"""Tests for diff parsing, baselines, reporters, CLI, and config loading."""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

import pytest

from py_lint import cli
from py_lint.config import load_config
from py_lint.diff import (
    filter_findings_by_baseline,
    filter_findings_by_diff,
    load_baseline,
    parse_unified_diff,
    write_baseline,
)
from py_lint.models import Finding, Severity
from py_lint.reporters import (
    format_agy_hook,
    format_claude_hook,
    format_github,
    format_sarif,
    format_text,
)


def _sample_finding(
    tmp_path: Path,
    *,
    rel: str = "app.py",
    rule: str = "HYG001",
    severity: Severity = Severity.ERROR,
    line: int = 2,
    col: int = 1,
    message: str = "bad marker",
) -> Finding:
    return Finding(
        rule=rule,
        severity=severity,
        path=tmp_path / rel,
        line=line,
        col=col,
        message=message,
    )


# --- Diff & Baseline ---


def test_parse_unified_diff_and_filter_findings(tmp_path: Path) -> None:
    diff_text = (
        "diff --git a/app.py b/app.py\n"
        "--- a/app.py\n"
        "+++ b/app.py\n"
        "@@ -1,0 +2,2 @@\n"
        "+x = 1\n"
        "+y = 2\n"
    )
    changed = parse_unified_diff(diff_text, tmp_path)
    app_resolved = (tmp_path / "app.py").resolve()
    assert changed == {app_resolved: {2, 3}}

    f_on_changed = _sample_finding(tmp_path, line=2)
    f_on_unchanged = _sample_finding(tmp_path, line=10)
    f_other_file = _sample_finding(tmp_path, rel="other.py", line=2)

    kept = filter_findings_by_diff([f_on_changed, f_on_unchanged, f_other_file], changed)
    assert kept == [f_on_changed]


def test_write_and_filter_baseline(tmp_path: Path) -> None:
    f1 = _sample_finding(tmp_path, rule="HYG001", line=2)
    f2 = _sample_finding(tmp_path, rule="TYPE001", line=5)
    baseline_path = tmp_path / ".py-lint-baseline"

    write_baseline(baseline_path, [f1], tmp_path)
    loaded = load_baseline(baseline_path)
    remaining = filter_findings_by_baseline([f1, f2], loaded, tmp_path)
    assert remaining == [f2]


# --- Reporters ---


def test_format_text_and_github(tmp_path: Path) -> None:
    assert format_text([], tmp_path) == "py-lint: 0 errors, 0 warnings"

    f = _sample_finding(
        tmp_path, rel="src/app.py", rule="TYPE001", line=4, col=5, message="bare ignore"
    )
    text_out = format_text([f], tmp_path)
    assert "src/app.py:4:5 [ERROR] TYPE001 bare ignore" in text_out
    assert "py-lint: 1 errors, 0 warnings" in text_out

    gh_out = format_github([f], tmp_path)
    assert gh_out == "::error file=src/app.py,line=4,col=5,title=TYPE001::bare ignore"


def test_format_sarif_valid_schema(tmp_path: Path) -> None:
    f = _sample_finding(
        tmp_path, rel="app.py", rule="READ002", line=3, col=1, message="silent except"
    )
    raw = format_sarif([f], tmp_path)
    doc: dict[str, Any] = json.loads(raw)
    assert doc["version"] == "2.1.0"
    assert "sarif-schema-2.1.0.json" in doc["$schema"]
    runs = doc["runs"]
    assert len(runs) == 1
    assert runs[0]["tool"]["driver"]["name"] == "py-lint"
    assert len(runs[0]["results"]) == 1
    assert runs[0]["results"][0]["ruleId"] == "READ002"


def test_format_claude_hook(tmp_path: Path) -> None:
    warn = _sample_finding(tmp_path, rule="READ001", severity=Severity.WARNING, line=1)
    err = _sample_finding(tmp_path, rule="HYG001", severity=Severity.ERROR, line=2)

    out_warn, code_warn = format_claude_hook([warn], tmp_path, strict=False)
    assert out_warn == ""
    assert code_warn == 0

    out_strict, code_strict = format_claude_hook([warn], tmp_path, strict=True)
    assert "READ001" in out_strict
    assert code_strict == 2

    many_errors = [_sample_finding(tmp_path, line=i) for i in range(1, 45)]
    out_trunc, code_err = format_claude_hook(many_errors + [err], tmp_path, max_lines=30)
    assert code_err == 2
    assert len(out_trunc.splitlines()) == 30
    assert "more lines truncated" in out_trunc


