"""Unified diff parsing, git diff integration, and baseline filtering."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from py_lint.models import Finding

_HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")
_FILE_LEVEL_RULES: frozenset[str] = frozenset(
    {"RUFF_FMT", "SOLID002", "SIZE001", "SIZE002", "LAY001"}
)


def _parse_diff_target(line: str, repo_root: Path) -> Path | None:
    target = line[4:].strip()
    if target == "/dev/null":
        return None
    if target.startswith("b/"):
        target = target[2:]
    return (repo_root / target).resolve()


def parse_unified_diff(diff_text: str, repo_root: Path) -> dict[Path, set[int]]:
    """Parse unified diff text into a mapping of resolved file paths to added line numbers."""
    changed: dict[Path, set[int]] = {}
    current_path: Path | None = None

    for line in diff_text.splitlines():
        if line.startswith("+++ "):
            current_path = _parse_diff_target(line, repo_root)
            if current_path is not None:
                changed.setdefault(current_path, set())
            continue

        if current_path is not None and (hunk_match := _HUNK_RE.match(line)) is not None:
            start = int(hunk_match.group(1))
            count_str = hunk_match.group(2)
            count = 1 if count_str is None else int(count_str)
            if count > 0:
                changed[current_path].update(range(start, start + count))

    return changed


def changed_lines_from_git(repo_root: Path, base_ref: str) -> dict[Path, set[int]]:
    """Run git diff against base_ref and return added line numbers per resolved file."""
    cmd_three_dot = ["git", "diff", "--unified=0", "--no-color", f"{base_ref}...HEAD"]
    proc = subprocess.run(
        cmd_three_dot,
        cwd=repo_root,
        capture_output=True,
        text=True,
        timeout=30,
    )
    if proc.returncode != 0:
        cmd_two_dot = ["git", "diff", "--unified=0", "--no-color", base_ref]
        proc = subprocess.run(
            cmd_two_dot,
            cwd=repo_root,
            capture_output=True,
            text=True,
            timeout=30,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"git diff failed for {base_ref!r}: {proc.stderr.strip() or proc.stdout.strip()}"
            )

    return parse_unified_diff(proc.stdout, repo_root)


def filter_findings_by_diff(
    findings: list[Finding],
    changed: dict[Path, set[int]],
) -> list[Finding]:
    """Keep findings on changed lines, or file-level findings in changed files."""
    kept: list[Finding] = []
    for finding in findings:
        resolved = finding.path.resolve()
        if resolved not in changed:
            continue
        added_lines = changed[resolved]
        if finding.line in added_lines or (finding.line <= 1 and finding.rule in _FILE_LEVEL_RULES):
            kept.append(finding)
    return kept


def baseline_key(finding: Finding, root: Path) -> str:
    """Return a stable baseline key `relpath:rule:line` for a finding."""
    resolved_root = root.resolve()
    resolved_path = finding.path.resolve()
    try:
        relpath = resolved_path.relative_to(resolved_root).as_posix()
    except ValueError:
        relpath = finding.path.as_posix()
    return f"{relpath}:{finding.rule}:{finding.line}"


def load_baseline(path: Path) -> set[str]:
    """Load baseline keys from a baseline file (one key per line)."""
    if not path.is_file():
        return set()
    keys: set[str] = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            keys.add(stripped)
    return keys


def write_baseline(path: Path, findings: list[Finding], root: Path) -> None:
    """Write sorted unique baseline keys for findings to path."""
    keys = sorted({baseline_key(f, root) for f in findings})
    content = "\n".join(keys) + ("\n" if keys else "")
    path.write_text(content, encoding="utf-8")


def filter_findings_by_baseline(
    findings: list[Finding],
    baseline: set[str],
    root: Path,
) -> list[Finding]:
    """Filter out findings whose baseline_key is present in baseline."""
    return [f for f in findings if baseline_key(f, root) not in baseline]
