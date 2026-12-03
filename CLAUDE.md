# Project guide

Take-home project, Python (src layout, package `app`, pytest, ruff).

## Layout
- `src/` application code
- `tests/` unit / integration / e2e, shared `fixtures/` and `helpers/`
- `docs/` architecture, decisions (ADRs), api, assignment (original prompt + requirements)
- `scripts/` dev and utility scripts
- `data/` raw (never edited) and processed inputs
- `.claude/` plans, reports, notes

## Conventions
- Write a plan in `.claude/plans/` before non-trivial work.
- Put test/review output in `.claude/reports/`.
- Record significant design choices as ADRs in `docs/decisions/`.

## Commands
- Install: `pip install -e ".[dev]"`
- Test: `pytest` (markers: integration, e2e); lint: `ruff check . && ruff format --check .`
- Run: TODO
