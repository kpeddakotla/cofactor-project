# Architecture

```mermaid
flowchart TD
    T[transcript .txt] --> N[Normalize: number utterances, text never changed afterwards]
    N --> X["Redact PHI locally (placeholders)"]
    X --> P1["1. Prepare (LLM)<br/>speaker turns, encounter split, header fields, ASR flags"]
    P1 --> C1[Code: apply speaker turns, validate split, drop flags not found in their line]
    C1 --> P2["2. Extract (LLM)<br/>facts with exact quotes, one block per encounter"]
    P2 --> G1[Code: ground facts against the encounter's own lines]
    G1 --> P3["3. Write (LLM)<br/>narrative S/O/A from verified narrative facts only"]
    G1 -- "medications, allergies, vitals, tests, plan" --> R
    P3 --> G2[Code: ground sentences against their cited facts]
    G2 --> P4["4. Validate (Haiku, optional)<br/>meaning of each fact and sentence vs its quotes"]
    P4 --> R[Code: review list, render example-format note + JSON]
```

| Module | Role |
|---|---|
| `normalize.py` | split the raw text into numbered utterances; render them for prompts |
| `redact.py` | reversible PHI redaction before model calls; restore in the final note |
| `stages.py` | the four LLM phases and the checks on their direct output |
| `grounding.py` | generic checks: exact quotes, numbers, citations (no vocabulary lists) |
| `review.py` | "Items to Verify Before Signing" |
| `render.py` | header and note in the example layout; prints verified facts no sentence carries |
| `pipeline.py` | wires the phases per file; one failing file does not stop the batch |
| `llm.py` | backends with structured output, shared disk cache and usage totals: Anthropic (real) and Ollama (local stand-in for development) |
| `config.py` / `cli.py` | settings from `.env`; `python -m scribe run` |

Calls per transcript file: 4 (3 with `--no-validate`). Each encounter is a separate block inside each call. Decisions: [ADR 0004](../decisions/0004-grounding-at-every-stage.md), [ADR 0006](../decisions/0006-four-phase-pipeline.md).
