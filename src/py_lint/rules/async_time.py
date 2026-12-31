"""Asyncio and time-handling AST rules."""

from __future__ import annotations

import ast
from pathlib import Path

from py_lint.config import Config, matches_any_glob
from py_lint.models import Finding, Severity

_BLOCKING_CALLS: dict[str, frozenset[str]] = {
    "time": frozenset({"sleep"}),
    "requests": frozenset({"get", "post", "put", "patch", "delete", "head", "request"}),
    "subprocess": frozenset({"run", "call", "check_call", "check_output", "Popen"}),
    "bcrypt": frozenset({"hashpw", "checkpw"}),
}


def _dotted_name(node: ast.AST) -> str | None:
    """Return dotted attribute name for simple Name/Attribute chains."""
    parts: list[str] = []
    cur: ast.AST = node
    while isinstance(cur, ast.Attribute):
        parts.append(cur.attr)
        cur = cur.value
    if isinstance(cur, ast.Name):
        parts.append(cur.id)
        return ".".join(reversed(parts))
    return None


def _is_blocking_call(call: ast.Call) -> str | None:
    """Return dotted name if call is a known blocking sync call, else None."""
    name: str | None = _dotted_name(call.func)
    if name is None:
        return None
    if name == "urllib.request.urlopen":
        return name
    parts: list[str] = name.split(".")
    if len(parts) == 2:
        mod, fn = parts
        if fn in _BLOCKING_CALLS.get(mod, frozenset()):
            return name
    return None


def _walk_async_body(node: ast.AST) -> list[ast.AST]:
    """Yield nodes inside an async function without descending into nested sync defs."""
    collected: list[ast.AST] = []
    stack: list[ast.AST] = list(ast.iter_child_nodes(node))
    while stack:
        cur: ast.AST = stack.pop()
        if isinstance(cur, ast.FunctionDef):
            continue
        collected.append(cur)
        stack.extend(ast.iter_child_nodes(cur))
    return collected


def _check_async001(
    path: Path,
    tree: ast.Module,
    severity: Severity,
) -> list[Finding]:
    """Flag standalone `create_task(...)` expressions whose Task is not retained."""
    findings: list[Finding] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Expr) or not isinstance(node.value, ast.Call):
            continue
        name: str | None = _dotted_name(node.value.func)
        if name in {"asyncio.create_task", "loop.create_task"}:
            findings.append(
                Finding(
                    rule="ASYNC001",
                    severity=severity,
                    path=path,
                    line=node.lineno,
                    col=node.col_offset,
                    message=f"Unassigned `{name}(...)` can be garbage-collected mid-flight",
                )
            )
    return findings


def _check_async_call(
    path: Path,
    fn_name: str,
    inner: ast.Call,
    sev_002: Severity | None,
    sev_003: Severity | None,
) -> list[Finding]:
    out: list[Finding] = []
    if sev_002 is not None and (blocking := _is_blocking_call(inner)) is not None:
        out.append(
            Finding(
                rule="ASYNC002",
                severity=sev_002,
                path=path,
                line=inner.lineno,
                col=inner.col_offset,
                message=f"Blocking call `{blocking}()` inside `async def {fn_name}`",
            )
        )
    if sev_003 is not None and _dotted_name(inner.func) == "asyncio.get_event_loop":
        out.append(
            Finding(
                rule="ASYNC003",
                severity=sev_003,
                path=path,
                line=inner.lineno,
                col=inner.col_offset,
                message="Use `asyncio.get_running_loop()` inside `async def`",
            )
        )
    return out


def _check_async002_and_003(
    path: Path,
    tree: ast.Module,
    sev_002: Severity | None,
    sev_003: Severity | None,
) -> list[Finding]:
    """Flag blocking calls and `asyncio.get_event_loop()` inside `async def`."""
    findings: list[Finding] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.AsyncFunctionDef):
            continue
        for inner in _walk_async_body(node):
            if isinstance(inner, ast.Call):
                findings.extend(_check_async_call(path, node.name, inner, sev_002, sev_003))
    return findings


def _check_time001(
    path: Path,
    tree: ast.Module,
    severity: Severity,
) -> list[Finding]:
    """Flag naive/local-timezone clock calls (`datetime.now()`, `utcnow()`, `date.today()`)."""
    findings: list[Finding] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name: str | None = _dotted_name(node.func)
        if name == "datetime.now" and not node.args and not node.keywords:
            msg: str = "`datetime.now()` without `tz` returns a naive local datetime"
        elif name == "datetime.utcnow":
            msg = "`datetime.utcnow()` is deprecated and returns a naive datetime"
        elif name == "date.today":
            msg = "`date.today()` uses local timezone; pass explicit UTC date"
        else:
            continue
        findings.append(
            Finding(
                rule="TIME001",
                severity=severity,
                path=path,
                line=node.lineno,
                col=node.col_offset,
                message=msg,
            )
        )
    return findings


def check_file(
    path: Path,
    source: str,
    tree: ast.Module,
    config: Config,
) -> list[Finding]:
    """Run all asyncio and time-handling rules."""
    del source
    findings: list[Finding] = []
    if (sev := config.severity_for("ASYNC001")) is not None:
        findings.extend(_check_async001(path, tree, sev))

    sev_002: Severity | None = config.severity_for("ASYNC002")
    sev_003: Severity | None = config.severity_for("ASYNC003")
    if sev_002 is not None or sev_003 is not None:
        findings.extend(_check_async002_and_003(path, tree, sev_002, sev_003))

    if (
        not matches_any_glob(path, config.test_globs)
        and (sev := config.severity_for("TIME001")) is not None
    ):
        findings.extend(_check_time001(path, tree, sev))

    return findings
