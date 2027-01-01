from __future__ import annotations

import ast
from pathlib import Path
from typing import Final

import pytest

from py_lint import cli
from py_lint.config import Config
from py_lint.models import Finding
from py_lint.rules import docstrings

_MESSAGE: Final[str] = (
    "docstring or bare string is not allowed; "
    "make the name and types say it, or show the reason in a test"
)
_ERROR_DOC001: Final[str] = "[ERROR] DOC001"


def _project(root: Path, config: str = "") -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "pyproject.toml").write_text("[tool.py-lint]\n" + config, encoding="utf-8")
    return root


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _check(
    capsys: pytest.CaptureFixture[str],
    *args: str,
) -> tuple[int, str]:
    code: int = cli.main(["check", "--no-ruff", "--no-format", *args])
    out_text, err_text = capsys.readouterr()
    return code, out_text + err_text


def _check_module(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    text: str,
    relative: str = "src/pkg/mod.py",
) -> tuple[int, str]:
    root: Path = _project(tmp_path / "proj")
    module: Path = _write(root / relative, text)
    return _check(capsys, "--root", str(root), str(module))


def test_module_class_function_method_and_async_docstrings_are_flagged(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out = _check_module(
        tmp_path,
        capsys,
        '"""Module."""\n'
        "class Box:\n"
        '    """Class."""\n'
        "    def run(self) -> None:\n"
        '        """Method."""\n'
        "        def inner() -> None:\n"
        '            """Nested."""\n'
        "async def fetch() -> None:\n"
        '    """Async."""\n'
        "def plain() -> None:\n"
        '    """Function."""\n',
    )

    assert code == 1
    assert out.count(_ERROR_DOC001) == 6
    assert _MESSAGE in out


def test_docstring_is_reported_at_its_line_and_column() -> None:
    source: str = 'def f() -> None:\n    """Doc."""\n    return None\n'
    findings: list[Finding] = docstrings.check_file(
        Path("mod.py"), source, ast.parse(source), Config()
    )

    assert len(findings) == 1
    assert findings[0].line == 2
    assert findings[0].col == 4
    assert findings[0].message == _MESSAGE


def test_other_string_literals_are_not_flagged(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out = _check_module(
        tmp_path,
        capsys,
        "text_value = 'text'\n"
        "def f() -> str:\n"
        "    value: str = 'hi'\n"
        "    return value\n"
        "def g() -> None:\n"
        "    return None\n",
    )

    assert code == 0
    assert "DOC001" not in out


def test_bare_strings_in_any_position_are_flagged(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out = _check_module(
        tmp_path,
        capsys,
        "value: int = 1\n"
        "'second statement'\n"
        "class Box:\n"
        "    size: int = 1\n"
        "    'after an assignment'\n"
        "def f(name: str) -> str:\n"
        "    f'{name}'\n"
        "    return name\n",
    )

    assert code == 1
    assert out.count(_ERROR_DOC001) == 3


def test_tests_and_migrations_are_not_exempt(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root: Path = _project(tmp_path / "proj")
    test_file: Path = _write(root / "tests" / "test_mod.py", '"""Why."""\n')
    migration: Path = _write(root / "migrations" / "0001.py", 'def up() -> None:\n    """Up."""\n')

    code, out = _check(capsys, "--root", str(root), str(test_file), str(migration))

    assert code == 1
    assert out.count(_ERROR_DOC001) == 2


def test_inline_ignore_does_not_silence_doc001(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out = _check_module(tmp_path, capsys, '"""Doc."""  # py-lint: ignore[DOC001] -- x\n')

    assert code == 1
    assert _ERROR_DOC001 in out


def test_doc001_is_an_error_without_strict_types(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out = _check_module(tmp_path, capsys, '"""Doc."""\n')

    assert code == 1
    assert _ERROR_DOC001 in out