def test_format_agy_hook(tmp_path: Path) -> None:
    warn = _sample_finding(tmp_path, rule="READ001", severity=Severity.WARNING, line=1)
    err = _sample_finding(tmp_path, rule="HYG001", severity=Severity.ERROR, line=2)

    out_clean, code_clean = format_agy_hook([warn], tmp_path)
    assert out_clean == "{}"
    assert code_clean == 0

    out_err, code_err = format_agy_hook([err], tmp_path)
    assert code_err == 0
    payload = json.loads(out_err)
    assert "overwriteResult" in payload
    assert "HYG001" in payload["overwriteResult"]


# --- CLI Hook & Check ---


def test_cli_hook_claude_and_agy(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    bad_file = tmp_path / "bad.py"
    bad_file.write_text("x = 1  # type: ignore\n", encoding="utf-8")

    # Claude payload
    claude_payload = json.dumps({"tool_input": {"file_path": str(bad_file)}})
    monkeypatch.setattr("sys.stdin", io.StringIO(claude_payload))
    rc_claude = cli.main(["hook", "--target", "auto", "--no-ruff"])
    assert rc_claude == 2
    assert "TYPE001" in capsys.readouterr().err

    # Agy payload with findings
    agy_payload = json.dumps({"toolCall": {"args": {"Path": str(bad_file)}}})
    monkeypatch.setattr("sys.stdin", io.StringIO(agy_payload))
    rc_agy = cli.main(["hook", "--target", "auto", "--no-ruff"])
    assert rc_agy == 0
    agy_out = json.loads(capsys.readouterr().out)
    assert "TYPE001" in agy_out["overwriteResult"]

    # Agy payload with non-empty error -> {} and exit 0
    agy_err_payload = json.dumps(
        {"toolCall": {"args": {"Path": str(bad_file)}}, "error": "tool failed"}
    )
    monkeypatch.setattr("sys.stdin", io.StringIO(agy_err_payload))
    rc_agy_err = cli.main(["hook", "--target", "auto", "--no-ruff"])
    assert rc_agy_err == 0
    assert capsys.readouterr().out.strip() == "{}"


def test_cli_check_exit_codes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    clean_file = tmp_path / "clean.py"
    clean_file.write_text("def ok() -> int:\n    return 1\n", encoding="utf-8")
    rc_clean = cli.main(
        ["check", str(tmp_path), "--root", str(tmp_path), "--no-ruff", "--format", "github"]
    )
    assert rc_clean == 0
    assert capsys.readouterr().out == ""

    bad_file = tmp_path / "bad.py"
    bad_file.write_text("x = 1  # type: ignore\n", encoding="utf-8")
    rc_bad = cli.main(
        ["check", str(tmp_path), "--root", str(tmp_path), "--no-ruff", "--format", "github"]
    )
    assert rc_bad == 1
    assert "::error file=bad.py" in capsys.readouterr().out


# --- Config Loading ---


def test_load_config_from_pyproject(tmp_path: Path) -> None:
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text(
        "[tool.py-lint]\n"
        'promote_to_error = ["READ001"]\n'
        'demote_to_warning = ["HYG001"]\n'
        'disable = ["SOLID005"]\n'
        'layers = [{ path_glob = "**/core/**/*.py", forbid_imports = ["sqlalchemy"] }]\n',
        encoding="utf-8",
    )
    cfg = load_config(tmp_path)
    assert cfg.severity_for("READ001") == Severity.ERROR
    assert cfg.severity_for("HYG001") == Severity.WARNING
    assert cfg.severity_for("SOLID005") is None
    assert len(cfg.layers) == 1
    assert cfg.layers[0].path_glob == "**/core/**/*.py"
    assert cfg.layers[0].forbid_imports == ("sqlalchemy",)
