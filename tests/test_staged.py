"""Tests for `py-lint check --staged` and plugin error reporting."""

from __future__ import annotations

import io
import json
import subprocess
from pathlib import Path

import pytest

from py_lint import cli
from py_lint import diff as diff_mod


def _git(repo: Path, *args: str) -> str:
    proc: subprocess.CompletedProcess[str] = subprocess.run(
        ["git", *args],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert proc.returncode == 0, proc.stderr
    return proc.stdout


def _init_repo(repo: Path) -> None:
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q")


def _commit_all(repo: Path, message: str = "base") -> None:
    _git(repo, "add", "-A")
    _git(repo, "-c", "user.name=py-lint-test", "-c", "user.email=", "commit", "-q", "-m", message)


def test_parse_staged_diff_paths_with_spaces_and_unicode(tmp_path: Path) -> None:
    diff_text: str = (
        "diff --git a/my file.py b/my file.py\n"
        "--- a/my file.py\n"
        "+++ b/my file.py\t\n"
        "@@ -1,0 +2,2 @@\n"
        "+x = 1\n"
        "+y = 2\n"
        "diff --git a/\u00fcn\u00ef.py b/\u00fcn\u00ef.py\n"
        "--- a/\u00fcn\u00ef.py\n"
        "+++ b/\u00fcn\u00ef.py\n"
        "@@ -3 +3 @@\n"
        "-old\n"
        "+new\n"
    )
    changed: dict[Path, set[int]] = diff_mod.parse_staged_diff(diff_text, tmp_path)
    assert changed == {
        (tmp_path / "my file.py").resolve(): {2, 3},
        (tmp_path / "\u00fcn\u00ef.py").resolve(): {3},
    }


def test_parse_staged_diff_quoted_names(tmp_path: Path) -> None:
    diff_text: str = (
        'diff --git "a/tab\\there.py" "b/tab\\there.py"\n'
        '--- "a/tab\\there.py"\n'
        '+++ "b/tab\\there.py"\n'
        "@@ -0,0 +1 @@\n"
        "+a = 1\n"
        'diff --git "a/q\\"d.py" "b/q\\"d.py"\n'
        '--- "a/q\\"d.py"\n'
        '+++ "b/q\\"d.py"\n'
        "@@ -0,0 +4 @@\n"
        "+b = 2\n"
    )
    changed: dict[Path, set[int]] = diff_mod.parse_staged_diff(diff_text, tmp_path)
    assert changed == {
        (tmp_path / "tab\there.py").resolve(): {1},
        (tmp_path / 'q"d.py').resolve(): {4},
    }


def test_parse_staged_diff_rename_and_deletion(tmp_path: Path) -> None:
    diff_text: str = (
        "diff --git a/old.py b/new.py\n"
        "similarity index 90%\n"
        "rename from old.py\n"
        "rename to new.py\n"
        "--- a/old.py\n"
        "+++ b/new.py\n"
        "@@ -2 +2 @@\n"
        "-a\n"
        "+b\n"
        "diff --git a/gone.py b/gone.py\n"
        "deleted file mode 100644\n"
        "--- a/gone.py\n"
        "+++ /dev/null\n"
        "@@ -1,2 +0,0 @@\n"
        "-x\n"
        "-y\n"
    )
    changed: dict[Path, set[int]] = diff_mod.parse_staged_diff(diff_text, tmp_path)
    assert changed == {(tmp_path / "new.py").resolve(): {2}}


def test_parse_staged_diff_content_line_is_not_a_header(tmp_path: Path) -> None:
    diff_text: str = (
        "diff --git a/app.py b/app.py\n--- a/app.py\n+++ b/app.py\n@@ -1,0 +1,1 @@\n+++ b/fake.py\n"
    )
    changed: dict[Path, set[int]] = diff_mod.parse_staged_diff(diff_text, tmp_path)
    assert changed == {(tmp_path / "app.py").resolve(): {1}}


def test_parse_staged_diff_deleted_lines_only_has_no_entries(tmp_path: Path) -> None:
    diff_text: str = (
        "diff --git a/app.py b/app.py\n--- a/app.py\n+++ b/app.py\n@@ -1,2 +1,0 @@\n-x\n-y\n"
    )
    assert diff_mod.parse_staged_diff(diff_text, tmp_path) == {}


def test_staged_reports_only_staged_lines(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo: Path = tmp_path / "repo"
    _init_repo(repo)
    (repo / "app.py").write_text("a = 1\n", encoding="utf-8")
    _commit_all(repo)
    (repo / "app.py").write_text(
        "a = 1\nb = 2  # type: ignore\n",
        encoding="utf-8",
    )
    _git(repo, "add", "app.py")
    (repo / "app.py").write_text(
        "a = 1\nb = 2  # type: ignore\nc = 3  # type: ignore\n",
        encoding="utf-8",
    )
    rc: int = cli.main(
        ["check", "--staged", "--root", str(repo), "--no-ruff", "--format", "github"]
    )
    out: str = capsys.readouterr().out
    assert rc == 1
    assert "file=app.py,line=2," in out
    assert "line=3," not in out


def test_staged_nothing_staged_exits_zero(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo: Path = tmp_path / "repo"
    _init_repo(repo)
    (repo / "app.py").write_text("x = 1\n", encoding="utf-8")
    _commit_all(repo)
    (repo / "app.py").write_text("x = 1  # type: ignore\n", encoding="utf-8")
    rc: int = cli.main(
        ["check", "--staged", "--root", str(repo), "--no-ruff", "--format", "github"]
    )
    assert rc == 0
    assert capsys.readouterr().out == ""


def test_staged_deleted_lines_only_exits_zero(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo: Path = tmp_path / "repo"
    _init_repo(repo)
    (repo / "app.py").write_text("x = 1\ny = 2\n", encoding="utf-8")
    _commit_all(repo)
    (repo / "app.py").write_text("y = 2\n", encoding="utf-8")
    _git(repo, "add", "app.py")
    rc: int = cli.main(
        ["check", "--staged", "--root", str(repo), "--no-ruff", "--format", "github"]
    )
    assert rc == 0
    assert capsys.readouterr().out == ""


def test_staged_works_from_subfolder(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repo: Path = tmp_path / "repo"
    sub: Path = repo / "pkg"
    _init_repo(repo)
    sub.mkdir()
    (sub / "mod.py").write_text("a = 1\n", encoding="utf-8")
    _commit_all(repo)
    (sub / "mod.py").write_text("a = 1\nb = 2  # type: ignore\n", encoding="utf-8")
    _git(repo, "add", "pkg/mod.py")
    monkeypatch.chdir(sub)
    rc: int = cli.main(["check", ".", "--staged", "--no-ruff", "--format", "github"])
    assert rc == 1
    assert "::error file=mod.py,line=2," in capsys.readouterr().out


def test_staged_in_repo_without_commits(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repo: Path = tmp_path / "repo"
    _init_repo(repo)
    (repo / "new.py").write_text("x = 1  # type: ignore\n", encoding="utf-8")
    _git(repo, "add", "new.py")
    rc: int = cli.main(
        ["check", "--staged", "--root", str(repo), "--no-ruff", "--format", "github"]
    )
    assert rc == 1
    assert "::error file=new.py,line=1," in capsys.readouterr().out


def test_staged_in_linked_worktree(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repo: Path = tmp_path / "repo"
    _init_repo(repo)
    (repo / "app.py").write_text("a = 1\n", encoding="utf-8")
    _commit_all(repo)
    wt: Path = tmp_path / "wt"
    _git(repo, "worktree", "add", "-q", "-b", "wt-branch", str(wt))
    (wt / "app.py").write_text("a = 1\nb = 2  # type: ignore\n", encoding="utf-8")
    _git(wt, "add", "app.py")
    rc: int = cli.main(["check", "--staged", "--root", str(wt), "--no-ruff", "--format", "github"])
    assert rc == 1
    assert "::error file=app.py,line=2," in capsys.readouterr().out


def test_staged_with_diff_is_argparse_error(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc_info:
        cli.main(["check", "--staged", "--diff", "HEAD"])
    assert exc_info.value.code == 2
    assert "not allowed with" in capsys.readouterr().err


def test_staged_outside_repo_reports_git_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "app.py").write_text("x = 1\n", encoding="utf-8")
    rc: int = cli.main(["check", "--staged", "--root", str(tmp_path), "--no-ruff"])
    assert rc == 2
    assert capsys.readouterr().err.startswith("py-lint git diff error:")


def test_staged_scan_reads_disk_so_unstaged_edit_above_shifts_lines(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo: Path = tmp_path / "repo"
    _init_repo(repo)
    (repo / "app.py").write_text("a = 1\n", encoding="utf-8")
    _commit_all(repo)
    (repo / "app.py").write_text("a = 1\nb = 2  # type: ignore\n", encoding="utf-8")
    _git(repo, "add", "app.py")
    (repo / "app.py").write_text("# top\na = 1\nb = 2  # type: ignore\n", encoding="utf-8")
    rc: int = cli.main(
        ["check", "--staged", "--root", str(repo), "--no-ruff", "--format", "github"]
    )
    assert rc == 0
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize(
    ("spec", "expected_reason"),
    [
        ("nope_mod_xyz:Foo", "cannot import module"),
        ("os:NoSuchClassXyz", "has no attribute"),
        ("builtins:int", "not a valid RulePlugin"),
    ],
)
def test_check_bad_plugin_spec_exits_two(
    tmp_path: Path,
    spec: str,
    expected_reason: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (tmp_path / "clean.py").write_text("def ok() -> int:\n    return 1\n", encoding="utf-8")
    rc: int = cli.main(
        ["check", str(tmp_path), "--root", str(tmp_path), "--no-ruff", "--plugin", spec]
    )
    err: str = capsys.readouterr().err
    assert rc == 2
    assert err.startswith(f"py-lint plugin error: {spec}: ")
    assert expected_reason in err


def test_hook_claude_bad_plugin_exits_two(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    target: Path = tmp_path / "clean.py"
    target.write_text("def ok() -> int:\n    return 1\n", encoding="utf-8")
    payload: str = json.dumps({"tool_input": {"file_path": str(target)}})
    monkeypatch.setattr("sys.stdin", io.StringIO(payload))
    rc: int = cli.main(["hook", "--target", "claude", "--no-ruff", "--plugin", "nope_mod_xyz:Foo"])
    assert rc == 2
    assert capsys.readouterr().err.startswith("py-lint plugin error: nope_mod_xyz:Foo: ")


def test_hook_agy_bad_plugin_overwrites_result(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    target: Path = tmp_path / "clean.py"
    target.write_text("def ok() -> int:\n    return 1\n", encoding="utf-8")
    payload: str = json.dumps({"toolCall": {"args": {"Path": str(target)}}})
    monkeypatch.setattr("sys.stdin", io.StringIO(payload))
    rc: int = cli.main(["hook", "--target", "agy", "--no-ruff", "--plugin", "nope_mod_xyz:Foo"])
    assert rc == 0
    result: dict[str, str] = json.loads(capsys.readouterr().out)
    assert result["overwriteResult"].startswith("py-lint plugin error: nope_mod_xyz:Foo: ")


class _BrokenEntryPoint:
    name: str = "broken"

    def load(self) -> object:
        raise ImportError("boom")


def test_check_entry_point_failure_warns_on_stderr(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(
        "importlib.metadata.entry_points",
        lambda **_: [_BrokenEntryPoint()],
    )
    (tmp_path / "clean.py").write_text("def ok() -> int:\n    return 1\n", encoding="utf-8")
    rc: int = cli.main(["check", str(tmp_path), "--root", str(tmp_path), "--no-ruff"])
    out, err = capsys.readouterr()
    assert rc == 0
    assert "py-lint plugin warning: Failed to load plugin 'broken': boom" in err
