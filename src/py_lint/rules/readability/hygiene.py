"""HYG001 leftover edit markers and TYPE001 unexplained type-ignore comments."""

from __future__ import annotations

import io
import re
import tokenize
from collections.abc import Iterator
from pathlib import Path

from py_lint.config import Config
from py_lint.models import Finding, Severity

_HYG001_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"^<{7}( |$)"),
    re.compile(r"^>{7}( |$)"),
    re.compile(r"<{4,} *SEARCH"),
    re.compile(r"-{4,} *SEARCH"),
    re.compile(r"\+{3,} *REPLACE"),
    re.compile(r">{4,}\+{2,}"),
)


_TYPE_IGNORE_RE: re.Pattern[str] = re.compile(r"#\s*type:\s*ignore(?:\[([^\]]*)\])?(.*)")


def _has_type_ignore_reason(tail: str) -> bool:
    """Return True if a type: ignore comment has an explanatory reason."""
    stripped: str = tail.strip()
    if not stripped:
        return False
    if "#" in stripped or "--" in stripped:
        return True
    words: list[str] = [w for w in stripped.split() if w.strip("-#,:;")]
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
        tokens: Iterator[tokenize.TokenInfo] = tokenize.generate_tokens(
            io.StringIO(source).readline
        )
        for tok in tokens:
            if tok.type != tokenize.COMMENT:
                continue
            match: re.Match[str] | None = _TYPE_IGNORE_RE.search(tok.string)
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


def check_tool_artifacts(path: Path, source: str, config: Config) -> list[Finding]:
    """Scan raw text lines for leftover merge/AI edit markers (HYG001)."""
    sev: Severity | None = config.severity_for("HYG001")
    if sev is None:
        return []
    return _check_hyg001(path, source, sev)
