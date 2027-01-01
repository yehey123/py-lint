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


def _text(lines: int, trailing_newline: bool = True) -> str:
    body: str = "\n".join(f"v{i} = {i}" for i in range(lines))
    if lines == 0:
        return ""
    return body + "\n" if trailing_newline else body


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _check(
    capsys: pytest.CaptureFixture[str],
    *args: str,
) -> tuple[int, str]:
    code: int = cli.main(["check", "--no-ruff", "--no-format", *args])
    out, err = capsys.readouterr()
    return code, out + err


def test_size_limit_400_is_ok_and_401_is_flagged(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root: Path = _project(tmp_path / "proj")
    ok_file: Path = _write(root / "src" / "pkg" / "ok.py", _text(400))
    big_file: Path = _write(root / "src" / "pkg" / "big.py", _text(401))
    _write(root / "src" / "pkg" / "__init__.py", "")

    code, out = _check(capsys, "--root", str(root), str(ok_file), str(big_file))

    assert code == 1
    assert out.count("SIZE001") == 1
    assert "big.py:1:0 [ERROR] SIZE001" in out
    assert "401 lines" in out
    assert "limit is 400" in out
    assert "split it into modules" in out
    assert "ok.py" not in out


def test_test_file_limit_500_is_ok_and_501_is_flagged(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root: Path = _project(tmp_path / "proj")
    ok_file: Path = _write(root / "tests" / "test_ok.py", _text(500))
    big_file: Path = _write(root / "tests" / "test_big.py", _text(501))

    code, out = _check(capsys, "--root", str(root), str(ok_file), str(big_file))

    assert code == 1
    assert "test_big.py:1:0 [ERROR] SIZE001" in out
    assert "501 lines" in out
    assert "limit is 500" in out
    assert "test_ok.py" not in out


def test_missing_final_newline_counts_last_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root: Path = _project(tmp_path / "proj")
    ok_file: Path = _write(root / "tests" / "test_ok.py", _text(500, trailing_newline=False))
    big_file: Path = _write(root / "tests" / "test_big.py", _text(501, trailing_newline=False))

    code, out = _check(capsys, "--root", str(root), str(ok_file), str(big_file))

    assert code == 1
    assert "test_big.py:1:0 [ERROR] SIZE001" in out
    assert "test_ok.py" not in out


def test_empty_file_has_no_size_finding(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root: Path = _project(tmp_path / "proj")
    empty: Path = _write(root / "src" / "pkg" / "__init__.py", "")

    code, out = _check(capsys, "--root", str(root), str(empty))

    assert code == 0
    assert "SIZE001" not in out


def test_limits_changed_in_config(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root: Path = _project(tmp_path / "proj", "max_file_lines = 10\nmax_test_file_lines = 12\n")
    ok_file: Path = _write(root / "pkg.py", _text(10))
    big_file: Path = _write(root / "pkg2.py", _text(11))
    test_ok: Path = _write(root / "tests" / "test_a.py", _text(12))
    test_big: Path = _write(root / "tests" / "test_b.py", _text(13))

    code, out = _check(
        capsys, "--root", str(root), str(ok_file), str(big_file), str(test_ok), str(test_big)
    )

    assert code == 1
    assert "pkg2.py:1:0 [ERROR] SIZE001" in out
    assert "limit is 10" in out
    assert "test_b.py:1:0 [ERROR] SIZE001" in out
    assert "limit is 12" in out
    assert "pkg.py:" not in out
    assert "test_a.py" not in out


def test_size_exception_silences_error(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root: Path = _project(tmp_path / "proj", 'size_exceptions = ["src/pkg/big.py"]\n')
    big_file: Path = _write(root / "src" / "pkg" / "big.py", _text(401))
    _write(root / "src" / "pkg" / "__init__.py", "")

    code, out = _check(capsys, "--root", str(root), str(big_file))

    assert code == 0
    assert "SIZE001" not in out


def test_unnecessary_size_exception_is_a_warning(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root: Path = _project(tmp_path / "proj", 'size_exceptions = ["small.py"]\n')
    small: Path = _write(root / "small.py", _text(3))

    code, out = _check(capsys, "--root", str(root), str(small))

    assert code == 0
    assert "small.py:1:0 [WARN] SIZE001" in out
    assert "remove it from size_exceptions" in out


def _raw_project(root: Path, body: str) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "pyproject.toml").write_text("[tool.py-lint]\n" + body, encoding="utf-8")
    return root


def _long_many_functions() -> str:
    head: str = (
        "from typing import Final\n\n"
        + "\n\n".join(f"def f{i}() -> int:\n    return {i}" for i in range(11))
        + "\n"
    )
    tail: list[str] = [f"V{i}: Final[int] = {i}" for i in range(401 - len(head.splitlines()))]
    return head + "\n".join(tail) + "\n"


def test_size_rules_are_off_without_size_limits(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root: Path = _raw_project(tmp_path / "proj", "")
    big_file: Path = _write(root / "src" / "pkg" / "big.py", _long_many_functions())
    _write(root / "src" / "pkg" / "__init__.py", "")
    assert len(big_file.read_text(encoding="utf-8").splitlines()) == 401

    code, out = _check(capsys, "--root", str(root), str(big_file))

    assert code == 0
    assert "SIZE001" not in out
    assert "SIZE002" not in out


def test_size_rules_are_off_with_size_limits_false(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root: Path = _raw_project(tmp_path / "proj", "size_limits = false\n")
    big_file: Path = _write(root / "src" / "pkg" / "big.py", _long_many_functions())
    _write(root / "src" / "pkg" / "__init__.py", "")

    code, out = _check(capsys, "--root", str(root), str(big_file))

    assert code == 0
    assert "SIZE001" not in out
    assert "SIZE002" not in out


def test_size_exception_is_not_a_warning_without_size_limits(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root: Path = _raw_project(tmp_path / "proj", 'size_exceptions = ["src/pkg/small.py"]\n')
    small_file: Path = _write(root / "src" / "pkg" / "small.py", "x = 1\n")
    _write(root / "src" / "pkg" / "__init__.py", "")

    code, out = _check(capsys, "--root", str(root), str(small_file))

    assert code == 0
    assert "SIZE001" not in out


def test_size_limits_must_be_a_boolean(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root: Path = _raw_project(tmp_path / "proj", 'size_limits = "yes"\n')
    small_file: Path = _write(root / "pkg.py", "x = 1\n")

    code, out = _check(capsys, "--root", str(root), str(small_file))

    assert code == 2
    assert "size_limits must be a boolean" in out


def test_size_rule_does_not_accept_inline_ignore(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root: Path = _project(tmp_path / "proj")
    text: str = "# py-lint: ignore[SIZE001] -- trying to bypass\n" + _text(400)
    big_file: Path = _write(root / "pkg.py", text)

    code, out = _check(capsys, "--root", str(root), str(big_file))

    assert code == 1
    assert "pkg.py:1:0 [ERROR] SIZE001" in out


def test_layout_off_by_default_allows_loose_root_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root: Path = _project(tmp_path / "proj")
    loose: Path = _write(root / "tool.py", "x = 1\n")

    code, out = _check(capsys, "--root", str(root), str(loose))

    assert code == 0
    assert "LAY001" not in out


def test_layout_src_flags_loose_root_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root: Path = _project(tmp_path / "proj", 'layout = "src"\n')
    loose: Path = _write(root / "tool.py", "x = 1\n")

    code, out = _check(capsys, "--root", str(root), str(loose))

    assert code == 1
    assert "tool.py:1:0 [ERROR] LAY001" in out
    assert "src/<package>/" in out
    assert "tests/" in out


def test_layout_src_allows_root_conftest_and_tests(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root: Path = _project(tmp_path / "proj", 'layout = "src"\n')
    conftest: Path = _write(root / "conftest.py", "x = 1\n")
    test_file: Path = _write(root / "tests" / "test_a.py", "x = 1\n")
    _write(root / "src" / "pkg" / "__init__.py", "")
    module: Path = _write(root / "src" / "pkg" / "mod.py", "x = 1\n")

    code, out = _check(capsys, "--root", str(root), str(conftest), str(test_file), str(module))

    assert code == 0
    assert "LAY001" not in out


def test_layout_missing_init_is_reported_once_per_folder(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root: Path = _project(tmp_path / "proj", 'layout = "src"\n')
    _write(root / "src" / "pkg" / "__init__.py", "")
    first: Path = _write(root / "src" / "pkg" / "sub" / "a.py", "x = 1\n")
    second: Path = _write(root / "src" / "pkg" / "sub" / "b.py", "x = 2\n")

    code, out = _check(capsys, "--root", str(root), str(first), str(second))

    assert code == 1
    assert out.count("LAY001") == 1
    assert "src/pkg/sub/" in out
    assert "__init__.py" in out


def test_layout_missing_init_not_reported_when_present(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root: Path = _project(tmp_path / "proj", 'layout = "src"\n')
    _write(root / "src" / "pkg" / "sub" / "__init__.py", "")
    module: Path = _write(root / "src" / "pkg" / "sub" / "a.py", "x = 1\n")

    code, out = _check(capsys, "--root", str(root), str(module))

    assert code == 0
    assert "LAY001" not in out


def test_layout_exceptions_exact_file_and_folder(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root: Path = _project(
        tmp_path / "proj",
        'layout = "src"\nlayout_exceptions = ["setup_helper.py", "scripts/"]\n',
    )
    exact: Path = _write(root / "setup_helper.py", "x = 1\n")
    in_folder: Path = _write(root / "scripts" / "run.py", "x = 1\n")
    not_listed: Path = _write(root / "other.py", "x = 1\n")

    code, out = _check(capsys, "--root", str(root), str(exact), str(in_folder), str(not_listed))

    assert code == 1
    assert "setup_helper.py" not in out
    assert "scripts/run.py" not in out
    assert "other.py:1:0 [ERROR] LAY001" in out


def test_unknown_layout_value_is_config_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root: Path = _project(tmp_path / "proj", 'layout = "flat"\n')
    module: Path = _write(root / "pkg.py", "x = 1\n")

    code, out = _check(capsys, "--root", str(root), str(module))

    assert code == 2
    assert "py-lint config error" in out
    assert "layout" in out


def test_hook_reports_size_and_layout_for_claude_and_agy(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root: Path = _project(tmp_path / "proj", 'layout = "src"\n')
    big_file: Path = _write(root / "src" / "pkg" / "big.py", _text(401))
    _write(root / "src" / "pkg" / "__init__.py", "")
    loose: Path = _write(root / "loose.py", "x = 1\n")

    monkeypatch.setattr(
        "sys.stdin", io.StringIO(json.dumps({"tool_input": {"file_path": str(big_file)}}))
    )
    rc_claude: int = cli.main(["hook", "--target", "claude", "--no-ruff"])
    assert rc_claude == 2
    assert "SIZE001" in capsys.readouterr().err

    monkeypatch.setattr(
        "sys.stdin", io.StringIO(json.dumps({"toolCall": {"args": {"Path": str(loose)}}}))
    )
    rc_agy: int = cli.main(["hook", "--target", "agy", "--no-ruff"])
    assert rc_agy == 0
    agy_out: dict[str, str] = json.loads(capsys.readouterr().out)
    assert "LAY001" in agy_out["overwriteResult"]

    monkeypatch.setattr(
        "sys.stdin", io.StringIO(json.dumps({"toolCall": {"args": {"Path": str(big_file)}}}))
    )
    rc_agy_size: int = cli.main(["hook", "--target", "agy", "--no-ruff"])
    assert rc_agy_size == 0
    assert "SIZE001" in json.loads(capsys.readouterr().out)["overwriteResult"]


def test_file_from_other_project_uses_its_own_config(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    current: Path = _project(tmp_path / "current")
    other: Path = _project(tmp_path / "other", "max_file_lines = 10\n")
    foreign: Path = _write(other / "pkg.py", _text(11))
    monkeypatch.chdir(current)

    code, out = _check(capsys, str(foreign))

    assert code == 1
    assert "pkg.py:1:0 [ERROR] SIZE001" in out
    assert "limit is 10" in out


def test_file_from_linked_worktree_uses_its_pyproject(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    worktree: Path = _project(tmp_path / "wt", "max_file_lines = 10\n")
    (worktree / ".git").write_text("gitdir: /elsewhere/.git/worktrees/wt\n", encoding="utf-8")
    module: Path = _write(worktree / "pkg.py", _text(11))
    elsewhere: Path = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)

    code, out = _check(capsys, str(module))

    assert code == 1
    assert "pkg.py:1:0 [ERROR] SIZE001" in out
    assert "limit is 10" in out


def test_without_pyproject_uses_defaults_and_no_layout(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    bare: Path = tmp_path / "bare"
    big_file: Path = _write(bare / "pkg.py", _text(401))
    loose: Path = _write(bare / "tool.py", "x = 1\n")

    code, out = _check(capsys, "--root", str(bare), str(big_file), str(loose))

    assert code == 0
    assert "SIZE001" not in out
    assert "LAY001" not in out


def test_invalid_config_of_foreign_file_is_config_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    current: Path = _project(tmp_path / "current")
    other: Path = _project(tmp_path / "other", 'layout = "nope"\n')
    foreign: Path = _write(other / "pkg.py", "x = 1\n")
    monkeypatch.chdir(current)

    code, out = _check(capsys, str(foreign))

    assert code == 2
    assert f"py-lint config error: {(other / 'pyproject.toml').resolve()}: " in out
    assert "layout" in out
    assert "Traceback" not in out


def test_broken_toml_of_foreign_file_is_config_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    current: Path = _project(tmp_path / "current")
    other: Path = _project(tmp_path / "other", "max_file_lines = \n")
    foreign: Path = _write(other / "pkg.py", "x = 1\n")
    monkeypatch.chdir(current)

    code, out = _check(capsys, str(foreign))

    assert code == 2
    assert f"py-lint config error: {(other / 'pyproject.toml').resolve()}: " in out
    assert "Traceback" not in out


def test_layout_missing_init_in_package_folder_is_reported(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root: Path = _project(tmp_path / "proj", 'layout = "src"\n')
    module: Path = _write(root / "src" / "pkg" / "mod.py", "x = 1\n")
    _write(root / "src" / "assets" / "data.txt", "x\n")

    code, out = _check(capsys, "--root", str(root), str(module))

    assert code == 1
    assert out.count("LAY001") == 1
    assert "`src/pkg/` has .py files but no __init__.py" in out
    assert "assets" not in out


def test_size_exception_matches_through_symlinked_root(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    real: Path = _project(tmp_path / "real", 'size_exceptions = ["src/pkg/big.py"]\n')
    _write(real / "src" / "pkg" / "big.py", _text(401))
    _write(real / "src" / "pkg" / "__init__.py", "")
    link: Path = tmp_path / "link"
    link.symlink_to(real, target_is_directory=True)

    code, out = _check(capsys, "--root", str(link), str(link / "src" / "pkg" / "big.py"))

    assert code == 0
    assert "SIZE001" not in out
