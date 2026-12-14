"""Classification of import targets as internal, stdlib, or third-party.

Uses the set of discovered module names to decide whether an import target
belongs to the analyzed project (including partial dotted prefixes), the
Python standard library, or an external package.
"""

from __future__ import annotations

import sys
from dataclasses import replace

from pybound.models import ImportKind, ImportRef, ModuleInfo

_STDLIB_MODULES: frozenset[str] = (
    frozenset(sys.stdlib_module_names)
    | frozenset(sys.builtin_module_names)
    | frozenset({"__future__", "__main__"})
)


def _dotted_prefixes(target: str) -> list[str]:
    parts = target.split(".")
    return [".".join(parts[:i]) for i in range(1, len(parts) + 1)]


def _classify_ref(
    ref: ImportRef,
    known_modules: set[str],
    internal_packages: set[str],
) -> ImportRef:
    target = ref.target_module
    if not target:
        return ref

    # Refine ``from pkg.mod import Name`` to pkg.mod.Name when that exact
    # dotted name is itself a discovered module.
    refined = ref
    if ref.imported_name and ref.imported_name != "*":
        candidate = f"{target}.{ref.imported_name}"
        if candidate in known_modules:
            target = candidate
            refined = replace(ref, target_module=target)

    top_level = target.split(".", 1)[0]
    if top_level in internal_packages:
        kind = ImportKind.INTERNAL
    elif target in known_modules or any(
        prefix in known_modules for prefix in _dotted_prefixes(target)
    ):
        kind = ImportKind.INTERNAL
    elif top_level in _STDLIB_MODULES:
        kind = ImportKind.STDLIB
    else:
        kind = ImportKind.THIRD_PARTY
    return replace(refined, kind=kind)


def classify_modules(modules: list[ModuleInfo]) -> list[ModuleInfo]:
    """Return copies of ``modules`` with classified :attr:`ImportRef.kind`."""
    known_modules = {module.name for module in modules}
    internal_packages = {
        module.top_level_package
        for module in modules
        if module.is_package or "." in module.name
    }

    classified: list[ModuleInfo] = []
    for module in modules:
        updated_imports = tuple(
            _classify_ref(ref, known_modules, internal_packages)
            for ref in module.imports
        )
        if updated_imports == module.imports:
            classified.append(module)
        else:
            classified.append(replace(module, imports=updated_imports))
    return classified
