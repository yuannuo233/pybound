# pybound Architecture & Debugging Guide

This document explains how `pybound` is layered, how every subsystem isolates its responsibilities, and where to look first when diagnosing a bug.

## Layered Architecture

Dependencies flow strictly downward. Lower layers never import higher layers, and peer subsystems do not import one another. These constraints are not just documentation — they are enforced automatically on every test run via [`pybound.toml`](../pybound.toml) and [`tests/integration/test_self_check.py`](../tests/integration/test_self_check.py).

```mermaid
graph TD
  n0["pybound (package root)"]
  n1["pybound.__main__"]
  n2["pybound.cli"]
  n4["pybound.engine"]
  n9["pybound.rules"]
  n8["pybound.reporters"]
  n3["pybound.config"]
  n10["pybound.scanner"]
  n6["pybound.graph"]
  n7["pybound.models"]
  n11["pybound.trace"]
  n5["pybound.errors"]

  n1 --> n2
  n2 --> n0
  n2 --> n4
  n2 --> n8
  n2 --> n3
  n2 --> n7
  n2 --> n11
  n2 --> n5
  n4 --> n9
  n4 --> n0
  n4 --> n3
  n4 --> n10
  n4 --> n6
  n4 --> n7
  n4 --> n11
  n4 --> n5
  n9 --> n3
  n9 --> n7
  n9 --> n5
  n8 --> n7
  n8 --> n5
  n3 --> n10
  n3 --> n7
  n3 --> n5
  n10 --> n7
  n10 --> n5
  n6 --> n7
  n6 --> n5
  n7 --> n11
```

### Subsystem Responsibilities

| Layer | Package | Responsibility | Must NOT Depend On |
| :--- | :--- | :--- | :--- |
| Foundation | `pybound.errors` | `ErrorCode` enum (`E1xx`–`E6xx`) and structured `PyBoundError` hierarchy | Any internal module |
| Foundation | `pybound.trace` | `StageTrace` and `DiagnosticTracer` for per-stage timing | Any internal module |
| Data Models | `pybound.models` | Frozen dataclasses (`ImportRef`, `ModuleInfo`, `DependencyGraph`, `Violation`, `AnalysisReport`) | `scanner`, `graph`, `config`, `rules`, `reporters`, `engine`, `cli` |
| Graph | `pybound.graph` | Graph building, `--depth` collapsing, `--focus` slicing, iterative Tarjan SCC cycles, coupling metrics | `scanner`, `config`, `rules`, `reporters`, `engine`, `cli` |
| Scanner | `pybound.scanner` | Module discovery (`src/` & flat layouts), AST import parsing, scope/suppression extraction, classification | `graph`, `config`, `rules`, `reporters`, `engine`, `cli` |
| Config | `pybound.config` | Typed config schema, TOML loading, strict validation with typo suggestions, `init` template | `graph`, `rules`, `reporters`, `engine`, `cli` |
| Reporters | `pybound.reporters` | Text, JSON, SARIF 2.1.0, Mermaid, DOT, ASCII renderers (mutually isolated) | `config`, `scanner`, `graph`, `rules`, `engine`, `cli` |
| Rules | `pybound.rules` | Five isolated rules (`R001`–`R005`) operating on immutable `RuleContext` | `scanner`, `graph`, `reporters`, `engine`, `cli` |
| Engine | `pybound.engine` | Six-stage pipeline (`config -> discover -> parse -> graph -> metrics -> rules`) & `doctor` | `reporters`, `cli` |
| CLI | `pybound.cli` | Argument parsing, subcommand dispatch, file I/O, exit codes (`0/1/2/3/130`) | `scanner`, `rules` directly (must go through `engine`) |

## Six-Stage Analysis Pipeline

Running `pybound check . --trace` prints timing and counters for each stage:

