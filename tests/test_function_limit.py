"""Tests for SIZE002 (module-level function count per source file) and size_exceptions."""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from py_lint import cli


def _project(root: Path, config: str = "") -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "pyproject.toml").write_text(
        "[tool.py-lint]\nsize_limits = true\n" + config, encoding="utf-8"
    )
    return root


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _funcs(count: int) -> str:
    body: str = "\n\n".join(f"def f{i}() -> int:\n    return {i}" for i in range(count))
    return body + "\n"


def _check(
    capsys: pytest.CaptureFixture[str],
    *args: str,
) -> tuple[int, str]:
    code: int = cli.main(["check", "--no-ruff", "--no-format", *args])
    out, err = capsys.readouterr()
    return code, out + err


def test_ten_functions_are_ok_and_eleven_is_flagged(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root: Path = _project(tmp_path / "proj")
    ok_file: Path = _write(root / "src" / "pkg" / "ok.py", _funcs(10))
    big_file: Path = _write(root / "src" / "pkg" / "rules.py", _funcs(11))
    _write(root / "src" / "pkg" / "__init__.py", "")

    code, out = _check(capsys, "--root", str(root), str(ok_file), str(big_file))

    assert code == 1
    assert out.count("SIZE002") == 1
    assert "rules.py:1:0 [ERROR] SIZE002" in out
    assert (
        "File has 11 functions outside classes, limit is 10; "
        "split it by topic into modules in a folder `rules/`"
    ) in out
    assert "ok.py" not in out


def test_methods_do_not_count(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    methods: str = "\n".join(f"    def m{i}(self) -> int:\n        return {i}" for i in range(15))
    text: str = "class Box:\n" + methods + "\n\n\n" + _funcs(10)
    root: Path = _project(tmp_path / "proj")
    module: Path = _write(root / "src" / "pkg" / "mod.py", text)

    code, out = _check(capsys, "--root", str(root), str(module))

    assert code == 0
    assert "SIZE002" not in out


def test_async_functions_count(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root: Path = _project(tmp_path / "proj", "max_file_functions = 2\n")
    module: Path = _write(
        root / "src" / "pkg" / "mod.py",
        "def a() -> int:\n    return 1\n\n\nasync def b() -> int:\n    return 2\n\n\n"
        "async def c() -> int:\n    return 3\n",
    )

    code, out = _check(capsys, "--root", str(root), str(module))

    assert code == 1
    assert "File has 3 functions outside classes, limit is 2" in out


def test_nested_functions_and_lambdas_are_not_counted(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root: Path = _project(tmp_path / "proj", "max_file_functions = 1\n")
    module: Path = _write(
        root / "src" / "pkg" / "mod.py",
        "def outer() -> int:\n"
        "    def inner() -> int:\n"
        "        return 1\n"
        "    value = lambda: 2\n"
        "    return inner() + value()\n",
    )

    code, out = _check(capsys, "--root", str(root), str(module))

    assert code == 0
    assert "SIZE002" not in out


def test_overload_group_counts_once(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root: Path = _project(tmp_path / "proj", "max_file_functions = 1\n")
    module: Path = _write(
        root / "src" / "pkg" / "mod.py",
        "from typing import overload\n"
        "\n"
        "\n"
        "@overload\n"
        "def conv(x: int) -> int: ...\n"
        "\n"
        "\n"
        "@overload\n"
        "def conv(x: str) -> str: ...\n"
        "\n"
        "\n"
        "def conv(x: int | str) -> int | str:\n"
        "    return x\n",
    )

    code, out = _check(capsys, "--root", str(root), str(module))

    assert code == 0
    assert "SIZE002" not in out


def test_functions_below_module_level_if_and_try_are_counted(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root: Path = _project(tmp_path / "proj", "max_file_functions = 3\n")
    module: Path = _write(
        root / "src" / "pkg" / "mod.py",
        "import sys\n"
        "\n"
        "if sys.version_info >= (3, 12):\n"
        "    def a() -> int:\n"
        "        return 1\n"
        "else:\n"
        "    def b() -> int:\n"
        "        return 2\n"
        "\n"
        "try:\n"
        "    def c() -> int:\n"
        "        return 3\n"
        "except ImportError:\n"
        "    def d() -> int:\n"
        "        return 4\n",
    )

    code, out = _check(capsys, "--root", str(root), str(module))

    assert code == 1
    assert "File has 4 functions outside classes, limit is 3" in out


def test_test_files_are_exempt(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root: Path = _project(tmp_path / "proj", "max_file_functions = 1\n")
    test_file: Path = _write(root / "tests" / "test_many.py", _funcs(30))

    code, out = _check(capsys, "--root", str(root), str(test_file))

    assert code == 0
    assert "SIZE002" not in out


def test_migration_files_are_exempt(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root: Path = _project(tmp_path / "proj", "max_file_functions = 1\n")
    migration: Path = _write(root / "src" / "pkg" / "migrations" / "0001_init.py", _funcs(30))

    code, out = _check(capsys, "--root", str(root), str(migration))

    assert code == 0
    assert "SIZE002" not in out


def test_package_init_message_says_split_into_modules(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root: Path = _project(tmp_path / "proj")
    init_file: Path = _write(root / "src" / "pkg" / "__init__.py", _funcs(11))

    code, out = _check(capsys, "--root", str(root), str(init_file))

    assert code == 1
    assert "__init__.py:1:0 [ERROR] SIZE002" in out
    assert "File has 11 functions outside classes, limit is 10; split it into modules" in out
    assert "folder" not in out


def test_size_exception_within_both_limits_warns(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root: Path = _project(tmp_path / "proj", 'size_exceptions = ["src/pkg/small.py"]\n')
    small: Path = _write(root / "src" / "pkg" / "small.py", _funcs(3))

    code, out = _check(capsys, "--root", str(root), str(small))

    assert code == 0
    assert "small.py:1:0 [WARN] SIZE001" in out
    assert "remove it from size_exceptions" in out


def test_size_exception_with_too_long_only_is_silenced(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root: Path = _project(tmp_path / "proj", 'size_exceptions = ["src/pkg/long.py"]\n')
    long_file: Path = _write(root / "src" / "pkg" / "long.py", "v = 1\n" * 401)

    code, out = _check(capsys, "--root", str(root), str(long_file))

    assert code == 0
    assert "SIZE001" not in out
    assert "SIZE002" not in out


def test_size_exception_with_too_many_functions_only_is_silenced(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root: Path = _project(tmp_path / "proj", 'size_exceptions = ["src/pkg/many.py"]\n')
    many: Path = _write(root / "src" / "pkg" / "many.py", _funcs(11))

    code, out = _check(capsys, "--root", str(root), str(many))

    assert code == 0
    assert "SIZE002" not in out
    assert "remove it from size_exceptions" not in out


def test_changed_function_limit_from_config(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root: Path = _project(tmp_path / "proj", "max_file_functions = 5\n")
    ok_file: Path = _write(root / "src" / "pkg" / "ok.py", _funcs(5))
    big_file: Path = _write(root / "src" / "pkg" / "big.py", _funcs(6))

    code, out = _check(capsys, "--root", str(root), str(ok_file), str(big_file))

    assert code == 1
    assert "big.py:1:0 [ERROR] SIZE002" in out
    assert "File has 6 functions outside classes, limit is 5" in out
    assert "ok.py" not in out


def test_syntax_error_gives_no_size002_and_no_crash(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root: Path = _project(tmp_path / "proj", "max_file_functions = 1\n")
    broken: Path = _write(
        root / "src" / "pkg" / "broken.py",
        "def a() -> int:\n    return 1\n\n\ndef b() -> int:\n    return 2\n\n\nx = (\n",
    )

    code, out = _check(capsys, "--root", str(root), str(broken))

    assert code == 1
    assert "SYNTAX001" in out
    assert "SIZE002" not in out
    assert "Traceback" not in out


def test_inline_ignore_does_not_silence_size002(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root: Path = _project(tmp_path / "proj")
    text: str = "# py-lint: ignore[SIZE002] -- trying to bypass\n" + _funcs(11)
    big_file: Path = _write(root / "src" / "pkg" / "big.py", text)

    code, out = _check(capsys, "--root", str(root), str(big_file))

    assert code == 1
    assert "big.py:1:0 [ERROR] SIZE002" in out


def test_hook_reports_size002_for_claude_and_agy(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root: Path = _project(tmp_path / "proj")
    big_file: Path = _write(root / "src" / "pkg" / "rules.py", _funcs(11))
    _write(root / "src" / "pkg" / "__init__.py", "")

    monkeypatch.setattr(
        "sys.stdin", io.StringIO(json.dumps({"tool_input": {"file_path": str(big_file)}}))
    )
    rc_claude: int = cli.main(["hook", "--target", "claude", "--no-ruff"])
    assert rc_claude == 2
    assert "SIZE002" in capsys.readouterr().err

    monkeypatch.setattr(
        "sys.stdin", io.StringIO(json.dumps({"toolCall": {"args": {"Path": str(big_file)}}}))
    )
    rc_agy: int = cli.main(["hook", "--target", "agy", "--no-ruff"])
    assert rc_agy == 0
    assert "SIZE002" in json.loads(capsys.readouterr().out)["overwriteResult"]


def _overloaded(extra: str) -> str:
    return (
        "from typing import overload\n"
        "\n"
        "\n"
        "@overload\n"
        "def conv(x: int) -> int: ...\n"
        "\n"
        "\n"
        "@overload\n"
        "def conv(x: str) -> str: ...\n"
        "\n"
        "\n"
        "@overload\n"
        "def conv(x: bytes) -> bytes: ...\n"
        "\n"
        "\n"
        "def conv(x: int | str | bytes) -> int | str | bytes:\n"
        "    return x\n"
        "\n"
        "\n" + extra
    )


def test_overloads_with_implementation_count_as_one(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root: Path = _project(tmp_path / "proj")
    module: Path = _write(root / "src" / "pkg" / "mod.py", _overloaded(_funcs(9)))

    code, out = _check(capsys, "--root", str(root), str(module))

    assert code == 0
    assert "SIZE002" not in out


def test_overloads_with_implementation_count_as_one_when_over_limit(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root: Path = _project(tmp_path / "proj")
    module: Path = _write(root / "src" / "pkg" / "mod.py", _overloaded(_funcs(10)))

    code, out = _check(capsys, "--root", str(root), str(module))

    assert code == 1
    assert "mod.py:1:0 [ERROR] SIZE002" in out
    assert "File has 11 functions outside classes, limit is 10" in out


def test_two_plain_functions_with_same_name_count_twice(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root: Path = _project(tmp_path / "proj", "max_file_functions = 1\n")
    module: Path = _write(
        root / "src" / "pkg" / "mod.py",
        "def g() -> int:\n    return 1\n\n\ndef g() -> int:\n    return 2\n",
    )

    code, out = _check(capsys, "--root", str(root), str(module))

    assert code == 1
    assert "File has 2 functions outside classes, limit is 1" in out
