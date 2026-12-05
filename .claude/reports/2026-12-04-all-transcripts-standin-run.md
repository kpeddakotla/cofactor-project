# Report: all 9 transcripts with a hand-written stand-in model

- **Date:** 2026-12-04

## Summary
All 9 transcripts (11 encounters) ran through the real pipeline code. The four model responses were written by the assistant, with no planted errors and no pipeline changes during the run.

**This measures the code, not model quality.** The author of the answers knows the code's rules; the validation stand-in marked everything supported; line numbers were looked up from quotes; speaker turns in unlabelled files were marked only around some quotes; redaction was off.

## Results
| Measure | Result |
|---|---|
| Facts passing code grounding | 203 of 207 |
| Narrative sentences kept | 80 of 83 |
| Verified narrative facts absent from the note body | 10 (6 lost with a removed sentence, 4 never cited by the writer) |
| Facts with unclear speaker | 66 (mostly an artefact of the partial turn marking) |
| Must-capture recall (encounters 3, 4) | 13/13, 10/11 |

### The 4 rejections
| Fact | Reason | Verdict |
|---|---|---|
| "two tablets" of ibuprofen | number not in quote | correct: the quote did not include it |
| quote containing a speaker label | quote not found | correct: author error |
| "about one energy drink a day" (quote: "once a day") | number not in quote | false rejection |
| "the three words" (quote lists them) | number not in quote | false rejection |

## Findings
1. **Verified facts can silently vanish from the note.** Narrative facts appear only through sentences. If the writer skips one, nothing reports it; if a sentence is removed, its other facts go with it.
2. **"Who said this could not be determined" becomes a wall of text** on unlabelled transcripts.
3. **Normal findings appear as a Diagnosis** with a suggested code, and "Possible: Likely ..." doubles up.
4. **Medications and Allergies print after the family and social history paragraphs.**
5. **A bad encounter split works as designed** (first attempt used stale line numbers): nothing crossed between patients and the unassigned lines were flagged. The warning listed every line id and should use ranges.
6. **Headers** are mostly "Not stated"; a medical student can appear as the clinician.
7. `scripts/evaluate.py` crashed on a JSON file that was not a note (fixed).

## Next steps
Fix 1 to 4 (general rules, not specific to these files). Leave the strict number check as is. Rerun with a real model to measure extraction, turn marking and validation.
