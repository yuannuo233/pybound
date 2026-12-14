"""Intermediate representation (IR) models produced by the scanner layer."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path


class ImportKind(str, Enum):
    """Origin classification of an import target."""

    INTERNAL = "internal"
    STDLIB = "stdlib"
    THIRD_PARTY = "third_party"
    UNRESOLVED = "unresolved"


class ImportScope(str, Enum):
    """Execution context in which an import statement appears.

    ``TOP_LEVEL`` imports run when the module is imported. The others do not:
    ``TYPE_CHECKING`` (under ``if TYPE_CHECKING:``), ``MAIN_GUARD`` (under
    ``if __name__ == "__main__":``) and ``LAZY`` (inside a function body).
    """

    TOP_LEVEL = "top_level"
    TYPE_CHECKING = "type_checking"
    LAZY = "lazy"
    MAIN_GUARD = "main_guard"


@dataclass(frozen=True)
class ImportRef:
    """Single resolved import statement inside a Python module."""

    source_module: str
    target_module: str
    raw_target: str
    imported_name: str | None
    file_path: Path
    line: int
    col: int
    is_relative: bool = False
    relative_level: int = 0
    scope: ImportScope = ImportScope.TOP_LEVEL
    kind: ImportKind = ImportKind.UNRESOLVED
    suppressed_rules: frozenset[str] = field(default_factory=frozenset)
    is_dynamic: bool = False

    @property
    def top_level_package(self) -> str:
        """Top-level distribution/import package name (first dotted segment)."""
        if not self.target_module:
            return ""
        return self.target_module.split(".", 1)[0]

    def to_dict(self) -> dict[str, object]:
        return {
            "source_module": self.source_module,
            "target_module": self.target_module,
            "raw_target": self.raw_target,
            "imported_name": self.imported_name,
            "file_path": str(self.file_path),
            "line": self.line,
            "col": self.col,
            "is_relative": self.is_relative,
            "relative_level": self.relative_level,
            "scope": self.scope.value,
            "kind": self.kind.value,
            "suppressed_rules": sorted(self.suppressed_rules),
            "is_dynamic": self.is_dynamic,
        }


@dataclass(frozen=True)
class ParseWarning:
    """Non-fatal issue discovered while reading or parsing a source file."""

    file_path: Path
    message: str
    line: int | None = None
    code: str = "W301"

    def to_dict(self) -> dict[str, object]:
        return {
            "file_path": str(self.file_path),
            "message": self.message,
            "line": self.line,
            "code": self.code,
        }


@dataclass(frozen=True)
class ModuleInfo:
    """Discovered Python module with its parsed imports."""

    name: str
    file_path: Path
    source_root: Path
    is_package: bool
    imports: tuple[ImportRef, ...] = ()
    line_count: int = 0

    @property
    def parent_package(self) -> str:
        """Parent package dotted name, or empty string for top-level modules."""
        if "." not in self.name:
            return ""
        return self.name.rsplit(".", 1)[0]

    @property
    def top_level_package(self) -> str:
        return self.name.split(".", 1)[0]

    def to_dict(self) -> dict[str, object]:
        return {
            "name": self.name,
            "file_path": str(self.file_path),
            "source_root": str(self.source_root),
            "is_package": self.is_package,
            "line_count": self.line_count,
            "import_count": len(self.imports),
        }
