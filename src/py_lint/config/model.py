"""Config dataclasses and default rule severities for py-lint."""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

from py_lint.models import Severity

DEFAULT_RUFF_RULES: str = "ANN0,ANN2,PTH,UP031,UP032,PGH003,PT009,PT027,S108,B,SIM,ASYNC,DTZ,PERF"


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
        "SIZE002",
        "LAY001",
        "TYPE002",
        "TYPE003",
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
    max_file_functions: int = 10
    max_test_file_lines: int = 500
    size_exceptions: tuple[str, ...] = ()
    layout: str | None = None
    layout_exceptions: tuple[str, ...] = ()
    strict_types: bool = False
    size_limits: bool = False
    project_root: Path | None = None

    def severity_for(self, rule: str) -> Severity | None:
        """Return the configured Severity for a rule, or None if disabled."""
        rule_upper: str = rule.upper()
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
        merged_errors: frozenset[str] = self.error_rules | error_rules
        merged_warnings: frozenset[str] = self.warning_rules | warning_rules
        merged_layers: tuple[LayerRule, ...] = (
            self.layers if self.has_custom_layers else (*self.layers, *layers)
        )
        return replace(
            self,
            error_rules=merged_errors,
            warning_rules=merged_warnings,
            layers=merged_layers,
        )
