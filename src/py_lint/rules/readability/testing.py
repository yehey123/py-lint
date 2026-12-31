"""TEST001: `.call_args[...]` subscripting in test files."""

from __future__ import annotations

import ast
from pathlib import Path

from py_lint.models import Finding, Severity


def _check_test001(
    path: Path,
    tree: ast.Module,
    severity: Severity,
) -> list[Finding]:
    """Flag `.call_args[...]` subscripting in test files."""
    return [
        Finding(
            rule="TEST001",
            severity=severity,
            path=path,
            line=node.lineno,
            col=node.col_offset,
            message=(
                "Avoid `.call_args[...]` subscripting; use "
                "`assert_called_once_with` or `assert_called_with`"
            ),
        )
        for node in ast.walk(tree)
        if (
            isinstance(node, ast.Subscript)
            and isinstance(node.value, ast.Attribute)
            and node.value.attr == "call_args"
        )
    ]
