# ADR 0009: Reversible PHI redaction before any model call

- **Status:** accepted
- **Date:** 2026-12-04

## Context
Transcripts contain protected health information (PHI). The pipeline sends text to an external model API. A signed medical record legitimately names the patient, so the identifiers must be kept out of the model call without being lost from the note.

## Options
| Option | Verdict |
|---|---|
| Ask the LLM to find identifiers | Rejected: the PHI has already left the machine by then |
| Patterns only | Catches phone numbers and dates but no names |
| Permanently strip identifiers | The note becomes useless as a medical record |
| **Local patterns + local NER, reversible placeholders** | Chosen |

## Decision
- After normalization, code replaces identifiers with placeholders such as `[NAME_A]`. Structured identifiers (email, URL, SSN, phone, IP, record numbers, calendar dates, ZIP, ages over 89) use patterns; names and places use spaCy `en_core_web_lg`, which runs locally.
- Prompts, model responses and the on-disk cache contain placeholders only. The mapping is held in memory and never written.
- The note is restored locally. `--deidentified-output` keeps the placeholders instead.
- **Fails closed:** if the NER model is missing, nothing is sent.
- On by default whenever text leaves the machine: the Anthropic provider and Ollama `:cloud` models. Off for local Ollama models.

## Consequences
- **Good:** much less PHI leaves the machine, and grounding works unchanged because it runs on the same redacted text.
- **Misses (measured on the sample transcripts):** in `encounter_5`, a child's name mis-transcribed in lowercase ("ramish", "rames", "Rish", "Ry") is **not** redacted.
- **Over-redaction:** "Morphine" (`encounter_3`) and "Gardil" (`encounter_1`) are treated as names or places, so the model cannot reason about them; public figures in the mental status exam (`encounter_10`) are hidden too.
- Relative times ("last week", "tomorrow") are kept because the note depends on them.
- **This is risk reduction, not de-identification.** See [compliance.md](../compliance.md).
- **Next:** add a second local detector (for example a local LLM through Ollama, or a clinical de-identification model) and measure recall on labelled data.
