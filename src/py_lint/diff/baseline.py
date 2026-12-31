"""Baseline files that suppress already-known findings."""

from __future__ import annotations

from pathlib import Path

from py_lint.models import Finding


def baseline_key(finding: Finding, root: Path) -> str:
    """Return a stable baseline key `relpath:rule:line` for a finding."""
    resolved_root: Path = root.resolve()
    resolved_path: Path = finding.path.resolve()
    try:
        relpath: str = resolved_path.relative_to(resolved_root).as_posix()
    except ValueError:
        relpath = finding.path.as_posix()
    return f"{relpath}:{finding.rule}:{finding.line}"


def load_baseline(path: Path) -> set[str]:
    """Load baseline keys from a baseline file (one key per line)."""
    if not path.is_file():
        return set()
    keys: set[str] = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped: str = line.strip()
        if stripped and not stripped.startswith("#"):
            keys.add(stripped)
    return keys


def write_baseline(path: Path, findings: list[Finding], root: Path) -> None:
    """Write sorted unique baseline keys for findings to path."""
    keys: list[str] = sorted({baseline_key(f, root) for f in findings})
    content: str = "\n".join(keys) + ("\n" if keys else "")
    path.write_text(content, encoding="utf-8")


def filter_findings_by_baseline(
    findings: list[Finding],
    baseline: set[str],
    root: Path,
) -> list[Finding]:
    """Filter out findings whose baseline_key is present in baseline."""
    return [f for f in findings if baseline_key(f, root) not in baseline]
