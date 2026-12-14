"""R005: Verify third-party imports are declared in pyproject.toml."""

from __future__ import annotations

from pathlib import Path
import re
import tomllib
from typing import Any

from pybound.errors import ErrorCode, RuleError
from pybound.models.ir import ImportKind
from pybound.models.report import Violation
from pybound.rules.base import (
    RuleContext,
    RuleResult,
    is_ref_suppressed,
    parse_severity,
    should_skip_by_scope,
)

# Common import-name -> PyPI distribution name mappings.
DEFAULT_PACKAGE_ALIASES: dict[str, str] = {
    "PIL": "pillow",
    "yaml": "pyyaml",
    "cv2": "opencv-python",
    "bs4": "beautifulsoup4",
    "sklearn": "scikit-learn",
    "dotenv": "python-dotenv",
    "dateutil": "python-dateutil",
    "Crypto": "pycryptodome",
    "jwt": "pyjwt",
    "attr": "attrs",
    "serial": "pyserial",
    "OpenSSL": "pyopenssl",
    "wx": "wxpython",
    "gi": "pygobject",
    "pkg_resources": "setuptools",
    "dns": "dnspython",
    "magic": "python-magic",
    "fitz": "pymupdf",
    "docx": "python-docx",
    "pptx": "python-pptx",
}

_REQ_NAME_RE = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")


def normalize_dist_name(name: str) -> str:
    """Normalize a Python distribution name according to PEP 503."""
    return re.sub(r"[-_.]+", "-", name.strip()).lower()


def _extract_requirement_name(spec: str) -> str | None:
    match = _REQ_NAME_RE.match(spec)
    if not match:
        return None
    return normalize_dist_name(match.group(1))


def _load_declared_distributions(
    pyproject_path: Path,
    include_optional_groups: tuple[str, ...],
) -> set[str]:
    if not pyproject_path.is_file():
        raise RuleError(
            f"Rule R005 (declared_deps) could not find pyproject.toml at: {pyproject_path}",
            code=ErrorCode.RULE_CONFIG_INVALID,
            stage="rules",
            context={"pyproject_path": str(pyproject_path)},
            hint="Set declared_deps.pyproject_path to a valid file or disable [declared_deps].",
        )
    try:
        data: dict[str, Any] = tomllib.loads(pyproject_path.read_bytes().decode("utf-8-sig"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise RuleError(
            f"Rule R005 failed to parse {pyproject_path}: {exc}",
            code=ErrorCode.RULE_CONFIG_INVALID,
            stage="rules",
            context={"pyproject_path": str(pyproject_path)},
            hint="Fix the syntax error in pyproject.toml.",
        ) from exc

    declared: set[str] = set()
    project = data.get("project")
    if isinstance(project, dict):
        # The project's own distribution name is always allowed.
        proj_name = project.get("name")
        if isinstance(proj_name, str) and proj_name:
            declared.add(normalize_dist_name(proj_name))

        deps = project.get("dependencies", [])
        if isinstance(deps, list):
            for spec in deps:
                if isinstance(spec, str) and (name := _extract_requirement_name(spec)):
                    declared.add(name)

        opt_deps = project.get("optional-dependencies", {})
        if isinstance(opt_deps, dict):
            for group in include_optional_groups:
                group_items = opt_deps.get(group, [])
                if isinstance(group_items, list):
                    for spec in group_items:
                        if isinstance(spec, str) and (name := _extract_requirement_name(spec)):
                            declared.add(name)

    # PEP 735 [dependency-groups]
    dep_groups = data.get("dependency-groups", {})
    if isinstance(dep_groups, dict):
        for group in include_optional_groups:
            group_items = dep_groups.get(group, [])
            if isinstance(group_items, list):
                for spec in group_items:
                    if isinstance(spec, str) and (name := _extract_requirement_name(spec)):
                        declared.add(name)

    return declared


class DeclaredDepsRule:
    """Checks third-party imports against dependencies declared in ``pyproject.toml``."""

    rule_id = "R005"
    rule_name = "undeclared-dependency"

    def evaluate(self, ctx: RuleContext) -> RuleResult:
        cfg = ctx.config.declared_deps
        if not cfg.enabled:
            return RuleResult()

        pyproject = Path(cfg.pyproject_path)
        if not pyproject.is_absolute():
            pyproject = ctx.root_path / pyproject

        declared = _load_declared_distributions(pyproject, cfg.include_optional_groups)

        aliases: dict[str, str] = {
            k.lower(): normalize_dist_name(v) for k, v in DEFAULT_PACKAGE_ALIASES.items()
        }
        for import_name, dist_name in cfg.package_aliases.items():
            aliases[import_name.lower()] = normalize_dist_name(dist_name)

        ignored = {pkg.strip().lower() for pkg in cfg.ignore_packages if pkg.strip()}

        severity = parse_severity(cfg.severity)
        violations: list[Violation] = []
        suppressed = 0

        for mod_name in sorted(ctx.graph.modules):
            mod_info = ctx.graph.modules[mod_name]
            for ref in mod_info.imports:
                if ref.kind != ImportKind.THIRD_PARTY:
                    continue
                if should_skip_by_scope(
                    ref,
                    allow_type_checking=cfg.allow_type_checking,
                    allow_lazy=False,
                ):
                    continue

                top_pkg = ref.top_level_package
                if not top_pkg:
                    continue

                expected_dist = aliases.get(top_pkg.lower(), normalize_dist_name(top_pkg))
                if top_pkg.lower() in ignored:
                    continue
                if expected_dist in declared:
                    continue

                if is_ref_suppressed(ref, self.rule_id, self.rule_name):
                    suppressed += 1
                    continue

                alias_note = (
                    f" (mapped to distribution '{expected_dist}')"
                    if expected_dist != normalize_dist_name(top_pkg)
                    else ""
                )
                violations.append(
                    Violation(
                        rule_id=self.rule_id,
                        rule_name=self.rule_name,
                        severity=severity,
                        message=(
                            f"Third-party package '{top_pkg}'{alias_note} imported by '{mod_name}' "
                            f"is not declared in {pyproject.name}."
                        ),
                        source_module=mod_name,
                        target_module=ref.target_module,
                        file_path=ref.file_path,
                        line=ref.line,
                        col=ref.col,
                        hint=(
                            f"Add '{expected_dist}' to [project].dependencies in {pyproject.name}, "
                            f"or map an alias in [declared_deps.package_aliases]."
                        ),
                    )
                )

        return RuleResult(violations=tuple(violations), suppressed_count=suppressed)
