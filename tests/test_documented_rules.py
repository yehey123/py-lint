from __future__ import annotations

import ast
import importlib.metadata
from pathlib import Path
from typing import Final

import pytest

from py_lint import cli
from py_lint.config import Config, LayerRule
from py_lint.diff import filter_findings_by_diff
from py_lint.models import Finding, Severity
from py_lint.plugins import PluginSpecError, discover_plugins
from py_lint.rules.project_structure import count_lines
from py_lint.rules.readability.budgets import _count_params

_STRICT: Final[str] = "strict_types = true\n"
_BROKEN_NAME: Final[str] = "broken_plugin_xyz"
_COUNT_LINES_CASES: Final[list[tuple[bytes, int]]] = [
    (b"", 0),
    (b"a\n", 1),
    (b"a\nb", 2),
    (b"a\nb\n", 2),
]
_PARAM_CASES: Final[list[tuple[str, int]]] = [
    ("class C:\n    def f(self, a, /, b, *args, c, **kwargs) -> None:\n        pass\n", 5),
    ("class C:\n    @classmethod\n    def f(cls, a) -> None:\n        pass\n", 1),
]
_USER_LAYER: Final[LayerRule] = LayerRule(path_glob="src/app/**", forbid_imports=("db",))
_PLUGIN_LAYER: Final[LayerRule] = LayerRule(path_glob="src/domain/**", forbid_imports=("web",))


class _FakeEntryPoint:
    def __init__(self, name: str) -> None:
        self.name: str = name

    def load(self) -> object:
        raise ImportError("no module named missing_dependency_xyz")


def _no_entry_points(*, group: str) -> list[_FakeEntryPoint]:
    return []


def _one_broken_entry_point(*, group: str) -> list[_FakeEntryPoint]:
    return [_FakeEntryPoint(_BROKEN_NAME)]


def _method_node(source: str) -> ast.FunctionDef:
    module: ast.Module = ast.parse(source)
    class_node: ast.stmt = module.body[0]
    assert isinstance(class_node, ast.ClassDef)
    method: ast.stmt = class_node.body[0]
    assert isinstance(method, ast.FunctionDef)
    return method


def _finding(path: Path, rule: str, line: int) -> Finding:
    return Finding(rule=rule, severity=Severity.ERROR, path=path, line=line, col=0, message="m")


def _project(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "pyproject.toml").write_text("[tool.py-lint]\n" + _STRICT, encoding="utf-8")
    return root


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _check(capsys: pytest.CaptureFixture[str], *args: str) -> tuple[int, str]:
    code: int = cli.main(["check", "--no-ruff", "--no-format", *args])
    out_text, err_text = capsys.readouterr()
    return code, out_text + err_text


@pytest.mark.parametrize(("data", "expected"), _COUNT_LINES_CASES)
def test_count_lines_matches_wc_and_counts_unterminated_last_line(
    data: bytes, expected: int
) -> None:
    assert count_lines(data) == expected


@pytest.mark.parametrize(("source", "expected"), _PARAM_CASES)
def test_count_params_skips_self_and_cls_and_counts_every_other_kind(
    source: str, expected: int
) -> None:
    assert _count_params(_method_node(source)) == expected


def test_diff_filter_keeps_file_level_finding_on_line_one_in_changed_file(tmp_path: Path) -> None:
    module: Path = tmp_path / "mod.py"
    changed: dict[Path, set[int]] = {module.resolve(): {5}}
    finding: Finding = _finding(module, "SIZE001", 1)

    assert filter_findings_by_diff([finding], changed) == [finding]


def test_diff_filter_drops_line_one_finding_for_rule_not_file_level(tmp_path: Path) -> None:
    module: Path = tmp_path / "mod.py"
    changed: dict[Path, set[int]] = {module.resolve(): {5}}

    assert filter_findings_by_diff([_finding(module, "TYPE001", 1)], changed) == []


def test_diff_filter_drops_file_level_finding_in_unchanged_file(tmp_path: Path) -> None:
    changed_file: Path = tmp_path / "mod.py"
    unchanged_file: Path = tmp_path / "other.py"
    changed: dict[Path, set[int]] = {changed_file.resolve(): {5}}

    assert filter_findings_by_diff([_finding(unchanged_file, "SIZE001", 1)], changed) == []


def test_plugin_error_rule_does_not_re_enable_user_disabled_rule() -> None:
    config: Config = Config(disabled_rules=frozenset({"SIZE001"}))

    merged: Config = config.merge_plugin_defaults(
        error_rules=frozenset({"SIZE001"}), warning_rules=frozenset()
    )

    assert merged.severity_for("SIZE001") is None


def test_plugin_error_rule_does_not_promote_user_demoted_rule() -> None:
    config: Config = Config(demoted_rules=frozenset({"TYPE001"}))

    merged: Config = config.merge_plugin_defaults(
        error_rules=frozenset({"TYPE001"}), warning_rules=frozenset()
    )

    assert merged.severity_for("TYPE001") == Severity.WARNING


def test_plugin_layers_are_dropped_when_user_has_custom_layers() -> None:
    config: Config = Config(layers=(_USER_LAYER,), has_custom_layers=True)

    merged: Config = config.merge_plugin_defaults(
        error_rules=frozenset(), warning_rules=frozenset(), layers=(_PLUGIN_LAYER,)
    )

    assert merged.layers == (_USER_LAYER,)


def test_plugin_layers_are_appended_after_user_layers_without_custom_layers() -> None:
    config: Config = Config(layers=(_USER_LAYER,), has_custom_layers=False)

    merged: Config = config.merge_plugin_defaults(
        error_rules=frozenset(), warning_rules=frozenset(), layers=(_PLUGIN_LAYER,)
    )

    assert merged.layers == (_USER_LAYER, _PLUGIN_LAYER)


def test_explicit_spec_with_missing_module_raises_plugin_spec_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(importlib.metadata, "entry_points", _no_entry_points)

    with pytest.raises(PluginSpecError):
        discover_plugins(extra_specs=("no_such_module_xyz:Plugin",))


def test_explicit_spec_without_colon_raises_plugin_spec_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(importlib.metadata, "entry_points", _no_entry_points)

    with pytest.raises(PluginSpecError):
        discover_plugins(extra_specs=("no_such_module_xyz",))


def test_entry_point_import_error_is_warned_once_by_name_and_skipped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(importlib.metadata, "entry_points", _one_broken_entry_point)
    messages: list[str] = []

    assert discover_plugins(on_warning=messages.append) == []
    assert len(messages) == 1
    assert _BROKEN_NAME in messages[0]


def test_walrus_inside_comprehension_does_not_bind_name_for_type002(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root: Path = _project(tmp_path / "proj")
    module: Path = _write(root / "src" / "pkg" / "mod.py", "[y := 1 for _ in range(2)]\ny = 2\n")

    code, out = _check(capsys, "--root", str(root), str(module))

    assert code == 1
    assert out.count("`y` has no type hint") == 1


def test_walrus_in_if_test_binds_name_for_type002(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root: Path = _project(tmp_path / "proj")
    module: Path = _write(root / "src" / "pkg" / "mod.py", "if (n := 3):\n    pass\nn = 4\n")

    code, out = _check(capsys, "--root", str(root), str(module))

    assert code == 0
    assert "TYPE002" not in out
