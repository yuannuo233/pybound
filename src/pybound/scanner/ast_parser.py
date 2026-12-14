"""AST-level import extraction with scope tracking, PEP 263 encoding, and dynamic calls.

Reads a discovered file using Python's own PEP 263 encoding detection,
parses it with :mod:`ast`, and produces :class:`ModuleInfo` plus any
:class:`ParseWarning` records.

Tracked scopes:
- ``TOP_LEVEL``: executed eagerly at import time.
- ``TYPE_CHECKING``: inside ``if TYPE_CHECKING:`` (including aliases such as
  ``from typing import TYPE_CHECKING as TC`` and compound conditions).
- ``MAIN_GUARD``: inside ``if __name__ == "__main__":`` (never run on import).
- ``LAZY``: inside a function or async-function body.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
import io
from pathlib import Path
import re
import tokenize

from pybound.errors import ErrorCode, ParseError
from pybound.models import ImportRef, ImportScope, ModuleInfo, ParseWarning
from pybound.scanner.discovery import DiscoveredFile

_SUPPRESS_COMMENT_RE = re.compile(
    r"#\s*pybound\s*:\s*ignore\s*(?:\[\s*([^\]]*)\s*\])?"
)


# --------------------------------------------------------------------------- #
# Source reading
# --------------------------------------------------------------------------- #


def _read_python_source(file_path: Path) -> str:
    """Read Python source honoring BOMs and PEP 263 ``# coding: ...`` declarations."""
    try:
        raw = file_path.read_bytes()
    except OSError as exc:
        raise ParseError(
            f"Unable to read Python source file: {file_path}",
            code=ErrorCode.SOURCE_READ_ERROR,
            stage="parse",
            hint="Check file permissions and ensure the path is readable.",
            context={"file": str(file_path), "reason": str(exc)},
        ) from exc

    try:
        # ``detect_encoding`` is what CPython itself uses: it handles a UTF-8 BOM
        # (returning ``utf-8-sig``) and the two-line coding cookie window.
        encoding, _ = tokenize.detect_encoding(io.BytesIO(raw).readline)
        return raw.decode(encoding)
    except (SyntaxError, LookupError, UnicodeDecodeError) as exc:
        # SyntaxError: malformed cookie; LookupError: unknown codec name;
        # UnicodeDecodeError: bytes that are invalid in the declared encoding.
        raise ParseError(
            f"Unable to decode Python source file: {file_path}",
            code=ErrorCode.SOURCE_READ_ERROR,
            stage="parse",
            hint="Save the file as UTF-8, or declare its real encoding with a `# coding:` header.",
            context={"file": str(file_path), "reason": str(exc)},
        ) from exc


def _parse_suppressions(source: str) -> dict[int, frozenset[str]]:
    """Map 1-based line number -> rule tokens suppressed by real Python comments.

    Uses :func:`tokenize.generate_tokens` so ``# pybound: ignore`` text inside
    string literals is never mistaken for a suppression comment.
    Supports ``# pybound: ignore`` (suppresses everything via ``"*"``) and
    ``# pybound: ignore[R001, layer-violation]`` (lowercased, stripped tokens).
    """
    suppressions: dict[int, frozenset[str]] = {}
    try:
        tokens = tokenize.generate_tokens(io.StringIO(source).readline)
        for tok in tokens:
            if tok.type != tokenize.COMMENT:
                continue
            match = _SUPPRESS_COMMENT_RE.search(tok.string)
            if match is None:
                continue
            line_number = tok.start[0]
            bracket = match.group(1)
            if bracket is None:
                parsed = frozenset({"*"})
            else:
                parsed = frozenset(
                    token.strip().lower()
                    for token in bracket.split(",")
                    if token.strip()
                )
            if parsed:
                suppressions[line_number] = suppressions.get(line_number, frozenset()) | parsed
    except tokenize.TokenError:
        pass
    return suppressions


