"""Configuration loading and rule severity resolution for py-lint."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, replace
from pathlib import Path, PurePosixPath
from typing import Any

from py_lint.models import Severity

DEFAULT_RUFF_RULES = "ANN0,ANN2,PTH,UP031,UP032,PGH003,PT009,PT027,S108,B,SIM,ASYNC,DTZ,PERF"

DEFAULT_ERROR_RULES: frozenset[str] = frozenset(
    {
        "HYG001",
        "SUPP001",
        "TYPE001",
        "TEST001",
        "ASYNC001",
        "ASYNC002",
        "ASYNC003",
        "TIME001",
        "SOLID001",
        "SOLID004",
        "READ002",
        "SIZE001",
        "LAY001",
    }
)

DEFAULT_WARNING_RULES: frozenset[str] = frozenset(
    {
        "READ001",
        "SOLID005",
        "SOLID006",
    }
)


@dataclass(frozen=True)
class LayerRule:
    """Architectural layer import restriction."""

    path_glob: str
    forbid_imports: tuple[str, ...]


@dataclass(frozen=True)
class Config:
    """Resolved py-lint configuration (framework-agnostic core + plugin options)."""

    paths: tuple[str, ...] = (".",)
    exclude: tuple[str, ...] = (
        ".venv",
        "venv",
        "__pycache__",
        ".git",
        ".claude",
        "node_modules",
        "build",
        "dist",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
    )
    plugins: tuple[str, ...] = ()
    run_ruff: bool = True
    run_ruff_format: bool = True
    ruff_rules: str = DEFAULT_RUFF_RULES
    error_rules: frozenset[str] = DEFAULT_ERROR_RULES
    warning_rules: frozenset[str] = DEFAULT_WARNING_RULES
    disabled_rules: frozenset[str] = frozenset()
    promoted_rules: frozenset[str] = frozenset()
    demoted_rules: frozenset[str] = frozenset()
    max_function_loc: int = 60
    max_cognitive_complexity: int = 15
    max_nesting: int = 4
    max_args: int = 7
    max_locals: int = 15
    max_route_db_ops: int = 12
    route_globs: tuple[str, ...] = ("**/routes/*.py", "**/endpoints/*.py", "**/routers/*.py")
    service_globs: tuple[str, ...] = ("**/services/**/*.py", "**/domain/**/*.py")
    model_globs: tuple[str, ...] = ("**/models/*.py",)
    migration_globs: tuple[str, ...] = ("**/alembic/versions/*.py", "**/migrations/*.py")
    test_globs: tuple[str, ...] = ("**/tests/**/*.py", "**/test_*.py", "**/*_test.py")
    tenant_tables_ignore: frozenset[str] = frozenset(
        {
            "users",
            "system_config",
            "db_config",
            "model_cache",
            "access_requests",
            "invite_tokens",
            "alembic_version",
        }
    )
    enforce_tenant_models: bool | None = None
    layers: tuple[LayerRule, ...] = ()
    has_custom_layers: bool = False
    hook_max_lines: int = 30
    max_file_lines: int = 400
    max_test_file_lines: int = 500
    size_exceptions: tuple[str, ...] = ()
    layout: str | None = None
    layout_exceptions: tuple[str, ...] = ()
    project_root: Path | None = None

    def severity_for(self, rule: str) -> Severity | None:
        """Return the configured Severity for a rule, or None if disabled."""
        rule_upper = rule.upper()
        if rule_upper in self.disabled_rules:
            return None
        if rule_upper in self.promoted_rules:
            return Severity.ERROR
        if rule_upper in self.demoted_rules:
            return Severity.WARNING
        if rule_upper in self.error_rules:
            return Severity.ERROR
        if rule_upper in self.warning_rules:
            return Severity.WARNING
        return Severity.WARNING

    def merge_plugin_defaults(
        self,
        *,
        error_rules: frozenset[str],
        warning_rules: frozenset[str],
        layers: tuple[LayerRule, ...] = (),
    ) -> Config:
        """Merge a plugin's default severities and layers without overriding user settings."""
        merged_errors = self.error_rules | error_rules
        merged_warnings = self.warning_rules | warning_rules
        merged_layers = self.layers if self.has_custom_layers else (*self.layers, *layers)
        return replace(
            self,
            error_rules=merged_errors,
            warning_rules=merged_warnings,
            layers=merged_layers,
        )


def _expand_glob_variants(pattern: str) -> list[str]:
    variants = [pattern]
    if "/**/" in pattern:
        variants.append(pattern.replace("/**/", "/"))
    expanded: list[str] = []
    for item in variants:
        expanded.append(item)
        if item.startswith("**/"):
            expanded.append(item[3:])
    return expanded


def matches_any_glob(path: Path, globs: tuple[str, ...]) -> bool:
    """Return True if path matches any glob pattern in globs."""
    posix_path = PurePosixPath(path.as_posix())
    for pattern in globs:
        if any(posix_path.match(variant) for variant in _expand_glob_variants(pattern)):
            return True
    return False


def _find_pyproject(start: Path) -> Path | None:
    current = start.resolve()
    if current.is_file():
        current = current.parent
    for candidate_dir in (current, *current.parents):
        candidate = candidate_dir / "pyproject.toml"
        if candidate.is_file():
            return candidate
    return None


