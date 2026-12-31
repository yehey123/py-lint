"""Argument parser construction for the py-lint CLI."""

from __future__ import annotations

import argparse
from pathlib import Path


def _add_check_args(check_p: argparse.ArgumentParser) -> None:
    check_p.add_argument("paths", nargs="*", help="Files or directories to check.")
    check_p.add_argument("--root", type=Path, default=Path.cwd(), help="Project root directory.")
    changed_mode: argparse._MutuallyExclusiveGroup = check_p.add_mutually_exclusive_group()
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
    parser: argparse.ArgumentParser = argparse.ArgumentParser(
        prog="py-lint", description="Python quality & SOLID/ACID linter."
    )
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser] = parser.add_subparsers(
        dest="command", required=True
    )
    check_p: argparse.ArgumentParser = subparsers.add_parser("check", help="Run py-lint on paths.")
    _add_check_args(check_p)
    hook_p: argparse.ArgumentParser = subparsers.add_parser(
        "hook", help="Run py-lint as an editor/agent PostToolUse hook."
    )
    _add_hook_args(hook_p)
    return parser
