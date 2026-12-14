# pybound

**Zero-dependency Python module architecture boundary, cycle, and dependency analyzer.**

[中文说明 (README_ZH.md)](README_ZH.md) · [Architecture & Debugging Guide](docs/ARCHITECTURE.md) · [Contributing](CONTRIBUTING.md)

> **License:** [PolyForm Noncommercial 1.0.0](LICENSE.md) — free for personal, educational, and other noncommercial use. Commercial use requires a separate license.

`pybound` statically parses your Python codebase with the standard library (`ast` + `tomllib`), builds the full module dependency graph, detects circular imports, enforces layered architecture boundaries, guards private modules, verifies third-party imports against `pyproject.toml`, and exports reports in **Text**, **JSON**, **SARIF 2.1.0**, **Mermaid**, **Graphviz DOT**, and **ASCII**.

- **Zero runtime dependencies** — pure Python 3.11+ standard library.
- **Fast static analysis** — never imports or executes your application code, respects PEP 263 `# coding:` declarations, and tracks literal `importlib.import_module(...)` / `__import__(...)` calls.
- **Scope-aware** — distinguishes top-level imports, `if TYPE_CHECKING:` blocks (including aliases and compound boolean conditions), `if __name__ == "__main__":` guards, and function-level lazy imports; parses `# pybound: ignore[...]` only from real Python comments via `tokenize`.
- **CI-ready** — deterministic exit codes (`0` pass, `1` violations, `2` config/runtime error) and RFC 3986 percent-encoded SARIF 2.1.0 output.
- **Self-enforcing** — `pybound` validates its own 11-layer architecture and subsystem isolation on every test run.

---

## Quick Start

Run directly from a checkout (no installation required):

```bash
# Inspect the bundled demo project (triggers R001, R003, R004, R005 and suppresses R002)
PYTHONPATH=src python -m pybound check examples/sample_app

# Generate a starter pybound.toml in your project
PYTHONPATH=src python -m pybound init /path/to/your/project

# Validate your config and discovered modules
PYTHONPATH=src python -m pybound doctor /path/to/your/project

# Export a package-level Mermaid dependency diagram
PYTHONPATH=src python -m pybound graph . --depth 2 --format mermaid
```

Or install it as a package to get the `pybound` command (requires Python 3.11+):

```bash
# from a clone of this repository
pip install .

# or straight from GitHub
pip install git+https://github.com/yuannuo233/pybound.git

pybound check . --trace
```

---

## Built-in Rules

| Rule ID | Name | What It Checks |
| :--- | :--- | :--- |
| **R001** | `layer-violation` | Enforces top-down architectural layers (`[[layers]]`). Supports `strict` mode (adjacent layers only) and scope exemptions. |
| **R002** | `forbidden-import` | Blocks imports matching `source -> target` glob patterns (`[[forbid]]`), for both internal modules and third-party libraries. |
| **R003** | `circular-import` | Detects circular dependencies via iterative Tarjan SCC and reports the shortest representative cycle path with source line evidence. |
| **R004** | `private-import` | Prevents importing `_private` modules from outside their owning package (dunder modules like `__main__` are allowed). |
| **R005** | `undeclared-dependency` | Verifies third-party imports against `[project].dependencies`, optional extras, and PEP 735 `[dependency-groups]` in `pyproject.toml`, with built-in and custom import-to-PyPI aliases. |

### Inline Suppression

Suppress specific rules (or all rules) on an import statement:

```python
from sample_app.api.routes import list_orders  # pybound: ignore[R002]
import legacy_sdk  # pybound: ignore[R005]
from app.internal import helper  # pybound: ignore
```

---

## CLI Commands

| Command | Purpose | Key Flags |
| :--- | :--- | :--- |
| `pybound check [PATH]` | Run all enabled architecture and dependency rules | `--config`, `--format {text,json,sarif}`, `--output`, `--fail-on {error,warning,info}`, `--no-color`, `--trace`, `--ignore-syntax-errors` |
| `pybound graph [PATH]` | Export the dependency graph | `--format {mermaid,dot,ascii}`, `--depth N`, `--focus MODULE`, `--hops N`, `--include-external`, `--include-stdlib`, `--output`, `--trace` |
| `pybound metrics [PATH]` | Print module coupling (`Ca`, `Ce`, `Instability`, orphans) | `--format {text,json}`, `--sort {module,ca,ce,instability}`, `--output`, `--no-color`, `--trace` |
| `pybound init [PATH]` | Generate a starter `pybound.toml` | `--force` |
| `pybound doctor [PATH]` | Validate config, source roots, and warn on dead rules | `--config` |

### Exit Codes

- `0` — Success (no violations at or above `--fail-on`, or non-check command succeeded).
- `1` — Violations found meeting `--fail-on` (or `doctor` reported configuration advisories).
- `2` — Predictable configuration, discovery, parse, or I/O error (`PyBoundError` with `E1xx`–`E6xx` code and hint).
- `3` — Unexpected internal error (re-run with `--trace` for full traceback).

---

## Example Configuration (`pybound.toml`)

```toml
source_roots = ["src"]

[[layers]]
name = "app-layers"
container = "sample_app"
layers = ["api", "service", "domain"]
strict = false
allow_type_checking = true
severity = "error"

[[forbid]]
name = "domain-no-http"
source = "sample_app.domain.*"
target = "requests"
reason = "Keep domain logic free of HTTP clients."
severity = "error"

[cycles]
enabled = true
allow_type_checking = true
allow_lazy = false

[private]
enabled = true
allow_same_top_level = false

[declared_deps]
enabled = true
pyproject_path = "pyproject.toml"
include_optional_groups = []
package_aliases = { yaml = "PyYAML", PIL = "Pillow" }
severity = "warning"
```

---

## Sample Output

Running `PYTHONPATH=src python -m pybound check examples/sample_app` produces:

```text
pybound v0.1.0
root: .../examples/sample_app  (config: .../examples/sample_app/pybound.toml)

Summary
  modules:         10
  internal edges:  10
  external deps:   2
  cycles:          1
  violations:      3 error, 1 warning, 0 info
  suppressed:      1
  failing on:      error

Violations
  [R004] ERROR  .../api/routes.py:9:0  sample_app.api.routes -> sample_app.domain._secret  private-import
      Module 'sample_app.api.routes' imports private module 'sample_app.domain._secret' (owned by package 'sample_app.domain').
      hint: Import from the public API of 'sample_app.domain' instead of accessing private member '_secret'.
...
== FAIL ==
```

---

## Running Tests

No third-party test runner is needed:

```bash
python -m unittest discover -s tests -t . -v
```

This runs unit tests for every subsystem, end-to-end CLI tests, and the self-architecture dogfooding test (`tests/integration/test_self_check.py`).

## License

Copyright 2026 yuannuo233. Licensed under the [PolyForm Noncommercial License 1.0.0](LICENSE.md).

- **Free for noncommercial use** — personal study, hobby projects, research, and use by schools, charities, and public institutions.
- **Commercial use is not permitted** without a separate license from the author; to discuss one, please open an issue.

The code is public, but this is not an OSI-approved open-source license, because it excludes commercial use.
