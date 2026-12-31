"""Typed parsing of [tool.py-lint] values."""

from __future__ import annotations

from typing import TypedDict

from py_lint.config.model import LayerRule


class ConfigOverrides(TypedDict, total=False):
    """Config fields a [tool.py-lint] table can set; every key is optional."""

    paths: tuple[str, ...]
    exclude: tuple[str, ...]
    plugins: tuple[str, ...]
    route_globs: tuple[str, ...]
    service_globs: tuple[str, ...]
    model_globs: tuple[str, ...]
    migration_globs: tuple[str, ...]
    test_globs: tuple[str, ...]
    size_exceptions: tuple[str, ...]
    layout_exceptions: tuple[str, ...]
    run_ruff: bool
    run_ruff_format: bool
    strict_types: bool
    size_limits: bool
    max_function_loc: int
    max_cognitive_complexity: int
    max_nesting: int
    max_args: int
    max_locals: int
    max_route_db_ops: int
    hook_max_lines: int
    max_file_lines: int
    max_file_functions: int
    max_test_file_lines: int
    ruff_rules: str
    tenant_tables_ignore: frozenset[str]
    enforce_tenant_models: bool | None
    layers: tuple[LayerRule, ...]
    has_custom_layers: bool
    layout: str
    promoted_rules: frozenset[str]
    demoted_rules: frozenset[str]
    disabled_rules: frozenset[str]


def _as_str_tuple(value: object, field_name: str) -> tuple[str, ...]:
    if not isinstance(value, list):
        raise ValueError(f"[tool.py-lint].{field_name} must be a list of strings")
    items: list[str] = []
    for item in value:
        if not isinstance(item, str):
            raise ValueError(f"[tool.py-lint].{field_name} must be a list of strings")
        items.append(item)
    return tuple(items)


def _as_bool(value: object, field_name: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"[tool.py-lint].{field_name} must be a boolean")
    return value


def _as_int(value: object, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"[tool.py-lint].{field_name} must be an integer")
    return int(value)


def _as_str(value: object, field_name: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"[tool.py-lint].{field_name} must be a string")
    return value


def _parse_layers(value: object) -> tuple[LayerRule, ...]:
    if not isinstance(value, list):
        raise ValueError("[tool.py-lint].layers must be a list of tables")
    rules: list[LayerRule] = []
    for idx, item in enumerate(value):
        if not isinstance(item, dict):
            raise ValueError(f"[tool.py-lint].layers[{idx}] must be a table")
        path_glob: object = item.get("path_glob")
        forbid: object = item.get("forbid", item.get("forbid_imports"))
        if not isinstance(path_glob, str):
            raise ValueError(f"[tool.py-lint].layers[{idx}].path_glob must be a string")
        if not isinstance(forbid, list):
            raise ValueError(f"[tool.py-lint].layers[{idx}].forbid must be a list of strings")
        forbid_imports: list[str] = []
        for x in forbid:
            if not isinstance(x, str):
                raise ValueError(f"[tool.py-lint].layers[{idx}].forbid must be a list of strings")
            forbid_imports.append(x)
        rules.append(LayerRule(path_glob=path_glob, forbid_imports=tuple(forbid_imports)))
    return tuple(rules)


def _parse_severity_overrides(raw: dict[str, object]) -> ConfigOverrides:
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


def _parse_scalar_overrides(raw: dict[str, object]) -> ConfigOverrides:
    updates: ConfigOverrides = {}
    updates.update(_parse_list_and_flag_overrides(raw))
    updates.update(_parse_int_overrides(raw))
    updates.update(_parse_misc_overrides(raw))
    return updates


