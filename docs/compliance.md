# Privacy and compliance status

**This project is not certified or demonstrably HIPAA compliant, and software alone cannot make it so.** This page lists what the code does and what an organisation would still have to do before using real patient data.

## Technical safeguards in the code
| Safeguard | Where |
|---|---|
| Identifiers replaced before any call to an external model; restored locally | `redact.py`, [ADR 0009](decisions/0009-phi-redaction.md) |
| Redaction fails closed if its local model is missing | `redact.py`, `cli.py` |
| Response cache holds redacted text only (when redaction is on) | `llm.py` |
| Optional fully redacted notes (`--deidentified-output`) | `pipeline.py` |
| Fully local processing option | `--provider ollama` with a local model. Ollama `:cloud` models are remote, and redaction is on for them |
| Sensitive content (substance use, sexual and mental health) flagged for portal restriction | `review.py` |
| Notes are drafts: separate review page and signature line | `render.py` |

## Coverage of HIPAA Safe Harbor identifiers (45 CFR 164.514(b)(2))
| Identifier | Handling |
|---|---|
| Names | Local NER plus titles such as "Mr"/"Dr". **Incomplete** on mis-transcribed or lowercase names |
| Geographic subdivisions | NER places and ZIP codes. Street addresses only partly |
| Dates and ages over 89 | Calendar dates and "NN years old" patterns. Spoken-out dates and bare years may remain |
| Phone, email, SSN, URL, IP | Patterns for common written forms; spoken digit sequences are missed |
| Medical record, health plan, account numbers | Only when introduced by words such as "MRN" or "account" |
| Fax, certificate, vehicle, device, biometric, photo and other unique identifiers | **Not handled** |

Because of these gaps, redacted output **does not meet Safe Harbor** and must still be treated as PHI.

## Required before real patient data
- A Business Associate Agreement with the model provider, and data-retention terms that fit it.
- Encryption at rest and access control for transcripts, notes, JSON records and cache; these are plain files today.
- Audit logging, retention and deletion policies, and a risk assessment.
- Patient consent for recording, as required locally.
- Measured redaction recall on labelled data, and expert determination if data is to be treated as de-identified.

## In this repository
The sample transcripts are committed under `data/raw/`. The assignment is marked confidential, so the repository must stay private. `experiments/`, `outputs-local/`, `.cache/` and `.env` are ignored by git.

Reference: HHS guidance on de-identification, https://www.hhs.gov/hipaa/for-professionals/special-topics/de-identification/index.html
