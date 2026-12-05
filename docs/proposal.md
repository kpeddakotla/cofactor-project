# Proposal: Ambient-scribe notes that clinicians can verify quickly

## 1. The problem
Clinicians spend much of their working day on documentation. Physicians spend nearly two hours on the EHR and desk work for every hour of direct patient care [Sinsky et al., 2016], and primary care physicians spend almost six hours a day in the EHR [Arndt et al., 2017]. Ambient AI scribes promise to give that time back by turning recorded visits into notes. However, **a draft note isn't finished documentation.** The clinician still signs it and is legally and clinically responsible for every word. If checking the draft is slow, or its errors are hard to see, the scribe has moved the work around rather than removed it.

## 2. Context
- **How an ambient scribe works:** visit audio → speech-to-text transcript → language model → structured note (here, a SOAP note: Subjective, Objective, Assessment, Plan).
- **The data we were given** consists of 9 real-world-style transcripts. They are messy in the ways production data is:
  - three different visits joined into one file (encounter 1)
  - no speaker labels or punctuation, with patient answers missing (encounter 2)
  - the patient labelled as "Student" in the speaker labels, and the transcript cut off before the exam (encounter 3)
  - speech-to-text errors on safety-critical words: "sofa" for sulfa, "penicellin", "exedin" for Excedrin, "menitis" for meningitis
  - an encounter that isn't a clinical visit at all: a parent's complaint about their son's care (encounter 5)
  - exam-only encounters with almost no history or plan (encounters 6, 7, 9)
- **The target format** is the example SOAP note: a header, narrative S/O/A, a numbered Plan, and a signature.
- **Even the reference notes contain errors.** The example EMR notes list "NKDA" (no known drug allergies) next to two drug allergies, give stage IIIB cancer alongside distant metastases, and put the tumour in both the right and the left upper lobe. Documentation errors are common, including in human-written notes.

## 3. Consequences of the current approach (paste the transcript into a single prompt, get a note back)
| Drawback | What happens | Example from our data |
|---|---|---|
| **Fluent but unverifiable** | The note reads well, but nothing links a sentence to its source. Checking it means rereading the whole transcript, so the review burden stays the same | Every encounter |
| **Hallucination by template-filling** | The model fills the empty SOAP sections with plausible findings | Encounter 3 stops before the exam; a naive note may invent vitals or exam findings |
| **Speech-to-text errors reach safety-critical fields** | Misheard allergy or drug names are silently "fixed" or kept as nonsense | "sofa" → sulfa allergy; "penicellin" |
| **Dropped follow-ups** | Plan items such as callbacks, second doses or referrals get compressed away | Encounter 5 is a complaint about a missed callback; encounter 1 includes a second Gardasil dose |
| **Wrong attribution and negation** | Family history becomes patient history; "denies X" becomes "X" | "Grandma had brain cancer" |
| **Wrong unit of work** | Several visits merged into one note; a non-clinical conversation forced into a clinical template | Encounters 1 and 5 |
| **Privacy blind spots** | Confidential disclosures appear in notes the patient portal shows | An adolescent's alcohol use and sexual history in encounter 1 |
| **Errors compound across LLM steps** | Each step trusts the last one's output, so a misreading early on becomes a confident falsehood in the final note | Any multi-step chain without per-step checks |
| **Unmeasurable quality** | No way to say how often the note is right, or what it costs | — |

## 4. Our solution
A pipeline that produces a SOAP note in the exact layout of the example, plus the evidence needed to trust it. Each LLM phase has one job, and code checks its output before the next phase runs:
1. **Prepare (LLM):** mark who is speaking, including when one line holds two people, split the file into visits, note the patient and clinician, and flag likely mis-transcriptions. It labels the transcript and never rewrites it, so everything stays checkable against what was actually said.
2. **Extract (LLM):** pull out individual facts, each marked present, absent, possible, past or family history, with an exact supporting quote. **Code then grounds every fact against the transcript** and drops any it can't support.
3. **Write (LLM):** write the narrative from verified facts only, never the transcript, citing facts in every sentence. **Code then grounds every sentence** against its facts.
4. **Validate (smaller LLM, optional):** independently judge each sentence against only its source quotes.
5. **Check and format (code):**
   - allergy and medication safety rules
   - sensitive-content tagging
   - the action-item Plan list
   - an "Items to Verify Before Signing" list below the signature
   - the final rendering in the example note's format

