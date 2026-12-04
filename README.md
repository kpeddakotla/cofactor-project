# scribe: ambient-scribe transcripts → verifiable SOAP notes

> **Why this exists:** [docs/proposal.md](docs/proposal.md) covers the problem, what goes wrong with a naive scribe, and how this pipeline addresses it.
> **Requirements checklist:** [docs/assignment/README.md](docs/assignment/README.md)
> **Sections 2–3 (RAG and agentic design):** [docs/design/sections_2_3.md](docs/design/sections_2_3.md)

## Quickstart
```
python -m venv .venv
.venv\Scripts\activate        # Windows  (source .venv/bin/activate on macOS/Linux)
pip install -e ".[dev]"
copy .env.example .env        # then set ANTHROPIC_API_KEY
python -m scribe run data/raw/transcripts --out outputs/
```
The generated notes are committed in [outputs/](outputs/), so you can read them without an API key.

## Pipeline at a glance
TODO (diagram and stage descriptions; see ADR 0002)

## Design decisions
- [ADR 0001: Anthropic SDK with Pydantic schemas](docs/decisions/0001-llm-provider-and-sdk.md)
- [ADR 0002: Extract → verify → compose chain](docs/decisions/0002-extract-verify-compose-chain.md)
- [ADR 0003: Output format mirrors the example SOAP note](docs/decisions/0003-output-format.md)
- [ADR 0004: Ground every LLM output against the transcript, at every stage](docs/decisions/0004-grounding-at-every-stage.md)

## What's better done without an LLM
TODO

## Prompt engineering
TODO (prompts live in [prompts/](prompts/))

## Data findings
TODO (summary of the transcript quirks; see the plan)

## Evaluation
TODO (see [docs/eval_results.md](docs/eval_results.md))

## Test / lint
```
pytest                    # unit and integration tests, no network
pytest -m live            # real API calls (needs a key)
ruff check . && ruff format --check .
```

## Limitations and future work
TODO
