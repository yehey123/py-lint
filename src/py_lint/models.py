"""Core data models and inline suppression parsing for py-lint."""

from __future__ import annotations

import io
import re
import tokenize
from collections.abc import Iterator
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

_SUPPRESSION_PREFIX_RE: re.Pattern[str] = re.compile(r"#\s*py-lint:\s*ignore\b", re.IGNORECASE)
_SUPPRESSION_FULL_RE: re.Pattern[str] = re.compile(
    r"#\s*py-lint:\s*ignore\s*\[\s*([^\]]*)\s*\]\s*--\s*(.+)$",
    re.IGNORECASE,
)


class Severity(StrEnum):
    """Severity level of a lint finding."""

    ERROR = "error"
    WARNING = "warning"


@dataclass(frozen=True)
class Finding:
    """A single lint finding reported by py-lint or ruff."""

    rule: str
    severity: Severity
    path: Path
    line: int
    col: int
    message: str
    source: str = "py-lint"


@dataclass(frozen=True)
class Suppression:
    """An inline suppression directive on a source line."""

    line: int
    rules: frozenset[str] | None
    reason: str


def _parse_comment(
    lineno: int,
    col_offset: int,
    comment_text: str,
) -> tuple[Suppression | None, tuple[int, int, str] | None]:
    prefix_match: re.Match[str] | None = _SUPPRESSION_PREFIX_RE.search(comment_text)
    if prefix_match is None:
        return None, None

    col: int = col_offset + prefix_match.start() + 1
    full_match: re.Match[str] | None = _SUPPRESSION_FULL_RE.search(
        comment_text[prefix_match.start() :]
    )
    if full_match is None:
        return None, (
            lineno,
            col,
            "Malformed py-lint ignore comment; expected `# py-lint: ignore[RULE1,RULE2] -- reason`",
        )

    raw_rules, raw_reason = full_match.group(1), full_match.group(2)
    rules: frozenset[str] = frozenset(r.strip().upper() for r in raw_rules.split(",") if r.strip())
    reason: str = raw_reason.strip()
    if not rules:
        return None, (
            lineno,
            col,
            "Malformed py-lint ignore comment; rule list `[...]` must not be empty",
        )
    if not reason:
        return None, (
            lineno,
            col,
            "Malformed py-lint ignore comment; non-empty `-- reason` is required",
        )
    return Suppression(line=lineno, rules=rules, reason=reason), None


def parse_suppressions(
    source: str,
) -> tuple[dict[int, list[Suppression]], list[tuple[int, int, str]]]:
    """Parse `# py-lint: ignore[RULE1,RULE2] -- reason` comments from Python source."""
    suppressions: dict[int, list[Suppression]] = {}
    malformed: list[tuple[int, int, str]] = []

    try:
        tokens: Iterator[tokenize.TokenInfo] = tokenize.generate_tokens(
            io.StringIO(source).readline
        )
        for tok in tokens:
            if tok.type != tokenize.COMMENT:
                continue
            sup, err = _parse_comment(tok.start[0], tok.start[1], tok.string)
            if err is not None:
                malformed.append(err)
            elif sup is not None:
                suppressions.setdefault(sup.line, []).append(sup)
    except tokenize.TokenError:
        pass

    return suppressions, malformed


def is_suppressed(finding: Finding, suppressions: dict[int, list[Suppression]]) -> bool:
    """Return True if any Suppression on finding.line covers finding.rule."""
    line_suppressions: list[Suppression] | None = suppressions.get(finding.line)
    if not line_suppressions:
        return False
    rule_upper: str = finding.rule.upper()
    return any(sup.rules is None or rule_upper in sup.rules for sup in line_suppressions)
