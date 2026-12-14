# Contributing to pybound

Thanks for your interest in contributing to **pybound**. The project aims to stay **stdlib-only**, **strictly modular**, and **easy to debug**.

## Licensing of Contributions

pybound is licensed under the [PolyForm Noncommercial License 1.0.0](LICENSE.md), which permits noncommercial use only. By opening a pull request, you agree that your contributions will be licensed under those same terms — so only submit work you have the right to license this way.

## Design Principles

1. **Zero runtime dependencies**: Python 3.11+ standard library only. Do not add third-party packages to `pyproject.toml`.
2. **Strict module boundaries**: Every subsystem has a single clear responsibility, enforced automatically by `pybound.toml` and `tests/integration/test_self_check.py`.
3. **Immutable data contracts**: Public models in `pybound.models` are frozen dataclasses with `.to_dict()` serialization.
4. **Actionable errors**: Intentional failures raise a `PyBoundError` subclass carrying a stable `ErrorCode`, `stage`, `context`, and `hint`.

## Module Map

```text
src/pybound/
├── errors.py              ErrorCode (E1xx–E6xx) & exception hierarchy
├── trace.py               StageTrace & DiagnosticTracer
├── models/                Immutable data contracts (IR, graph, report)
├── graph/                 Graph builder, depth collapse, focus slice, Tarjan cycles, metrics
├── scanner/               Filesystem discovery, AST parser, import classifier
├── config/                Typed schema, TOML loader, validator, init template
├── reporters/             Output formatters (text, json, sarif, mermaid, dot, ascii)
├── rules/                 Pluggable rules (R001..R005) — isolated from each other
├── engine/                6-stage analysis pipeline & doctor diagnostics
└── cli/                   Argument parser, subcommand handlers, exit codes
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the complete dependency map, error-code index, and bug-localization guide.

## Adding a Built-In Rule

1. Add any needed config dataclass in `src/pybound/config/schema.py` and validate it in `src/pybound/config/validator.py`.
2. Create a dedicated module `src/pybound/rules/<your_rule>.py` implementing the `Rule` protocol (`rule_id`, `rule_name`, `evaluate(ctx) -> RuleResult`). Besides the shared helpers in `pybound.rules.base`, import only `pybound.config`, `pybound.models`, and `pybound.errors` — never `scanner`, `graph`, or `reporters`.
3. Register the rule in `get_builtin_rules()` in `src/pybound/rules/__init__.py`.
4. Add SARIF metadata in `src/pybound/reporters/sarif.py` (`_BUILTIN_RULES`).
5. Add unit tests in `tests/unit/test_rules.py`.

## Adding a Reporter

1. Create a standalone module under `src/pybound/reporters/` implementing `ReportFormatter` or `GraphFormatter` from `base.py`.
2. Import only `pybound.errors`, `pybound.models`, `pybound.reporters.base`, and Python stdlib. Never import another reporter or any engine/scanner/rule module.
3. Register the format name in `src/pybound/reporters/__init__.py`.
4. Add unit tests in `tests/unit/test_reporters.py`.

## Running Checks Locally

```bash
# Run the full unit + integration + self-architecture test suite
python -m unittest discover -s tests -t . -v

# Validate pybound's own config and module discovery
PYTHONPATH=src python -m pybound doctor .

# Enforce pybound's own architecture rules with stage tracing
PYTHONPATH=src python -m pybound check . --trace
```
