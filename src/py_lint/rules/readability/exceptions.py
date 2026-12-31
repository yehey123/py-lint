"""READ002: broad except handlers that swallow exceptions."""

from __future__ import annotations

import ast
from pathlib import Path

from py_lint.models import Finding, Severity


def _call_logs_exception(call: ast.Call) -> bool:
    if isinstance(call.func, ast.Attribute) and call.func.attr == "exception":
        return True
    return any(
        kw.arg == "exc_info" and isinstance(kw.value, ast.Constant) and kw.value.value is True
        for kw in call.keywords
    )


def _handler_logs_or_raises(handler: ast.ExceptHandler) -> bool:
    """Return True if an except handler raises or logs with exception/exc_info."""
    return any(
        isinstance(child, ast.Raise)
        or (isinstance(child, ast.Call) and _call_logs_exception(child))
        for child in ast.walk(handler)
    )


def _check_read002(
    path: Path,
    tree: ast.Module,
    severity: Severity,
) -> list[Finding]:
    """Flag broad/bare except handlers that swallow exceptions silently."""
    findings: list[Finding] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ExceptHandler):
            continue
        is_broad: bool = node.type is None or (
            isinstance(node.type, ast.Name) and node.type.id in {"Exception", "BaseException"}
        )
        if is_broad and not _handler_logs_or_raises(node):
            findings.append(
                Finding(
                    rule="READ002",
                    severity=severity,
                    path=path,
                    line=node.lineno,
                    col=node.col_offset,
                    message=("Broad except handler neither re-raises nor logs exception details"),
                )
            )
    return findings
