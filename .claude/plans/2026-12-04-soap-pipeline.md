> **Historical.** This is the original plan. The current design is in docs/architecture/README.md and the ADRs.

# Plan: Cofactor MLE take-home: transcript → SOAP pipeline + RAG/agentic design

## Context
Cofactor AI take-home (`MLE Takehome/mle_takehome.pdf`, about 4 hours of effort, 48-hour window). It has three iterations, and only the first is implemented:
1. **Section 1 (implement):** an LLM pipeline that turns each transcript into a SOAP note. It needs thorough docs ("convince a skeptical engineer"), an explanation of the prompt and chain design, a justification for each non-LLM part, limitations and future work, and it must be reproducible.
2. **Section 2 (design only):** a RAG system for a basic EMR note (`Simple EMR Note.pdf`). Covers data sources, architecture (with the non-LLM parts justified) and evaluation/HITL.
3. **Section 3 (design only):** an agentic system for a complex EMR note (`Complex EMR Note.pdf`). Covers tool selection, agent roles, where fine-tuning or distillation fits (Chen et al. 2024), LLM vs non-LLM tradeoffs, and evaluation.

The deliverables are a git repo (Section 1) and a markdown doc (Sections 2 and 3), with sources cited throughout.
**Decisions so far:** Anthropic Claude (`claude-opus-5-5`, configurable), Sections 2 and 3 as markdown in the repo, and scope "solid core + light eval".

## Findings from the data review (these drive the design and go in the README)
| # | File | What's unusual | Design implication |
|---|---|---|---|
| — | dataset | The prompt says 10 transcripts, but there are **9** (no `encounter_8`) | Note it in the README |
| 1 | enc_1 | **3 separate encounters concatenated**: tension headache, likely appendicitis (ED), college sports physical | Needs an **encounter segmentation** step |
| 2 | enc_2 | No speaker labels, no punctuation, patient answers dropped ("what brings you in today thanks okay") | Speaker inference and gap flagging |
| 3 | enc_3 | Diarized, but the patient is labeled "Student". Cuts off before the exam and plan. Fall was on the left side but the pain is on the right | Don't trust labels; leave O, A and P empty and say they were not documented rather than inventing them |
| 4 | enc_4 | ASR line fragments, mis-transcriptions ("skin result" = scan result, "doughnutty thing" = CT). Pancreatic mass, a bad-news consult | Rejoin lines; flag suspected ASR errors |
| 5 | enc_5 | **Not a clinical visit**: a parent's complaint about their son's meningitis care. The patient isn't present, there's a `[GARBLED]` token, and the DOB (2012) doesn't match the stated age (4) | Classify the encounter type; a full SOAP note may not fit, so produce a constrained or administrative note |
| 6 | enc_6 | OSCE-style cardiovascular exam, almost all Objective, `[Date of Birth]` placeholder | Sparse S, A and P |
| 7 | enc_7 | Neuro exam follow-up after a concussion, unlabeled, residual left lid lag | — |
| 9 | enc_9 | Cranial nerve exam with bracketed actions (`[Complies]`) | Treat brackets as non-speech |
| 10 | enc_10 | Mental status screening, dated 1998, with orientation errors | — |

Other details: phonetic drug and allergen errors ("exedin" = Excedrin, "sofa" = sulfa, "menitis" = meningitis, "penicellin", "garden cell/gardil" = Gardasil). The example SOAP note is a therapy note written as narrative prose with a numbered Plan.
The example EMR notes are **internally inconsistent**. The simple note lists NKDA but also penicillin and sulfa allergies, and gives diarrhea as both 2 and 5 days. The complex note gives stage IIIB but lists brain and liver metastases, says RUL in one place and LUL in another, and calls the brain MRI negative while listing a brain metastasis. That makes a strong motivation for the validator and consistency agents in Sections 2 and 3.
⚠ The PDF is marked "Confidential: Not for Publication", so the **GitHub repo must be private**. I'll copy the transcripts into `data/raw/` but not commit the PDFs.

> Updated by ADR 0006: four LLM phases per file (prepare, extract, write, validate on Haiku). The diagram below shows the original stages.

