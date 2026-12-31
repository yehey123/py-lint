"""Tests for hygiene, typing, testing, readability, suppression, async, and time rules."""

from __future__ import annotations

from pathlib import Path

from py_lint.config import Config
from py_lint.engine import analyze_files
from py_lint.models import Finding


def _run_on_code(
    tmp_path: Path, rel_path: str, code: str, *, config: Config | None = None
) -> list[Finding]:
    target: Path = tmp_path / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(code, encoding="utf-8")
    cfg: Config = config or Config(run_ruff=False)
    findings, err = analyze_files(
        [target], cfg, root=tmp_path, include_project_rules=False, run_ruff_check=False
    )
    assert err is None
    return findings


def _rules(findings: list[Finding]) -> list[str]:
    return [f.rule for f in findings]


def test_hyg001_flags_merge_and_ai_markers(tmp_path: Path) -> None:
    ai_marker: str = ">" * 4 + "+" * 3 + " REPLACE"
    code: str = f"def foo() -> int:\n    # {ai_marker}\n    return 1\n"
    findings: list[Finding] = _run_on_code(tmp_path, "app.py", code)
    assert "HYG001" in _rules(findings)

    conflict: str = "<" * 7 + " HEAD\nx = 1\n" + ">" * 7 + " branch\n"
    conflict_findings: list[Finding] = _run_on_code(tmp_path, "conflict.py", conflict)
    assert "HYG001" in _rules(conflict_findings)


def test_hyg001_allows_backticked_doc_line(tmp_path: Path) -> None:
    code: str = (
        '"""Docs mentioning `<<<<<<< HEAD` in backticks."""\n\ndef foo() -> int:\n    return 1\n'
    )
    findings: list[Finding] = _run_on_code(tmp_path, "app.py", code)
    assert "HYG001" not in _rules(findings)


def test_type001_flags_bare_type_ignore(tmp_path: Path) -> None:
    code: str = "x = 1  # type: ignore\n"
    findings: list[Finding] = _run_on_code(tmp_path, "app.py", code)
    assert "TYPE001" in _rules(findings)


def test_type001_allows_scoped_type_ignore_with_reason(tmp_path: Path) -> None:
    code: str = "x = 1  # type: ignore[attr-defined]  # stub incomplete\n"
    findings: list[Finding] = _run_on_code(tmp_path, "app.py", code)
    assert "TYPE001" not in _rules(findings)


def test_test001_flags_call_args_indexing_in_tests(tmp_path: Path) -> None:
    code: str = "def test_something(mock_fn: object) -> None:\n    _ = mock_fn.call_args[0]\n"
    findings: list[Finding] = _run_on_code(tmp_path, "tests/test_foo.py", code)
    assert "TEST001" in _rules(findings)


def test_test001_allows_assert_called_once_with(tmp_path: Path) -> None:
    code: str = (
        "def test_something(mock_fn: object) -> None:\n    mock_fn.assert_called_once_with(1, 2)\n"
    )
    findings: list[Finding] = _run_on_code(tmp_path, "tests/test_foo.py", code)
    assert "TEST001" not in _rules(findings)


def test_read001_flags_deep_nesting_and_high_complexity(tmp_path: Path) -> None:
    code: str = (
        "def complex_fn(a: int, b: int, c: int, d: int, e: int) -> int:\n"
        "    if a > 0:\n"
        "        if b > 0:\n"
        "            if c > 0:\n"
        "                if d > 0:\n"
        "                    if e > 0:\n"
        "                        return 1\n"
        "    return 0\n"
    )
    findings: list[Finding] = _run_on_code(tmp_path, "app.py", code)
    assert "READ001" in _rules(findings)


def test_read001_flags_loc_budget_exceeded(tmp_path: Path) -> None:
    body: str = "\n".join(f"    x_{i} = {i}" for i in range(65))
    code: str = f"def long_fn() -> int:\n{body}\n    return x_0\n"
    findings: list[Finding] = _run_on_code(tmp_path, "app.py", code)
    assert "READ001" in _rules(findings)


def test_read001_allows_flat_elif_dispatch(tmp_path: Path) -> None:
    code: str = (
        "def dispatch(kind: str) -> int:\n"
        "    if kind == 'a':\n"
        "        return 1\n"
        "    elif kind == 'b':\n"
        "        return 2\n"
        "    elif kind == 'c':\n"
        "        return 3\n"
        "    elif kind == 'd':\n"
        "        return 4\n"
        "    return 0\n"
    )
    findings: list[Finding] = _run_on_code(tmp_path, "app.py", code)
    assert "READ001" not in _rules(findings)


def test_read002_flags_silent_except_pass(tmp_path: Path) -> None:
    code: str = (
        "def risky() -> None:\n    try:\n        int('x')\n    except Exception:\n        pass\n"
    )
    findings: list[Finding] = _run_on_code(tmp_path, "app.py", code)
    assert "READ002" in _rules(findings)


