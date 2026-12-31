"""Unified diff parsing, git diff integration, and baseline filtering."""

from __future__ import annotations

from py_lint.diff.baseline import (
    baseline_key,
    filter_findings_by_baseline,
    load_baseline,
    write_baseline,
)
from py_lint.diff.git import changed_lines_from_git, staged_lines_from_git
from py_lint.diff.parse import parse_staged_diff, parse_unified_diff
from py_lint.diff.scope import filter_findings_by_diff

__all__ = [
    "baseline_key",
    "changed_lines_from_git",
    "filter_findings_by_baseline",
    "filter_findings_by_diff",
    "load_baseline",
    "parse_staged_diff",
    "parse_unified_diff",
    "staged_lines_from_git",
    "write_baseline",
]
