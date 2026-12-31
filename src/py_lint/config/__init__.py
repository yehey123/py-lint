"""Configuration loading and rule severity resolution for py-lint."""

from __future__ import annotations

from py_lint.config.globs import matches_any_glob
from py_lint.config.loader import ConfigError, config_for_file, load_config
from py_lint.config.model import (
    DEFAULT_ERROR_RULES,
    DEFAULT_RUFF_RULES,
    DEFAULT_WARNING_RULES,
    Config,
    LayerRule,
)

__all__ = [
    "DEFAULT_ERROR_RULES",
    "DEFAULT_RUFF_RULES",
    "DEFAULT_WARNING_RULES",
    "Config",
    "ConfigError",
    "LayerRule",
    "config_for_file",
    "load_config",
    "matches_any_glob",
]
