"""Typed parsing of [tool.py-lint] values."""

from __future__ import annotations

from typing import Any

from py_lint.config.model import LayerRule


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
            "max_file_functions",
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
