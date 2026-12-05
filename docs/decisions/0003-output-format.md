# ADR 0003: Mirror the example SOAP note layout; extras fit inside it

- **Status:** accepted
- **Date:** 2026-12-04

## Context
The reviewers supplied an example SOAP note with these parts:
- header fields
- narrative Subjective, Objective and Assessment sections
- a numbered Plan
- a signature line

We also want to surface review flags, action items and sensitive-content tags, without the note looking unfamiliar.

## Decision
- **Header and sections:** a fixed code template reproduces the example's header fields and its Subjective / Objective / Assessment / Plan order. "Client" and "Therapist" become "Patient" and "Clinician".
- **Plan:** the action items *are* the numbered Plan.
- **Review flags:** an **"Items to Verify Before Signing"** numbered list on its own page (`<name>_review.md`), so it does not interfere with the SOAP note. The note ends with a one-line pointer under the signature so the page is not overlooked; inline `[verify]` and `[unverified]` marks stay next to the content they qualify. (Originally the list sat inside the note.)
- **Diagnosis:** the Diagnosis line carries a suggested ICD-10 code, always labelled "suggested, verify".
- **Citations:** these stay out of the prose and live in a JSON file alongside each note.

## Consequences
- **Good:**
  - Clinicians see a familiar note.
  - The format is guaranteed by a code template, not by the LLM.
  - An integration test checks the order of every heading against the example's layout.
- **Cost:** a fixed template is less flexible for non-clinical encounters such as `encounter_5`. For those, the content adapts and the skeleton stays the same.
