from __future__ import annotations

import ast
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Final

from py_lint.config import Config
from py_lint.models import Finding, Severity
from py_lint.rules.type_hints import _base_name, _bound_names, _flatten, _is_unhintable

RULE: Final[str] = "TYPE004"
_CONSTANT_RE: Final[re.Pattern[str]] = re.compile(r"^_*[A-Z][A-Z0-9_]*$")
_FINAL_HEADS: Final[frozenset[str]] = frozenset({"Final", "TypeAlias"})
_ENUM_SUFFIXES: Final[tuple[str, ...]] = ("Enum", "Flag")


def _is_constant_name(name: str) -> bool:
    return _CONSTANT_RE.match(name) is not None


def _annotation_head(annotation: ast.expr) -> str:
    head: ast.expr = annotation.value if isinstance(annotation, ast.Subscript) else annotation
    if isinstance(head, ast.Name):
        return head.id
    if isinstance(head, ast.Attribute) and isinstance(head.value, ast.Name):
        return head.attr
    return ""


def _annotation_accepted(annotation: ast.expr, in_class: bool) -> bool:
    head: str = _annotation_head(annotation)
    if head in _FINAL_HEADS:
        return True
    return in_class and head == "ClassVar"


def _assign_hits(stmt: ast.Assign) -> list[str]:
    if _is_unhintable(stmt.value):
        return []
    names: list[str] = []
    for target in stmt.targets:
        names.extend(_bound_names(target))
    return [name for name in names if _is_constant_name(name)]


def _annassign_hits(stmt: ast.AnnAssign, in_class: bool) -> list[str]:
    if stmt.value is None or not isinstance(stmt.target, ast.Name):
        return []
    if _is_unhintable(stmt.value) or _annotation_accepted(stmt.annotation, in_class):
        return []
    return [stmt.target.id] if _is_constant_name(stmt.target.id) else []


def _body_hits(body: list[ast.stmt], in_class: bool) -> Iterator[tuple[str, ast.stmt]]:
    for node in _flatten(body):
        if isinstance(node, ast.Assign):
            yield from ((name, node) for name in _assign_hits(node))
        elif isinstance(node, ast.AnnAssign):
            yield from ((name, node) for name in _annassign_hits(node, in_class))


def _scope_bodies(tree: ast.Module) -> Iterator[tuple[list[ast.stmt], bool]]:
    yield tree.body, False
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and not any(
            _base_name(base).endswith(_ENUM_SUFFIXES) for base in node.bases
        ):
            yield node.body, True


def check_file(
    path: Path,
    source: str,
    tree: ast.Module,
    config: Config,
) -> list[Finding]:
    del source
    severity: Severity | None = config.severity_for(RULE)
    if severity is None:
        return []
    return [
        Finding(
            rule=RULE,
            severity=severity,
            path=path,
            line=stmt.lineno,
            col=stmt.col_offset,
            message=f"constant `{name}` is not Final; write `{name}: Final[<type>] = ...`",
        )
        for body, in_class in _scope_bodies(tree)
        for name, stmt in _body_hits(body, in_class)
    ]
