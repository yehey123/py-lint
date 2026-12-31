"""Command-line interface for py-lint."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

from py_lint.config import Config, ConfigError, load_config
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
from py_lint.reporters import (
    format_agy_hook,
    format_claude_hook,
    format_github,
    format_sarif,
    format_text,
)


def _add_check_args(check_p: argparse.ArgumentParser) -> None:
    check_p.add_argument("paths", nargs="*", help="Files or directories to check.")
    check_p.add_argument("--root", type=Path, default=Path.cwd(), help="Project root directory.")
    changed_mode = check_p.add_mutually_exclusive_group()
    changed_mode.add_argument(
        "--diff", dest="diff_ref", default=None, help="Git base ref for diff filtering."
    )
    changed_mode.add_argument(
        "--staged",
        action="store_true",
        help="Report only findings on staged lines (git diff --cached).",
    )
    check_p.add_argument(
        "--format",
        dest="fmt",
        choices=("text", "github", "sarif"),
        default="text",
        help="Output format.",
    )
    check_p.add_argument(
        "--output", type=Path, default=None, help="Write formatted output to file."
    )
    check_p.add_argument("--no-ruff", action="store_true", help="Skip ruff execution.")
    check_p.add_argument("--no-format", action="store_true", help="Skip ruff format check.")
    check_p.add_argument(
        "--baseline", type=Path, default=None, help="Baseline JSON file to ignore."
    )
    check_p.add_argument(
        "--write-baseline", type=Path, default=None, help="Write findings to baseline JSON."
    )
    check_p.add_argument("--strict", action="store_true", help="Treat warnings as errors.")
    check_p.add_argument(
        "--plugin",
        action="append",
        default=[],
        dest="plugins",
        help="Extra plugin spec (`module:ClassName`), repeatable.",
    )


def _add_hook_args(hook_p: argparse.ArgumentParser) -> None:
    hook_p.add_argument(
        "--target",
        choices=("auto", "claude", "agy"),
        default="auto",
        help="Hook payload format.",
    )
    hook_p.add_argument("--no-ruff", action="store_true", help="Skip ruff execution.")
    hook_p.add_argument("--strict", action="store_true", help="Treat warnings as errors.")
    hook_p.add_argument(
        "--plugin",
        action="append",
        default=[],
        dest="plugins",
        help="Extra plugin spec (`module:ClassName`), repeatable.",
    )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="py-lint", description="Python quality & SOLID/ACID linter."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    check_p = subparsers.add_parser("check", help="Run py-lint on paths.")
    _add_check_args(check_p)
    hook_p = subparsers.add_parser("hook", help="Run py-lint as an editor/agent PostToolUse hook.")
    _add_hook_args(hook_p)
    return parser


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


def _detect_hook_target(payload: dict[str, Any], requested: str) -> str:
    if requested != "auto":
        return requested
    if "toolCall" in payload:
        return "agy"
    if "tool_input" in payload:
        return "claude"
    return "claude"


def _extract_hook_path(payload: dict[str, Any], target: str) -> str:
    if target == "agy":
        tool_args = payload.get("toolCall", {}).get("args", {})
        if not isinstance(tool_args, dict):
            return ""
        val = tool_args.get("Path") or tool_args.get("path") or tool_args.get("file_path") or ""
        return str(val)
    tool_input = payload.get("tool_input", {})
    if not isinstance(tool_input, dict):
        return ""
    return str(tool_input.get("file_path", ""))


def _emit_hook_result(
    target: str,
    findings: list[Finding],
    err: str | None,
    resolved: Path,
    config: Any,
    strict: bool,
) -> int:
    if err is not None:
        if target == "agy":
            print(json.dumps({"overwriteResult": f"py-lint tool error: {err}"}))
            return 0
        print(f"py-lint tool error: {err}", file=sys.stderr)
        return 2
    if target == "agy":
        out, code = format_agy_hook(findings, resolved.parent, config.hook_max_lines, strict)
        print(out)
        return code
    out, code = format_claude_hook(findings, resolved.parent, config.hook_max_lines, strict)
    if out:
        print(out, file=sys.stderr)
    return code


def _emit_plugin_error(target: str, message: str) -> int:
    text = f"py-lint plugin error: {message}"
    if target == "agy":
        print(json.dumps({"overwriteResult": text}))
        return 0
    print(text, file=sys.stderr)
    return 2


def _run_hook(args: argparse.Namespace) -> int:
    raw = sys.stdin.read().strip()
    if not raw:
        return 0
    try:
        payload: dict[str, Any] = json.loads(raw)
    except json.JSONDecodeError as exc:
        print(f"py-lint hook invalid JSON: {exc}", file=sys.stderr)
        return 2

    target = _detect_hook_target(payload, args.target)
    if target == "agy" and payload.get("error"):
        print("{}")
        return 0

    raw_path = _extract_hook_path(payload, target)
    file_path = Path(raw_path) if raw_path and raw_path.endswith(".py") else None
    if file_path is None or not file_path.exists():
        if target == "agy":
            print("{}")
        return 0

    resolved = file_path.resolve()
    try:
        config = load_config(resolved.parent)
    except (OSError, ValueError) as exc:
        if target == "agy":
            print(json.dumps({"overwriteResult": f"py-lint config error: {exc}"}))
            return 0
        print(f"py-lint config error: {exc}", file=sys.stderr)
        return 2
    if args.plugins:
        config = replace(config, plugins=(*config.plugins, *args.plugins))
    try:
        plugins = discover_plugins(config.plugins)
    except PluginSpecError as exc:
        return _emit_plugin_error(target, str(exc))
    findings, err = analyze_files(
        [resolved],
        config,
        root=resolved.parent,
        include_project_rules=False,
        run_ruff_check=not args.no_ruff,
        plugins=plugins,
    )
    return _emit_hook_result(target, findings, err, resolved, config, args.strict)


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for py-lint."""
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.command == "check":
        try:
            return _run_check(args)
        except ConfigError as exc:
            print(f"py-lint config error: {exc}", file=sys.stderr)
            return 2
    if args.command == "hook":
        return _run_hook(args)
    return 2


if __name__ == "__main__":
    sys.exit(main())
