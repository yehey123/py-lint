"""Runs every readability, hygiene, typing, and test-quality rule on one file."""

from __future__ import annotations

import ast
from pathlib import Path

from py_lint.config import Config, matches_any_glob
from py_lint.models import Finding
from py_lint.rules.readability.budgets import _check_read001
from py_lint.rules.readability.exceptions import _check_read002
from py_lint.rules.readability.hygiene import _check_hyg001, _check_type001
from py_lint.rules.readability.testing import _check_test001


def check_file(
    path: Path,
    source: str,
    tree: ast.Module,
    config: Config,
) -> list[Finding]:
    """Run all readability, hygiene, typing, and test-quality rules."""
    findings: list[Finding] = []
    is_test: bool = matches_any_glob(path, config.test_globs)
    is_migration: bool = matches_any_glob(path, config.migration_globs)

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