def _parse_list_and_flag_overrides(raw: dict[str, object]) -> ConfigOverrides:
    updates: ConfigOverrides = {}
    if "paths" in raw:
        updates["paths"] = _as_str_tuple(raw["paths"], "paths")
    if "exclude" in raw:
        updates["exclude"] = _as_str_tuple(raw["exclude"], "exclude")
    if "plugins" in raw:
        updates["plugins"] = _as_str_tuple(raw["plugins"], "plugins")
    if "route_globs" in raw:
        updates["route_globs"] = _as_str_tuple(raw["route_globs"], "route_globs")
    if "service_globs" in raw:
        updates["service_globs"] = _as_str_tuple(raw["service_globs"], "service_globs")
    if "model_globs" in raw:
        updates["model_globs"] = _as_str_tuple(raw["model_globs"], "model_globs")
    if "migration_globs" in raw:
        updates["migration_globs"] = _as_str_tuple(raw["migration_globs"], "migration_globs")
    if "test_globs" in raw:
        updates["test_globs"] = _as_str_tuple(raw["test_globs"], "test_globs")
    if "size_exceptions" in raw:
        updates["size_exceptions"] = _as_str_tuple(raw["size_exceptions"], "size_exceptions")
    if "layout_exceptions" in raw:
        updates["layout_exceptions"] = _as_str_tuple(raw["layout_exceptions"], "layout_exceptions")
    if "run_ruff" in raw:
        updates["run_ruff"] = _as_bool(raw["run_ruff"], "run_ruff")
    if "run_ruff_format" in raw:
        updates["run_ruff_format"] = _as_bool(raw["run_ruff_format"], "run_ruff_format")
    if "strict_types" in raw:
        updates["strict_types"] = _as_bool(raw["strict_types"], "strict_types")
    if "size_limits" in raw:
        updates["size_limits"] = _as_bool(raw["size_limits"], "size_limits")
    return updates


def _parse_int_overrides(raw: dict[str, object]) -> ConfigOverrides:
    updates: ConfigOverrides = {}
    if "max_function_loc" in raw:
        updates["max_function_loc"] = _as_int(raw["max_function_loc"], "max_function_loc")
    if "max_cognitive_complexity" in raw:
        updates["max_cognitive_complexity"] = _as_int(
            raw["max_cognitive_complexity"], "max_cognitive_complexity"
        )
    if "max_nesting" in raw:
        updates["max_nesting"] = _as_int(raw["max_nesting"], "max_nesting")
    if "max_args" in raw:
        updates["max_args"] = _as_int(raw["max_args"], "max_args")
    if "max_locals" in raw:
        updates["max_locals"] = _as_int(raw["max_locals"], "max_locals")
    if "max_route_db_ops" in raw:
        updates["max_route_db_ops"] = _as_int(raw["max_route_db_ops"], "max_route_db_ops")
    if "hook_max_lines" in raw:
        updates["hook_max_lines"] = _as_int(raw["hook_max_lines"], "hook_max_lines")
    if "max_file_lines" in raw:
        updates["max_file_lines"] = _as_int(raw["max_file_lines"], "max_file_lines")
    if "max_file_functions" in raw:
        updates["max_file_functions"] = _as_int(raw["max_file_functions"], "max_file_functions")
    if "max_test_file_lines" in raw:
        updates["max_test_file_lines"] = _as_int(raw["max_test_file_lines"], "max_test_file_lines")
    return updates


def _parse_misc_overrides(raw: dict[str, object]) -> ConfigOverrides:
    updates: ConfigOverrides = {}
    if "ruff_rules" in raw:
        updates["ruff_rules"] = _as_str(raw["ruff_rules"], "ruff_rules")
    if "tenant_tables_ignore" in raw:
        updates["tenant_tables_ignore"] = frozenset(
            _as_str_tuple(raw["tenant_tables_ignore"], "tenant_tables_ignore")
        )
    if "enforce_tenant_models" in raw:
        val: object = raw["enforce_tenant_models"]
        if val is None or isinstance(val, bool):
            updates["enforce_tenant_models"] = val
        else:
            raise ValueError("[tool.py-lint].enforce_tenant_models must be a boolean or null")
    if "layers" in raw:
        updates["layers"] = _parse_layers(raw["layers"])
        updates["has_custom_layers"] = True
    if "layout" in raw:
        layout: str = _as_str(raw["layout"], "layout")
        if layout != "src":
            raise ValueError(f'[tool.py-lint].layout must be "src", got "{layout}"')
        updates["layout"] = layout
    return updates