def _byte_col_to_char_col(lines: list[str], lineno: int, byte_col: int) -> int:
    """Convert CPython's UTF-8 byte column offset into a 0-based character column."""
    if byte_col <= 0 or lineno < 1 or lineno > len(lines):
        return max(0, byte_col)
    raw_line = lines[lineno - 1]
    if raw_line.isascii():
        return byte_col
    prefix = raw_line.encode("utf-8")[:byte_col]
    return len(prefix.decode("utf-8", errors="ignore"))


# --------------------------------------------------------------------------- #
# Guard-condition analysis
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class _GuardFacts:
    """What an ``if`` condition reveals about a boolean guard flag ``G``.

    ``G`` is either ``TYPE_CHECKING`` or ``__name__ == "__main__"``. The four
    fields are implication directions between the condition ``C`` and ``G``:
    """

    implies_flag: bool  # C  => G      (body runs only when G is true)
    implies_not_flag: bool  # C  => not G
    implied_by_flag: bool  # G  => C
    implied_by_not_flag: bool  # not G => C  (else-branch runs only when G is true)


_NEVER = _GuardFacts(False, False, False, False)
_FLAG = _GuardFacts(True, False, True, False)
_NOT_FLAG = _GuardFacts(False, True, False, True)


def _negate(facts: _GuardFacts) -> _GuardFacts:
    """Facts for ``not C`` derived from facts for ``C``."""
    return _GuardFacts(
        implied_by_not_flag=facts.implies_flag,
        implied_by_flag=facts.implies_not_flag,
        implies_not_flag=facts.implied_by_flag,
        implies_flag=facts.implied_by_not_flag,
    )


def _conjoin(left: _GuardFacts, right: _GuardFacts) -> _GuardFacts:
    """Facts for ``C1 and C2``."""
    return _GuardFacts(
        implies_flag=left.implies_flag or right.implies_flag,
        implies_not_flag=left.implies_not_flag or right.implies_not_flag,
        implied_by_flag=left.implied_by_flag and right.implied_by_flag,
        implied_by_not_flag=left.implied_by_not_flag and right.implied_by_not_flag,
    )


def _disjoin(left: _GuardFacts, right: _GuardFacts) -> _GuardFacts:
    """Facts for ``C1 or C2``."""
    return _GuardFacts(
        implies_flag=left.implies_flag and right.implies_flag,
        implies_not_flag=left.implies_not_flag and right.implies_not_flag,
        implied_by_flag=left.implied_by_flag or right.implied_by_flag,
        implied_by_not_flag=left.implied_by_not_flag or right.implied_by_not_flag,
    )


def _guard_facts(node: ast.AST, leaf) -> _GuardFacts:
    """Derive guard facts for a test expression.

    ``leaf(node)`` returns ``True`` when the expression is exactly the flag,
    ``False`` when it is exactly its negation, and ``None`` when unrelated.
    """
    verdict = leaf(node)
    if verdict is True:
        return _FLAG
    if verdict is False:
        return _NOT_FLAG
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        return _negate(_guard_facts(node.operand, leaf))
    if isinstance(node, ast.BoolOp):
        combine = _conjoin if isinstance(node.op, ast.And) else _disjoin
        facts = _guard_facts(node.values[0], leaf)
        for operand in node.values[1:]:
            facts = combine(facts, _guard_facts(operand, leaf))
        return facts
    return _NEVER


def _main_guard_leaf(node: ast.AST) -> bool | None:
    """Recognize ``__name__ == "__main__"`` (True) and ``__name__ != "__main__"`` (False)."""
    if not isinstance(node, ast.Compare) or len(node.ops) != 1 or len(node.comparators) != 1:
        return None
    left, right, op = node.left, node.comparators[0], node.ops[0]
    is_name = lambda part: isinstance(part, ast.Name) and part.id == "__name__"
    is_main = lambda part: isinstance(part, ast.Constant) and part.value == "__main__"
    if not ((is_name(left) and is_main(right)) or (is_main(left) and is_name(right))):
        return None
    if isinstance(op, ast.Eq):
        return True
    if isinstance(op, ast.NotEq):
        return False
    return None


