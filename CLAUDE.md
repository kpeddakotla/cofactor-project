# Project guide

Cofactor AI MLE take-home: a transcript → SOAP-note pipeline (`src/scribe`), plus design docs for RAG and agentic EMR systems. Python, src layout, pytest, ruff, Anthropic SDK.
Why: docs/proposal.md. Plan: .claude/plans/2026-12-04-soap-pipeline.md. Requirements: docs/assignment/README.md.

## Layout
- `src/` application code
- `tests/` unit / integration / e2e, shared `fixtures/` and `helpers/`
- `prompts/` one file per model phase
- `docs/` proposal, architecture, decisions (ADRs), compliance, design (Sections 2-3), assignment checklist
- `scripts/` evaluation
- `data/` raw transcripts (never edited) and gold lists
- `outputs/` committed notes from the real model; `outputs-local/` and `experiments/` are ignored
- `.claude/` plans, reports, notes

## Conventions
- Write a plan in `.claude/plans/` before non-trivial work.
- Put test/review output in `.claude/reports/`.
- Record significant design choices as ADRs in `docs/decisions/`.

## Commands
- Install: `pip install -e ".[dev]"`
- Test: `pytest` (markers: integration, e2e); lint: `ruff check . && ruff format --check .`
- Run: `python -m scribe run data/raw/transcripts --out outputs/` (needs `ANTHROPIC_API_KEY` in `.env`)
- Live API test: `pytest -m live` (tests/e2e/test_live.py; skipped by default and without a key)
- Local model without a key: `--provider ollama` (writes to `outputs-local/`, not committed; dev only)
- Skip validation: `--no-validate`; models via `SCRIBE_MODEL` / `SCRIBE_VERIFY_MODEL` in `.env`

## Project rules
- Output notes must match the layout of the example SOAP note (ADR 0003). Extras go inside that structure.
- LLM phases: prepare (labels only, never rewrites the transcript), extract, write (verified facts only), validate (optional, Haiku). Normalization, grounding, safety rules and rendering are code (ADR 0006).
- Speaker turns: the LLM marks them, code applies them without editing text, and code derives who said each quote (ADR 0008).
- PHI: redaction runs before any external model call and fails closed (ADR 0009, docs/compliance.md). Never claim HIPAA compliance.
- Grounding must stay generic: no word lists tuned to these transcripts. Code checks quotes, numbers and structure; meaning goes to the validator (ADR 0007).
- Never commit the assignment PDFs (they are confidential). The repo must stay private.
- Tests must not hit the network. Use the FakeLLM fixture; real calls are marked `live`.
