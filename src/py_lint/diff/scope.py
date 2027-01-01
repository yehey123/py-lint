from __future__ import annotations

from pathlib import Path
from typing import Final

from py_lint.models import Finding

_FILE_LEVEL_RULES: Final[frozenset[str]] = frozenset(
    {"RUFF_FMT", "SOLID002", "SIZE001", "SIZE002", "LAY001"}
)


def filter_findings_by_diff(
    findings: list[Finding],
    changed: dict[Path, set[int]],
) -> list[Finding]:
    kept: list[Finding] = []
    for finding in findings:
        resolved: Path = finding.path.resolve()
        if resolved not in changed:
            continue
        added_lines: set[int] = changed[resolved]
        if finding.line in added_lines or (finding.line <= 1 and finding.rule in _FILE_LEVEL_RULES):
            kept.append(finding)
    return kept
