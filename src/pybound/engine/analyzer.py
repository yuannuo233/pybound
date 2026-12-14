"""Six-stage analysis pipeline orchestrating discovery, parsing, graph, metrics, and rules."""

from __future__ import annotations

from dataclasses import dataclass, replace
import difflib
import logging
from pathlib import Path
import sys

from pybound import __version__
from pybound.config import PyBoundConfig, discover_config_path, load_config
from pybound.errors import DiscoveryError, ErrorCode
from pybound.graph import (
    build_dependency_graph,
    collapse_graph_by_depth,
    compute_metrics,
    filter_cycle_edges,
    find_cycles,
    focus_subgraph,
    restrict_internal_edges,
)
from pybound.models import AnalysisReport, CyclePath, DependencyGraph, ModuleInfo, ParseWarning
from pybound.rules import Rule, RuleContext, get_builtin_rules, matches_pattern, resolve_layer_index, run_rules
from pybound.scanner import (
    classify_modules,
    discover_modules,
    discover_modules_with_warnings,
    parse_module_imports,
    resolve_source_roots,
)
from pybound.trace import DiagnosticTracer

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class DoctorReport:
    """Typed diagnostics returned by :func:`diagnose_project`."""

    pybound_version: str
    python_version: str
    root_path: Path
    config_path: Path | None
    source_roots: tuple[Path, ...]
    module_count: int
    top_level_packages: tuple[str, ...]
    layer_rule_count: int
    forbid_rule_count: int
    cycles_enabled: bool
    private_enabled: bool
    declared_deps_enabled: bool
    advisories: tuple[str, ...] = ()

    @property
    def is_healthy(self) -> bool:
        return not self.advisories


def _check_suppression_tokens(
    modules: list[ModuleInfo],
    config: PyBoundConfig,
    active_rules: tuple[Rule, ...],
) -> list[ParseWarning]:
    """Emit W501 warnings when an inline ``# pybound: ignore[...]`` names an unknown rule."""
    known: set[str] = {"*"}
    for rule in active_rules:
        known.add(rule.rule_id.lower())
        known.add(rule.rule_name.lower())
    for layer_cfg in config.layers:
        known.add(layer_cfg.name.lower())
    for forbid_cfg in config.forbid:
        known.add(forbid_cfg.name.lower())

    known_sorted = sorted(known - {"*"})
    warnings: list[ParseWarning] = []
    seen: set[tuple[Path, int, str]] = set()
    for module in modules:
        for ref in module.imports:
            for token in sorted(ref.suppressed_rules):
                if token in known:
                    continue
                key = (ref.file_path, ref.line, token)
                if key in seen:
                    continue
                seen.add(key)
                close = difflib.get_close_matches(token, known_sorted, n=1)
                suggestion = f" Did you mean '{close[0]}'?" if close else ""
                warnings.append(
                    ParseWarning(
                        file_path=ref.file_path,
                        message=f"Unknown suppression tag '{token}' in `# pybound: ignore[...]`.{suggestion}",
                        line=ref.line,
                        code="W501",
                    )
                )
    return warnings


def analyze_project(
    root_path: Path,
    *,
    config: PyBoundConfig | None = None,
    config_path: Path | None = None,
    include_external: bool = False,
    include_stdlib: bool = False,
    ignore_syntax_errors: bool | None = None,
    rules: tuple[Rule, ...] | None = None,
) -> AnalysisReport:
    """Run the full pybound static analysis pipeline and return an immutable report."""
    resolved_root = Path(root_path).resolve()
    tracer = DiagnosticTracer()

    with tracer.stage("config") as details:
        active_config = config if config is not None else load_config(resolved_root, config_path)
        if ignore_syntax_errors is not None:
            active_config = replace(active_config, ignore_syntax_errors=ignore_syntax_errors)
        details["config_file"] = str(active_config.config_path) if active_config.config_path else "defaults"
        details["layer_rules"] = len(active_config.layers)
        details["forbid_rules"] = len(active_config.forbid)

    with tracer.stage("discover") as details:
        discovered, discovery_warnings = discover_modules_with_warnings(
            resolved_root,
            source_roots=active_config.source_roots,
            exclude=active_config.exclude,
        )
        details["files"] = len(discovered)
        details["warnings"] = len(discovery_warnings)
        if not discovered:
            raise DiscoveryError(
                f"No Python modules discovered under: {resolved_root}",
                code=ErrorCode.NO_PYTHON_FILES,
                stage="discover",
                context={
                    "root_path": str(resolved_root),
                    "source_roots": list(active_config.source_roots),
                },
                hint=(
                    "Check the target path, 'source_roots', and 'exclude' patterns in pybound.toml "
                    "or run 'pybound doctor' to inspect discovery settings."
                ),
            )

    with tracer.stage("parse") as details:
        parsed_modules: list[ModuleInfo] = []
        parse_warnings: list[ParseWarning] = list(discovery_warnings)
        for item in discovered:
            mod_info, mod_warnings = parse_module_imports(
                item,
                ignore_syntax_errors=active_config.ignore_syntax_errors,
            )
            parsed_modules.append(mod_info)
            parse_warnings.extend(mod_warnings)
        classified_modules = classify_modules(parsed_modules)
        total_imports = sum(len(m.imports) for m in classified_modules)
        details["modules"] = len(classified_modules)
        details["imports"] = total_imports
        details["warnings"] = len(parse_warnings)

    with tracer.stage("graph") as details:
        graph = build_dependency_graph(
            classified_modules,
            include_external=include_external,
            include_stdlib=include_stdlib,
        )
        cycles = find_cycles(
            graph,
            include_type_checking=active_config.cycles.include_type_checking,
            include_lazy=active_config.cycles.include_lazy,
            ignore_modules=active_config.cycles.ignore_modules,
        )
        details["nodes"] = len(graph.modules)
        details["edges"] = len(graph.edges)
        details["cycles"] = len(cycles)

    with tracer.stage("metrics") as details:
        metrics, summary = compute_metrics(graph, cycles)
        details["orphans"] = summary.orphan_count
        details["avg_instability"] = round(summary.average_instability, 3)

    with tracer.stage("rules") as details:
        active_rules = rules if rules is not None else get_builtin_rules()
        parse_warnings.extend(_check_suppression_tokens(classified_modules, active_config, active_rules))
        ctx = RuleContext(
            root_path=resolved_root,
            config=active_config,
            graph=graph,
            cycles=cycles,
        )
        rule_result = run_rules(ctx, rules=active_rules)
        details["violations"] = len(rule_result.violations)
        details["suppressed"] = rule_result.suppressed_count

    log.debug(
        "analysis complete: %d modules, %d cycles, %d violations",
        len(graph.modules),
        len(cycles),
        len(rule_result.violations),
    )
    return AnalysisReport(
        root_path=resolved_root,
        config_path=active_config.config_path,
        graph=graph,
        cycles=cycles,
        metrics=metrics,
        summary=summary,
        violations=rule_result.violations,
        warnings=tuple(parse_warnings),
        traces=tracer.records,
        suppressed_count=rule_result.suppressed_count,
        tool_version=__version__,
    )


