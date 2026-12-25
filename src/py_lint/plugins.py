"""Plugin contract and entry-point discovery for py-lint rule packs."""

from __future__ import annotations

import ast
import importlib
import importlib.metadata
import inspect
import logging
from pathlib import Path
from typing import Protocol, runtime_checkable

from py_lint.config import Config, LayerRule
from py_lint.models import Finding

logger = logging.getLogger(__name__)

API_VERSION = 1
PLUGIN_GROUP = "py_lint.plugins"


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


def _instantiate_and_validate(obj: object, label: str) -> RulePlugin | None:
    if inspect.isclass(obj):
        obj = obj()
    if not isinstance(obj, RulePlugin):
        logger.warning("Plugin %r does not satisfy RulePlugin protocol — skipped", label)
        return None
    if obj.api_version != API_VERSION:
        logger.warning(
            "Plugin %r has api_version=%r, core requires %d — skipped",
            label,
            obj.api_version,
            API_VERSION,
        )
        return None
    return obj


def _load_spec(spec: str) -> RulePlugin | None:
    """Load a plugin from a `module:attr` specification."""
    module_name, sep, attr_name = spec.partition(":")
    if not sep or not module_name or not attr_name:
        raise ValueError(f"Invalid plugin spec {spec!r}; expected `module:ClassName`")
    module = importlib.import_module(module_name)
    obj: object = getattr(module, attr_name)
    plugin = _instantiate_and_validate(obj, spec)
    if plugin is None:
        raise ValueError(f"Plugin {spec!r} does not satisfy RulePlugin v{API_VERSION}")
    return plugin


def discover_plugins(extra_specs: tuple[str, ...] = ()) -> list[RulePlugin]:
    """Discover installed `py_lint.plugins` entry points plus explicit `module:attr` specs."""
    by_name: dict[str, RulePlugin] = {}

    for ep in importlib.metadata.entry_points(group=PLUGIN_GROUP):
        try:
            loaded = ep.load()
        except (ImportError, AttributeError, TypeError, ValueError) as exc:
            logger.warning("Failed to load plugin %r: %s", ep.name, exc)
            continue
        plugin = _instantiate_and_validate(loaded, ep.name)
        if plugin is not None:
            by_name[plugin.name] = plugin

    for spec in extra_specs:
        plugin = _load_spec(spec)
        if plugin is not None:
            by_name[plugin.name] = plugin

    return [by_name[name] for name in sorted(by_name)]
