from __future__ import annotations

import ast
from pathlib import Path

from py_lint.config import Config
from py_lint.models import Finding
from py_lint.rules import async_time, docstrings, final_constants, readability, solid, type_hints


def check_all_file_rules(
    path: Path,
    source: str,
    tree: ast.Module,
    config: Config,
) -> list[Finding]:
    findings: list[Finding] = []
    findings.extend(readability.check_file(path, source, tree, config))
    findings.extend(async_time.check_file(path, source, tree, config))
    findings.extend(solid.check_file(path, source, tree, config))
    findings.extend(type_hints.check_file(path, source, tree, config))
    findings.extend(final_constants.check_file(path, source, tree, config))
    findings.extend(docstrings.check_file(path, source, tree, config))
    return findings


def check_all_project_rules(
    files: dict[Path, tuple[str, ast.Module]],
    config: Config,
) -> list[Finding]:
    return solid.check_project_constants(files, config)


__all__ = ["check_all_file_rules", "check_all_project_rules"]