def _as_str_tuple(value: Any, field_name: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ValueError(f"[tool.py-lint].{field_name} must be a list of strings")
    return tuple(value)


def _as_bool(value: Any, field_name: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"[tool.py-lint].{field_name} must be a boolean")
    return value


def _as_int(value: Any, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"[tool.py-lint].{field_name} must be an integer")
    return int(value)


def _as_str(value: Any, field_name: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"[tool.py-lint].{field_name} must be a string")
    return value


def _parse_layers(value: Any) -> tuple[LayerRule, ...]:
    if not isinstance(value, list):
        raise ValueError("[tool.py-lint].layers must be a list of tables")
    rules: list[LayerRule] = []
    for idx, item in enumerate(value):
        if not isinstance(item, dict):
            raise ValueError(f"[tool.py-lint].layers[{idx}] must be a table")
        path_glob = item.get("path_glob")
        forbid = item.get("forbid", item.get("forbid_imports"))
        if not isinstance(path_glob, str):
            raise ValueError(f"[tool.py-lint].layers[{idx}].path_glob must be a string")
        if not isinstance(forbid, list) or not all(isinstance(x, str) for x in forbid):
            raise ValueError(f"[tool.py-lint].layers[{idx}].forbid must be a list of strings")
        rules.append(LayerRule(path_glob=path_glob, forbid_imports=tuple(forbid)))
    return tuple(rules)


def _parse_severity_overrides(raw: dict[str, Any]) -> dict[str, Any]:
    promoted: set[str] = set()
    demoted: set[str] = set()
    disabled: set[str] = set()
    if "promote_to_error" in raw:
        promoted.update(
            r.upper() for r in _as_str_tuple(raw["promote_to_error"], "promote_to_error")
        )
    if "demote_to_warning" in raw:
        demoted.update(
            r.upper() for r in _as_str_tuple(raw["demote_to_warning"], "demote_to_warning")
        )
    if "disable" in raw:
        disabled.update(r.upper() for r in _as_str_tuple(raw["disable"], "disable"))
    return {
        "promoted_rules": frozenset(promoted),
        "demoted_rules": frozenset(demoted),
        "disabled_rules": frozenset(disabled),
    }


def _apply_field_parsers(
    raw: dict[str, Any], updates: dict[str, Any], fields: tuple[str, ...], parser: Any
) -> None:
    for field_name in fields:
        if field_name in raw:
            updates[field_name] = parser(raw[field_name], field_name)


def _parse_scalar_overrides(raw: dict[str, Any]) -> dict[str, Any]:
    updates: dict[str, Any] = {}
    _apply_field_parsers(
        raw,
        updates,
        (
            "paths",
            "exclude",
            "plugins",
            "route_globs",
            "service_globs",
            "model_globs",
            "migration_globs",
            "test_globs",
            "size_exceptions",
            "layout_exceptions",
        ),
        _as_str_tuple,
    )
    _apply_field_parsers(raw, updates, ("run_ruff", "run_ruff_format"), _as_bool)
    _apply_field_parsers(
        raw,
        updates,
        (
            "max_function_loc",
            "max_cognitive_complexity",
            "max_nesting",
            "max_args",
            "max_locals",
            "max_route_db_ops",
            "hook_max_lines",
            "max_file_lines",
            "max_test_file_lines",
        ),
        _as_int,
    )
    if "ruff_rules" in raw:
        updates["ruff_rules"] = _as_str(raw["ruff_rules"], "ruff_rules")
    if "tenant_tables_ignore" in raw:
        updates["tenant_tables_ignore"] = frozenset(
            _as_str_tuple(raw["tenant_tables_ignore"], "tenant_tables_ignore")
        )
    if "enforce_tenant_models" in raw:
        val = raw["enforce_tenant_models"]
        if val is not None and not isinstance(val, bool):
            raise ValueError("[tool.py-lint].enforce_tenant_models must be a boolean or null")
        updates["enforce_tenant_models"] = val
    if "layers" in raw:
        updates["layers"] = _parse_layers(raw["layers"])
        updates["has_custom_layers"] = True
    if "layout" in raw:
        layout = _as_str(raw["layout"], "layout")
        if layout != "src":
            raise ValueError(f'[tool.py-lint].layout must be "src", got "{layout}"')
        updates["layout"] = layout
    return updates


def load_config(start: Path) -> Config:
    """Walk start and its parents for pyproject.toml and load [tool.py-lint]."""
    pyproject = _find_pyproject(start)
    if pyproject is None:
        return Config()
    base = replace(Config(), project_root=pyproject.parent)

    with pyproject.open("rb") as fh:
        data = tomllib.load(fh)

    tool_section = data.get("tool")
    if not isinstance(tool_section, dict):
        return base
    raw = tool_section.get("py-lint")
    if not isinstance(raw, dict):
        return base

    updates = {**_parse_severity_overrides(raw), **_parse_scalar_overrides(raw)}
    return replace(base, **updates)


class ConfigError(ValueError):
    """Invalid [tool.py-lint] config of a project other than the root project."""

    def __init__(self, pyproject: Path, reason: str) -> None:
        super().__init__(f"{pyproject}: {reason}")


def config_for_file(path: Path, config: Config) -> Config:
    """Return the config of the project that owns path (loaded when it is not config's project)."""
    pyproject = _find_pyproject(path)
    owner = pyproject.parent if pyproject is not None else None
    if owner == config.project_root:
        return config
    try:
        return load_config(path)
    except (OSError, ValueError) as exc:
        raise ConfigError(pyproject or path, str(exc)) from exc