## Section 1: pipeline design (one LLM role per stage, deterministic code everywhere else)
**Grounding principle (ADR 0004): the LLM proposes, code decides.** Every LLM output is checked against the *original transcript*, never only against a previous LLM's output, so errors cannot stack up across stages.
```
transcript.txt
 → [0] Normalize (code)    rejoin ASR fragments, turn [bracketed] actions into tags, number utterances U1..Un
 → [1] Segment (LLM, low effort)  returns ONLY utterance indices + encounter type {clinical_visit, exam_only,
                           screening, bad_news_consult, administrative}; no text, so it can't invent content.
                           Code checks that segments are contiguous, don't overlap and cover every utterance
 → [2] Extract (LLM, structured output)  atomic facts {id, soap_section, category, text, assertion, speaker,
                           evidence_utterance_ids, verbatim_quote, sensitive, asr_suspect}, plus documentation gaps
 → [3] Ground facts (code) (a) EXACT quote match in the cited utterances after normalizing case and punctuation;
                           (b) fact-vs-quote check: every number, unit, dose, drug or allergen name and laterality word
                               in the fact must appear in the quote;
                           (c) negation cues in the quote must agree with the fact's assertion.
                           Facts that fail are dropped and logged with a reason
 → [4] Compose (LLM, structured output)  NARRATIVE S/O/A ONLY, from verified facts; every sentence cites fact ids;
                           an empty section says "Not documented in this encounter"
 → [5] Ground prose (code) sentence-vs-facts check: no new numbers, drugs, allergens or laterality, and no negation
                           flips relative to the cited facts; unknown fact ids are rejected
 → [6] Verify (LLM, narrow, different model = claude-sonnet-5-5)  for each sentence: sentence + its source quotes only →
                           supported / unsupported / contradicted. Contradicted is removed; both kinds of failure
                           go to Items to Verify
 → [7] Render (code)       example-layout note. Safety-critical content (allergies + reactions, meds + doses, vitals,
                           test values, Plan items) is rendered by CODE directly from verified fact fields and never
                           paraphrased by an LLM. Also writes the Items to Verify list and the JSON sidecar with full provenance
```
**Adversarial guard tests:** a FakeLLM injects an invented vital, a flipped negation, a swapped side, a changed dose, a family-history fact attributed to the patient, and a sentence citing a fact ID that doesn't exist. Each must be caught at the stage responsible.
**Why this chain rather than a single prompt:** extract-then-compose puts a checkable intermediate between the transcript and the prose. Grounding becomes a deterministic test rather than a vibe check, and hallucinations can be traced to a single stage. The cost is about 4 calls per encounter (segment, extract, compose, verify), which is trivial for 11 encounters. Segmentation is required because of enc_1, and an LLM finds topic shifts that regex on "my name is…" would miss, while code still validates the boundaries. Rendering is done in code so the format is consistent, the output diffs cleanly, and there's no risk of the LLM rearranging sections.
**What stays non-LLM:** normalization, both grounding checks (facts and prose), segment validation, rendering of safety-critical fields, caching and metrics. All of it is cheap, deterministic and unit-testable.
**Other choices:**
- Raw `anthropic` SDK with `messages.parse` and Pydantic schemas, not LangChain, DSPy or Instructor. Fewer dependencies, transparent behavior and schema-validated output.
- Prompts live in versioned `prompts/*.md` files.
- An on-disk response cache keyed on (model, prompt hash, input hash) makes reruns free and deterministic.
- **Generated outputs are committed**, so reviewers can read them without an API key.
- At implementation time I'll check `messages.parse` and `output_config` usage against `python/claude-api/README.md` in the claude-api skill.

**Light eval (`scripts/evaluate.py`, writing to `docs/eval_results.md` and `.claude/reports/`):**
- Grounding rate: the share of extracted facts that pass checks (a) to (c), with drop reasons broken down by stage.
- Prose grounding: the share of note sentences that cite verified facts, and the unsupported/contradicted rate from the verify stage.
- Section completeness and "not documented" counts.
- An LLM judge scoring against a rubric adapted from **PDQI-9**, with every criticism required to cite evidence.
- The self-preference bias of an LLM judge is called out as a limitation.

