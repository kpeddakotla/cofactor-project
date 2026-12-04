# ADR 0004: Ground every LLM output against the transcript, at every stage

- **Status:** accepted
- **Date:** 2026-12-04
- **Extends:** [ADR 0002](0002-extract-verify-compose-chain.md)

## Context
Each LLM hop is a chance to hallucinate or misread. In a chain, errors compound: a later stage trusts an earlier stage's output. In medical documentation, one invented vital sign, flipped negation ("denies chest pain" → "chest pain"), swapped side, or wrong dose can harm a patient.

ADR 0002 checks extracted quotes, but it leaves two gaps:
1. **Misreading a real quote.** The quote exists but the fact misstates it (negation, attribution, laterality, dose).
2. **Drift when writing the note.** The writing LLM paraphrases verified facts, and nothing checks the prose it produces.

## Decision
**The LLM proposes, code decides.** Every LLM output is checked against the *original transcript*, never only against a previous LLM's output, so errors cannot stack up across stages.

| Stage | Guard |
|---|---|
| Segment | The LLM returns **only utterance indices**, never text, so it cannot invent content. Code checks that segments are contiguous, don't overlap and cover every utterance. |
| Extract | (1) The quote must appear in the cited utterances **exactly**, after normalizing case, punctuation and whitespace; no loose fuzzy match. (2) **Fact-vs-quote check in code:** every number, unit, dose, drug or allergen name and laterality word in the fact must appear in the quote. (3) **Negation agreement:** negation cues in the quote ("no", "denies", "never", "not") must agree with the fact's `assertion` (present/absent). Facts that fail are dropped and logged. |
| Compose | (1) **Safety-critical content never passes through the writing LLM.** Allergies with reactions, medications and doses, vitals and test values, and Plan items are rendered by code directly from verified fact fields. (2) The LLM writes only the narrative S/O/A, and **every sentence must cite fact IDs**. (3) **Sentence-vs-facts check in code:** a sentence that brings in a number, drug, allergen or laterality not in its cited facts, or flips a negation, is removed or flagged. |
| Verify | An **independent, narrow LLM check** judges each sentence against only the source quotes of its cited facts. Items are sent in one batched call per note to save cost, and a sentence with no verdict is treated as unverified. It answers `supported / unsupported / contradicted`. It runs with a different prompt and, by default, a different model (`claude-sonnet-5-5`), to reduce correlated errors. `unsupported` and `contradicted` sentences go to **Items to Verify Before Signing**; `contradicted` ones are also removed from the note body. |
| Abstain | "Not documented in this encounter" is the default. Uncertainty is surfaced, never smoothed over. |

**Testing the guards:** adversarial tests send deliberately corrupted output from a FakeLLM through the pipeline. The corruptions are an invented vital, a flipped negation, a swapped side, a changed dose, a family-history fact attributed to the patient, and a sentence citing a fact ID that doesn't exist. Each must be caught.

**Measuring:**
- grounding rate (share of facts with a valid quote and passing the fact/quote checks)
- share of note sentences that are unsupported or contradicted
- critical-fact recall
- facts dropped per stage

These are reported in `docs/eval_results.md`.

## Consequences
- **Good:**
  - Content errors are caught at the stage that made them and can be traced to it.
  - The highest-risk fields never depend on LLM paraphrase.
  - The guards themselves are tested.
- **Cost:**
  - About one extra low-cost LLM call per note for the independent check.
  - More deterministic code.
  - Prose may read slightly more conservatively.
- **Remaining risk:** these checks catch invented content and mechanical errors well, but subtle clinical misinterpretation less reliably. The note is a **draft**: uncertain items are put in front of the clinician, and the clinician's signature is the final safeguard. This is stated in the README limitations.