def _resolve_relative_prefix(base_parts: list[str], level: int) -> str | None:
    """Package prefix for a relative import, or ``None`` when it escapes the top level."""
    up = level - 1
    if up >= len(base_parts):
        return None
    return ".".join(base_parts[: len(base_parts) - up])


# --------------------------------------------------------------------------- #
# Import extraction
# --------------------------------------------------------------------------- #


class _ImportExtractor(ast.NodeVisitor):
    """Collects import references while tracking execution scopes."""

    def __init__(
        self,
        *,
        module_name: str,
        file_path: Path,
        source_root: Path,
        is_package: bool,
        lines: list[str],
        suppressions: dict[int, frozenset[str]],
    ) -> None:
        self.module_name = module_name
        self.file_path = file_path
        self.source_root = source_root
        self.is_package = is_package
        self.lines = lines
        self.suppressions = suppressions
        self.imports: list[ImportRef] = []

        self._type_checking_depth = 0
        self._main_guard_depth = 0
        self._function_depth = 0
        # Local aliases of ``TYPE_CHECKING`` (``from typing import TYPE_CHECKING as TC``).
        self._type_checking_names: set[str] = {"TYPE_CHECKING"}
        # Local aliases of ``importlib.import_module`` (``from importlib import import_module as im``).
        self._import_module_names: set[str] = set()
        # Local names bound to the ``importlib`` module itself.
        self._importlib_names: set[str] = {"importlib"}

    # -- scope bookkeeping ------------------------------------------------- #

    def _scope(self) -> ImportScope:
        if self._type_checking_depth > 0:
            return ImportScope.TYPE_CHECKING
        if self._main_guard_depth > 0:
            return ImportScope.MAIN_GUARD
        if self._function_depth > 0:
            return ImportScope.LAZY
        return ImportScope.TOP_LEVEL

    def _suppressed(self, node: ast.AST) -> frozenset[str]:
        tokens: set[str] = set()
        for line in (getattr(node, "lineno", None), getattr(node, "end_lineno", None)):
            if line is not None:
                tokens |= self.suppressions.get(line, frozenset())
        return frozenset(tokens)

    def _package_parts(self) -> list[str]:
        """Dotted parts of the package an import in this file resolves against."""
        if self.is_package:
            return self.module_name.split(".")
        return self.module_name.split(".")[:-1]

    def _ref(
        self,
        *,
        target: str,
        raw_target: str,
        imported_name: str | None,
        node: ast.AST,
        is_relative: bool,
        relative_level: int,
        is_dynamic: bool = False,
    ) -> ImportRef:
        line = node.lineno  # type: ignore[attr-defined]
        byte_col = node.col_offset  # type: ignore[attr-defined]
        return ImportRef(
            source_module=self.module_name,
            target_module=target,
            raw_target=raw_target,
            imported_name=imported_name,
            file_path=self.file_path,
            line=line,
            col=_byte_col_to_char_col(self.lines, line, byte_col),
            is_relative=is_relative,
            relative_level=relative_level,
            scope=self._scope(),
            suppressed_rules=self._suppressed(node),
            is_dynamic=is_dynamic,
        )

    # -- imports ----------------------------------------------------------- #

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            if alias.name == "importlib":
                self._importlib_names.add(alias.asname or alias.name)
            self.imports.append(
                self._ref(
                    target=alias.name,
                    raw_target=alias.name,
                    imported_name=None,
                    node=node,
                    is_relative=False,
                    relative_level=0,
                )
            )

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        level = node.level or 0
        aliases = node.names

        if level == 0:
            base = node.module or ""
            self._record_local_aliases(base, aliases)
            for alias in aliases:
                self.imports.append(
                    self._ref(
                        target=base,
                        raw_target=base,
                        imported_name=alias.name,
                        node=node,
                        is_relative=False,
                        relative_level=0,
                    )
                )
            return

        prefix = _resolve_relative_prefix(self._package_parts(), level)
        if prefix is None:
            # Beyond the top-level package: cannot happen for importable code.
            for alias in aliases:
                self.imports.append(
                    self._ref(
                        target="",
                        raw_target="." * level + (node.module or alias.name or ""),
                        imported_name=alias.name,
                        node=node,
                        is_relative=True,
                        relative_level=level,
                    )
                )
            return

        if node.module:
            resolved = f"{prefix}.{node.module}" if prefix else node.module
            for alias in aliases:
                self.imports.append(
                    self._ref(
                        target=resolved,
                        raw_target="." * level + node.module,
                        imported_name=alias.name,
                        node=node,
                        is_relative=True,
                        relative_level=level,
                    )
                )
        else:
            # ``from . import foo, bar`` binds sibling modules (or the package for ``*``).
            for alias in aliases:
                if alias.name == "*":
                    target = prefix
                else:
                    target = f"{prefix}.{alias.name}" if prefix else alias.name
                self.imports.append(
                    self._ref(
                        target=target,
                        raw_target="." * level + alias.name,
                        imported_name=alias.name,
                        node=node,
                        is_relative=True,
                        relative_level=level,
                    )
                )

    def _record_local_aliases(self, base: str, aliases: list[ast.alias]) -> None:
        if base == "typing" or base == "typing_extensions":
            for alias in aliases:
                if alias.name == "TYPE_CHECKING":
                    self._type_checking_names.add(alias.asname or alias.name)
        elif base == "importlib":
            for alias in aliases:
                if alias.name == "import_module":
                    self._import_module_names.add(alias.asname or alias.name)

    # -- dynamic imports with static string arguments ---------------------- #

    def visit_Call(self, node: ast.Call) -> None:
        dynamic = self._dynamic_import_target(node)
        if dynamic is not None:
            target, raw_target, level = dynamic
            self.imports.append(
                self._ref(
                    target=target,
                    raw_target=raw_target,
                    imported_name=None,
                    node=node,
                    is_relative=level > 0,
                    relative_level=level,
                    is_dynamic=True,
                )
            )
        self.generic_visit(node)

    def _dynamic_import_target(self, node: ast.Call) -> tuple[str, str, int] | None:
        """Resolve ``importlib.import_module("x")`` / ``__import__("x")`` with literal names."""
        func = node.func
        is_import_module = False
        is_dunder_import = False
        if isinstance(func, ast.Name):
            is_dunder_import = func.id == "__import__"
            is_import_module = func.id in self._import_module_names
        elif isinstance(func, ast.Attribute) and func.attr == "import_module":
            is_import_module = (
                isinstance(func.value, ast.Name) and func.value.id in self._importlib_names
            )
        if not (is_dunder_import or is_import_module):
            return None

        name_arg: ast.AST | None = None
        package_arg: ast.AST | None = None
        positional = list(node.args)
        if positional:
            name_arg = positional[0]
        if is_import_module and len(positional) >= 2:
            package_arg = positional[1]
        for keyword in node.keywords:
            if keyword.arg == "name" and name_arg is None:
                name_arg = keyword.value
            elif keyword.arg == "package" and package_arg is None:
                package_arg = keyword.value

        if not isinstance(name_arg, ast.Constant) or not isinstance(name_arg.value, str):
            return None
        name = name_arg.value
        if not name or not all(segment.isidentifier() for segment in name.lstrip(".").split(".")):
            return None

        level = len(name) - len(name.lstrip("."))
        if level == 0:
            return name, name, 0
        if not is_import_module:
            return None

        # Relative names resolve against ``package`` (importlib.util.resolve_name semantics).
        if isinstance(package_arg, ast.Constant) and isinstance(package_arg.value, str):
            anchor = package_arg.value.split(".")
        elif isinstance(package_arg, ast.Name) and package_arg.id in {"__package__", "__name__"}:
            anchor = self._package_parts() if package_arg.id == "__package__" else self.module_name.split(".")
        else:
            return None
        remainder = name[level:]
        prefix = _resolve_relative_prefix(anchor, level)
        if prefix is None:
            return "", name, level
        target = f"{prefix}.{remainder}" if remainder else prefix
        return target, name, level

    # -- scope-tracking visitors ------------------------------------------- #

    def _visit_branch(self, statements: list[ast.stmt], field: str, guarded: bool) -> None:
        if not guarded:
            for statement in statements:
                self.visit(statement)
            return
        setattr(self, field, getattr(self, field) + 1)
        try:
            for statement in statements:
                self.visit(statement)
        finally:
            setattr(self, field, getattr(self, field) - 1)

    def visit_If(self, node: ast.If) -> None:
        guards = (
            ("_type_checking_depth", self._type_checking_leaf),
            ("_main_guard_depth", _main_guard_leaf),
        )
        for field, leaf in guards:
            facts = _guard_facts(node.test, leaf)
            body_guarded = facts.implies_flag
            orelse_guarded = facts.implied_by_not_flag
            if not (body_guarded or orelse_guarded):
                continue
            # ``node.test`` is deliberately not visited: it holds no imports.
            self._visit_branch(node.body, field, body_guarded)
            self._visit_branch(node.orelse, field, orelse_guarded)
            return
        self.generic_visit(node)

    def _type_checking_leaf(self, node: ast.AST) -> bool | None:
        if isinstance(node, ast.Name):
            return True if node.id in self._type_checking_names else None
        if isinstance(node, ast.Attribute):
            # ``typing.TYPE_CHECKING``, ``t.TYPE_CHECKING``, ... Kept deliberately
            # broad: mistaking a runtime import for a type-only one would hide a
            # real cycle, which is worse than reporting a spurious one.
            return True if node.attr == "TYPE_CHECKING" else None
        return None

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._enter_function(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._enter_function(node)

    def _enter_function(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        # Decorators and default values are evaluated where the function is defined.
        for decorator in node.decorator_list:
            self.visit(decorator)
        self.visit(node.args)
        self._function_depth += 1
        try:
            for statement in node.body:
                self.visit(statement)
        finally:
            self._function_depth -= 1


def parse_module_imports(
    discovered: DiscoveredFile,
    *,
    ignore_syntax_errors: bool = False,
) -> tuple[ModuleInfo, list[ParseWarning]]:
    """Parse one discovered file into a :class:`ModuleInfo` with import refs.

    Reads the source with its declared encoding, parses the AST, records inline
    ``# pybound: ignore`` suppressions, resolves relative imports, and tags each
    import with its execution scope.
    """
    source = _read_python_source(discovered.file_path)
    lines = source.splitlines()

    try:
        tree = ast.parse(source, filename=str(discovered.file_path))
    except SyntaxError as exc:
        if ignore_syntax_errors:
            warning = ParseWarning(
                file_path=discovered.file_path,
                message=f"Syntax error ignored: {exc.msg or 'invalid syntax'}",
                line=exc.lineno,
                code="W302",
            )
            module = ModuleInfo(
                name=discovered.module_name,
                file_path=discovered.file_path,
                source_root=discovered.source_root,
                is_package=discovered.is_package,
                imports=(),
                line_count=len(lines),
            )
            return module, [warning]
        raise ParseError(
            f"Syntax error while parsing: {discovered.file_path}",
            code=ErrorCode.SYNTAX_PARSE_ERROR,
            stage="parse",
            hint=(
                "Fix the syntax error, or set ignore_syntax_errors = true "
                "in your pybound configuration."
            ),
            context={"file": str(discovered.file_path), "line": exc.lineno},
        ) from exc

    visitor = _ImportExtractor(
        module_name=discovered.module_name,
        file_path=discovered.file_path,
        source_root=discovered.source_root,
        is_package=discovered.is_package,
        lines=lines,
        suppressions=_parse_suppressions(source),
    )
    visitor.generic_visit(tree)

    module = ModuleInfo(
        name=discovered.module_name,
        file_path=discovered.file_path,
        source_root=discovered.source_root,
        is_package=discovered.is_package,
        imports=tuple(visitor.imports),
        line_count=len(lines),
    )
    return module, []
