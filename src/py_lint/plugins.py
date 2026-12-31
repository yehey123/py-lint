"""Plugin contract and entry-point discovery for py-lint rule packs."""

from __future__ import annotations

import ast
import importlib
import importlib.metadata
import inspect
import logging
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Protocol, runtime_checkable

from py_lint.config import Config, LayerRule
from py_lint.models import Finding

logger: logging.Logger = logging.getLogger(__name__)

API_VERSION: int = 1
PLUGIN_GROUP: str = "py_lint.plugins"


@runtime_checkable
class RulePlugin(Protocol):
    """Contract for external py-lint rule packs (entry-point group `py_lint.plugins`)."""

    name: str
    api_version: int
    default_error_rules: frozenset[str]
    default_warning_rules: frozenset[str]
    default_layers: tuple[LayerRule, ...]

    def check_file(
        self,
        path: Path,
        source: str,
        tree: ast.Module,
        config: Config,
    ) -> list[Finding]:
        """Run single-file rules and return findings."""
        ...

    def check_project(
        self,
        files: dict[Path, tuple[str, ast.Module]],
        config: Config,
    ) -> list[Finding]:
        """Run cross-file rules and return findings."""
        ...


class PluginSpecError(ValueError):
    """An explicit `module:ClassName` plugin spec could not be loaded."""

    def __init__(self, spec: str, reason: str) -> None:
        super().__init__(f"{spec}: {reason}")
        self.spec: str = spec
        self.reason: str = reason


class _PluginProblem(Exception):
    pass


def _make_plugin(obj: object) -> RulePlugin:
    if inspect.isclass(obj):
        try:
            obj = obj()
        except Exception as exc:
            raise _PluginProblem(f"cannot instantiate: {exc}") from exc
    if not isinstance(obj, RulePlugin):
        raise _PluginProblem("not a valid RulePlugin (missing protocol members)")
    if obj.api_version != API_VERSION:
        raise _PluginProblem(f"api_version={obj.api_version!r}, core requires {API_VERSION}")
    return obj


def _load_spec(spec: str) -> RulePlugin:
    """Load a plugin from a `module:attr` specification, raising PluginSpecError on failure."""
    module_name, sep, attr_name = spec.partition(":")
    if not sep or not module_name or not attr_name:
        raise PluginSpecError(spec, "expected `module:ClassName`")
    try:
        module: ModuleType = importlib.import_module(module_name)
    except Exception as exc:
        raise PluginSpecError(spec, f"cannot import module {module_name!r}: {exc}") from exc
    if not hasattr(module, attr_name):
        raise PluginSpecError(spec, f"module {module_name!r} has no attribute {attr_name!r}")
    try:
        return _make_plugin(getattr(module, attr_name))
    except _PluginProblem as exc:
        raise PluginSpecError(spec, str(exc)) from exc


def discover_plugins(
    extra_specs: tuple[str, ...] = (),
    on_warning: Callable[[str], None] | None = None,
) -> list[RulePlugin]:
    """Discover installed `py_lint.plugins` entry points plus explicit `module:attr` specs.

    Entry points that fail to load are reported through `on_warning` (default: logger).
    Explicit specs that fail raise PluginSpecError.
    """
    warn: Callable[[str], None] = logger.warning if on_warning is None else on_warning
    by_name: dict[str, RulePlugin] = {}

    for ep in importlib.metadata.entry_points(group=PLUGIN_GROUP):
        try:
            loaded: object = ep.load()
        except (ImportError, AttributeError, TypeError, ValueError, SyntaxError) as exc:
            warn(f"Failed to load plugin {ep.name!r}: {exc}")
            continue
        try:
            plugin: RulePlugin = _make_plugin(loaded)
        except _PluginProblem as exc:
            warn(f"Plugin {ep.name!r} skipped: {exc}")
            continue
        by_name[plugin.name] = plugin

    for spec in extra_specs:
        plugin = _load_spec(spec)
        by_name[plugin.name] = plugin

    return [by_name[name] for name in sorted(by_name)]
