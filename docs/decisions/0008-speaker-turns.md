# ADR 0008: Speaker turns within a line, marked by the LLM and applied by code

- **Status:** accepted
- **Date:** 2026-12-04
- **Amends:** [ADR 0006](0006-four-phase-pipeline.md) (what the prepare phase returns)

## Context
Prepare originally gave one speaker role per line. Several transcripts have no labels or punctuation, so one line often holds two people. In `encounter_4`: "...whether or not this could be a type of cancer god i didn't expect that god i'm only 47." The first half is the doctor and the second is the patient. One role per line misattributes one of them, and nothing downstream could notice. In medical notes, a clinician's question or suggestion recorded as the patient's report is a serious error.

## Options
| Option | Verdict |
|---|---|
| Code rules (cue words, question phrasing) | Rejected: unreliable without punctuation, and tuned to particular transcripts |
| LLM rewrites the transcript as dialogue | Rejected: it can silently fix or drop words; one slip in a long file invalidates the whole rewrite; high output cost |
| **LLM marks where each turn starts** | Chosen |
| Speaker separation from audio | Best at the source, but only text is provided. Future work |

## Decision
- **Prepare** (now medium effort) returns markers: line id, the turn's first few words copied exactly, and a role (including `unclear`).
- **Code** finds each marker in its line, in order, and records character offsets. The text is never edited. A marker that can't be found leaves the whole line `unclear`.
- **Later phases** see `[role]` tags inside lines. Line ids are unchanged, so quotes, visit boundaries and mis-transcription flags are unaffected.
- **Who said a fact** is computed by code from the quote's position (for example `clinician then patient`). The extractor no longer claims it.
- **The validator** receives each quote with its role tags.
- **Unclear speakers** are listed under "Items to Verify Before Signing".

## Consequences
- **Good:** mixed lines are separated without any transcript-specific rules, and a bad marker only affects its own line.
- **Cost:** a longer prepare response.
- **Limits:** the model still decides where turns change. Code guarantees the text is unaltered, not that every boundary is right. Overlapping, unpunctuated speech can be ambiguous even to a person. A new visit starting mid-line is still not handled.
- **To measure:** compare turn markers with a hand-labelled excerpt of `encounter_4`.
