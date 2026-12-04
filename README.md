# scribe: ambient-scribe transcripts → verifiable SOAP notes

> **Why this exists:** [docs/proposal.md](docs/proposal.md) covers the problem, what goes wrong with a naive scribe, and how this pipeline addresses it.
> **Requirements checklist:** [docs/assignment/README.md](docs/assignment/README.md)
> **Sections 2–3 (RAG and agentic design):** [docs/design/sections_2_3.md](docs/design/sections_2_3.md)

## Quickstart
```
python -m venv .venv
.venv\Scriptsctivate        # Windows  (source .venv/bin/activate on macOS/Linux)
pip install -e ".[dev]"
copy .env.example .env        # cp on macOS/Linux
```
Open `.env` and set `ANTHROPIC_API_KEY=<your key>` (an empty value or `your-api-key-here` counts as not set). Then:
```
python -m scribe run data/raw/transcripts --out outputs/
python -m scribe run data/raw/transcripts/encounter_3.txt     # a single file
python -m scribe run data/raw/transcripts --no-validate       # skip the validation call
```
Each encounter produces `<name>.md` (the note) and `<name>.json` (facts, quotes, rejections, metrics). Responses are cached in `.cache/`, so reruns are free; `--no-cache` forces fresh calls.

## Pipeline at a glance
Four LLM phases per transcript file (three with `--no-validate`), with code checking each one's output.

| Step | Who | What | Code |
|---|---|---|---|
| Normalize | code | number utterances, keep the original text unchanged | `normalize.py` |
| **1. Prepare** | LLM | speaker role per line, encounter split and header fields, suspected mis-transcriptions (labels only, no rewriting) | `stages.py` |
| Check labels | code | apply roles, validate the split, drop flags whose word is not in the line | `stages.py` |
| **2. Extract** | LLM | facts with exact quotes, per encounter | `stages.py` |
| Ground facts | code | quote, number, unit, side, drug, negation, relative checks | `grounding.py` |
| **3. Write** | LLM | narrative S/O/A from verified facts only, citing them | `stages.py` |
| Ground sentences | code | no sentence may add to its facts or restate safety-critical ones | `grounding.py` |
| **4. Validate** (optional) | smaller LLM (Haiku) | each sentence vs its quotes | `stages.py` |
| Review and render | code | verify list, safety-critical fields, example-format note | `review.py`, `render.py` |

## Design decisions
- [ADR 0001: Anthropic SDK with Pydantic schemas](docs/decisions/0001-llm-provider-and-sdk.md)
- [ADR 0002: Extract → verify → compose chain](docs/decisions/0002-extract-verify-compose-chain.md)
- [ADR 0003: Output format mirrors the example SOAP note](docs/decisions/0003-output-format.md)
- [ADR 0004: Ground every LLM output against the transcript, at every stage](docs/decisions/0004-grounding-at-every-stage.md)
- [ADR 0005: Two LLM calls per file](docs/decisions/0005-two-llm-calls.md) (superseded)
- [ADR 0006: Prepare, extract, write, validate](docs/decisions/0006-four-phase-pipeline.md)

## What's better done without an LLM
- **Normalization, split validation:** deterministic, and a bad split must never silently lose text.
- **Grounding checks:** an exact string and vocabulary check cannot itself hallucinate.
- **Medications, allergies, vitals, test results and the Plan:** printed from verified facts, never rewritten by the writing model.
- **Review list, allergy-conflict check and layout:** rules that must behave the same every time.

## Prompt engineering
Prompts are plain files in [prompts/](prompts/), one per LLM call. Each tells the model how code will check its output (exact quotes, no new numbers), asks for schema-validated structured output, and allows "nothing documented" as an answer. Effort is low for preparing and validating, medium for extracting and writing.

## Data findings
- 9 transcripts were provided (no `encounter_8`).
- `encounter_1` holds three separate visits; `encounter_5` is a complaint, not a patient examination.
- Several files have no speaker labels or punctuation; `encounter_3` labels the patient "Student" and ends before the exam.
- Speech-to-text errors affect safety-critical words ("sofa" for sulfa, "penicellin").

## Evaluation
Per-note metrics (tokens, time, facts dropped, sentences removed) are in each JSON file. The critical-fact recall and rubric evaluation is not built yet.

## Test / lint
```
pytest                    # unit and integration tests, offline with a fake LLM
ruff check . && ruff format --check .
```
GitHub Actions ([ci.yml](.github/workflows/ci.yml)) runs the same on every push; no API key is needed.

## Limitations and future work
- Checks prove a quote exists and catch mechanical errors, not every subtle misreading. Notes are drafts for clinician review.
- The checks are conservative and the drug list is small: expect some false rejections, and an unlisted drug in prose is caught only by the verifier. RxNorm lookup would replace the list.
- Allergy conflict detection covers a few allergen families only.
- ICD-10 codes are model suggestions and are not validated against a code set.
- Speaker attribution in unlabelled transcripts is inferred by the model.
- The pipeline has not yet been run against the live API, so prompts are untuned.
