"""Readability, hygiene, typing, and test-quality AST rules."""

from __future__ import annotations

import ast
import io
import re
import tokenize
from pathlib import Path

from py_lint.config import Config, matches_any_glob
from py_lint.models import Finding, Severity

_HYG001_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"^<{7}( |$)"),
    re.compile(r"^>{7}( |$)"),
    re.compile(r"<{4,} *SEARCH"),
    re.compile(r"-{4,} *SEARCH"),
    re.compile(r"\+{3,} *REPLACE"),
    re.compile(r">{4,}\+{2,}"),
)

_TYPE_IGNORE_RE = re.compile(r"#\s*type:\s*ignore(?:\[([^\]]*)\])?(.*)")
_NestingNode = (
    ast.If,
    ast.For,
    ast.AsyncFor,
    ast.While,
    ast.Try,
    ast.With,
    ast.AsyncWith,
    ast.Match,
)


def _cc_boolop(node: ast.BoolOp, nesting: int) -> int:
    """Compute cognitive complexity for a boolean expression chain."""
    score = 1
    op_type = type(node.op)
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
    score = 1 if is_elif else 1 + nesting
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
        score = 1 + nesting + _cc_stmts(stmt.body, nesting + 1)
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


def _max_nesting_in_stmts(stmts: list[ast.stmt], depth: int) -> int:
    """Return maximum control-flow nesting depth across statements."""
    best = depth
    for stmt in stmts:
        best = max(best, _max_nesting_stmt(stmt, depth))
    return best


def _max_nesting_stmt(stmt: ast.stmt, depth: int) -> int:
    """Return maximum control-flow nesting depth for a statement."""
    if isinstance(stmt, ast.If):
        best = _max_nesting_in_stmts(stmt.body, depth + 1)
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
        body = getattr(stmt, "body", [])
        orelse = getattr(stmt, "orelse", [])
        return max(
            _max_nesting_in_stmts(body, depth + 1),
            _max_nesting_in_stmts(orelse, depth + 1),
        )
    return depth


def max_nesting_depth(node: ast.AST) -> int:
    """Compute maximum control-flow nesting depth (elif chains do not increment)."""
    body = getattr(node, "body", None)
    if isinstance(body, list):
        return _max_nesting_in_stmts(body, 0)
    return 0


def _count_params(node: ast.FunctionDef | ast.AsyncFunctionDef) -> int:
    """Count function parameters excluding self and cls."""
    args = node.args
    all_args = [*args.posonlyargs, *args.args, *args.kwonlyargs]
    names = [a.arg for a in all_args if a.arg not in {"self", "cls"}]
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


def _has_type_ignore_reason(tail: str) -> bool:
    """Return True if a type: ignore comment has an explanatory reason."""
    stripped = tail.strip()
    if not stripped:
        return False
    if "#" in stripped or "--" in stripped:
        return True
    words = [w for w in stripped.split() if w.strip("-#,:;")]
    return len(words) >= 2


def _check_hyg001(
    path: Path,
    source: str,
    severity: Severity,
) -> list[Finding]:
    """Flag leftover merge/AI edit markers in raw source lines."""
    findings: list[Finding] = []
    for lineno, line in enumerate(source.splitlines(), start=1):
        if "`" in line:
            continue
        if any(pat.search(line) for pat in _HYG001_PATTERNS):
            findings.append(
                Finding(
                    rule="HYG001",
                    severity=severity,
                    path=path,
                    line=lineno,
                    col=0,
                    message="Leftover merge or AI edit marker found",
                )
            )
    return findings


def _check_type001(
    path: Path,
    source: str,
    severity: Severity,
) -> list[Finding]:
    """Flag `# type: ignore` comments lacking an explanatory reason."""
    findings: list[Finding] = []
    try:
        tokens = tokenize.generate_tokens(io.StringIO(source).readline)
        for tok in tokens:
            if tok.type != tokenize.COMMENT:
                continue
            match = _TYPE_IGNORE_RE.search(tok.string)
            if match and not _has_type_ignore_reason(match.group(2)):
                findings.append(
                    Finding(
                        rule="TYPE001",
                        severity=severity,
                        path=path,
                        line=tok.start[0],
                        col=tok.start[1],
                        message="`# type: ignore` requires an explanatory reason",
                    )
                )
    except tokenize.TokenError:
        pass
    return findings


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
        loc = (node.end_lineno or node.lineno) - node.lineno + 1
        cc = cognitive_complexity(node)
        nesting = max_nesting_depth(node)
        args_count = _count_params(node)
        locals_count = _count_locals(node)
        exceeded: list[str] = []
        if loc > config.max_function_loc:
            exceeded.append(f"loc={loc}>{config.max_function_loc}")
        if cc > config.max_cognitive_complexity:
            exceeded.append(f"cognitive={cc}>{config.max_cognitive_complexity}")
        if nesting > config.max_nesting:
            exceeded.append(f"nesting={nesting}>{config.max_nesting}")
        if args_count > config.max_args:
            exceeded.append(f"args={args_count}>{config.max_args}")
        if locals_count > config.max_locals:
            exceeded.append(f"locals={locals_count}>{config.max_locals}")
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


def _handler_logs_or_raises(handler: ast.ExceptHandler) -> bool:
    """Return True if an except handler raises or logs with exception/exc_info."""
    for child in ast.walk(handler):
        if isinstance(child, ast.Raise):
            return True
        if isinstance(child, ast.Call):
            if isinstance(child.func, ast.Attribute) and child.func.attr == "exception":
                return True
            for kw in child.keywords:
                if (
                    kw.arg == "exc_info"
                    and isinstance(kw.value, ast.Constant)
                    and kw.value.value is True
                ):
                    return True
    return False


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
        is_broad = node.type is None or (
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


def check_file(
    path: Path,
    source: str,
    tree: ast.Module,
    config: Config,
) -> list[Finding]:
    """Run all readability, hygiene, typing, and test-quality rules."""
    findings: list[Finding] = []
    is_test = matches_any_glob(path, config.test_globs)
    is_migration = matches_any_glob(path, config.migration_globs)

    if (sev := config.severity_for("HYG001")) is not None:
        findings.extend(_check_hyg001(path, source, sev))
    if (sev := config.severity_for("TYPE001")) is not None:
        findings.extend(_check_type001(path, source, sev))
    if is_test and (sev := config.severity_for("TEST001")) is not None:
        findings.extend(_check_test001(path, tree, sev))
    if not is_test and not is_migration and (sev := config.severity_for("READ001")) is not None:
        findings.extend(_check_read001(path, tree, config, sev))
    if not is_test and (sev := config.severity_for("READ002")) is not None:
        findings.extend(_check_read002(path, tree, sev))

    return findings


def check_tool_artifacts(path: Path, source: str, config: Config) -> list[Finding]:
    """Scan raw text lines for leftover merge/AI edit markers (HYG001)."""
    sev = config.severity_for("HYG001")
    if sev is None:
        return []
    return _check_hyg001(path, source, sev)
