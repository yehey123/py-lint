"""Cognitive complexity of functions (SonarSource-inspired)."""

from __future__ import annotations

import ast


def _cc_boolop(node: ast.BoolOp, nesting: int) -> int:
    """Compute cognitive complexity for a boolean expression chain."""
    score: int = 1
    op_type: type[ast.boolop] = type(node.op)
    for value in node.values:
        if isinstance(value, ast.BoolOp):
            if type(value.op) is not op_type:
                score += 1
            score += _cc_boolop(value, nesting) - 1
        else:
            score += _cc_expr(value, nesting)
    return score


def _cc_expr(node: ast.AST, nesting: int) -> int:
    """Compute cognitive complexity for expressions."""
    if isinstance(node, ast.BoolOp):
        return _cc_boolop(node, nesting)
    if isinstance(node, ast.IfExp):
        return (
            1
            + nesting
            + _cc_expr(node.test, nesting + 1)
            + _cc_expr(node.body, nesting + 1)
            + _cc_expr(node.orelse, nesting + 1)
        )
    if isinstance(node, ast.Lambda):
        return _cc_expr(node.body, nesting + 1)
    return sum(_cc_expr(child, nesting) for child in ast.iter_child_nodes(node))


def _cc_if(node: ast.If, nesting: int, is_elif: bool = False) -> int:
    """Compute cognitive complexity for an if/elif/else chain."""
    score: int = 1 if is_elif else 1 + nesting
    score += _cc_expr(node.test, nesting)
    score += _cc_stmts(node.body, nesting + 1)
    if len(node.orelse) == 1 and isinstance(node.orelse[0], ast.If):
        score += _cc_if(node.orelse[0], nesting, is_elif=True)
    elif node.orelse:
        score += 1 + _cc_stmts(node.orelse, nesting + 1)
    return score


def _cc_stmt(stmt: ast.stmt, nesting: int) -> int:
    """Compute cognitive complexity for a single statement."""
    if isinstance(stmt, ast.If):
        return _cc_if(stmt, nesting)
    if isinstance(stmt, (ast.For, ast.AsyncFor, ast.While)):
        score: int = 1 + nesting + _cc_stmts(stmt.body, nesting + 1)
        if stmt.orelse:
            score += 1 + _cc_stmts(stmt.orelse, nesting + 1)
        return score
    if isinstance(stmt, ast.Try):
        score = _cc_stmts(stmt.body, nesting)
        for handler in stmt.handlers:
            score += 1 + nesting + _cc_stmts(handler.body, nesting + 1)
        if stmt.orelse:
            score += _cc_stmts(stmt.orelse, nesting)
        return score + _cc_stmts(stmt.finalbody, nesting)
    if isinstance(stmt, (ast.With, ast.AsyncWith)):
        return _cc_stmts(stmt.body, nesting + 1)
    if isinstance(stmt, ast.Match):
        return 1 + nesting + sum(_cc_stmts(c.body, nesting + 1) for c in stmt.cases)
    if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return _cc_stmts(stmt.body, nesting + 1)
    return _cc_expr(stmt, nesting)


def _cc_stmts(stmts: list[ast.stmt], nesting: int) -> int:
    """Compute cognitive complexity for a list of statements."""
    return sum(_cc_stmt(s, nesting) for s in stmts)


def cognitive_complexity(node: ast.FunctionDef | ast.AsyncFunctionDef) -> int:
    """Compute SonarSource-inspired cognitive complexity for a function."""
    return _cc_stmts(node.body, 0)
