"""Ruff executable discovery and runner integration."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

from py_lint.config import Config
from py_lint.models import Finding, Severity

_SEMVER_RE: re.Pattern[str] = re.compile(r"(\d+)")


def _pyenv_sort_key(path: Path) -> tuple[int, ...]:
    version_name: str = path.parent.parent.name
    return tuple(int(m) for m in _SEMVER_RE.findall(version_name))


def find_ruff(start_path: Path) -> Path | None:
    """Locate the ruff executable on PATH, in .venv/venv, or in ~/.pyenv."""
    on_path: str | None = shutil.which("ruff")
    if on_path is not None:
        return Path(on_path)

    current: Path = start_path.resolve()
    if current.is_file():
        current = current.parent

    for directory in (current, *current.parents):
        for venv_name in (".venv", "venv"):
            candidate: Path = directory / venv_name / "bin" / "ruff"
            if candidate.is_file():
                return candidate

    pyenv_versions: Path = Path.home() / ".pyenv" / "versions"
    if pyenv_versions.is_dir():
        candidates: list[Path] = [p for p in pyenv_versions.glob("*/bin/ruff") if p.is_file()]
        if candidates:
            candidates.sort(key=_pyenv_sort_key, reverse=True)
            return candidates[0]

    return None


def _parse_ruff_check_json(stdout: str) -> tuple[list[Finding], str | None]:
    if not stdout.strip():
        return ([], None)
    try:
        raw_items: object = json.loads(stdout)
    except json.JSONDecodeError as exc:
        return ([], f"Failed to parse ruff JSON output: {exc}")
    if not isinstance(raw_items, list):
        return ([], None)
    findings: list[Finding] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        loc: dict[str, int] = item.get("location") or {}
        findings.append(
            Finding(
                rule=str(item.get("code") or "RUFF"),
                severity=Severity.ERROR,
                path=Path(str(item.get("filename") or "")),
                line=int(loc.get("row") or 1),
                col=int(loc.get("column") or 1),
                message=str(item.get("message") or ""),
                source="ruff",
            )
        )
    return (findings, None)


def _run_ruff_format_check(
    ruff_bin: Path,
    str_paths: list[str],
    cwd: Path,
) -> tuple[list[Finding], str | None]:
    fmt_proc: subprocess.CompletedProcess[str] = subprocess.run(
        [str(ruff_bin), "format", "--check", "--diff", *str_paths],
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=60,
    )
    if fmt_proc.returncode not in (0, 1):
        err: str = fmt_proc.stderr.strip() or fmt_proc.stdout.strip()
        return ([], f"ruff format failed (exit {fmt_proc.returncode}): {err}")
    if fmt_proc.returncode != 1:
        return ([], None)

    seen_files: set[Path] = set()
    findings: list[Finding] = []
    for line in fmt_proc.stdout.splitlines():
        if not line.startswith("--- "):
            continue
        raw_file: str = line[4:].split("\t", 1)[0].strip()
        if not raw_file or raw_file == "/dev/null":
            continue
        file_path: Path = Path(raw_file)
        if file_path not in seen_files:
            seen_files.add(file_path)
            findings.append(
                Finding(
                    rule="RUFF_FMT",
                    severity=Severity.ERROR,
                    path=file_path,
                    line=1,
                    col=1,
                    message="File would be reformatted by ruff format",
                    source="ruff",
                )
            )
    return (findings, None)


def run_ruff(
    paths: list[Path],
    config: Config,
    cwd: Path,
) -> tuple[list[Finding], str | None]:
    """Run `ruff check` and optionally `ruff format --check --diff` on paths."""
    if not paths:
        return ([], None)

    ruff_bin: Path | None = find_ruff(cwd)
    if ruff_bin is None:
        return ([], "ruff executable not found on PATH, .venv, or pyenv")

    str_paths: list[str] = [str(p) for p in paths]
    check_proc: subprocess.CompletedProcess[str] = subprocess.run(
        [
            str(ruff_bin),
            "check",
            "--extend-select",
            config.ruff_rules,
            "--output-format",
            "json",
            "--no-fix",
            *str_paths,
        ],
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=60,
    )
    if check_proc.returncode not in (0, 1):
        err: str = check_proc.stderr.strip() or check_proc.stdout.strip()
        return ([], f"ruff check failed (exit {check_proc.returncode}): {err}")

    findings, parse_err = _parse_ruff_check_json(check_proc.stdout)
    if parse_err is not None:
        return ([], parse_err)

    if config.run_ruff_format:
        fmt_findings, fmt_err = _run_ruff_format_check(ruff_bin, str_paths, cwd)
        findings.extend(fmt_findings)
        if fmt_err is not None:
            return (findings, fmt_err)

    return (findings, None)
