from __future__ import annotations

import ast
from pathlib import Path
from typing import Final, TypeGuard

from py_lint.config import Config
from py_lint.models import Finding, Severity

RULE: Final[str] = "DOC001"
_MESSAGE: Final[str] = (
    "docstring or bare string is not allowed; "
    "make the name and types say it, or show the reason in a test"
)


def _is_bare_string(node: ast.AST) -> TypeGuard[ast.Expr]:
    if not isinstance(node, ast.Expr):
        return False
    value: ast.expr = node.value
    if isinstance(value, ast.JoinedStr):
        return True
    return isinstance(value, ast.Constant) and isinstance(value.value, str)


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
            line=node.lineno,
            col=node.col_offset,
            message=_MESSAGE,
        )
        for node in ast.walk(tree)
        if _is_bare_string(node)
    ]
