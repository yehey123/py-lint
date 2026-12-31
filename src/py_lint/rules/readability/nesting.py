"""Control-flow nesting depth of functions."""

from __future__ import annotations

import ast

_NestingNode: tuple[type[ast.stmt], ...] = (
    ast.If,
    ast.For,
    ast.AsyncFor,
    ast.While,
    ast.Try,
    ast.With,
    ast.AsyncWith,
    ast.Match,
)


def _max_nesting_in_stmts(stmts: list[ast.stmt], depth: int) -> int:
    """Return maximum control-flow nesting depth across statements."""
    best: int = depth
    for stmt in stmts:
        best = max(best, _max_nesting_stmt(stmt, depth))
    return best


def _max_nesting_stmt(stmt: ast.stmt, depth: int) -> int:
    """Return maximum control-flow nesting depth for a statement."""
    if isinstance(stmt, ast.If):
        best: int = _max_nesting_in_stmts(stmt.body, depth + 1)
        if len(stmt.orelse) == 1 and isinstance(stmt.orelse[0], ast.If):
            return max(best, _max_nesting_stmt(stmt.orelse[0], depth))
        if stmt.orelse:
            return max(best, _max_nesting_in_stmts(stmt.orelse, depth + 1))
        return best
    if isinstance(stmt, ast.Try):
        best = _max_nesting_in_stmts(stmt.body, depth + 1)
        for h in stmt.handlers:
            best = max(best, _max_nesting_in_stmts(h.body, depth + 1))
        best = max(best, _max_nesting_in_stmts(stmt.orelse, depth + 1))
        return max(best, _max_nesting_in_stmts(stmt.finalbody, depth + 1))
    if isinstance(stmt, ast.Match):
        return max(
            (_max_nesting_in_stmts(c.body, depth + 1) for c in stmt.cases),
            default=depth + 1,
        )
    if isinstance(stmt, _NestingNode):
        body: list[ast.stmt] = getattr(stmt, "body", [])
        orelse: list[ast.stmt] = getattr(stmt, "orelse", [])
        return max(
            _max_nesting_in_stmts(body, depth + 1),
            _max_nesting_in_stmts(orelse, depth + 1),
        )
    return depth


def max_nesting_depth(node: ast.AST) -> int:
    """Compute maximum control-flow nesting depth (elif chains do not increment)."""
    body: object = getattr(node, "body", None)
    if isinstance(body, list):
        return _max_nesting_in_stmts(body, 0)
    return 0