1. **`config`** (`pybound.config.loader` + `validator`): locate and validate `pybound.toml`.
2. **`discover`** (`pybound.scanner.discovery`): find importable `.py` files, honor root-anchored excludes (e.g. `/build`, `/dist`), assign dotted module names, and emit `W201` warnings on duplicate module-name collisions.
3. **`parse`** (`pybound.scanner.ast_parser` + `classifier`): decode files via PEP 263 `tokenize.detect_encoding`, extract static and literal dynamic (`importlib.import_module` / `__import__`) imports, resolve relative paths, tag `TOP_LEVEL`/`TYPE_CHECKING`/`MAIN_GUARD`/`LAZY` scopes with sound boolean guard analysis, convert UTF-8 byte offsets to character columns, parse `# pybound: ignore[...]` from `tokenize.COMMENT` tokens only, and classify internal/stdlib/third-party.
4. **`graph`** (`pybound.graph.builder` + `cycles`): assemble directed graph and compute a deterministic cycle cover for every non-trivial SCC via iterative Tarjan + BFS (excluding `MAIN_GUARD` edges).
5. **`metrics`** (`pybound.graph.metrics`): compute per-module `Ca`, `Ce`, external deps, instability, orphans, and project summary.
6. **`rules`** (`pybound.rules.*`): validate inline suppression tags (`W501` warnings with typo hints), evaluate all enabled rules, and sort violations deterministically.

## Error Code Reference

Every predictable failure carries a subsystem-scoped code:

| Code | Stage | Exception | Meaning | Where to Inspect |
| :--- | :--- | :--- | :--- | :--- |
| `E101` | `config` | `ConfigError` | Explicit `--config` file not found | `src/pybound/config/loader.py` |
| `E102` | `config` | `ConfigError` | TOML syntax or UTF-8 decode error | `src/pybound/config/loader.py` |
| `E103` | `config` | `ConfigError` | Unknown option, wrong type, or duplicate rule name | `src/pybound/config/validator.py` |
| `E104` | `config` | `ConfigError` | `pybound.toml` already exists during `init` | `src/pybound/config/template.py` |
| `E105` | `config` | `ConfigError` | OS I/O error reading/writing config | `src/pybound/config/loader.py` / `template.py` |
| `E201` | `discover` | `DiscoveryError` | Target path or configured `source_roots` does not exist / is not a dir | `src/pybound/scanner/discovery.py` |
| `E202` | `discover` | `DiscoveryError` | OS error walking the source tree | `src/pybound/scanner/discovery.py` |
| `E203` | `discover` | `DiscoveryError` | Zero Python files found under target | `src/pybound/engine/analyzer.py` |
| `E301` | `parse` | `ParseError` | Unable to read or decode a `.py` file as UTF-8 | `src/pybound/scanner/ast_parser.py` |
| `E302` | `parse` | `ParseError` | Python `SyntaxError` (unless `--ignore-syntax-errors`) | `src/pybound/scanner/ast_parser.py` |
| `E401` | `graph` | `GraphError` | `--focus` module/prefix not found in graph | `src/pybound/graph/builder.py` |
| `E402` | `graph` | `GraphError` | `--depth` less than 1 | `src/pybound/graph/builder.py` |
| `E501` | `rules` | `RuleError` | Rule configuration invalid (e.g., R005 missing `pyproject.toml`) | `src/pybound/rules/declared_deps.py` |
| `E502` | `rules` | `RuleError` | Unexpected rule evaluation failure | `src/pybound/rules/` |
| `E601` | `report` | `OutputError` | Unknown output format requested | `src/pybound/reporters/__init__.py` |
| `E602` | `report` | `OutputError` | Unable to write `--output` file | `src/pybound/cli/commands.py` |

## Bug Localization Cheat Sheet

| Symptom | First File to Check |
| :--- | :--- |
| A file is missing or unexpectedly scanned | `src/pybound/scanner/discovery.py` |
| Relative import (`from ..x import y`) resolved wrong | `src/pybound/scanner/ast_parser.py` |
| `from pkg import submod` points to `pkg` instead of `pkg.submod`, or stdlib misclassified | `src/pybound/scanner/classifier.py` |
| Duplicate edges after `--depth` or missing nodes in `--focus` | `src/pybound/graph/builder.py` |
| Missing/extra cycle or wrong representative cycle path | `src/pybound/graph/cycles.py` |
| Wrong `Ca`, `Ce`, or `Instability` number | `src/pybound/graph/metrics.py` |
| Wrong violation from a specific rule | `src/pybound/rules/{layers,forbid,cycles,private,declared_deps}.py` |
| Formatting glitch in Text / JSON / SARIF / Mermaid / DOT / ASCII | `src/pybound/reporters/<format>.py` |
| Wrong CLI flag, exit code, or `--trace` destination | `src/pybound/cli/{parser,commands,main}.py` |
