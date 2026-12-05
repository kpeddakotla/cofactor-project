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
- **Review flags:** an **"Items to Verify Before Signing"** numbered list at the bottom of the same file, **after** the signature and clinician lines and separated by a horizontal rule, so the SOAP note reads uninterrupted. Inline `[verify]` and `[unverified]` marks stay next to the content they qualify. (A separate review file was tried and dropped.)
- **Diagnosis:** only named abnormal or suspected conditions, each with a suggested ICD-10 code labelled "suggested, verify" and at most one "Possible:" marker. Normal conclusions stay in the Assessment.
- **Order within Subjective:** reason for visit and history of present illness, medications, allergies, family history, social history.
- **Nothing verified disappears:** a narrative fact no sentence carries is printed from the fact itself, and a rejected medication, allergy, vital sign, test result, plan or assessment item is announced in the body as unverified.
- **Citations:** these stay out of the prose and live in a JSON file alongside each note.

## Consequences
- **Good:**
  - Clinicians see a familiar note.
  - The format is guaranteed by a code template, not by the LLM.
  - An integration test checks the order of every heading against the example's layout.
- **Cost:** a fixed template is less flexible for non-clinical encounters such as `encounter_5`. For those, the content adapts and the skeleton stays the same.
