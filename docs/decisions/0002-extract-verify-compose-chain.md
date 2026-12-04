# ADR 0002: Extract → verify → compose chain instead of a single prompt

- **Status:** accepted; call structure amended by [ADR 0006](0006-four-phase-pipeline.md) (prepare, extract, write, validate)
- **Date:** 2026-12-04

## Context
A single prompt from transcript to note produces fluent prose that can't be checked. It also fills empty SOAP sections with plausible content, and it can't tell where one encounter ends and the next begins. The data has all of these problems: `encounter_1` contains three visits, `encounter_3` stops before the exam, and several transcripts have ASR errors.

## Decision
The pipeline runs in stages:
1. Normalize (code)
2. Segment (LLM, validated by code)
3. Extract atomic facts, each with a verbatim quote and utterance IDs (LLM)
4. **Verify the quotes against the transcript (code)**
5. Compose the note from verified facts only (LLM)
6. Run safety and format checks and render the note (code)

## Consequences
- **Good:**
  - Hallucinated facts are dropped mechanically.
  - Every sentence can be traced to the transcript.
  - Failures can be traced to a single stage.
  - Each stage can be tested on its own.
- **Cost:** about 3 LLM calls per encounter, which is trivial at this scale. The pipeline also has more code than a single prompt would.
- **Known gap:** the check confirms that a quote *exists*, not that it was *interpreted* correctly. The LLM judge and the critical-fact recall eval cover that partly.
