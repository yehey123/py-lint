"""Unified and staged git diff text parsing."""

from __future__ import annotations

import re
from pathlib import Path

_HUNK_RE: re.Pattern[str] = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")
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


def _parse_diff_target(line: str, repo_root: Path) -> Path | None:
    target: str = line[4:].strip()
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
            start: int = int(hunk_match.group(1))
            count_str: str | None = hunk_match.group(2)
            count: int = 1 if count_str is None else int(count_str)
            if count > 0:
                changed[current_path].update(range(start, start + count))

    return changed


def _unquote_git_path(raw: str) -> str:
    body: str = raw[1:-1]
    out: bytearray = bytearray()
    index: int = 0
    while index < len(body):
        char: str = body[index]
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
    target: str = raw[:-1] if raw.endswith("\t") else raw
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
    in_header: bool = False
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
        hunk_match: re.Match[str] | None = _HUNK_RE.match(line)
        if current is None or hunk_match is None:
            continue
        start: int = int(hunk_match.group(1))
        count_str: str | None = hunk_match.group(2)
        count: int = 1 if count_str is None else int(count_str)
        if count > 0:
            changed.setdefault(current, set()).update(range(start, start + count))
    return changed
