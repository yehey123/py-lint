"""Project-structure rules: SIZE001 (file length), SIZE002 (functions), LAY001 (layout)."""

from __future__ import annotations

import ast
from pathlib import Path

from py_lint.config import Config, config_for_file, matches_any_glob
from py_lint.models import Finding, Severity
from py_lint.rules.function_count import (
    FUNCTION_RULE,
    function_count_finding,
    function_count_status,
)

SIZE_RULE: str = "SIZE001"
LAYOUT_RULE: str = "LAY001"


def count_lines(data: bytes) -> int:
    """Count lines as `wc -l` does, plus one for a last line without a newline."""
    if not data:
        return 0
    return data.count(b"\n") + (0 if data.endswith(b"\n") else 1)


def _relative(path: Path, project_root: Path | None) -> str | None:
    if project_root is None:
        return None
    try:
        return path.resolve().relative_to(project_root).as_posix()
    except ValueError:
        return None


def _lines_status(path: Path, config: Config) -> tuple[int, int] | None:
    """Return (lines, limit) when SIZE001 applies to path, else None."""
    if not config.size_limits:
        return None
    if config.severity_for(SIZE_RULE) is None or matches_any_glob(path, config.migration_globs):
        return None
    try:
        data: bytes = path.read_bytes()
    except OSError:
        return None
    is_test: bool = matches_any_glob(path, config.test_globs)
    limit: int = config.max_test_file_lines if is_test else config.max_file_lines
    return count_lines(data), limit


def _exception_findings(
    path: Path,
    lines_status: tuple[int, int] | None,
    funcs_status: tuple[int, int] | None,
) -> list[Finding]:
    if lines_status is None:
        return []
    lines, limit = lines_status
    if lines > limit or (funcs_status is not None and funcs_status[0] > funcs_status[1]):
        return []
    return [
        Finding(
            rule=SIZE_RULE,
            severity=Severity.WARNING,
            path=path,
            line=1,
            col=0,
            message=(
                f"File has {lines} lines, within its limit of {limit}; "
                "remove it from size_exceptions"
            ),
        )
    ]


def _check_size(path: Path, config: Config, tree: ast.Module | None) -> list[Finding]:
    lines_status: tuple[int, int] | None = _lines_status(path, config)
    funcs_status: tuple[int, int] | None = function_count_status(path, tree, config)
    rel: str | None = _relative(path, config.project_root)
    if rel is not None and rel in config.size_exceptions:
        return _exception_findings(path, lines_status, funcs_status)
    findings: list[Finding] = []
    severity: Severity | None = config.severity_for(SIZE_RULE)
    if severity is not None and lines_status is not None and lines_status[0] > lines_status[1]:
        lines, limit = lines_status
        findings.append(
            Finding(
                rule=SIZE_RULE,
                severity=severity,
                path=path,
                line=1,
                col=0,
                message=f"File has {lines} lines, limit is {limit}; split it into modules",
            )
        )
    if funcs_status is not None:
        func_severity: Severity | None = config.severity_for(FUNCTION_RULE)
        if func_severity is not None:
            finding: Finding | None = function_count_finding(path, *funcs_status, func_severity)
            if finding is not None:
                findings.append(finding)
    return findings


def _layout_allowed(rel: str, exceptions: tuple[str, ...]) -> bool:
    parts: list[str] = rel.split("/")
    if rel == "conftest.py" or parts[0] == "tests":
        return True
    if parts[0] == "src" and len(parts) >= 3:
        return True
    return rel in exceptions or any(e.endswith("/") and rel.startswith(e) for e in exceptions)


def _check_layout_file(path: Path, config: Config) -> list[Finding]:
    severity: Severity | None = config.severity_for(LAYOUT_RULE)
    if config.layout is None or severity is None:
        return []
    rel: str | None = _relative(path, config.project_root)
    if rel is None or _layout_allowed(rel, config.layout_exceptions):
        return []
    return [
        Finding(
            rule=LAYOUT_RULE,
            severity=severity,
            path=path,
            line=1,
            col=0,
            message=(
                f"`{rel}` is outside src/<package>/ and tests/; move it to src/<package>/ or tests/"
            ),
        )
    ]


def check_file_structure(path: Path, config: Config, tree: ast.Module | None) -> list[Finding]:
    """Run SIZE001, SIZE002 and LAY001 for one file, using the owning project config."""
    file_config: Config = config_for_file(path, config)
    return [*_check_size(path, file_config, tree), *_check_layout_file(path, file_config)]


def check_layout_folders(files: list[Path], config: Config) -> list[Finding]:
    """LAY001: report once per folder below src/<package>/ that has .py files but no __init__.py."""
    reported: set[Path] = set()
    findings: list[Finding] = []
    for path in sorted(files):
        file_config: Config = config_for_file(path, config)
        severity: Severity | None = file_config.severity_for(LAYOUT_RULE)
        if file_config.layout is None or severity is None:
            continue
        rel: str | None = _relative(path, file_config.project_root)
        if rel is None or len(rel.split("/")) < 3 or not rel.startswith("src/"):
            continue
        folder: Path = path.parent
        if folder in reported:
            continue
        reported.add(folder)
        if (folder / "__init__.py").exists():
            continue
        findings.append(
            Finding(
                rule=LAYOUT_RULE,
                severity=severity,
                path=path,
                line=1,
                col=0,
                message=(
                    f"`{rel.rsplit('/', 1)[0]}/` has .py files but no __init__.py; "
                    "add one so the folder is a package"
                ),
            )
        )
    return findings
