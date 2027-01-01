from __future__ import annotations

import re
from pathlib import Path
from typing import Final

import pytest

from py_lint import cli
from py_lint.config import load_config

_MESSAGE_TEMPLATE: Final[str] = (
    "constant `{name}` is not Final; write `{name}: Final[<type>] = ...`"
)
_ERROR_TYPE004: Final[str] = "[ERROR] TYPE004"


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
    config: str = "",
) -> tuple[int, str]:
    root: Path = _project(tmp_path / "proj", config)
    module: Path = _write(root / "src" / "pkg" / "mod.py", text)
    return _check(capsys, "--root", str(root), str(module))


def test_plain_module_constant_is_an_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out = _check_module(tmp_path, capsys, "MAX_SIZE = 10\n")

    assert code == 1
    assert out.count(_ERROR_TYPE004) == 1
    assert _MESSAGE_TEMPLATE.format(name="MAX_SIZE") in out


def test_chained_and_tuple_targets_are_flagged(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out = _check_module(tmp_path, capsys, "A = B = 1\nC, D = 1, 2\n")

    assert code == 1
    assert out.count(_ERROR_TYPE004) == 4
    assert _MESSAGE_TEMPLATE.format(name="C") in out
    assert _MESSAGE_TEMPLATE.format(name="D") in out


def test_constants_under_module_if_and_try_are_flagged(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out = _check_module(
        tmp_path,
        capsys,
        "import sys\nif sys.version_info >= (3, 11):\n    IF_LIMIT = 1\n"
        "try:\n    TRY_LIMIT = 2\nexcept ImportError:\n    pass\n",
    )

    assert code == 1
    assert out.count(_ERROR_TYPE004) == 2


def test_class_body_constant_is_flagged(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, out = _check_module(tmp_path, capsys, "class Box:\n    LIMIT = 4\n")

    assert code == 1
    assert _MESSAGE_TEMPLATE.format(name="LIMIT") in out


def test_function_local_constant_is_not_flagged(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out = _check_module(tmp_path, capsys, "def run() -> None:\n    LOCAL = 1\n")

    assert code == 0
    assert "TYPE004" not in out


def test_final_and_type_alias_annotations_are_accepted(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out = _check_module(
        tmp_path,
        capsys,
        "import typing\n"
        "from typing import Final, TypeAlias\n"
        "MAX: Final[int] = 1\n"
        "BARE: Final = 2\n"
        "QUALIFIED: typing.Final[int] = 3\n"
        "ALIAS: TypeAlias = int\n"
        "QUALIFIED_ALIAS: typing.TypeAlias = int\n",
    )

    assert code == 0
    assert "TYPE004" not in out


def test_final_type_alias_and_class_var_through_module_alias_are_accepted(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out = _check_module(
        tmp_path,
        capsys,
        "import typing as t\n"
        "MAX: t.Final[int] = 1\n"
        "ALIAS: t.TypeAlias = int\n"
        "class Box:\n"
        "    LIMIT: t.ClassVar[int] = 2\n",
    )

    assert code == 0
    assert "TYPE004" not in out


def test_other_annotation_on_constant_is_flagged(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out = _check_module(tmp_path, capsys, "MAX: int = 1\n")

    assert code == 1
    assert _MESSAGE_TEMPLATE.format(name="MAX") in out


def test_annotation_without_value_is_not_flagged(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out = _check_module(tmp_path, capsys, "MAX: int\n")

    assert code == 0
    assert "TYPE004" not in out


def test_classvar_is_accepted_in_class_body_only(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out = _check_module(
        tmp_path,
        capsys,
        "from typing import ClassVar\n"
        "class Box:\n"
        "    LIMIT: ClassVar[int] = 1\n"
        "MODULE: ClassVar[int] = 2\n",
    )

    assert code == 1
    assert out.count(_ERROR_TYPE004) == 1
    assert _MESSAGE_TEMPLATE.format(name="MODULE") in out


def test_enum_and_flag_members_are_not_flagged(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out = _check_module(
        tmp_path,
        capsys,
        "from enum import Enum, Flag\n"
        "class Color(Enum):\n    RED = 1\n"
        "class Perm(Flag):\n    READ = 4\n",
    )

    assert code == 0
    assert "TYPE004" not in out


def test_unhintable_factories_are_not_flagged(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out = _check_module(
        tmp_path,
        capsys,
        "from typing import NewType, TypeVar\nT = TypeVar('T')\nUserId = NewType('UserId', int)\n",
    )

    assert code == 0
    assert "TYPE004" not in out


def test_lowercase_names_are_not_constants(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out = _check_module(tmp_path, capsys, "limit = 1\n")

    assert code == 0
    assert "TYPE004" not in out


@pytest.mark.parametrize(
    "config_line",
    [
        'disable = ["TYPE004"]\n',
        'disable = ["DOC001"]\n',
        'demote_to_warning = ["TYPE004"]\n',
        'demote_to_warning = ["DOC001"]\n',
    ],
)
def test_config_cannot_disable_or_demote_locked_rules(tmp_path: Path, config_line: str) -> None:
    root: Path = _project(tmp_path / "proj", config_line)
    rule: str = "TYPE004" if "TYPE004" in config_line else "DOC001"
    field: str = config_line.split(" ")[0]
    expected: str = f"[tool.py-lint].{field} cannot list {rule}; this rule is mandatory"

    with pytest.raises(ValueError, match=re.escape(expected)):
        load_config(root)


def test_inline_ignore_does_not_silence_type004(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out = _check_module(tmp_path, capsys, "MAX = 1  # py-lint: ignore[TYPE004] -- x\n")

    assert code == 1
    assert _ERROR_TYPE004 in out


def test_final_duplicate_is_still_found_by_solid006(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root: Path = _project(tmp_path / "proj")
    first: Path = _write(
        root / "src" / "pkg" / "a.py",
        'from typing import Final\nSHARED_LABEL: Final[str] = "value-here"\n',
    )
    second: Path = _write(
        root / "src" / "pkg" / "b.py",
        'from typing import Final\nSHARED_LABEL: Final[str] = "value-here"\n',
    )

    _, out = _check(capsys, "--root", str(root), str(first), str(second))

    assert out.count("SOLID006") == 2
    assert "TYPE004" not in out