## Output format: mirror `Medical Visit SOAP Note.pdf` exactly
Each `outputs/<encounter>.md` follows the example's structure and voice. Anything extra fits inside that structure; nothing is bolted on.
```
**Patient Full Name:** <stated name, or "Not stated in transcript">
**Patient Date of Birth:** <…>
**Date of Service:** <…>
**Exact start time and end time:** <…>
**Session Location:** <setting if inferable, e.g. "Emergency department (per clinician)">
**Diagnosis:** (<ICD-10 code> – suggested, verify) <clinician's stated impression>

**Subjective:**
<third-person narrative paragraph; uses the patient's own words in "quotes" as the example does;
 pertinent negatives written as prose: "She denies nausea or vomiting.">

**Objective:**
<narrative paragraph of exam findings, observed presentation and test results (as with the GAD-7 in the example);
 "No physical examination or vital signs were documented in this encounter." when absent>

**Assessment:**
<narrative synthesis limited to the clinician's stated or clearly implied impression; hedged where uncertain>

**Plan:**
1. <numbered action items, each with owner and timing when stated; these ARE the action-item checklist>
…
N. <follow-up / next appointment, as in the example's last item>

**Items to Verify Before Signing:**
1. <the review card: suspected ASR corrections on allergies/meds ("'sofa' → sulfa"), contradictions,
   undocumented elements, sensitive content flagged for portal restriction>

Clinician Signature: __________________________ Date: __________
<clinician name and role if stated, e.g. "Kelsey Layman, Medical Student", or "Clinician: not stated">
```
**How each value-add fits:**
- Action items become the **Plan list** itself.
- Assertion status shows up as natural prose ("denies…", "family history of…").
- The review card sits **directly above the signature line**, where a clinician verifies before signing, in the same bold-label + numbered-list style.
- The ICD-10 code fills the example's Diagnosis slot and is always labelled "suggested, verify".
- "Client" and "Therapist" become "Patient" and "Clinician", since these are medical rather than therapy encounters. Field order and labels otherwise match the example.
- Fact citations stay **out of the prose**, to keep the note as clean as the example. They live in the JSON sidecar (and the optional HTML viewer).
- enc_5 (administrative) keeps the same skeleton, but S/O/A/P describe the complaint consultation about the absent son and say plainly that no patient was examined.

The renderer is a fixed code template, not an LLM. The format is guaranteed, and a golden-file test checks it against the expected layout.

## Value-add layer: the note should save the clinician time, not only transcribe
The real cost of ambient scribes is **clinician review time and errors that slip through unnoticed**. Each addition below is small, uses data the pipeline already extracts, and is justified by something actually found in these transcripts.

**Core (build these):**
1. **Review card ("Items to Verify Before Signing", placed above the signature line).** It ranks what the clinician must verify before signing:
   - suspected ASR corrections on safety-critical fields, e.g. heard "sofa" → likely **sulfa** (allergy, verify)
   - contradictions (enc_3: the fall was on the left side but the pain is on the right)
   - critical elements that are missing (no vitals, no plan, encounter cut off)
   - a per-section confidence level

   This turns "read the whole note against the transcript" into a checklist of a few items.
2. **Action items and follow-ups as a structured checklist.** These are orders, vaccines, labs, referrals, callbacks, patient instructions and next appointments, each with an owner and timing if one was stated. Examples:
   - enc_1c: MenACWY + Gardasil now, a nurse appointment for Gardasil dose 2, STI screening
   - enc_4: specialist review of the CT, follow-up tomorrow
   - enc_5: practice manager callback today, written acknowledgement within 3 days

   Dropped follow-ups are exactly what enc_5 is complaining about, so this has the strongest real-world payoff.
3. **Assertion status on every fact:** `present | absent | possible | historical | family`. Pertinent negatives ("denies nausea", "no weakness") matter clinically, and naive extraction mixes up "grandma had brain cancer" with "patient has cancer". It's one schema field plus a prompt rule, and the renderer groups facts by it.
4. **Safety-critical field rules in code:** allergies (with the reaction), medications (with dose and route if stated) and any new or changed diagnosis are never silently normalized. The raw ASR text is always shown next to the proposed term. A deterministic allergy-vs-plan check also runs, e.g. penicillin allergy against an antibiotic plan.
5. **Sensitive-content tagging:** substance use, sexual health, mental health, and confidential disclosures from adolescents. enc_1c is a minor who was told "this stays between us". Tagged facts are marked so a clinician can choose to restrict them; this matters for patient portal / open-notes release.
6. **Critical-fact recall eval, replacing heavy reliance on an LLM judge.** I'll hand-label a small gold checklist of must-capture facts for about 4 encounters (allergies, meds, diagnoses or impressions, plan items) and measure recall and precision. Omissions are the scribe failure that hurts patients. The PDQI-9 LLM judge is kept as a secondary signal.
7. **Operational metrics per note:** tokens, cost, latency, and the number of facts dropped by the grounding check. Each encounter runs on its own, so one bad transcript yields a partial note with an error rather than crashing the batch. These numbers feed the Section 2/3 discussion of cost and latency.
8. **Continuity across the three sections.** The Section 1 fact schema (evidence, assertion, category) becomes the shared intermediate representation that the Section 2 RAG and Section 3 agents build on. The design doc shows how each iteration extends it rather than replacing it.

