"""Loading py-lint configuration from pyproject.toml files."""

from __future__ import annotations

import tomllib
from dataclasses import replace
from pathlib import Path

from py_lint.config.model import Config
from py_lint.config.parsing import (
    ConfigOverrides,
    _parse_scalar_overrides,
    _parse_severity_overrides,
)


def _find_pyproject(start: Path) -> Path | None:
    current: Path = start.resolve()
    if current.is_file():
        current = current.parent
    for candidate_dir in (current, *current.parents):
        candidate: Path = candidate_dir / "pyproject.toml"
        if candidate.is_file():
            return candidate
    return None


def load_config(start: Path) -> Config:
    """Walk start and its parents for pyproject.toml and load [tool.py-lint]."""
    pyproject: Path | None = _find_pyproject(start)
    if pyproject is None:
        return Config()
    base: Config = replace(Config(), project_root=pyproject.parent)

    with pyproject.open("rb") as fh:
        data: dict[str, object] = tomllib.load(fh)

    tool_section: object = data.get("tool")
    if not isinstance(tool_section, dict):
        return base
    raw: object = tool_section.get("py-lint")
    if not isinstance(raw, dict):
        return base

    updates: ConfigOverrides = {**_parse_severity_overrides(raw), **_parse_scalar_overrides(raw)}
    return replace(base, **updates)


class ConfigError(ValueError):
    """Invalid [tool.py-lint] config of a project other than the root project."""

    def __init__(self, pyproject: Path, reason: str) -> None:
        super().__init__(f"{pyproject}: {reason}")


def config_for_file(path: Path, config: Config) -> Config:
    """Return the config of the project that owns path (loaded when it is not config's project)."""
    pyproject: Path | None = _find_pyproject(path)
    owner: Path | None = pyproject.parent if pyproject is not None else None
    if owner == config.project_root:
        return config
    try:
        return load_config(path)
    except (OSError, ValueError) as exc:
        raise ConfigError(pyproject or path, str(exc)) from exc
