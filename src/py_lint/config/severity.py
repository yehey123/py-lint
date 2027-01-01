from __future__ import annotations

from py_lint.config.parsing import _as_str_tuple
from py_lint.models import LOCKED_RULES


def read_rule_names(
    raw: dict[str, object],
    field_name: str,
    *,
    reject_locked: bool,
) -> frozenset[str]:
    if field_name not in raw:
        return frozenset()
    names: list[str] = []
    for rule in _as_str_tuple(raw[field_name], field_name):
        upper: str = rule.upper()
        if reject_locked and upper in LOCKED_RULES:
            raise ValueError(
                f"[tool.py-lint].{field_name} cannot list {upper}; this rule is mandatory"
            )
        names.append(upper)
    return frozenset(names)


def parse_severity_overrides(
    raw: dict[str, object],
) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    promoted: frozenset[str] = read_rule_names(raw, "promote_to_error", reject_locked=False)
    demoted: frozenset[str] = read_rule_names(raw, "demote_to_warning", reject_locked=True)
    disabled: frozenset[str] = read_rule_names(raw, "disable", reject_locked=True)
    return promoted, demoted, disabled
