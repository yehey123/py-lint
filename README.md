# py-lint

Framework-agnostic Python quality gate (cognitive complexity, readability, async/time safety, SOLID boundaries, inline suppressions, tool-artifact hygiene, and `ruff` orchestration) with an `importlib.metadata` plugin architecture (`py_lint.plugins`).

Works across **4 surfaces** from one engine:
1. **Claude Code** `PostToolUse` hook (`hooks/claude/settings-snippet.json`)
2. **Antigravity (`agy`)** `PostToolUse` plugin hook (`hooks/agy/`)
3. **pre-commit** (`.pre-commit-hooks.yaml`)
4. **Reusable GitHub Action** (`action.yml` & `.github/workflows/python-gate.yml`)

## Plugin Ecosystem
Install only the framework rule packs your repo needs — `py-lint` discovers them automatically via the `py_lint.plugins` entry-point group (or `--plugin module:ClassName`):
- `py-lint-acid` — SQLAlchemy, Alembic, Postgres, SQLite ACID & FastAPI web-DB boundary rules (`ACID001–009`, `SOLID002–003`)
- `py-lint-pydantic` — Pydantic v2 hygiene rules (`PYD001–006`)
- Custom convention packs — implement `py_lint.plugins.RulePlugin` (`API_VERSION = 1`)

## Quickstart
```bash
pip install -e .
py-lint check src tests
py-lint check src --diff origin/main --format github
py-lint check src --format sarif --output py-lint.sarif
py-lint check --staged                      # only findings on staged lines (git diff --cached)
```

`--staged` cannot be combined with `--diff`. It works from a subfolder, in a linked worktree and
in a repository without commits. Only added lines are checked; a staged file is read from disk,
so unstaged edits above a staged line can shift its number and make a finding missed or wrong.
Plugin load failures exit 2 with `py-lint plugin error: <spec>: <reason>`.

## Commit hook with plugins
```sh
#!/bin/sh
exec py-lint check --staged --plugin py_lint_acid:AcidPlugin --plugin py_lint_pydantic:PydanticPlugin
```
Save as `.git/hooks/pre-commit` (or your `core.hooksPath`) and make it executable.

## Reusable GitHub Action
```yaml
jobs:
  python-gate:
    uses: yehey123/py-lint/.github/workflows/python-gate.yml@main
    with:
      paths: "backend/src scripts"
      plugins: "git+https://github.com/yehey123/py-lint-acid.git@main git+https://github.com/yehey123/py-lint-pydantic.git@main"
      mode: "diff"
```

## Inline Suppression
```python
# py-lint: ignore[READ002] -- intentional best-effort fallback on optional cache
```
Bare `# py-lint: ignore` without `[RULES]` and `-- reason` is rejected (`SUPP001`).

## Core Rules
- **Errors:** `HYG001`, `SUPP001`, `TYPE001`, `TEST001`, `READ002`, `ASYNC001–003`, `TIME001`, `SOLID001` (configurable layers), `SOLID004`, `SIZE001` (file length) and `SIZE002` (module-level functions per file), both off unless `size_limits = true`, `LAY001` (src layout, off unless `layout = "src"`), `TYPE002` and `TYPE003` (strict types, off unless `strict_types = true`), `DOC001` (no docstrings or bare string statements) and `TYPE004` (constants must be `Final`), plus `ruff` check + format.
- **Warnings:** `READ001` (cognitive complexity + budgets), `SOLID005`, `SOLID006`.
- `DOC001` and `TYPE004` are always on: they cannot be disabled, demoted or ignored inline.

## File Size and Layout
```toml
[tool.py-lint]
size_limits = false           # turns on SIZE001 and SIZE002
max_file_lines = 400          # SIZE001 limit for source files
max_test_file_lines = 500     # SIZE001 limit for test files
max_file_functions = 10       # SIZE002 limit for module-level functions (methods excluded)
size_exceptions = []          # exact project-relative paths, no globs
layout = "src"                # enables LAY001
layout_exceptions = []        # exact files, or folders ending in "/"
strict_types = false          # TYPE002 (every declaration typed) and TYPE003 (no `Any`)
```
- `size_exceptions` covers both SIZE001 and SIZE002; a listed file gets a warning only when it is within every limit that applies.
- `SIZE002` counts module-level functions (sync and async, also below a module-level `if` or `try`; an `@overload` group counts once). Methods, nested functions and test or migration files are not counted.
- `strict_types = true` turns on two errors. `TYPE002` flags every declaration without a type hint: module and class constants, locals, nested function locals, and `self.x` attributes (once per class), with a hint written as `name: <type> = ...`. Parameters, `global`/`nonlocal` names, loop, `with` and `except` targets, tuple unpacking, dunder names, `_`, `TypeVar`/`NewType`-style factories and Enum/Flag members are skipped. `TYPE003` flags every `Any` imported from `typing` or `typing_extensions` and every `typing.Any` attribute use. Migration files are exempt; test files are not.
- `SIZE001` counts lines like `wc -l` (plus a last line without newline). Split the file into modules; inline ignores do not apply. A listed exception that is already within its limit gets a warning to remove it.
- `LAY001` requires .py files under `src/<package>/` or `tests/` (root `conftest.py` is allowed), and a folder at or below `src/<package>/` with .py files needs an `__init__.py` (reported once per folder).
