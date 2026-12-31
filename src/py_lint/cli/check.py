"""Check command execution for the py-lint CLI."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import replace
from pathlib import Path

from py_lint.config import Config, load_config
from py_lint.diff import (
    changed_lines_from_git,
    filter_findings_by_baseline,
    filter_findings_by_diff,
    load_baseline,
    staged_lines_from_git,
    write_baseline,
)
from py_lint.engine import analyze_files, collect_python_files
from py_lint.models import Finding, Severity
from py_lint.plugins import PluginSpecError, discover_plugins
from py_lint.reporters import format_github, format_sarif, format_text


def _format_output(fmt: str, findings: list[Finding], root: Path) -> str:
    if fmt == "github":
        return format_github(findings, root)
    if fmt == "sarif":
        return format_sarif(findings, root)
    return format_text(findings, root)


def _filter_diff_files(
    files: list[Path], root: Path, diff_ref: str
) -> tuple[list[Path], dict[Path, set[int]]]:
    changed = changed_lines_from_git(root, diff_ref)
    if not changed:
        return [], changed
    changed_set = {p.resolve() for p in changed}
    return [f for f in files if f in changed_set], changed


def _apply_baseline(
    findings: list[Finding], args: argparse.Namespace, root: Path
) -> list[Finding] | None:
    if args.write_baseline is not None:
        write_baseline(args.write_baseline, findings, root)
    if args.baseline is None:
        return findings
    try:
        baseline = load_baseline(args.baseline)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"py-lint baseline error: {exc}", file=sys.stderr)
        return None
    return filter_findings_by_baseline(findings, baseline, root)


def _warn_plugin(message: str) -> None:
    print(f"py-lint plugin warning: {message}", file=sys.stderr)


def _filter_staged_files(files: list[Path], root: Path) -> tuple[list[Path], dict[Path, set[int]]]:
    changed = staged_lines_from_git(root)
    return [f for f in files if f in changed], changed


def _effective_config(args: argparse.Namespace, config: Config) -> Config:
    if args.no_format:
        config = replace(config, run_ruff_format=False)
    if args.plugins:
        config = replace(config, plugins=(*config.plugins, *args.plugins))
    return config


def _restrict_to_changes(
    args: argparse.Namespace, files: list[Path], root: Path
) -> tuple[list[Path], dict[Path, set[int]]]:
    if args.staged:
        return _filter_staged_files(files, root)
    return _filter_diff_files(files, root, args.diff_ref)


def _run_check(args: argparse.Namespace) -> int:
    root = args.root.resolve()
    try:
        config = load_config(root)
    except (OSError, ValueError) as exc:
        print(f"py-lint config error: {exc}", file=sys.stderr)
        return 2
    config = _effective_config(args, config)
    try:
        plugins = discover_plugins(config.plugins, on_warning=_warn_plugin)
    except PluginSpecError as exc:
        print(f"py-lint plugin error: {exc}", file=sys.stderr)
        return 2

    raw_paths = [Path(p) for p in args.paths] if args.paths else [Path(p) for p in config.paths]
    files = collect_python_files([p if p.is_absolute() else (root / p) for p in raw_paths], config)

    changed: dict[Path, set[int]] = {}
    changed_mode = args.staged or args.diff_ref is not None
    if changed_mode:
        try:
            files, changed = _restrict_to_changes(args, files, root)
        except (OSError, RuntimeError) as exc:
            print(f"py-lint git diff error: {exc}", file=sys.stderr)
            return 2

    if not files:
        _emit_output(_format_output(args.fmt, [], root), args.output)
        return 0

    findings, err = analyze_files(
        files, config, root=root, run_ruff_check=not args.no_ruff, plugins=plugins
    )
    if err is not None:
        print(f"py-lint tool error: {err}", file=sys.stderr)
        return 2

    if changed_mode:
        findings = filter_findings_by_diff(findings, changed)
    filtered = _apply_baseline(findings, args, root)
    if filtered is None:
        return 2

    _emit_output(_format_output(args.fmt, filtered, root), args.output)
    has_error = any(f.severity == Severity.ERROR for f in filtered)
    has_warning = any(f.severity == Severity.WARNING for f in filtered)
    return 1 if has_error or (args.strict and has_warning) else 0


def _emit_output(output: str, output_path: Path | None) -> None:
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(output, encoding="utf-8")
    elif output:
        print(output)