**Stretch (only if the core is done early):**
- A static **HTML viewer**: the note on the left and the transcript on the right. Clicking a sentence highlights its source utterances, and review-card items link to the evidence. It makes "trust but verify" fast.

**Deliberately out of scope** (mentioned as future work):
- patient-facing after-visit summary
- FHIR resource export
- automated billing/ICD coding (Section 2/3 territory)
- real-time streaming

## Repo layout (rename `src/app` to `src/scribe`)
- `src/scribe/`: `config.py`, `llm.py` (client, cache, retries), `schemas.py`, `normalize.py`, `segment.py`, `extract.py`, `grounding.py`, `compose.py`, `render.py`, `pipeline.py`, `cli.py` (`python -m scribe run data/raw/transcripts --out outputs/`)
- `prompts/`: segment, extract, compose and judge prompts
- `outputs/`: `<encounter>[_partN].md` and `.json`
- `tests/`:
  - unit tests for normalize, segment validation, grounding, render and schemas
  - an integration test of the full pipeline with a `FakeLLM` fixture (no network, so CI stays green)
  - fixtures holding transcript snippets
- Docs:
  - `README.md`: quickstart, design rationale, data findings, limitations and future work
  - `docs/decisions/0001..000N`: ADRs for chain design, provider, grounding and segmentation
  - `docs/design/sections_2_3.md`
- Dependencies to add to `pyproject.toml`: `anthropic`, `pydantic>=2`, `rapidfuzz`, `python-dotenv`.

## Sections 2 and 3 doc (`docs/design/sections_2_3.md`, Mermaid diagrams)
**Section 2 (RAG):**
- Data sources:
  - patient history via FHIR (the highest value)
  - UMLS/SNOMED CT, RxNorm, LOINC and ICD-10-CM for normalization and coding
  - specialty note templates and exemplar notes for style retrieval
  - allergy and interaction data (RxNav)
  - guidelines, used sparingly
- Architecture: preprocessing (segmentation, NER/negation with medspaCy or scispaCy, regex for vitals and doses), hybrid BM25 + dense retrieval, section-wise generation, and post-processing (code validation, consistency rules).
- Evaluation: grounding/faithfulness, coding accuracy, MEDCON/ROUGE against references (ACI-Bench), PDQI-9 clinician review, clinician edit distance as an online signal, and a regression set.

**Section 3 (agentic):**
- Tools: FHIR query, terminology/coding, a deterministic lab reference-range interpreter, clinical calculators, drug database, guideline search, structured extractors, table/figure builders and a consistency validator.
- Roles: orchestrator → section workers → coder → validator/critic → human review.
- Distillation: high-volume narrow tasks (section extraction, ICD coding) distilled from a large model into small fine-tuned models (Chen et al. 2024). Tradeoffs covered: cost, latency, drift and PHI on-prem.
- Evaluation: component-level, trajectory/tool-call accuracy, end-to-end, clinician HITL, and a feedback loop from edits into eval sets and fine-tuning data.
- Running example: the inconsistencies in the example notes, shown being caught by the validator.

**Citations:**
- Gao et al. 2023 (arXiv 2312.10997)
- Singh et al. 2025 agentic RAG (arXiv 2501.09136)
- Chen et al. 2024 (link to confirm)
- promptingguide.ai
- ACI-Bench (Yim et al. 2023)
- PDQI-9 (Stetson et al. 2012)
- UMLS/SNOMED/RxNorm/LOINC/FHIR docs

