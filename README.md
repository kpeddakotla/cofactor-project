# scribe: ambient-scribe transcripts → verifiable SOAP notes

> **Why this exists:** [docs/proposal.md](docs/proposal.md) covers the problem, what goes wrong with a naive scribe, and how this pipeline addresses it.
> **Requirements checklist:** [docs/assignment/README.md](docs/assignment/README.md)
> **Sections 2–3 (RAG and agentic design):** [docs/design/sections_2_3.md](docs/design/sections_2_3.md)

## Run it yourself
**1. Set up** (once; Python 3.10+):
```
python -m venv .venv
.venv\Scripts\activate          # Windows; macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"
python -m spacy download en_core_web_lg   # local model for PHI redaction, about 400 MB
copy .env.example .env          # macOS/Linux: cp .env.example .env
```
**2. Add your key.** Open `.env` and replace `your-api-key-here` with your Anthropic API key. Until you do, the pipeline exits with a clear "ANTHROPIC_API_KEY is not set" message and no calls are made.

**3. Check everything works offline** (no key needed, no cost):
```
pytest
```

**4. Run one transcript first**, then read the result:
```
python -m scribe run data/raw/transcripts/encounter_3.txt
```
This writes `outputs/encounter_3.md` (the SOAP note, with the items to verify below the clinician line) and `outputs/encounter_3.json` (every fact, quote, rejection and metric behind it). The console ends with the call count, tokens and time.

**5. Run everything:**
```
python -m scribe run data/raw/transcripts
```
`encounter_1` contains three visits, so it produces `encounter_1_part1.md` to `_part3.md`.

**Options:**
| Flag | Effect |
|---|---|
| `--out <dir>` | where notes are written (default `outputs/`) |
| `--no-validate` | skip phase 4; 3 calls per file instead of 4, and each note says validation was skipped |
| `--provider ollama` | use a local model instead of Claude; no key needed (see below) |
| `--no-redact` | send identifiers to the model; only for data without PHI or covered by an agreement |
| `--deidentified-output` | keep `[NAME_A]`-style placeholders in the written notes |
| `--no-cache` | ignore cached responses and call the API again (use after editing a prompt only if you want fresh output for unchanged input; edited prompts already miss the cache) |

Responses are cached in `.cache/llm/`, so rerunning the same input costs nothing and gives the same notes. Models can be changed in `.env` with `SCRIBE_MODEL` (default `claude-opus-5-5`) and `SCRIBE_VERIFY_MODEL` (default `claude-haiku-5-5`). The installed `scribe` command is the same as `python -m scribe`.

### Without an API key: run a local model with Ollama
For development only: local models are much weaker than Claude, so use this to exercise the pipeline, not to judge note quality.
```
winget install Ollama.Ollama        # or download from ollama.com; it then runs in the background
ollama pull qwen3:8b                # about 5 GB, one time
python -m scribe run data/raw/transcripts/encounter_3.txt --provider ollama
```
Notes go to `outputs-local/` (not committed), so they never mix with the real ones.

**Cloud models through Ollama** (names ending `:cloud` or `-cloud`) run on remote servers, so PHI redaction switches on automatically. They need `ollama signin` once:
```
ollama signin
ollama pull kimi-k3.1-pro:cloud
$env:SCRIBE_MODEL = "kimi-k3.1-pro:cloud"     # also used for validation
python -m scribe run tests/fixtures/synthetic_visit.txt --provider ollama --out outputs-local/kimi
``` To make Ollama the default, put `SCRIBE_PROVIDER=ollama` in `.env`; `SCRIBE_MODEL` picks another local model (a smaller one such as `qwen3:4b` is faster on a small GPU). Expect minutes per call on a laptop, and more facts rejected by the grounding checks.

**What to look at in a note:** the header, narrative S/O/A, code-printed medications, allergies, vitals and Plan, and, below the clinician line, the numbered "Items to Verify Before Signing". The JSON's `rejections` list explains anything that was left out.

## Privacy
Identifiers are replaced with placeholders **before** any text reaches the Claude API, and restored locally in the finished note. This reduces exposure; it is **not** full de-identification and does not by itself make the system HIPAA compliant. See [docs/compliance.md](docs/compliance.md) for coverage and known gaps.

## Evaluation scripts
```
python scripts/evaluate.py recall outputs              # must-capture statements found in the notes
python scripts/evaluate.py extract encounter_3 --provider ollama   # extraction only: grounding and recall
python scripts/evaluate.py validator                   # does the validation model reject known-wrong claims?
python scripts/evaluate.py validator --provider ollama # the same on a local model
```
Must-capture lists and validator cases are in `data/gold/`. The lists cover encounters 3 and 4 and were written by hand; they are small.

## Pipeline at a glance
Four LLM phases per transcript file (three with `--no-validate`), with code checking each one's output.

| Step | Who | What | Code |
|---|---|---|---|
| Normalize | code | number utterances, keep the original text unchanged | `normalize.py` |
| Redact PHI | local code + NER | identifiers become placeholders before any model call | `redact.py` |
| **1. Prepare** | LLM | where each speaker turn starts (a line can hold several), encounter split and header fields, suspected mis-transcriptions (labels only, no rewriting) | `stages.py` |
| Check labels | code | apply turns (text unchanged), validate the split, drop flags whose word is not in the line | `stages.py` |
| **2. Extract** | LLM | facts with exact quotes, per encounter | `stages.py` |
| Ground facts | code | exact quote in its own lines, numbers match | `grounding.py` |
| **3. Write** | LLM | narrative S/O/A from verified facts only, citing them | `stages.py` |
| Ground sentences | code | cites real facts, no new numbers, never restates safety-critical facts | `grounding.py` |
| **4. Validate** (optional) | smaller LLM (Haiku) | meaning of every fact and sentence vs its quotes: negation, who it is about, side, drug, dose; unproven sentences are removed | `stages.py` |
| Review and render | code | verify list, safety-critical fields, example-format note | `review.py`, `render.py` |

