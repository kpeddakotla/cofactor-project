# ADR 0007: Generic grounding — structural checks in code, meaning checks by the validator

- **Status:** accepted
- **Date:** 2026-12-04
- **Amends:** [ADR 0004](0004-grounding-at-every-stage.md)

## Context
The first version of ADR 0004 checked meaning in code with hand-written word lists: a few drug and allergen names, family-relation words, left/right, negation cues, and a table of allergy-to-drug conflicts. Those lists were tuned to the 9 transcripts we have. On a new transcript they fail in both directions:
- They miss errors: "lisinopril", "auntie", "contralateral" and "nil by mouth" are not on any list.
- They reject correct facts: "the patient has no fever **but** has a cough" contains a negation word.

The system has to work on transcripts we have never seen.

## Decision
Code keeps only checks that hold for any transcript, in any specialty:

| Check (code) | Why it is generic |
|---|---|
| The quote appears exactly in the cited lines of its own encounter | String matching |
| Numbers in a fact or sentence also appear in its source (digits or spelled out) | Numbers are language-level, not vocabulary |
| A flagged mis-transcription actually occurs in its quote | String matching |
| Fact ids are unique; sentences cite existing facts only | Structure |
| Sentences never restate medications, allergies, vitals, test results or plan items; code prints those | Structure |
| The encounter split covers every line, in order | Structure |

Every check on **meaning** moves to the validator: negation, who a statement is about, certainty, side, body part, drug, dose and timing. The validator now judges **facts as well as sentences**, each against only its own quotes. Each fact is sent with how it is recorded (for example "absent: denied or negative" or "about a relative, not the patient"), so a wrong label is caught as well as wrong text. It is still one call per file.
- A **contradicted fact** is removed, along with every sentence citing it. A removed safety-critical fact is listed in "Items to Verify".
- An **unsupported fact** is kept but flagged.
- An **unsupported or contradicted sentence** is removed from the note body and listed for review. An experiment showed that flagging alone left an invented "examination was unremarkable" in the Objective section.

Allergy-versus-treatment conflicts come from the extract phase, which is asked to report them as contradictions. They are shown to the clinician as flags and never change the note body.

## Consequences
- **Good:**
  - No vocabulary tied to this dataset.
  - Code checks cannot be gamed by unfamiliar words.
  - Meaning errors on safety-critical facts are now caught before code prints them.
- **Cost:** a larger validation call, since every fact is now an item.
- **Weaker without validation:** with `--no-validate`, only the structural and numeric checks run. Each note says so explicitly.
- **Trust in the validator:** meaning checks now depend on it, and it is a smaller model. The tests plant a flipped negation, an invented side, a wrong drug and a relative's history recorded as the patient's, and check that a contradicting validator removes each one. Real-world accuracy has to be measured in the evaluation.
- **Future:** where vocabulary does matter (drug classes for allergy conflicts, coding), use a real terminology service such as RxNorm or UMLS, as in the Section 2 design, rather than a hand-written list.
