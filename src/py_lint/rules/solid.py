"""Framework-agnostic SOLID & architecture rules for py-lint core."""

from __future__ import annotations

import ast
from pathlib import Path

from py_lint.config import Config, LayerRule, matches_any_glob
from py_lint.models import Finding, Severity

_IGNORED_CONSTANTS: frozenset[str] = frozenset(
    {
        "LOGGER",
        "ROUTER",
        "PREFIX",
        "SCOPES",
        "VERSION",
        "API_VERSION",
        "DEFAULT_TIMEOUT",
        "MAX_SIZE",
        "REVISION",
        "DOWN_REVISION",
        "BRANCH_LABELS",
        "DEPENDS_ON",
    }
)


def _imported_modules(node: ast.Import | ast.ImportFrom) -> list[str]:
    if isinstance(node, ast.Import):
        return [alias.name for alias in node.names]
    return [node.module] if node.module else []


def _matching_forbidden_layer(mod: str, active_layers: list[LayerRule]) -> LayerRule | None:
    for layer in active_layers:
        if any(mod == f or mod.startswith(f"{f}.") for f in layer.forbid_imports):
            return layer
    return None


def _check_solid001(
    path: Path,
    tree: ast.Module,
    config: Config,
    severity: Severity,
) -> list[Finding]:
    """Enforce configured architectural layer import boundaries."""
    active_layers: list[LayerRule] = [
        layer for layer in config.layers if matches_any_glob(path, (layer.path_glob,))
    ]
    if not active_layers:
        return []
    findings: list[Finding] = []
    seen: set[tuple[int, str]] = set()
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Import, ast.ImportFrom)):
            continue
        for mod in _imported_modules(node):
            key: tuple[int, str] = (node.lineno, mod)
            if key in seen:
                continue
            if (layer := _matching_forbidden_layer(mod, active_layers)) is not None:
                seen.add(key)
                findings.append(
                    Finding(
                        rule="SOLID001",
                        severity=severity,
                        path=path,
                        line=node.lineno,
                        col=node.col_offset,
                        message=f"Layer `{layer.path_glob}` forbids importing `{mod}`",
                    )
                )
    return findings


def _check_solid004(
    path: Path,
    tree: ast.Module,
    severity: Severity,
) -> list[Finding]:
    """Flag calls to builtin `__import__(...)`."""
    return [
        Finding(
            rule="SOLID004",
            severity=severity,
            path=path,
            line=node.lineno,
            col=node.col_offset,
            message="Avoid `__import__(...)`; use explicit imports or `importlib.import_module`",
        )
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "__import__"
    ]


def _is_type_name_expr(expr: ast.expr) -> bool:
    if not isinstance(expr, ast.Attribute) or expr.attr != "__name__":
        return False
    val: ast.expr = expr.value
    if (
        isinstance(val, ast.Call)
        and isinstance(val.func, ast.Name)
        and val.func.id == "type"
        and len(val.args) == 1
    ):
        return True
    return isinstance(val, ast.Attribute) and val.attr == "__class__"


def _check_solid005(
    path: Path,
    tree: ast.Module,
    severity: Severity,
) -> list[Finding]:
    """Flag fragile `type(x).__name__ == '...'` or `x.__class__.__name__ == '...'` checks."""
    findings: list[Finding] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Compare):
            continue
        sides: list[ast.expr] = [node.left, *node.comparators]
        if any(_is_type_name_expr(s) for s in sides):
            findings.append(
                Finding(
                    rule="SOLID005",
                    severity=severity,
                    path=path,
                    line=node.lineno,
                    col=node.col_offset,
                    message=(
                        "Avoid runtime `__name__` type branching; use `isinstance` or `Protocol`"
                    ),
                )
            )
    return findings


def _collect_module_constants(tree: ast.Module) -> list[tuple[str, int, int]]:
    hits: list[tuple[str, int, int]] = []
    for stmt in tree.body:
        targets: list[ast.expr]
        if isinstance(stmt, ast.Assign):
            targets = list(stmt.targets)
        elif isinstance(stmt, ast.AnnAssign) and stmt.value is not None:
            targets = [stmt.target]
        else:
            continue
        value: ast.expr | None = stmt.value
        if not isinstance(value, ast.Constant) or not isinstance(value.value, (int, float, str)):
            continue
        hits.extend(
            (target.id, stmt.lineno, stmt.col_offset)
            for target in targets
            if isinstance(target, ast.Name)
            and len(target.id) >= 6
            and target.id.isupper()
            and target.id not in _IGNORED_CONSTANTS
        )
    return hits


def check_project_constants(
    files: dict[Path, tuple[str, ast.Module]],
    config: Config,
) -> list[Finding]:
    """SOLID006: flag duplicate module-level ALL_CAPS constants across modules."""
    severity: Severity | None = config.severity_for("SOLID006")
    if severity is None:
        return []
    definitions: dict[str, list[tuple[Path, int, int]]] = {}
    for path, (_, tree) in files.items():
        if matches_any_glob(path, config.test_globs) or matches_any_glob(
            path, config.migration_globs
        ):
            continue
        for name, line, col in _collect_module_constants(tree):
            definitions.setdefault(name, []).append((path, line, col))

    findings: list[Finding] = []
    for name, locs in definitions.items():
        distinct_paths: list[Path] = sorted({p for p, _, _ in locs})
        if len(distinct_paths) < 2:
            continue
        for path, line, col in locs:
            others: str = ", ".join(p.name for p in distinct_paths if p != path)
            findings.append(
                Finding(
                    rule="SOLID006",
                    severity=severity,
                    path=path,
                    line=line,
                    col=col,
                    message=f"Constant `{name}` is duplicated in {others}",
                )
            )
    return findings


def check_file(
    path: Path,
    source: str,
    tree: ast.Module,
    config: Config,
) -> list[Finding]:
    """Run all framework-agnostic single-file SOLID rules."""
    del source
    findings: list[Finding] = []
    if (sev := config.severity_for("SOLID001")) is not None:
        findings.extend(_check_solid001(path, tree, config, sev))
    if (sev := config.severity_for("SOLID004")) is not None:
        findings.extend(_check_solid004(path, tree, sev))
    if (sev := config.severity_for("SOLID005")) is not None:
        findings.extend(_check_solid005(path, tree, sev))
    return findings
