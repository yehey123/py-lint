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


_C_ESCAPES: dict[str, int] = {
    "a": 7,
    "b": 8,
    "t": 9,
    "n": 10,
    "v": 11,
    "f": 12,
    "r": 13,
    '"': 34,
    "\\": 92,
}


def _unquote_git_path(raw: str) -> str:
    body = raw[1:-1]
    out = bytearray()
    index = 0
    while index < len(body):
        char = body[index]
        if char != "\\":
            out.extend(char.encode("utf-8"))
            index += 1
        elif body[index + 1].isdigit():
            out.append(int(body[index + 1 : index + 4], 8))
            index += 4
        else:
            out.append(_C_ESCAPES[body[index + 1]])
            index += 2
    return out.decode("utf-8", errors="replace")


def _staged_target(raw: str, top: Path) -> Path | None:
    target = raw[:-1] if raw.endswith("\t") else raw
    if target == "/dev/null":
        return None
    if target.startswith('"'):
        target = _unquote_git_path(target)
    if target.startswith("b/"):
        target = target[2:]
    return (top / target).resolve()


def parse_staged_diff(diff_text: str, top: Path) -> dict[Path, set[int]]:
    """Parse `git diff --cached --unified=0` text into added new-side line numbers per file."""
    changed: dict[Path, set[int]] = {}
    current: Path | None = None
    in_header = False
    for line in diff_text.splitlines():
        if line.startswith("diff --git "):
            current = None
            in_header = True
            continue
        if line.startswith("@@"):
            in_header = False
        if in_header and line.startswith("+++ "):
            current = _staged_target(line[4:], top)
            continue
        hunk_match = _HUNK_RE.match(line)
        if current is None or hunk_match is None:
            continue
        start = int(hunk_match.group(1))
        count_str = hunk_match.group(2)
        count = 1 if count_str is None else int(count_str)
        if count > 0:
            changed.setdefault(current, set()).update(range(start, start + count))
    return changed


def _run_git(cwd: Path, args: list[str]) -> bytes:
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=cwd,
            capture_output=True,
            timeout=30,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"git {args[0]} timed out") from exc
    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", errors="replace").strip()
        if not detail:
            detail = proc.stdout.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"git {args[0]} failed: {detail}")
    return proc.stdout


def staged_lines_from_git(repo_root: Path) -> dict[Path, set[int]]:
    """Return added line numbers of the staged (index vs HEAD) changes per resolved file."""
    top = Path(_run_git(repo_root, ["rev-parse", "--show-toplevel"]).decode("utf-8").strip())
    diff_bytes = _run_git(
        top,
        [
            "-c",
            "core.quotePath=false",
            "diff",
            "--cached",
            "--unified=0",
            "--no-color",
            "--no-ext-diff",
            "--find-renames",
            "--src-prefix=a/",
            "--dst-prefix=b/",
        ],
    )
    return parse_staged_diff(diff_bytes.decode("utf-8", errors="replace"), top)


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
