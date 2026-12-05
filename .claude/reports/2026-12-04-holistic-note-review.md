# Report: holistic review of all generated notes

- **Date:** 2026-12-04
- **Input:** the 11 notes from the [stand-in run](2026-12-04-all-transcripts-standin-run.md) (9 transcripts)

## Summary
The layout holds up and safety content (allergies, medications, plans) is consistently surfaced. The main weaknesses are verified content dropping out of the note, a review list too long and repetitive to be used, and a Diagnosis line that duplicates or misstates the Assessment.

Review text is 1,012 words against 2,197 words of note (including headers); on `encounter_1_part3` the review list is longer than the note.

## Findings: pipeline behaviour
| # | Trend | Seen in | General fix |
|---|---|---|---|
| 1 | Verified facts missing from the body: skipped by the writer or lost with a removed sentence | part3, 6, 7, 9, 10 | Code appends any verified narrative fact no kept sentence cites |
| 2 | No guaranteed reason for visit | 7, 9, 10 | Code prints the chief complaint first in Subjective |
| 3 | "Who said this could not be determined" is one huge line listing whole facts | part1, part2, part3, 2, 5, 7 | Name only allergies, medications, diagnoses and plans; count the rest; mark inline |
| 4 | Diagnosis repeats the Assessment | 8 of 11 notes | Diagnosis holds a short condition name and code only |
| 5 | Normal results listed as a Diagnosis with a code | 6, 9, 10 | Only abnormal or suspected conditions qualify |
| 6 | "Possible: Probable / Likely / Possible ..." | part1, part2, 2 | One certainty marker |
| 7 | "No vital signs were documented" on every clinical visit | 5 of 5 | State it once in Objective, not as a review item |
| 8 | Negative answers flagged as sensitive ("denies illicit drug use") | part1, 3 | Flag only affirmed sensitive content, plus anything promised confidential |
| 9 | One mis-transcription produces several review items; trivial ones sit beside allergy ones | part1, part3, 4 | Group by term; safety-critical first, the rest on one line |
| 10 | Medications and Allergies print after family and social history | part1, part2, part3, 2, 3 | Order: history of present illness, history, medications, allergies, family, social |
| 11 | A rejected medication leaves no trace in the note body (ibuprofen) | part2 | Print "1 medication could not be verified, see below" on the Medications line |
| 12 | Abnormal screening answers are not highlighted (wrong date) beside a reassuring Assessment | 10 | Needs the model to report it as a contradiction; check with a real model |

## Artefacts of the stand-in (do not fix in code)
- Many unclear speakers: turns were only marked around some quotes.
- Session Location always blank, and the son's date of birth missing in `encounter_5`: the answers left them empty.
- Omissions in exam findings (for example `encounter_9`): the answers were selective. Nothing flagged them, so omission detection is still unproven.
- Repeated "Allergies: ... allergy" wording in `encounter_3`: older answers written before the prompt change.

## Limits of the data
Date of service and session times are absent from every transcript; patient names appear in few. "Not stated in transcript" is correct.

## Not tested
Model extraction quality, speaker-turn accuracy, validator accuracy, omission detection, redaction (off in this run).

## Next steps
1, 2 and 11 (nothing verified or safety-related goes missing), then 3, 7, 8 and 9 (review list), then 4, 5, 6 and 10 (layout). All are rules about fact categories, none depend on the wording of these transcripts.
