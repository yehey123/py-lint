"""TYPE002 and TYPE003: every declaration needs a type; explicit Any is banned.

Both rules run only when `strict_types = true` is set in [tool.py-lint].
"""

from __future__ import annotations

import ast
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

from py_lint.config import Config, matches_any_glob
from py_lint.models import Finding, Severity

HINT_RULE: str = "TYPE002"
ANY_RULE: str = "TYPE003"

_UNHINTABLE_FACTORIES: frozenset[str] = frozenset(
    {
        "TypeVar",
        "ParamSpec",
        "TypeVarTuple",
        "NewType",
        "NamedTuple",
        "namedtuple",
        "TypedDict",
        "Enum",
        "StrEnum",
        "IntEnum",
        "TypeAliasType",
    }
)
_TYPING_MODULES: frozenset[str] = frozenset({"typing", "typing_extensions"})
_ANY_MESSAGE: str = (
    "`Any` turns type checking off; use a precise type, a TypedDict, a Protocol, "
    "or `object` with isinstance checks"
)


@dataclass
class _ClassLog:
    assigned: list[tuple[str, ast.stmt]] = field(default_factory=list)
    annotated: set[str] = field(default_factory=set)


@dataclass
class _Scope:
    skip: frozenset[str]
    enum: bool
    method_log: _ClassLog | None
    bound: set[str] = field(default_factory=set)
    annotated: set[str] = field(default_factory=set)

    @staticmethod
    def capture_names(pattern: ast.pattern) -> set[str]:
        names: set[str] = set()
        for sub in ast.walk(pattern):
            if isinstance(sub, (ast.MatchAs, ast.MatchStar)) and sub.name is not None:
                names.add(sub.name)
            elif isinstance(sub, ast.MatchMapping) and sub.rest is not None:
                names.add(sub.rest)
        return names

    @staticmethod
    def walrus_names(node: ast.AST) -> set[str]:
        """Walrus targets in a node's own expressions, not in its nested statements."""
        names: set[str] = set()
        pending: list[ast.AST] = [
            child for child in ast.iter_child_nodes(node) if not isinstance(child, ast.stmt)
        ]
        while pending:
            current: ast.AST = pending.pop()
            if isinstance(
                current,
                (ast.stmt, ast.Lambda, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp),
            ):
                continue
            if isinstance(current, ast.NamedExpr) and isinstance(current.target, ast.Name):
                names.add(current.target.id)
            pending.extend(ast.iter_child_nodes(current))
        return names

    def annotate(self, stmt: ast.AnnAssign) -> None:
        if isinstance(stmt.target, ast.Name):
            self.annotated.add(stmt.target.id)
            self.bound.add(stmt.target.id)
            return
        attr: str | None = _self_attr(stmt.target)
        if attr is not None and self.method_log is not None:
            self.method_log.annotated.add(attr)


@dataclass
class _Checker:
    path: Path
    severity: Severity
    findings: list[Finding] = field(default_factory=list)

    def flag(self, name: str, stmt: ast.stmt) -> None:
        self.findings.append(
            Finding(
                rule=HINT_RULE,
                severity=self.severity,
                path=self.path,
                line=stmt.lineno,
                col=stmt.col_offset,
                message=f"`{name}` has no type hint; write `{name}: <type> = ...`",
            )
        )

    def scope(
        self,
        body: list[ast.stmt],
        skip: frozenset[str],
        *,
        enum: bool,
        class_log: _ClassLog | None,
        method_log: _ClassLog | None,
    ) -> set[str]:
        state: _Scope = _Scope(skip=skip, enum=enum, method_log=method_log)
        for node in _flatten(body):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                self.function(node, class_log)
            elif isinstance(node, ast.ClassDef):
                self.klass(node)
            elif isinstance(node, ast.AnnAssign):
                state.annotate(node)
            elif isinstance(node, ast.Assign):
                self._assign(node, state)
            state.bound.update(_statement_bindings(node))
        return state.annotated

    def function(
        self, node: ast.FunctionDef | ast.AsyncFunctionDef, class_log: _ClassLog | None
    ) -> None:
        declared: set[str] = set()
        for stmt in _flatten(node.body):
            if isinstance(stmt, (ast.Global, ast.Nonlocal)):
                declared.update(stmt.names)
        skip: frozenset[str] = frozenset(_param_names(node.args) | declared)
        self.scope(node.body, skip, enum=False, class_log=None, method_log=class_log)

    def klass(self, node: ast.ClassDef) -> None:
        enum: bool = any(_base_name(base).endswith(("Enum", "Flag")) for base in node.bases)
        log: _ClassLog = _ClassLog()
        class_annotated: set[str] = self.scope(
            node.body, frozenset(), enum=enum, class_log=log, method_log=None
        )
        log.annotated.update(class_annotated)
        if enum:
            return
        reported: set[str] = set()
        for attr, stmt in log.assigned:
            if attr in log.annotated or attr in reported:
                continue
            reported.add(attr)
            self.flag(f"self.{attr}", stmt)

    def _assign(self, stmt: ast.Assign, state: _Scope) -> None:
        target: ast.expr | None = stmt.targets[0] if len(stmt.targets) == 1 else None
        if isinstance(target, ast.Name):
            name: str = target.id
            if (
                not state.enum
                and name not in state.bound
                and name not in state.skip
                and not _is_exempt(name)
                and not _is_unhintable(stmt.value)
            ):
                self.flag(name, stmt)
        elif target is not None and state.method_log is not None:
            attr: str | None = _self_attr(target)
            if attr is not None and not _is_exempt(attr) and not _is_unhintable(stmt.value):
                state.method_log.assigned.append((attr, stmt))
        for tgt in stmt.targets:
            state.bound.update(_bound_names(tgt))


