"""Glob matching helpers for py-lint configuration."""

from __future__ import annotations

from pathlib import Path, PurePosixPath


def _expand_glob_variants(pattern: str) -> list[str]:
    variants: list[str] = [pattern]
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
    posix_path: PurePosixPath = PurePosixPath(path.as_posix())
    for pattern in globs:
        if any(posix_path.match(variant) for variant in _expand_glob_variants(pattern)):
            return True
    return False
