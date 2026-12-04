# ADR 0005: Two LLM calls per transcript file

- **Status:** superseded by [ADR 0006](0006-four-phase-pipeline.md)
- **Date:** 2026-12-04
- **Amends:** [ADR 0002](0002-extract-verify-compose-chain.md) and [ADR 0004](0004-grounding-at-every-stage.md)

## Context
The first implementation used one segmentation call per file plus extract, compose and verify calls per encounter: 42 calls for the 9 transcripts. That adds latency, cost and more places to fail.

## Decision
- **Call 1, draft:** one structured response holding the encounter split, each encounter's facts, and narrative sentences that cite those facts.
- **Grounding (code):** facts are checked against their own encounter's lines. Sentences are then checked against the facts that survived, and may not cite safety-critical facts.
- **Call 2, verify:** one call on a different model covering every grounded sentence in the file, each with only its own quotes.

Normalization was never an LLM call; it is code.

## Consequences
- **Good:** 18 calls instead of 42 for this dataset, and the transcript is sent to the main model once rather than once per stage.
- **What still holds:** the code checks and the independent verifier from ADR 0004. A sentence citing a rejected fact is removed.
- **Weaker:** the writer now sees the raw transcript and its own unchecked facts, so isolation depends on the sentence checks and the verifier rather than on withholding input.
- **Weaker:** an invalid split can no longer be retried cheaply. Notes are still produced, grounded within their own ranges, and flagged with any unassigned lines.
- **Weaker:** a failed draft call loses every encounter in that file. A failed verify call keeps the notes and flags every sentence as unchecked.
