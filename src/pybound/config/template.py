"""Starter configuration generator behind ``pybound init``."""

from __future__ import annotations

from pathlib import Path

from pybound.errors import ConfigError, ErrorCode

_NON_PACKAGE_DIRS = frozenset({"tests", "test", "docs", "examples", "scripts", "build", "dist", "venv"})


def guess_package(root_path: Path) -> tuple[str | None, str]:
    """Guess ``(primary_package, source_root)`` from the project layout.

    Prefers a ``src/`` layout and returns ``"."`` as the source root for flat
    layouts. ``None`` is returned as the package when nothing can be guessed.
    """
    src_dir = root_path / "src"
    search_dir = src_dir if src_dir.is_dir() else root_path
    source_root = "src" if src_dir.is_dir() else "."

    candidates: list[str] = []
    try:
        entries = sorted(search_dir.iterdir(), key=lambda item: item.name)
    except OSError:
        return None, source_root
    for entry in entries:
        name = entry.name
        if name.startswith(".") or name in _NON_PACKAGE_DIRS or not name.isidentifier():
            continue
        if entry.is_dir() and (entry / "__init__.py").is_file():
            candidates.append(name)
    return (candidates[0] if candidates else None), source_root


def render_init_template(root_path: Path) -> str:
    """Build a ready-to-edit ``pybound.toml`` tailored to ``root_path``."""
    package, source_root = guess_package(root_path)
    package_name = package or "my_package"
    if source_root == "src":
        roots_line = 'source_roots = ["src"]'
    else:
        roots_line = '# source_roots = ["."]   # flat layout: leave unset to scan the project root'

    return f'''# pybound configuration — Python architecture boundary checker.
# Validate your setup with: pybound doctor .

# Directories that hold importable Python packages (relative to this file).
{roots_line}

# Glob patterns skipped during discovery (leading '/' anchors to source root).
exclude = [".git", ".venv", "venv", "__pycache__", "/build", "/dist"]

# ── R003 · Circular dependencies ───────────────────────────────────────────
[cycles]
enabled = true
allow_type_checking = true   # imports under `if TYPE_CHECKING:` are not edges
allow_lazy = false           # imports inside functions are still edges
severity = "error"

# ── R004 · Private modules (`_name` may only be imported by siblings) ──────
[private]
enabled = true
allow_same_top_level = false
allow_type_checking = false
ignore_modules = []
severity = "error"

# ── R005 · Third-party imports must be declared in pyproject.toml ──────────
[declared_deps]
enabled = false
pyproject_path = "pyproject.toml"
include_optional_groups = []
ignore_packages = []
package_aliases = {{}}        # e.g. {{ yaml = "PyYAML", PIL = "Pillow" }}
severity = "warning"

# ── R001 · Layer boundaries (uncomment and adapt) ──────────────────────────
# Layers are listed from the highest (entry points) to the lowest (foundation).
# A layer may only import from layers below it.
# [[layers]]
# name = "{package_name}-layers"
# container = "{package_name}"
# layers = ["cli", "service", "domain"]
# strict = false               # true: only the immediately lower layer is allowed
# allow_type_checking = true
# severity = "error"

# ── R002 · Forbidden dependencies (uncomment and adapt) ─────────────────────
# [[forbid]]
# name = "domain-stays-pure"
# source = "{package_name}.domain.*"
# target = "requests"
# reason = "The domain layer must not depend on an HTTP client."
# severity = "error"
'''


def write_init_config(root_path: Path, *, force: bool = False) -> Path:
    """Write a starter ``pybound.toml`` into ``root_path`` and return its path."""
    target = root_path / "pybound.toml"
    if target.exists() and not force:
        raise ConfigError(
            f"Configuration file already exists: {target}",
            code=ErrorCode.CONFIG_INIT_EXISTS,
            stage="config",
            context={"path": str(target)},
            hint="Pass --force to overwrite it.",
        )

    content = render_init_template(root_path)
    try:
        with target.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
    except OSError as exc:
        raise ConfigError(
            f"Could not write configuration file: {target}",
            code=ErrorCode.CONFIG_IO_ERROR,
            stage="config",
            context={"path": str(target), "os_error": exc.strerror or str(exc)},
            hint="Check that the directory is writable.",
        ) from exc
    return target
