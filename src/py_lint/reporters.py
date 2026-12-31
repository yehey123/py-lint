"""Output formatters for text, GitHub Actions, SARIF 2.1.0, and agent hooks."""

from __future__ import annotations

import json
from pathlib import Path
from typing import TypedDict

from py_lint import __version__
from py_lint.models import Finding, Severity


class SarifText(TypedDict):
    text: str


class SarifRule(TypedDict):
    id: str
    shortDescription: SarifText


class SarifArtifactLocation(TypedDict):
    uri: str


class SarifRegion(TypedDict):
    startLine: int
    startColumn: int


class SarifPhysicalLocation(TypedDict):
    artifactLocation: SarifArtifactLocation
    region: SarifRegion


class SarifLocation(TypedDict):
    physicalLocation: SarifPhysicalLocation


class SarifResult(TypedDict):
    ruleId: str
    level: str
    message: SarifText
    locations: list[SarifLocation]


class SarifDriver(TypedDict):
    name: str
    version: str
    rules: list[SarifRule]


class SarifTool(TypedDict):
    driver: SarifDriver


class SarifRun(TypedDict):
    tool: SarifTool
    results: list[SarifResult]


SarifLog = TypedDict(
    "SarifLog",
    {
        "$schema": str,
        "version": str,
        "runs": list[SarifRun],
    },
)


def rel_display(path: Path, root: Path) -> str:
    """Return a POSIX relative path string when possible, otherwise path.as_posix()."""
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def format_text(findings: list[Finding], root: Path) -> str:
    """Format findings as concise text lines with a summary footer."""
    if not findings:
        return "py-lint: 0 errors, 0 warnings"

    lines: list[str] = []
    errors: int = 0
    warnings: int = 0
    for f in findings:
        tag: str
        if f.severity == Severity.ERROR:
            errors += 1
            tag = "ERROR"
        else:
            warnings += 1
            tag = "WARN"
        lines.append(f"{rel_display(f.path, root)}:{f.line}:{f.col} [{tag}] {f.rule} {f.message}")

    lines.append(f"py-lint: {errors} errors, {warnings} warnings")
    return "\n".join(lines)


def _escape_github(value: str) -> str:
    return value.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def format_github(findings: list[Finding], root: Path) -> str:
    """Format findings as GitHub Actions workflow commands."""
    lines: list[str] = []
    for f in findings:
        level: str = "error" if f.severity == Severity.ERROR else "warning"
        file_str: str = _escape_github(rel_display(f.path, root))
        title_str: str = _escape_github(f.rule)
        msg_str: str = _escape_github(f.message)
        lines.append(
            f"::{level} file={file_str},line={f.line},col={f.col},title={title_str}::{msg_str}"
        )
    return "\n".join(lines)


def format_sarif(findings: list[Finding], root: Path) -> str:
    """Format findings as a SARIF 2.1.0 JSON document."""
    seen_rules: dict[str, SarifRule] = {}
    results: list[SarifResult] = []

    for f in findings:
        if f.rule not in seen_rules:
            seen_rules[f.rule] = {
                "id": f.rule,
                "shortDescription": {"text": f.rule},
            }
        level: str = "error" if f.severity == Severity.ERROR else "warning"
        results.append(
            {
                "ruleId": f.rule,
                "level": level,
                "message": {"text": f.message},
                "locations": [
                    {
                        "physicalLocation": {
                            "artifactLocation": {
                                "uri": rel_display(f.path, root),
                            },
                            "region": {
                                "startLine": max(1, f.line),
                                "startColumn": max(1, f.col),
                            },
                        }
                    }
                ],
            }
        )

    sarif: SarifLog = {
        "$schema": "https://raw.githubusercontent.com/oasis-tcs/sarif-spec/main/Schemata/sarif-schema-2.1.0.json",
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "py-lint",
                        "version": __version__,
                        "rules": list(seen_rules.values()),
                    }
                },
                "results": results,
            }
        ],
    }
    return json.dumps(sarif, indent=2)


def _blocking_findings(findings: list[Finding], strict: bool) -> list[Finding]:
    if strict:
        return list(findings)
    return [f for f in findings if f.severity == Severity.ERROR]


def _truncate_lines(text: str, max_lines: int) -> str:
    lines: list[str] = text.splitlines()
    if len(lines) <= max_lines:
        return text
    kept: list[str] = lines[: max(1, max_lines - 1)]
    kept.append(f"... ({len(lines) - len(kept)} more lines truncated)")
    return "\n".join(kept)


def format_claude_hook(
    findings: list[Finding],
    root: Path,
    max_lines: int = 30,
    strict: bool = False,
) -> tuple[str, int]:
    """Format blocking findings for a Claude Code hook (exit 2 when blocking)."""
    blocking: list[Finding] = _blocking_findings(findings, strict)
    if not blocking:
        return ("", 0)
    msg: str = _truncate_lines(format_text(blocking, root), max_lines)
    return (msg, 2)


def format_agy_hook(
    findings: list[Finding],
    root: Path,
    max_lines: int = 30,
    strict: bool = False,
) -> tuple[str, int]:
    """Format blocking findings for an agy hook (`{"overwriteResult": ...}`, exit 0)."""
    blocking: list[Finding] = _blocking_findings(findings, strict)
    if not blocking:
        return ("{}", 0)
    msg: str = _truncate_lines(format_text(blocking, root), max_lines)
    return (json.dumps({"overwriteResult": msg}), 0)