def _flatten(stmts: list[ast.stmt]) -> Iterator[ast.AST]:
    """Yield statements in source order, each header node just before its body.

    Headers (if/for/while/with/match) and except handlers and match cases are yielded
    so that the names they bind are seen before the statements that follow them.
    """
    for stmt in stmts:
        if isinstance(stmt, (ast.If, ast.While, ast.For, ast.AsyncFor)):
            yield stmt
            yield from _flatten(stmt.body)
            yield from _flatten(stmt.orelse)
        elif isinstance(stmt, (ast.With, ast.AsyncWith)):
            yield stmt
            yield from _flatten(stmt.body)
        elif isinstance(stmt, (ast.Try, ast.TryStar)):
            yield from _flatten(stmt.body)
            for handler in stmt.handlers:
                yield handler
                yield from _flatten(handler.body)
            yield from _flatten(stmt.orelse)
            yield from _flatten(stmt.finalbody)
        elif isinstance(stmt, ast.Match):
            yield stmt
            for case in stmt.cases:
                yield case
                yield from _flatten(case.body)
        else:
            yield stmt


def _statement_bindings(node: ast.AST) -> set[str]:
    """Names a node binds in the enclosing scope, excluding its nested bodies.

    Covers def/class names, imports, for/with targets, except names, match captures,
    and walrus targets. Walrus inside comprehensions and lambdas is ignored.
    """
    names: set[str] = set()
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        names.add(node.name)
    elif isinstance(node, (ast.For, ast.AsyncFor)):
        names.update(_bound_names(node.target))
    elif isinstance(node, (ast.With, ast.AsyncWith)):
        names.update(
            name
            for item in node.items
            if item.optional_vars is not None
            for name in _bound_names(item.optional_vars)
        )
    elif isinstance(node, ast.ExceptHandler) and node.name is not None:
        names.add(node.name)
    elif isinstance(node, ast.match_case):
        names.update(_Scope.capture_names(node.pattern))
    elif isinstance(node, ast.Import):
        names.update(alias.asname or alias.name.split(".")[0] for alias in node.names)
    elif isinstance(node, ast.ImportFrom):
        names.update(alias.asname or alias.name for alias in node.names if alias.name != "*")
    names.update(_Scope.walrus_names(node))
    return names


def _bound_names(target: ast.expr) -> Iterator[str]:
    if isinstance(target, ast.Name):
        yield target.id
    elif isinstance(target, (ast.Tuple, ast.List)):
        for elt in target.elts:
            yield from _bound_names(elt)
    elif isinstance(target, ast.Starred):
        yield from _bound_names(target.value)


def _param_names(args: ast.arguments) -> set[str]:
    names: set[str] = {arg.arg for arg in (*args.posonlyargs, *args.args, *args.kwonlyargs)}
    for extra in (args.vararg, args.kwarg):
        if extra is not None:
            names.add(extra.arg)
    return names


def _base_name(node: ast.expr) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return ""


def _self_attr(node: ast.expr) -> str | None:
    if (
        isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and node.value.id == "self"
    ):
        return node.attr
    return None


def _is_exempt(name: str) -> bool:
    return name == "_" or (name.startswith("__") and name.endswith("__"))


def _is_unhintable(value: ast.expr) -> bool:
    if not isinstance(value, ast.Call):
        return False
    func: ast.expr = value.func
    if isinstance(func, ast.Name):
        return func.id in _UNHINTABLE_FACTORIES
    if isinstance(func, ast.Attribute):
        return func.attr in _UNHINTABLE_FACTORIES
    return False


def _any_findings(path: Path, tree: ast.Module, severity: Severity) -> list[Finding]:
    def finding(node: ast.stmt | ast.expr) -> Finding:
        return Finding(
            rule=ANY_RULE,
            severity=severity,
            path=path,
            line=node.lineno,
            col=node.col_offset,
            message=_ANY_MESSAGE,
        )

    nodes: list[ast.AST] = list(ast.walk(tree))
    typing_aliases: set[str] = {
        alias.asname or alias.name
        for node in nodes
        if isinstance(node, ast.Import)
        for alias in node.names
        if alias.name in _TYPING_MODULES
    }
    imports: list[Finding] = [
        finding(node)
        for node in nodes
        if isinstance(node, ast.ImportFrom)
        and node.module in _TYPING_MODULES
        and any(alias.name == "Any" for alias in node.names)
    ]
    uses: list[Finding] = [
        finding(node)
        for node in nodes
        if isinstance(node, ast.Attribute)
        and node.attr == "Any"
        and isinstance(node.value, ast.Name)
        and node.value.id in typing_aliases
    ]
    return [*imports, *uses]


def check_file(
    path: Path,
    source: str,
    tree: ast.Module,
    config: Config,
) -> list[Finding]:
    """Flag undeclared-type declarations (TYPE002) and explicit Any (TYPE003) in strict mode."""
    del source
    if not config.strict_types or matches_any_glob(path, config.migration_globs):
        return []
    findings: list[Finding] = []
    hint_severity: Severity | None = config.severity_for(HINT_RULE)
    if hint_severity is not None:
        checker: _Checker = _Checker(path=path, severity=hint_severity)
        checker.scope(tree.body, frozenset(), enum=False, class_log=None, method_log=None)
        findings.extend(checker.findings)
    any_severity: Severity | None = config.severity_for(ANY_RULE)
    if any_severity is not None:
        findings.extend(_any_findings(path, tree, any_severity))
    return findings
