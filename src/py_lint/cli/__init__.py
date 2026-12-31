"""Command-line interface for py-lint."""

from __future__ import annotations

import sys

from py_lint.cli.check import _run_check
from py_lint.cli.hook import _run_hook
from py_lint.cli.parser import _build_parser
from py_lint.config import ConfigError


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
