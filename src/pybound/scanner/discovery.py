"""Filesystem discovery of importable Python modules.

Discovers ``.py`` files under one or more source roots, computes dotted
module names relative to each source root, and safely skips excluded
directories (build artifacts, virtualenvs, caches, etc.).
"""

from __future__ import annotations

from dataclasses import dataclass
import fnmatch
import os
from pathlib import Path

from pybound.errors import DiscoveryError, ErrorCode
from pybound.models.ir import ParseWarning

#: Directory and file patterns skipped when ``exclude`` is not configured.
#: Leading ``/`` anchors a pattern to the source root so top-level packaging
#: folders (``/build``, ``/dist``) are skipped without hiding real packages
#: such as ``myapp.build`` or ``myapp.dist``.
DEFAULT_EXCLUDES: tuple[str, ...] = (
    ".git",
    ".hg",
    ".svn",
    ".venv",
    "venv",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    "__pycache__",
    "/build",
    "/dist",
    "node_modules",
    ".tox",
    ".eggs",
)


@dataclass(frozen=True)
class DiscoveredFile:
    """A Python source file located during discovery with its module name."""

    module_name: str
    file_path: Path
    source_root: Path
    is_package: bool


def _is_excluded(name: str, relative_posix: str, exclude: tuple[str, ...]) -> bool:
    """True if a name or its POSIX relative path matches any exclude pattern.

    - Patterns starting with ``/`` are anchored to the source root (matched
      against ``relative_posix`` only).
    - Unanchored patterns match either the bare directory/file name or
      ``relative_posix``.
    """
    for pattern in exclude:
        if pattern.startswith("/"):
            anchored = pattern.lstrip("/")
            if relative_posix and fnmatch.fnmatchcase(relative_posix, anchored):
                return True
            continue
        if fnmatch.fnmatchcase(name, pattern):
            return True
        if relative_posix and fnmatch.fnmatchcase(relative_posix, pattern):
            return True
    return False


def _iter_python_files(
    root: Path, exclude: tuple[str, ...]
) -> list[tuple[Path, Path]]:
    """Yield ``(absolute_path, relative_path)`` for every importable ``.py`` file.

    Directories whose name is not a valid Python identifier (e.g.
    ``docs-src``) are skipped because nothing inside them can be imported.
    """
    found: list[tuple[Path, Path]] = []
    for dirpath, dirnames, filenames in os.walk(root):
        rel_dir = Path(dirpath).relative_to(root)
        kept_dirs: list[str] = []
        for dirname in sorted(dirnames):
            if not dirname.isidentifier():
                continue
            rel_subdir = dirname if rel_dir == Path(".") else (rel_dir / dirname).as_posix()
            if _is_excluded(dirname, rel_subdir, exclude):
                continue
            kept_dirs.append(dirname)
        dirnames[:] = kept_dirs
        for filename in sorted(filenames):
            if not filename.endswith(".py"):
                continue
            full_path = Path(dirpath) / filename
            rel_path = rel_dir / filename
            if not filename[:-3].isidentifier():
                continue
            rel_file = filename if rel_dir == Path(".") else rel_path.as_posix()
            if _is_excluded(filename, rel_file, exclude):
                continue
            found.append((full_path, rel_path))
    return found


def resolve_source_roots(
    root_path: Path, configured_roots: tuple[str, ...] = ()
) -> list[Path]:
    """Resolve the effective list of source roots to scan.

    ``configured_roots`` entries may be relative to ``root_path`` or absolute.
    When empty, auto-detect a ``src/`` layout when it exists and contains
    importable ``.py`` files.
    """
    root = Path(root_path)
    if not root.exists():
        raise DiscoveryError(
            f"Target path does not exist: {root}",
            code=ErrorCode.TARGET_NOT_FOUND,
            stage="discover",
            hint=(
                "Check the directory passed on the command line "
                "(or configured as target) before running pybound."
            ),
            context={"path": str(root)},
        )
    if not root.is_dir():
        raise DiscoveryError(
            f"Target path is not a directory: {root}",
            code=ErrorCode.TARGET_NOT_FOUND,
            stage="discover",
            hint="Pass the project root directory, not a single file.",
            context={"path": str(root)},
        )
    if configured_roots:
        resolved: list[Path] = []
        for entry in configured_roots:
            candidate = Path(entry)
            if not candidate.is_absolute():
                candidate = root / candidate
            if not candidate.is_dir():
                raise DiscoveryError(
                    f"Configured source root does not exist or is not a directory: {candidate}",
                    code=ErrorCode.TARGET_NOT_FOUND,
                    stage="discover",
                    hint=(
                        "Fix the source_roots entry in pybound.toml "
                        "(paths are relative to the project root)."
                    ),
                    context={"path": str(candidate)},
                )
            resolved.append(candidate)
        return resolved

    src_dir = root / "src"
    if src_dir.is_dir() and _iter_python_files(src_dir, DEFAULT_EXCLUDES):
        return [src_dir]
    return [root]


def discover_modules_with_warnings(
    root_path: Path,
    *,
    source_roots: tuple[str, ...] = (),
    exclude: tuple[str, ...] = DEFAULT_EXCLUDES,
) -> tuple[list[DiscoveredFile], list[ParseWarning]]:
    """Discover importable Python modules and report duplicate module collisions.

    When two files map to the same dotted module name (for example ``pkg.py``
    and ``pkg/__init__.py``, or collisions across multiple ``source_roots``),
    the first discovered file is kept and a ``W201`` warning is emitted for
    the shadowed file.
    """
    roots = resolve_source_roots(Path(root_path), source_roots)
    found: dict[str, DiscoveredFile] = {}
    warnings: list[ParseWarning] = []
    try:
        for root in roots:
            for full_path, rel_path in _iter_python_files(root, exclude):
                if rel_path.name == "__init__.py":
                    if len(rel_path.parts) == 1:
                        module_name = root.name
                    else:
                        module_name = ".".join(rel_path.parts[:-1])
                    is_package = True
                else:
                    module_name = ".".join((*rel_path.parts[:-1], rel_path.stem))
                    is_package = False

                if module_name in found:
                    existing = found[module_name]
                    warnings.append(
                        ParseWarning(
                            file_path=full_path,
                            message=(
                                f"Duplicate module name '{module_name}' ignored "
                                f"(already discovered at {existing.file_path})."
                            ),
                            line=None,
                            code="W201",
                        )
                    )
                    continue

                found[module_name] = DiscoveredFile(
                    module_name=module_name,
                    file_path=full_path,
                    source_root=root,
                    is_package=is_package,
                )
    except OSError as exc:
        raise DiscoveryError(
            f"Unable to walk source tree: {exc}",
            code=ErrorCode.DISCOVERY_IO_ERROR,
            stage="discover",
            hint=(
                "Check filesystem permissions or remove broken symlinks "
                "inside the source tree."
            ),
            context={"reason": str(exc)},
        ) from exc

    ordered = sorted(
        found.values(),
        key=lambda item: (item.module_name, str(item.file_path)),
    )
    return ordered, warnings


def discover_modules(
    root_path: Path,
    *,
    source_roots: tuple[str, ...] = (),
    exclude: tuple[str, ...] = DEFAULT_EXCLUDES,
) -> list[DiscoveredFile]:
    """Discover importable Python modules under ``root_path``."""
    discovered, _ = discover_modules_with_warnings(
        root_path,
        source_roots=source_roots,
        exclude=exclude,
    )
    return discovered
