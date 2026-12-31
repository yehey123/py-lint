"""READ001: functions exceeding readability budgets."""

from __future__ import annotations

import ast
from pathlib import Path

from py_lint.config import Config
from py_lint.models import Finding, Severity
from py_lint.rules.readability.complexity import cognitive_complexity
from py_lint.rules.readability.nesting import max_nesting_depth


def _count_params(node: ast.FunctionDef | ast.AsyncFunctionDef) -> int:
    """Count function parameters excluding self and cls."""
    args: ast.arguments = node.args
    all_args: list[ast.arg] = [*args.posonlyargs, *args.args, *args.kwonlyargs]
    names: list[str] = [a.arg for a in all_args if a.arg not in {"self", "cls"}]
    if args.vararg:
        names.append(args.vararg.arg)
    if args.kwarg:
        names.append(args.kwarg.arg)
    return len(names)


def _count_locals(node: ast.FunctionDef | ast.AsyncFunctionDef) -> int:
    """Count distinct assigned local variable names in a function."""
    names: set[str] = set()
    for child in ast.walk(node):
        if isinstance(child, ast.Name) and isinstance(child.ctx, ast.Store):
            names.add(child.id)
    return len(names)


def _exceeded_budgets(node: ast.FunctionDef | ast.AsyncFunctionDef, config: Config) -> list[str]:
    checks: tuple[
        tuple[str, int, int],
        tuple[str, int, int],
        tuple[str, int, int],
        tuple[str, int, int],
        tuple[str, int, int],
    ] = (
        ("loc", (node.end_lineno or node.lineno) - node.lineno + 1, config.max_function_loc),
        ("cognitive", cognitive_complexity(node), config.max_cognitive_complexity),
        ("nesting", max_nesting_depth(node), config.max_nesting),
        ("args", _count_params(node), config.max_args),
        ("locals", _count_locals(node), config.max_locals),
    )
    return [f"{name}={val}>{limit}" for name, val, limit in checks if val > limit]


def _check_read001(
    path: Path,
    tree: ast.Module,
    config: Config,
    severity: Severity,
) -> list[Finding]:
    """Flag functions exceeding readability budgets."""
    findings: list[Finding] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        exceeded: list[str] = _exceeded_budgets(node, config)
        if exceeded:
            findings.append(
                Finding(
                    rule="READ001",
                    severity=severity,
                    path=path,
                    line=node.lineno,
                    col=node.col_offset,
                    message=f"{node.name}() exceeds readability budget: {', '.join(exceeded)}",
                )
            )
    return findings