def build_graph_view(
    root_path: Path,
    *,
    config_path: Path | None = None,
    depth: int | None = None,
    focus: str | None = None,
    hops: int = 1,
    include_external: bool = False,
    include_stdlib: bool = False,
) -> tuple[DependencyGraph, tuple[CyclePath, ...], AnalysisReport]:
    """Build a dependency graph view with optional depth collapse and focus slice.

    Before collapsing or slicing, internal edges are filtered with the same
    cycle-scope policy from ``pybound.toml`` so that ``TYPE_CHECKING`` imports
    do not turn into false cycles when packages are collapsed by ``--depth``.
    """
    resolved_root = Path(root_path).resolve()
    cfg = load_config(resolved_root, config_path)
    report = analyze_project(
        resolved_root,
        config=cfg,
        include_external=include_external,
        include_stdlib=include_stdlib,
    )
    graph = report.graph
    cycles = report.cycles

    if depth is not None or focus is not None:
        scoped_edges = filter_cycle_edges(
            graph,
            include_type_checking=cfg.cycles.include_type_checking,
            include_lazy=cfg.cycles.include_lazy,
            ignore_modules=cfg.cycles.ignore_modules,
        )
        graph = restrict_internal_edges(graph, scoped_edges)
        if depth is not None:
            graph = collapse_graph_by_depth(graph, depth)
        if focus is not None:
            graph = focus_subgraph(graph, focus, hops=hops)
        cycles = find_cycles(
            graph,
            include_type_checking=cfg.cycles.include_type_checking,
            include_lazy=cfg.cycles.include_lazy,
        )

    return graph, cycles, report


def diagnose_project(
    root_path: Path,
    *,
    config_path: Path | None = None,
) -> DoctorReport:
    """Inspect environment, configuration, source roots, and discovered modules."""
    resolved_root = Path(root_path).resolve()
    found_config = discover_config_path(resolved_root, config_path)
    cfg = load_config(resolved_root, config_path)
    roots = resolve_source_roots(resolved_root, cfg.source_roots)
    discovered = discover_modules(
        resolved_root,
        source_roots=cfg.source_roots,
        exclude=cfg.exclude,
    )
    module_names = [item.module_name for item in discovered]
    top_packages = tuple(sorted({name.split(".", 1)[0] for name in module_names}))

    advisories: list[str] = []
    if not module_names:
        advisories.append("No Python modules were discovered under the configured source_roots.")
    else:
        for rule_cfg in cfg.layers:
            matched_indices = {
                idx
                for name in module_names
                if (idx := resolve_layer_index(name, rule_cfg)) is not None
            }
            for idx, layer in enumerate(rule_cfg.layers):
                if idx not in matched_indices:
                    prefix = f"{rule_cfg.container}.{layer}" if rule_cfg.container else layer
                    advisories.append(
                        f"Layer rule '{rule_cfg.name}': layer '{prefix}' matched 0 modules (typo or empty?)."
                    )
        for rule_cfg in cfg.forbid:
            if not any(matches_pattern(name, rule_cfg.source) for name in module_names):
                advisories.append(
                    f"Forbid rule '{rule_cfg.name}': source pattern '{rule_cfg.source}' matched 0 modules."
                )

    if cfg.declared_deps.enabled:
        pyproject = Path(cfg.declared_deps.pyproject_path)
        if not pyproject.is_absolute():
            pyproject = resolved_root / pyproject
        if not pyproject.is_file():
            advisories.append(
                f"Rule R005 is enabled, but pyproject.toml was not found at {pyproject}."
            )

    return DoctorReport(
        pybound_version=__version__,
        python_version=sys.version.split()[0],
        root_path=resolved_root,
        config_path=found_config,
        source_roots=tuple(roots),
        module_count=len(discovered),
        top_level_packages=top_packages,
        layer_rule_count=len(cfg.layers),
        forbid_rule_count=len(cfg.forbid),
        cycles_enabled=cfg.cycles.enabled,
        private_enabled=cfg.private.enabled,
        declared_deps_enabled=cfg.declared_deps.enabled,
        advisories=tuple(advisories),
    )