def test_read002_allows_logger_exception_and_raise(tmp_path: Path) -> None:
    code: str = (
        "import logging\n"
        "logger = logging.getLogger(__name__)\n\n"
        "def logged() -> None:\n"
        "    try:\n"
        "        int('x')\n"
        "    except Exception:\n"
        "        logger.exception('failed')\n\n"
        "def reraised() -> None:\n"
        "    try:\n"
        "        int('x')\n"
        "    except Exception:\n"
        "        raise\n"
    )
    findings: list[Finding] = _run_on_code(tmp_path, "app.py", code)
    assert "READ002" not in _rules(findings)


def test_supp001_valid_suppression_suppresses_finding(tmp_path: Path) -> None:
    code: str = (
        "def risky() -> None:\n"
        "    try:\n"
        "        int('x')\n"
        "    except Exception:  # py-lint: ignore[READ002] -- intentional fallback\n"
        "        pass\n"
    )
    findings: list[Finding] = _run_on_code(tmp_path, "app.py", code)
    assert "READ002" not in _rules(findings)
    assert "SUPP001" not in _rules(findings)


def test_supp001_bare_ignore_triggers_supp001(tmp_path: Path) -> None:
    code: str = "x = 1  # py-lint: ignore\n"
    findings: list[Finding] = _run_on_code(tmp_path, "app.py", code)
    assert "SUPP001" in _rules(findings)


def test_async001_flags_bare_create_task(tmp_path: Path) -> None:
    code: str = (
        "import asyncio\n\n"
        "async def work() -> None:\n"
        "    pass\n\n"
        "async def main() -> None:\n"
        "    asyncio.create_task(work())\n"
    )
    findings: list[Finding] = _run_on_code(tmp_path, "app.py", code)
    assert "ASYNC001" in _rules(findings)


def test_async001_allows_assigned_create_task(tmp_path: Path) -> None:
    code: str = (
        "import asyncio\n\n"
        "async def work() -> None:\n"
        "    pass\n\n"
        "async def main() -> None:\n"
        "    task = asyncio.create_task(work())\n"
        "    await task\n"
    )
    findings: list[Finding] = _run_on_code(tmp_path, "app.py", code)
    assert "ASYNC001" not in _rules(findings)


def test_async002_flags_blocking_calls_in_async_def(tmp_path: Path) -> None:
    code: str = (
        "import subprocess\n"
        "import time\n"
        "import requests\n\n"
        "async def bad() -> None:\n"
        "    time.sleep(1)\n"
        "    requests.get('https://example.com')\n"
        "    subprocess.run(['echo', 'hi'], check=True)\n"
    )
    findings: list[Finding] = _run_on_code(tmp_path, "app.py", code)
    async002: list[Finding] = [f for f in findings if f.rule == "ASYNC002"]
    assert len(async002) == 3


def test_async002_allows_nested_sync_helper_with_run_in_executor(tmp_path: Path) -> None:
    code: str = (
        "import asyncio\n"
        "import time\n\n"
        "async def good() -> None:\n"
        "    def _sync_work() -> None:\n"
        "        time.sleep(1)\n"
        "    loop = asyncio.get_running_loop()\n"
        "    await loop.run_in_executor(None, _sync_work)\n"
    )
    findings: list[Finding] = _run_on_code(tmp_path, "app.py", code)
    assert "ASYNC002" not in _rules(findings)


def test_async003_flags_get_event_loop_in_async_def(tmp_path: Path) -> None:
    code: str = "import asyncio\n\nasync def bad() -> None:\n    _ = asyncio.get_event_loop()\n"
    findings: list[Finding] = _run_on_code(tmp_path, "app.py", code)
    assert "ASYNC003" in _rules(findings)


def test_async003_allows_get_running_loop(tmp_path: Path) -> None:
    code: str = "import asyncio\n\nasync def good() -> None:\n    _ = asyncio.get_running_loop()\n"
    findings: list[Finding] = _run_on_code(tmp_path, "app.py", code)
    assert "ASYNC003" not in _rules(findings)


def test_time001_flags_naive_datetime_now_and_date_today(tmp_path: Path) -> None:
    code: str = (
        "from datetime import date, datetime\n\n"
        "def bad() -> tuple[datetime, date]:\n"
        "    return datetime.now(), date.today()\n"
    )
    findings: list[Finding] = _run_on_code(tmp_path, "app.py", code)
    time001: list[Finding] = [f for f in findings if f.rule == "TIME001"]
    assert len(time001) == 2


def test_time001_allows_timezone_aware_datetime_now(tmp_path: Path) -> None:
    code: str = (
        "from datetime import datetime, timezone\n\n"
        "def good() -> datetime:\n"
        "    return datetime.now(tz=timezone.utc)\n"
    )
    findings: list[Finding] = _run_on_code(tmp_path, "app.py", code)
    assert "TIME001" not in _rules(findings)
