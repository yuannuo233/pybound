# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - 2026-12-14

### Added
- **Zero-dependency Python 3.11+ core** built solely on the Python standard library (`ast`, `tomllib`, `sys.stdlib_module_names`, `unittest`).
- **Scanner subsystem** (`pybound.scanner`): automatic `src/` and flat-layout module discovery with root-anchored excludes (`/build`, `/dist`) and duplicate-module `W201` warnings; PEP 263 encoding-aware AST parsing with relative-import resolution, sound boolean `TYPE_CHECKING` / `__name__ == "__main__"` / lazy scope tracking, literal `importlib.import_module` & `__import__` detection, Unicode character column offsets, `tokenize`-based comment-only `# pybound: ignore[...]` parsing, and internal/stdlib/third-party classification.
- **Graph subsystem** (`pybound.graph`): directed dependency graph construction, `--depth` package collapsing with edge merging, `--focus` upstream/downstream subgraph slicing, iterative Tarjan SCC cycle-cover detection (covering every node in tangled multi-cycle SCCs), and Robert C. Martin coupling metrics (`Ca`, `Ce`, `Instability`, orphans).
- **Declarative rule engine** (`pybound.rules`):
  - `R001` (`layer-violation`): top-down architectural layer enforcement (strict and non-strict).
  - `R002` (`forbidden-import`): glob-based targeted import prohibitions (internal or external).
  - `R003` (`circular-import`): circular dependency detection between internal modules (exempting `if __name__ == "__main__":` guards).
  - `R004` (`private-import`): cross-package private (`_prefixed`) module encapsulation.
  - `R005` (`undeclared-dependency`): third-party imports verified against `pyproject.toml` dependencies, optional groups, PEP 735 dependency groups, and package aliases.
  - `W501` warning for typos or unknown tags in inline `# pybound: ignore[...]` comments.
- **Multi-format reporters** (`pybound.reporters`): Text, JSON, RFC 3986 URI-encoded SARIF v2.1.0, Mermaid, Graphviz DOT, and ASCII tree.
- **CLI** (`pybound.cli`): `check`, `graph`, `metrics`, `init`, and `doctor` subcommands with `--trace` stage timing diagnostics and structured error codes (`E101`–`E602`).
- **Dogfooding self-check**: `pybound.toml` enforces `pybound`'s own layered architecture and subsystem isolation on every test run.
- **Example application**: `examples/sample_app` demonstrating all five rules and targeted inline suppression.
