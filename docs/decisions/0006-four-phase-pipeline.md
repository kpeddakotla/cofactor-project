# ADR 0006: Prepare, extract, write, validate

- **Status:** accepted
- **Date:** 2026-12-04
- **Supersedes:** [ADR 0005](0005-two-llm-calls.md)
- **Amended by:** [ADR 0008](0008-speaker-turns.md): prepare marks speaker turns within lines, at medium effort

## Context
ADR 0005 combined splitting, extraction and writing in a single call. That saved calls, but it had two costs:
- The writer could see the raw transcript, so its isolation rested on the checks downstream.
- The model had to do every job at once on messy input: unlabelled speakers, wrong labels, several visits in one file.

A clean, labelled base makes every later phase more complete.

## Decision
There are four LLM phases per transcript file, with every encounter handled as a separate section of each call:

| Phase | Model | Sees | Returns |
|---|---|---|---|
| 1. Prepare | main, low effort | the numbered transcript | a role per line, encounter boundaries with header fields, suspected mis-transcriptions |
| 2. Extract | main | the transcript with roles, one block per encounter | facts with exact quotes, and contradictions |
| 3. Write | main | **verified narrative facts only** | S/O/A sentences that cite facts |
| 4. Validate (optional, on by default) | `claude-haiku-5-5` | each sentence plus only its own quotes | supported / unsupported / contradicted |

Code runs between the phases:
- It applies the prepare labels and validates the split and the flags.
- It grounds the facts, then the sentences ([ADR 0004](0004-grounding-at-every-stage.md)).
- It prints the safety-critical fields itself and builds the review list.

**The prepare phase never rewrites the transcript.** It returns labels keyed to line ids, and code attaches them to the original text. All grounding still runs against what was actually transcribed. If the model rewrote the text (fixing words, adding punctuation, dropping garbled parts), later checks would compare LLM output against LLM output, and a guess such as "sofa" → "sulfa" would become an unflagged fact. Suspected mis-transcriptions are kept as hints, and the raw word is always shown to the clinician.

## Consequences
- **Good:**
  - Each phase has one job, and later phases get a labelled, split base.
  - The writer is isolated from the transcript again.
  - Encounters stay separate in every call.
- **Calls:** 4 per file (3 with `--no-validate`), 36 for this dataset. That's fewer than the original 42, and it adds the prepare phase.
- **Validator on Haiku:** cheap and suited to a narrow yes/no task, but a weaker reader than Sonnet. The model is configurable through `SCRIBE_VERIFY_MODEL`. Haiku has no server-side refusal fallback, so the fallback is sent to the main model only.
- **Optional validation:** skipping it is recorded in each note's verify list.
- **Failures:**
  - If prepare or extract fails, the whole file is lost and reported.
  - If write fails, the file is lost too.
  - If validate fails, the notes are kept and every sentence is flagged as unchecked.