## Reading a note
The note follows the example's layout. Below the clinician line, **Items to Verify Before Signing** lists what needs a human decision. `[verify]` and `[unverified]` mark content in place, and "item(s) could not be verified" in a section means something was left out rather than absent from the visit.

## Design decisions
- [ADR 0001: Anthropic SDK with Pydantic schemas](docs/decisions/0001-llm-provider-and-sdk.md)
- [ADR 0002: Extract → verify → compose chain](docs/decisions/0002-extract-verify-compose-chain.md) (call structure amended by 0006)
- [ADR 0003: Output format mirrors the example SOAP note](docs/decisions/0003-output-format.md)
- [ADR 0004: Ground every LLM output against the transcript, at every stage](docs/decisions/0004-grounding-at-every-stage.md)
- [ADR 0005: Two LLM calls per file](docs/decisions/0005-two-llm-calls.md) (superseded)
- [ADR 0006: Prepare, extract, write, validate](docs/decisions/0006-four-phase-pipeline.md)
- [ADR 0007: Generic grounding: structural checks in code, meaning checks by the validator](docs/decisions/0007-generic-grounding.md)
- [ADR 0008: Speaker turns within a line](docs/decisions/0008-speaker-turns.md)
- [ADR 0009: Reversible PHI redaction](docs/decisions/0009-phi-redaction.md)

## What's better done without an LLM
- **Normalization and checking the prepare labels:** deterministic, and a bad split must never silently lose text.
- **Structural grounding:** exact quote matching, number matching and citation checks cannot hallucinate and need no vocabulary, so they work on any transcript. Meaning is left to the validator ([ADR 0007](docs/decisions/0007-generic-grounding.md)).
- **Medications, allergies, vitals, test results and the Plan:** printed from verified facts, never rewritten by the writing model.
- **Review list and layout:** rules that must behave the same every time.

## Prompt engineering
Prompts are plain files in [prompts/](prompts/), one per LLM phase: [prepare](prompts/prepare.md), [extract](prompts/extract.md), [write](prompts/write.md) and [validate](prompts/validate.md). Each one:
- tells the model exactly how code will check its output (exact quotes, no new numbers, sides or drugs);
- asks for schema-validated structured output, so there is no free-text parsing;
- allows "nothing documented" as an answer instead of rewarding filled-in sections.

The prepare prompt returns labels only and never rewritten text. The write prompt refers to "the patient" unless the transcript itself gives a title, so gender is never guessed from a name. Effort is low for validating and medium for the other phases.

## Data findings
- 9 transcripts were provided (no `encounter_8`).
- `encounter_1` holds three separate visits; `encounter_5` is a complaint, not a patient examination.
- Several files have no speaker labels or punctuation; `encounter_3` labels the patient "Student" and ends before the exam.
- Speech-to-text errors affect safety-critical words ("sofa" for sulfa, "penicellin").

## Evaluation
Per-note metrics (tokens, time, facts dropped, sentences removed) are in each JSON file. Recall and validator checks are in `scripts/evaluate.py`; no results from a real model exist yet, and a rubric score is not built.

## Tests
```
pytest                         # all offline tests (fake LLM, synthetic data); this is what CI runs
pytest tests/unit              # one layer only
pytest -k grounding            # by name
pytest --cov                   # with coverage
pytest -m live                 # one real end-to-end call set (needs the key; a few cents)
ruff check . && ruff format --check .
```
- **Unit tests** cover normalization, every code grounding rule with corrupted inputs (invented or changed numbers, fake quotes, wrong lines), the validator removing planted meaning errors (flipped negation, wrong side, wrong drug, relative's history put on the patient) and every sentence that cites them, each phase's input and output handling, and the API wrapper (cache, refusals, missing key) with the SDK mocked.
- **Integration tests** run the whole pipeline on [a synthetic transcript](tests/fixtures/synthetic_visit.txt) with [a fake LLM](tests/helpers/fake_llm.py) that returns planted errors, and check that each one is caught, that the note keeps the example layout, and that the writer never sees the transcript or safety-critical facts.
- **The live test** is skipped unless you ask for it with `-m live`.

GitHub Actions ([ci.yml](.github/workflows/ci.yml)) runs lint and the offline tests on every push; no key is needed.

## Limitations and future work
- Checks prove a quote exists and catch mechanical errors, not every subtle misreading. Notes are drafts for clinician review.
- Meaning errors (negation, attribution, side, drug) are caught only by the validator, a smaller model; with `--no-validate` only quote, number and structure checks run.
- Allergy-versus-treatment conflicts depend on the extract phase noticing them; a terminology service such as RxNorm would make drug-class checks deterministic.
- ICD-10 codes are model suggestions and are not validated against a code set.
- Speaker turns in unlabelled transcripts are inferred by the model; unmarked text is flagged as unclear, but a wrongly placed boundary may not be noticed. Audio-based speaker separation would be better.
- PHI redaction misses some identifiers (mis-transcribed names in particular) and sometimes hides drug names.
- The omission check is another model judgement; it can miss things too.
- The Ollama backend is for development only; its notes are not representative of Claude's.
- The validator runs on Haiku for cost; it is a weaker reader than the main model.
- The pipeline has not yet been run against the live API, so prompts are untuned. Runs so far used hand-written stand-in responses or a small local model ([reports](.claude/reports/)).
- A fact the writer skips is printed as a plain sentence from the fact, which reads less smoothly.