Each note also comes with a JSON file linking every sentence to the transcript lines it came from. The JSON file records how many facts passed grounding, plus calls, tokens and time; a script scores how many hand-listed critical facts were captured.

## 5. How it addresses each drawback
| Drawback | Mechanism |
|---|---|
| Fluent but unverifiable | Every fact carries a quote and line numbers, which code checks. The source of any sentence can be looked up in the JSON file  |
| Hallucination by template-filling | The note is written only from verified facts. Empty sections say "Not documented", never invented content |
| Speech-to-text errors in safety-critical fields | Allergy and medication terms are never corrected silently. The raw text and the suggested term go in "Items to Verify" ("heard 'sofa' → likely sulfa") |
| Dropped follow-ups | Action items are extracted as their own category and become the numbered Plan, with owner and timing |
| Wrong attribution and negation | Each fact records whether it is present, absent or family history, and who said it. The validator checks those labels against the quote |
| Wrong unit of work | The split step separates visits and classifies each one. Non-clinical encounters are documented as what they actually are |
| Privacy blind spots | Sensitive facts are tagged and flagged for possible restriction from the patient portal |
| Errors compound across LLM steps | **The LLM proposes, code decides** ([ADR 0004](decisions/0004-grounding-at-every-stage.md)). Every LLM output is checked against the original transcript, not against the previous step: the prepare phase returns labels keyed to line numbers and never rewrites the transcript; every quote must appear exactly in the transcript and every number must match; every sentence must cite real facts; the writer never sees the transcript; and an independent check on a smaller, different model confirms the meaning of every fact and sentence (negation, who it is about, side, drug) against its source quotes. No word lists are tuned to particular transcripts ([ADR 0007](decisions/0007-generic-grounding.md)). Allergies, medications, doses, vitals and Plan items are filled in by code and never paraphrased by an LLM |
| Unmeasurable quality | Grounding rate, critical-fact recall against hand-written checklists, a validator test set, and calls, tokens and time per note. A PDQI-9 rubric score is planned, not built |

## 6. How it improves the process
- **Before:** read a full note, reread the transcript to check it, and hope nothing important was misheard or missed.
- **After:** read a note in a familiar format, then work through a short numbered list of exactly what needs a human decision, and sign. Source evidence is one lookup away when it's needed.
- **Follow-ups become a checklist.** They no longer depend on someone remembering a sentence in a paragraph.
- **Errors can be traced and measured.** A bad sentence can be traced back to the stage that produced it, so the system can be improved with evidence rather than guesswork.
- **It lays the foundation for what comes next.** The verified fact records are the shared data that the RAG system (Section 2) and the agentic system (Section 3) build on, adding patient history, terminology coding and cross-checks rather than starting over.

**Honest limits.**
- The checks confirm that each quote exists, not that the model interpreted it correctly.
- Speaker inference on unlabelled transcripts is imperfect.
- The LLM-judge score is biased toward the model's own output.
- The evaluation sample is small.

These are covered in the README under future work.

*Sources:*
- Sinsky et al., "Allocation of Physician Time in Ambulatory Practice: A Time and Motion Study in 4 Specialties," *Annals of Internal Medicine*, 2016. https://www.acpjournals.org/doi/10.7326/M16-0961
- Arndt et al., "Tethered to the EHR: Primary Care Physician Workload Assessment Using EHR Event Log Data and Time-Motion Observations," *Annals of Family Medicine*, 2017. https://www.annfammed.org/content/15/5/419
- Stetson et al., "Assessing Electronic Note Quality Using the Physician Documentation Quality Instrument (PDQI-9)," *Applied Clinical Informatics*, 2012. https://doi.org/10.4338/ACI-2011-11-RA-0070
