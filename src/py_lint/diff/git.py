"""Git subprocess integration for changed and staged lines."""

from __future__ import annotations

import subprocess
from pathlib import Path

from py_lint.diff.parse import parse_staged_diff, parse_unified_diff


def _run_git(cwd: Path, args: list[str]) -> bytes:
    try:
        proc: subprocess.CompletedProcess[bytes] = subprocess.run(
            ["git", *args],
            cwd=cwd,
            capture_output=True,
            timeout=30,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"git {args[0]} timed out") from exc
    if proc.returncode != 0:
        detail: str = proc.stderr.decode("utf-8", errors="replace").strip()
        if not detail:
            detail = proc.stdout.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"git {args[0]} failed: {detail}")
    return proc.stdout


def changed_lines_from_git(repo_root: Path, base_ref: str) -> dict[Path, set[int]]:
    """Run git diff against base_ref and return added line numbers per resolved file."""
    cmd_three_dot: list[str] = ["git", "diff", "--unified=0", "--no-color", f"{base_ref}...HEAD"]
    proc: subprocess.CompletedProcess[str] = subprocess.run(
        cmd_three_dot,
        cwd=repo_root,
        capture_output=True,
        text=True,
        timeout=30,
    )
    if proc.returncode != 0:
        cmd_two_dot: list[str] = ["git", "diff", "--unified=0", "--no-color", base_ref]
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


def staged_lines_from_git(repo_root: Path) -> dict[Path, set[int]]:
    """Return added line numbers of the staged (index vs HEAD) changes per resolved file."""
    top: Path = Path(_run_git(repo_root, ["rev-parse", "--show-toplevel"]).decode("utf-8").strip())
    diff_bytes: bytes = _run_git(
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
