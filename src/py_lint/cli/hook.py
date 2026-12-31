"""Hook command execution for the py-lint CLI."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import replace
from pathlib import Path

from py_lint.config import Config, load_config
from py_lint.engine import analyze_files
from py_lint.models import Finding
from py_lint.plugins import PluginSpecError, RulePlugin, discover_plugins
from py_lint.reporters import format_agy_hook, format_claude_hook


def _detect_hook_target(payload: dict[str, object], requested: str) -> str:
    if requested != "auto":
        return requested
    if "toolCall" in payload:
        return "agy"
    if "tool_input" in payload:
        return "claude"
    return "claude"


def _extract_hook_path(payload: dict[str, object], target: str) -> str:
    if target == "agy":
        tool_call: object = payload.get("toolCall", {})
        if not isinstance(tool_call, dict):
            return ""
        tool_args: object = tool_call.get("args", {})
        if not isinstance(tool_args, dict):
            return ""
        val: object = tool_args.get("Path") or tool_args.get("path") or tool_args.get("file_path")
        return str(val or "")
    tool_input: object = payload.get("tool_input", {})
    if not isinstance(tool_input, dict):
        return ""
    return str(tool_input.get("file_path", ""))


def _emit_hook_result(
    target: str,
    findings: list[Finding],
    err: str | None,
    resolved: Path,
    config: Config,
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
    text: str = f"py-lint plugin error: {message}"
    if target == "agy":
        print(json.dumps({"overwriteResult": text}))
        return 0
    print(text, file=sys.stderr)
    return 2


def _decode_payload(raw: str) -> dict[str, object] | None:
    try:
        decoded: object = json.loads(raw)
    except json.JSONDecodeError as exc:
        print(f"py-lint hook invalid JSON: {exc}", file=sys.stderr)
        return None
    if not isinstance(decoded, dict):
        print("py-lint hook invalid JSON: expected an object", file=sys.stderr)
        return None
    return decoded


def _run_hook(args: argparse.Namespace) -> int:
    raw: str = sys.stdin.read().strip()
    if not raw:
        return 0
    payload: dict[str, object] | None = _decode_payload(raw)
    if payload is None:
        return 2

    target: str = _detect_hook_target(payload, args.target)
    if target == "agy" and payload.get("error"):
        print("{}")
        return 0

    raw_path: str = _extract_hook_path(payload, target)
    file_path: Path | None = Path(raw_path) if raw_path and raw_path.endswith(".py") else None
    if file_path is None or not file_path.exists():
        if target == "agy":
            print("{}")
        return 0

    resolved: Path = file_path.resolve()
    try:
        config: Config = load_config(resolved.parent)
    except (OSError, ValueError) as exc:
        if target == "agy":
            print(json.dumps({"overwriteResult": f"py-lint config error: {exc}"}))
            return 0
        print(f"py-lint config error: {exc}", file=sys.stderr)
        return 2
    if args.plugins:
        config = replace(config, plugins=(*config.plugins, *args.plugins))
    try:
        plugins: list[RulePlugin] = discover_plugins(config.plugins)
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
