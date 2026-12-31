"""Core analysis engine for py-lint (core rules + discovered plugins + ruff)."""

from __future__ import annotations

import ast
from pathlib import Path

from py_lint.config import Config
from py_lint.models import Finding, Severity, Suppression, is_suppressed, parse_suppressions
from py_lint.plugins import RulePlugin, discover_plugins
from py_lint.rules import check_all_file_rules, check_all_project_rules
from py_lint.rules.project_structure import check_file_structure, check_layout_folders
from py_lint.rules.readability import check_tool_artifacts
from py_lint.runners.ruff_runner import run_ruff


def _is_excluded(path: Path, exclude: tuple[str, ...] | list[str] | set[str]) -> bool:
    if not exclude:
        return False
    exclude_set: set[str] = set(exclude)
    return any(part in exclude_set for part in path.parts)


def _collect_from_target(resolved: Path, exclude: tuple[str, ...]) -> list[Path]:
    if not resolved.exists():
        return []
    if resolved.is_file():
        return (
            [resolved] if resolved.suffix == ".py" and not _is_excluded(resolved, exclude) else []
        )
    if resolved.is_dir():
        return [
            p.resolve()
            for p in resolved.rglob("*.py")
            if p.is_file() and not _is_excluded(p, exclude)
        ]
    return []


def collect_python_files(targets: list[Path], config: Config) -> list[Path]:
    """Recursively gather `.py` files from *targets*, skipping excluded paths."""
    collected: set[Path] = set()
    for target in targets:
        collected.update(_collect_from_target(target.resolve(), config.exclude))
    return sorted(collected)


def _merge_plugin_configs(config: Config, plugins: list[RulePlugin]) -> Config:
    effective: Config = config
    for plugin in plugins:
        effective = effective.merge_plugin_defaults(
            error_rules=plugin.default_error_rules,
            warning_rules=plugin.default_warning_rules,
            layers=plugin.default_layers,
        )
    return effective


def _analyze_single_file(
    path: Path,
    config: Config,
    plugins: list[RulePlugin],
) -> tuple[list[Finding], tuple[Path, str, ast.Module] | None]:
    """Read, parse, and run file-level core + plugin rules on a single file."""
    try:
        source: str = path.read_text(encoding="utf-8")
    except OSError as exc:
        msg: str = f"Unable to read file: {exc}"
        return [Finding("SYNTAX001", Severity.ERROR, path, 1, 0, msg)], None

    try:
        tree: ast.Module = ast.parse(source, filename=str(path))
    except SyntaxError as exc:
        hyg: list[Finding] = check_tool_artifacts(path, source, config)
        err: Finding = Finding(
            "SYNTAX001",
            Severity.ERROR,
            path,
            exc.lineno or 1,
            exc.offset or 0,
            f"Syntax error: {exc.msg}",
        )
        return [*hyg, err], None

    suppressions, malformed = parse_suppressions(source)
    raw_findings: list[Finding] = []
    supp_severity: Severity | None = config.severity_for("SUPP001")
    if supp_severity is not None:
        raw_findings.extend(
            Finding(
                rule="SUPP001",
                severity=supp_severity,
                path=path,
                line=line_no,
                col=col_no,
                message=f"Malformed suppression comment: {reason}",
            )
            for line_no, col_no, reason in malformed
        )

    raw_findings.extend(check_all_file_rules(path, source, tree, config))
    for plugin in plugins:
        raw_findings.extend(plugin.check_file(path, source, tree, config))

    filtered: list[Finding] = [f for f in raw_findings if not is_suppressed(f, suppressions)]
    return filtered, (path, source, tree)


def _run_project_rules(
    parsed: list[tuple[Path, str, ast.Module]],
    active_plugins: list[RulePlugin],
    effective_config: Config,
) -> list[Finding]:
    parsed_map: dict[Path, tuple[str, ast.Module]] = {p: (src, tree) for p, src, tree in parsed}
    project_findings: list[Finding] = check_all_project_rules(parsed_map, effective_config)
    for plugin in active_plugins:
        project_findings.extend(plugin.check_project(parsed_map, effective_config))
    suppressions_by_path: dict[Path, dict[int, list[Suppression]]] = {
        p: parse_suppressions(src)[0] for p, src, _ in parsed
    }
    return [
        f for f in project_findings if not is_suppressed(f, suppressions_by_path.get(f.path, {}))
    ]


def analyze_files(
    files: list[Path],
    config: Config,
    root: Path,
    *,
    include_project_rules: bool = True,
    run_ruff_check: bool = True,
    plugins: list[RulePlugin] | None = None,
) -> tuple[list[Finding], str | None]:
    """Analyze Python files with core rules, plugins, and optional ruff."""
    active_plugins: list[RulePlugin] = (
        discover_plugins(config.plugins) if plugins is None else plugins
    )
    effective_config: Config = _merge_plugin_configs(config, active_plugins)

    all_findings: list[Finding] = []
    parsed: list[tuple[Path, str, ast.Module]] = []

    for file_path in files:
        file_findings, parsed_entry = _analyze_single_file(
            file_path, effective_config, active_plugins
        )
        all_findings.extend(file_findings)
        tree: ast.Module | None = parsed_entry[2] if parsed_entry is not None else None
        all_findings.extend(check_file_structure(file_path, effective_config, tree))
        if parsed_entry is not None:
            parsed.append(parsed_entry)

    all_findings.extend(check_layout_folders(files, effective_config))

    if include_project_rules and (len(parsed) > 1 or effective_config.enforce_tenant_models):
        all_findings.extend(_run_project_rules(parsed, active_plugins, effective_config))

    if run_ruff_check and effective_config.run_ruff:
        ruff_findings, err = run_ruff(files, effective_config, cwd=root)
        if err is not None:
            all_findings.sort(key=lambda f: (str(f.path), f.line, f.col, f.rule))
            return all_findings, err
        all_findings.extend(ruff_findings)

    all_findings.sort(key=lambda f: (str(f.path), f.line, f.col, f.rule))
    return all_findings, None
