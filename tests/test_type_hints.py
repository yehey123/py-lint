from __future__ import annotations

from pathlib import Path
from typing import Final

import pytest

from py_lint import cli

_STRICT: Final[str] = "strict_types = true\n"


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


def test_off_by_default_gives_no_finding(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root: Path = _project(tmp_path / "proj")
    module: Path = _write(
        root / "src" / "pkg" / "mod.py",
        "from typing import Any, Final\n"
        '_DB_MUTATION_ATTRS: Final[frozenset[str]] = frozenset({"commit"})\n',
    )

    code, out = _check(capsys, "--root", str(root), str(module))

    assert code == 0
    assert "TYPE00" not in out


def test_untyped_constant_is_an_error_in_strict_mode(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root: Path = _project(tmp_path / "proj", _STRICT)
    module: Path = _write(
        root / "src" / "pkg" / "mod.py", '_DB_MUTATION_ATTRS = frozenset({"commit"})\n'
    )

    code, out = _check(capsys, "--root", str(root), str(module))

    assert code == 1
    assert out.count("TYPE002") == 1
    assert "[ERROR] TYPE002" in out
    assert (
        "`_DB_MUTATION_ATTRS` has no type hint; write `_DB_MUTATION_ATTRS: <type> = ...`"
    ) in out


def test_annotated_constant_is_clean(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root: Path = _project(tmp_path / "proj", _STRICT)
    module: Path = _write(
        root / "src" / "pkg" / "mod.py",
        '_DB_MUTATION_ATTRS: Final[frozenset[str]] = frozenset({"commit"})\n',
    )

    code, out = _check(capsys, "--root", str(root), str(module))

    assert code == 0
    assert "TYPE002" not in out


def test_dunder_underscore_and_type_factories_are_clean(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root: Path = _project(tmp_path / "proj", _STRICT)
    module: Path = _write(
        root / "src" / "pkg" / "mod.py",
        "import typing\n"
        "from typing import NewType, TypeVar\n"
        '__all__ = ["T"]\n'
        "_ = print\n"
        'T = TypeVar("T")\n'
        'UserId = typing.NewType("UserId", int)\n'
        'Alias = NewType("Alias", str)\n',
    )

    code, out = _check(capsys, "--root", str(root), str(module))

    assert code == 0
    assert "TYPE002" not in out


def test_tuple_chained_and_loop_targets_are_clean(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root: Path = _project(tmp_path / "proj", _STRICT)
    module: Path = _write(
        root / "src" / "pkg" / "mod.py",
        "a, b = 1, 2\n"
        "c = d = 3\n"
        "for I in range(2):\n"
        "    pass\n"
        "with open(__file__) as handle:\n"
        "    pass\n"
        "try:\n"
        "    pass\n"
        "except ValueError as err:\n"
        "    pass\n",
    )

    code, out = _check(capsys, "--root", str(root), str(module))

    assert code == 0
    assert "TYPE002" not in out


def test_module_if_and_try_constants_are_reported(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root: Path = _project(tmp_path / "proj", _STRICT)
    module: Path = _write(
        root / "src" / "pkg" / "mod.py",
        "import sys\n"
        "if sys.version_info >= (3, 11):\n"
        "    _IF_LIMIT = 1\n"
        "else:\n"
        "    _IF_LIMIT = 2\n"
        "try:\n"
        "    _TRY_LIMIT = 3\n"
        "except ImportError:\n"
        "    _TRY_LIMIT = 4\n",
    )

    code, out = _check(capsys, "--root", str(root), str(module))

    assert code == 1
    assert out.count("TYPE002") == 2
    assert "`_IF_LIMIT` has no type hint" in out
    assert "`_TRY_LIMIT` has no type hint" in out


def test_locals_nested_functions_class_and_self_attributes_are_reported(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root: Path = _project(tmp_path / "proj", _STRICT)
    module: Path = _write(
        root / "src" / "pkg" / "mod.py",
        "class Box:\n"
        "    LIMIT = 4\n"
        "    def __init__(self, size: int) -> None:\n"
        "        self.size = size\n"
        "        self.count = 0\n"
        "    def again(self) -> None:\n"
        "        self.count = 1\n"
        "    def run(self) -> int:\n"
        "        local = 5\n"
        "        def inner() -> int:\n"
        "            nested = 6\n"
        "            return nested\n"
        "        return local + inner()\n",
    )

    code, out = _check(capsys, "--root", str(root), str(module))

    assert code == 1
    assert out.count("TYPE002") == 5
    assert "`LIMIT` has no type hint" in out
    assert "`self.size` has no type hint" in out
    assert out.count("`self.count` has no type hint") == 1
    assert "`local` has no type hint" in out
    assert "`nested` has no type hint" in out


def test_annotation_on_self_or_class_level_makes_attribute_clean(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root: Path = _project(tmp_path / "proj", _STRICT)
    module: Path = _write(
        root / "src" / "pkg" / "mod.py",
        "class Box:\n"
        "    kind: str = 'a'\n"
        "    def __init__(self) -> None:\n"
        "        self.ready: bool = False\n"
        "        self.kind = 'b'\n"
        "    def flip(self) -> None:\n"
        "        self.ready = True\n",
    )

    code, out = _check(capsys, "--root", str(root), str(module))

    assert code == 0
    assert "TYPE002" not in out


def test_parameters_globals_nonlocals_and_loop_targets_are_clean(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root: Path = _project(tmp_path / "proj", _STRICT)
    module: Path = _write(
        root / "src" / "pkg" / "mod.py",
        "level: int = 0\n"
        "def bump(value: int) -> int:\n"
        "    global level\n"
        "    level = value\n"
        "    value = value + 1\n"
        "    return value\n"
        "def outer() -> int:\n"
        "    count: int = 0\n"
        "    def inner() -> int:\n"
        "        nonlocal count\n"
        "        count = count + 1\n"
        "        return count\n"
        "    return inner()\n"
        "def loops(items: list[int]) -> int:\n"
        "    total: int = 0\n"
        "    for item in items:\n"
        "        total = total + item\n"
        "    left, right = items[0], items[1]\n"
        "    return total + left + right\n",
    )

    code, out = _check(capsys, "--root", str(root), str(module))

    assert code == 0
    assert "TYPE002" not in out


def test_enum_and_flag_members_are_clean(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root: Path = _project(tmp_path / "proj", _STRICT)
    module: Path = _write(
        root / "src" / "pkg" / "mod.py",
        "from enum import Enum, Flag\n"
        "class Color(Enum):\n"
        "    RED = 1\n"
        "    GREEN = 2\n"
        "class Perm(Flag):\n"
        "    READ = 4\n",
    )

    code, out = _check(capsys, "--root", str(root), str(module))

    assert code == 0
    assert "TYPE002" not in out


def test_annotated_then_reassigned_is_clean(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root: Path = _project(tmp_path / "proj", _STRICT)
    module: Path = _write(root / "src" / "pkg" / "mod.py", "limit: int = 1\nlimit = 2\n")

    code, out = _check(capsys, "--root", str(root), str(module))

    assert code == 0
    assert "TYPE002" not in out


def test_assigned_twice_is_reported_once(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root: Path = _project(tmp_path / "proj", _STRICT)
    module: Path = _write(
        root / "src" / "pkg" / "mod.py",
        "_LIMIT = 1\n_LIMIT = 2\ndef f() -> None:\n    x: int = 0\n    x = 1\n    x = 2\n",
    )

    code, out = _check(capsys, "--root", str(root), str(module))

    assert code == 1
    assert out.count("`_LIMIT` has no type hint") == 1
    assert "`x`" not in out


def test_test_files_are_covered_and_migrations_are_exempt(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root: Path = _project(tmp_path / "proj", _STRICT)
    test_file: Path = _write(root / "tests" / "test_mod.py", "_LIMIT = 1\n")
    migration: Path = _write(
        root / "migrations" / "0001.py", "from typing import Any\n_LIMIT = 1\n"
    )

    code, out = _check(capsys, "--root", str(root), str(test_file), str(migration))

    assert code == 1
    assert out.count("TYPE002") == 1
    assert "test_mod.py" in out
    assert "TYPE003" not in out


def test_any_import_alias_and_attribute_use_are_reported(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root: Path = _project(tmp_path / "proj", _STRICT)
    module: Path = _write(
        root / "src" / "pkg" / "mod.py",
        "from typing import Any\n"
        "from typing_extensions import Any as Anything\n"
        "import typing as t\n"
        "def f(a: t.Any) -> None:\n"
        "    return None\n",
    )

    code, out = _check(capsys, "--root", str(root), str(module))

    assert code == 1
    assert out.count("[ERROR] TYPE003") == 3
    assert (
        "`Any` turns type checking off; use a precise type, a TypedDict, a Protocol, "
        "or `object` with isinstance checks"
    ) in out


def test_object_annotation_is_clean(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root: Path = _project(tmp_path / "proj", _STRICT)
    module: Path = _write(
        root / "src" / "pkg" / "mod.py",
        "from typing import Final, TypeVar\n"
        "_VALUE: Final[object] = 1\n"
        "def f(value: object) -> object:\n"
        "    return value\n",
    )

    code, out = _check(capsys, "--root", str(root), str(module))

    assert code == 0
    assert "TYPE003" not in out


def test_disable_turns_each_rule_off(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root: Path = _project(tmp_path / "proj", _STRICT + 'disable = ["TYPE002", "TYPE003"]\n')
    module: Path = _write(
        root / "src" / "pkg" / "mod.py",
        "from typing import Any, Final\n_LIMIT: Final = 1\n",
    )

    code, out = _check(capsys, "--root", str(root), str(module))

    assert code == 0
    assert "TYPE00" not in out


def test_demote_to_warning_keeps_exit_zero(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root: Path = _project(tmp_path / "proj", _STRICT + 'demote_to_warning = ["TYPE002"]\n')
    module: Path = _write(root / "src" / "pkg" / "mod.py", "limit = 1\n")

    code, out = _check(capsys, "--root", str(root), str(module))

    assert code == 0
    assert "[WARN] TYPE002" in out


_BINDING_CASES: Final[list[str]] = [
    "for x in range(3):\n    pass\nx = 5\n",
    'with open("a") as fh:\n    pass\nfh = None\n',
    "if (n := 3):\n    pass\nn = 4\n",
    "try:\n    import tomllib\nexcept ImportError:\n    tomllib = None\n",
    "try:\n    from a import g\nexcept ImportError:\n    g = None\n",
    "try:\n    pass\nexcept ValueError as err:\n    pass\nerr = None\n",
    "import a.b\na = None\n",
    "import a as b\nb = None\n",
    "def helper() -> None:\n    pass\nhelper = None\n",
    "class Thing:\n    pass\nThing = None\n",
    "match 1:\n    case [int(v)]:\n        pass\nv = 2\n",
    "match 1:\n    case other:\n        pass\nother = 2\n",
]


@pytest.mark.parametrize("source", _BINDING_CASES)
def test_name_bound_by_non_assignment_is_clean(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], source: str
) -> None:
    root: Path = _project(tmp_path / "proj", _STRICT)
    module: Path = _write(root / "src" / "pkg" / "mod.py", source)

    code, out = _check(capsys, "--root", str(root), str(module))

    assert code == 0
    assert "TYPE002" not in out


def test_assignment_before_loop_is_still_reported(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root: Path = _project(tmp_path / "proj", _STRICT)
    module: Path = _write(root / "src" / "pkg" / "mod.py", "x = 1\nfor x in range(3):\n    pass\n")

    code, out = _check(capsys, "--root", str(root), str(module))

    assert code == 1
    assert out.count("`x` has no type hint") == 1


def test_nested_function_loop_variable_does_not_hide_outer_assignment(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root: Path = _project(tmp_path / "proj", _STRICT)
    module: Path = _write(
        root / "src" / "pkg" / "mod.py",
        "def outer() -> None:\n"
        "    def inner() -> None:\n"
        "        for value in range(2):\n"
        "            pass\n"
        "    value = 1\n",
    )

    code, out = _check(capsys, "--root", str(root), str(module))

    assert code == 1
    assert out.count("`value` has no type hint") == 1
