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
```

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
- **Errors:** `HYG001`, `SUPP001`, `TYPE001`, `TEST001`, `READ002`, `ASYNC001–003`, `TIME001`, `SOLID001` (configurable layers), `SOLID004`, plus `ruff` check + format.
- **Warnings:** `READ001` (cognitive complexity + budgets), `SOLID005`, `SOLID006`.
