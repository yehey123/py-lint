"""Tests for framework-agnostic core SOLID rules and the RulePlugin contract."""

from __future__ import annotations

import ast
from pathlib import Path

from py_lint.config import Config, LayerRule
from py_lint.engine import analyze_files
from py_lint.models import Finding, Severity
from py_lint.plugins import API_VERSION


def _run_on_code(
    tmp_path: Path,
    rel_path: str,
    code: str,
    *,
    config: Config | None = None,
) -> list[Finding]:
    target: Path = tmp_path / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(code, encoding="utf-8")
    cfg: Config = config or Config(run_ruff=False)
    findings, err = analyze_files(
        [target],
        cfg,
        root=tmp_path,
        include_project_rules=False,
        run_ruff_check=False,
        plugins=[],
    )
    assert err is None
    return findings


def _rules(findings: list[Finding]) -> list[str]:
    return [f.rule for f in findings]


def test_solid001_flags_configured_forbidden_layer_import(tmp_path: Path) -> None:
    cfg: Config = Config(
        run_ruff=False,
        layers=(LayerRule("**/domain/**/*.py", ("web_framework",)),),
        has_custom_layers=True,
    )
    findings: list[Finding] = _run_on_code(
        tmp_path, "domain/svc.py", "import web_framework\n", config=cfg
    )
    assert "SOLID001" in _rules(findings)


def test_solid001_allows_clean_layer_import(tmp_path: Path) -> None:
    cfg: Config = Config(
        run_ruff=False,
        layers=(LayerRule("**/domain/**/*.py", ("web_framework",)),),
        has_custom_layers=True,
    )
    findings: list[Finding] = _run_on_code(
        tmp_path, "domain/svc.py", "from pathlib import Path\n", config=cfg
    )
    assert "SOLID001" not in _rules(findings)


def test_solid004_flags_dunder_import(tmp_path: Path) -> None:
    findings: list[Finding] = _run_on_code(tmp_path, "loader.py", 'mod = __import__("json")\n')
    assert "SOLID004" in _rules(findings)


def test_solid004_allows_normal_import(tmp_path: Path) -> None:
    findings: list[Finding] = _run_on_code(tmp_path, "loader.py", "import json\n")
    assert "SOLID004" not in _rules(findings)


def test_solid005_flags_type_name_comparison(tmp_path: Path) -> None:
    code: str = 'def f(x: object) -> bool:\n    return type(x).__name__ == "Foo"\n'
    findings: list[Finding] = _run_on_code(tmp_path, "svc.py", code)
    assert "SOLID005" in _rules(findings)


def test_solid005_allows_isinstance(tmp_path: Path) -> None:
    code: str = "def f(x: object) -> bool:\n    return isinstance(x, int)\n"
    findings: list[Finding] = _run_on_code(tmp_path, "svc.py", code)
    assert "SOLID005" not in _rules(findings)


def test_solid006_flags_duplicated_all_caps_constant(tmp_path: Path) -> None:
    a: Path = tmp_path / "a.py"
    b: Path = tmp_path / "b.py"
    a.write_text("SHARED_EXPIRE_HOURS = 24\n", encoding="utf-8")
    b.write_text("SHARED_EXPIRE_HOURS = 24\n", encoding="utf-8")
    findings, err = analyze_files(
        [a, b], Config(run_ruff=False), root=tmp_path, run_ruff_check=False, plugins=[]
    )
    assert err is None
    assert _rules(findings).count("SOLID006") == 2


def test_solid006_flags_typed_duplicated_constant(tmp_path: Path) -> None:
    a: Path = tmp_path / "a.py"
    b: Path = tmp_path / "b.py"
    a.write_text("SHARED_EXPIRE_HOURS: int = 24\n", encoding="utf-8")
    b.write_text("SHARED_EXPIRE_HOURS: int = 24\n", encoding="utf-8")
    findings, err = analyze_files(
        [a, b], Config(run_ruff=False), root=tmp_path, run_ruff_check=False, plugins=[]
    )
    assert err is None
    assert _rules(findings).count("SOLID006") == 2


def test_solid006_flags_mixed_typed_and_untyped_constant(tmp_path: Path) -> None:
    a: Path = tmp_path / "a.py"
    b: Path = tmp_path / "b.py"
    a.write_text("SHARED_EXPIRE_HOURS: int = 24\n", encoding="utf-8")
    b.write_text("SHARED_EXPIRE_HOURS = 24\n", encoding="utf-8")
    findings, err = analyze_files(
        [a, b], Config(run_ruff=False), root=tmp_path, run_ruff_check=False, plugins=[]
    )
    assert err is None
    assert _rules(findings).count("SOLID006") == 2


class _FakePlugin:
    name: str = "fake"
    api_version: int = API_VERSION
    default_error_rules: frozenset[str] = frozenset({"FAKE001"})
    default_warning_rules: frozenset[str] = frozenset()
    default_layers: tuple[LayerRule, ...] = (LayerRule("**/core/*.py", ("forbidden_pkg",)),)

    def check_file(
        self,
        path: Path,
        source: str,
        tree: ast.Module,
        config: Config,
    ) -> list[Finding]:
        del source, tree
        sev: Severity | None = config.severity_for("FAKE001")
        if sev is None:
            return []
        return [Finding(rule="FAKE001", severity=sev, path=path, line=1, col=0, message="fake hit")]

    def check_project(
        self,
        files: dict[Path, tuple[str, ast.Module]],
        config: Config,
    ) -> list[Finding]:
        del files, config
        return []


def test_plugin_protocol_merges_rules_layers_and_respects_user_overrides(tmp_path: Path) -> None:
    target: Path = tmp_path / "core/app.py"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("import forbidden_pkg\n", encoding="utf-8")

    findings, err = analyze_files(
        [target],
        Config(run_ruff=False),
        root=tmp_path,
        run_ruff_check=False,
        plugins=[_FakePlugin()],
    )
    assert err is None
    by_rule: dict[str, Severity] = {f.rule: f.severity for f in findings}
    assert by_rule["FAKE001"] == Severity.ERROR
    assert by_rule["SOLID001"] == Severity.ERROR

    demoted_cfg: Config = Config(run_ruff=False, demoted_rules=frozenset({"FAKE001"}))
    findings2, _ = analyze_files(
        [target],
        demoted_cfg,
        root=tmp_path,
        run_ruff_check=False,
        plugins=[_FakePlugin()],
    )
    by_rule2: dict[str, Severity] = {f.rule: f.severity for f in findings2}
    assert by_rule2["FAKE001"] == Severity.WARNING