## Execution order
0. Write `docs/proposal.md` (draft in the appendix below) and link it near the top of the README as "Why this exists".
1. Copy the transcripts and register the inputs.
2. Schemas, normalize, and grounding of facts and prose (with tests, including the adversarial guard tests).
3. LLM wrapper and cache.
4. Segment, extract, compose, then the independent verify stage.
5. Review card, action items, safety and sensitive rules (code).
6. Render and the CLI.
7. Run all 9 transcripts and review the outputs by hand.
8. Gold checklists, then the eval script and report.
9. README and ADRs.
10. Sections 2 and 3 doc.
11. Final lint, tests and commit.
12. Stretch: HTML viewer.

Plans and reports go in `.claude/plans/` and `.claude/reports/`, following CLAUDE.md.

## Verification
- `pytest` (unit tests plus the FakeLLM integration test, no network) and `ruff check . && ruff format --check .`
- `python -m scribe run data/raw/transcripts --out outputs/`, with a real key, produces notes for 11 encounters (enc_1 split into 3).
- Hand-check that enc_3 has no invented exam findings, enc_5 is classified administrative, and the ASR flags appear.
- Hand-check that the enc_1c review card flags "penicellin" → penicillin and the peanut anaphylaxis, that its action items list both vaccines, Gardasil dose 2 and STI screening, and that its alcohol and sexual-history facts are tagged sensitive.
- Hand-check that enc_2 shows "sofa" → sulfa flagged for verification, and that the enc_5 action items include the callback and the 3-day acknowledgement.
- `python scripts/evaluate.py` gives a grounding rate near 100%, critical-fact recall and precision against the gold checklists, a PDQI-style score table, and cost/latency per note, all written to `docs/eval_results.md`.
- A second run hits the cache with zero API calls and produces byte-identical outputs.

---
## Appendix: draft of `docs/proposal.md`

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
| **Unmeasurable quality** | No way to say how often the note is right, or what it costs | — |

## 4. Our solution
A pipeline that produces a SOAP note in the exact layout of the example, plus the evidence needed to trust it:
1. **Clean (code):** join transcript fragments and number every utterance.
2. **Split (LLM):** find where each encounter starts and ends and classify it as clinical visit, exam only, screening, bad-news consult or administrative. Code checks the split.
3. **Extract (LLM):** pull out individual facts. Each fact records its SOAP section, whether it is present, absent, possible, past or family history, who said it, and an exact supporting quote.
4. **Verify (code):** check every quote against the transcript and drop any fact that can't be supported.
5. **Write (LLM):** write the note only from verified facts. Sections with nothing documented say so.
6. **Check and format (code):**
   - allergy and medication safety rules
   - sensitive-content tagging
   - the action-item Plan list
   - an "Items to Verify Before Signing" list placed just above the signature
   - the final rendering in the example note's format

Each note also comes with a JSON file linking every sentence to the transcript lines it came from. An evaluation tracks how many facts are backed by the transcript, how many critical facts are captured, and the cost and latency of each note.

## 5. How it addresses each drawback
| Drawback | Mechanism |
|---|---|
| Fluent but unverifiable | Every fact carries a quote and line numbers, which code checks. The source of any sentence can be looked up in the JSON file (or the HTML viewer) |
| Hallucination by template-filling | The note is written only from verified facts. Empty sections say "Not documented", never invented content |
| Speech-to-text errors in safety-critical fields | Allergy and medication terms are never corrected silently. The raw text and the suggested term go in "Items to Verify" ("heard 'sofa' → likely sulfa") |
| Dropped follow-ups | Action items are extracted as their own category and become the numbered Plan, with owner and timing |
| Wrong attribution and negation | Each fact records whether it is present, absent or family history, and who said it. The prose follows those labels |
| Wrong unit of work | The split step separates visits and classifies each one. Non-clinical encounters are documented as what they actually are |
| Privacy blind spots | Sensitive facts are tagged and flagged for possible restriction from the patient portal |
| Unmeasurable quality | Grounding rate, critical-fact recall against hand-labelled checklists, a PDQI-9 rubric score, and cost and latency per note |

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
- Sinsky et al., "Allocation of Physician Time in Ambulatory Practice," *Annals of Internal Medicine*, 2016.
- Arndt et al., "Tethered to the EHR," *Annals of Family Medicine*, 2017.
- Stetson et al., PDQI-9, 2012.
