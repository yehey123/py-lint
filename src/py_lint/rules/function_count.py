"""SIZE002: limit the number of module-level functions in one source file."""

from __future__ import annotations

import ast
from pathlib import Path

from py_lint.config import Config, matches_any_glob
from py_lint.models import Finding, Severity

FUNCTION_RULE: str = "SIZE002"


def _is_overload(node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    for decorator in node.decorator_list:
        if isinstance(decorator, ast.Name) and decorator.id == "overload":
            return True
        if isinstance(decorator, ast.Attribute) and decorator.attr == "overload":
            return True
    return False


def _collect_defs(
    stmts: list[ast.stmt], defs: list[ast.FunctionDef | ast.AsyncFunctionDef]
) -> None:
    for stmt in stmts:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            defs.append(stmt)
        elif isinstance(stmt, ast.If):
            _collect_defs(stmt.body, defs)
            _collect_defs(stmt.orelse, defs)
        elif isinstance(stmt, ast.Try):
            _collect_defs(stmt.body, defs)
            for handler in stmt.handlers:
                _collect_defs(handler.body, defs)
            _collect_defs(stmt.orelse, defs)
            _collect_defs(stmt.finalbody, defs)


def count_module_functions(tree: ast.Module) -> int:
    """Count module-level functions, also below module-level if/try; methods excluded.

    An @overload group and its implementation (same name) count as one.
    """
    defs: list[ast.FunctionDef | ast.AsyncFunctionDef] = []
    _collect_defs(tree.body, defs)
    overloaded: set[str] = {node.name for node in defs if _is_overload(node)}
    keys: set[object] = set()
    for node in defs:
        if node.name in overloaded:
            keys.add(("overload", node.name))
        else:
            keys.add(id(node))
    return len(keys)


def function_count_status(
    path: Path, tree: ast.Module | None, config: Config
) -> tuple[int, int] | None:
    """Return (count, limit) when SIZE002 applies to path, else None."""
    if not config.size_limits:
        return None
    if tree is None or config.severity_for(FUNCTION_RULE) is None:
        return None
    if matches_any_glob(path, config.test_globs) or matches_any_glob(path, config.migration_globs):
        return None
    return count_module_functions(tree), config.max_file_functions


def function_count_finding(
    path: Path, count: int, limit: int, severity: Severity
) -> Finding | None:
    """Return the SIZE002 finding when count is over limit, else None."""
    if count <= limit:
        return None
    where: str = "split it into modules"
    if path.name not in {"__init__.py", "__main__.py"}:
        where = f"split it by topic into modules in a folder `{path.stem}/`"
    return Finding(
        rule=FUNCTION_RULE,
        severity=severity,
        path=path,
        line=1,
        col=0,
        message=f"File has {count} functions outside classes, limit is {limit}; {where}",
    )
