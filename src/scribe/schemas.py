"""Data models shared by all stages. LLM response schemas live here too."""

from typing import Literal

from pydantic import BaseModel

Section = Literal["S", "O", "A", "P"]
Category = Literal[
    "chief_complaint",
    "symptom",
    "history",
    "family_history",
    "social_history",
    "medication",
    "allergy",
    "vital",
    "test_result",
    "exam",
    "impression",
    "plan",
    "other",
]
Assertion = Literal["present", "absent", "possible", "historical", "family"]
EncounterType = Literal[
    "clinical_visit", "exam_only", "screening", "bad_news_consult", "administrative"
]

# Rendered by code straight from verified facts; the writing LLM never sees them.
CODE_RENDERED: set[str] = {"medication", "allergy", "vital", "test_result", "plan"}


class Utterance(BaseModel):
    id: int
    speaker: str = ""
    text: str


# --- Stage 1: segmentation (indices only, so it cannot invent content) ---
class Segment(BaseModel):
    start: int
    end: int
    encounter_type: EncounterType
    label: str


class Segmentation(BaseModel):
    segments: list[Segment]


# --- Stage 2: extraction ---
class ExtractedFact(BaseModel):
    section: Section
    category: Category
    text: str
    assertion: Assertion
    speaker: str
    utterance_ids: list[int]
    quote: str
    sensitive: bool
    asr_heard: str  # suspected mis-transcription as it appears in the quote, else ""
    asr_suggested: str  # proposed correction, else ""
    icd10: str  # only for impression facts, else ""


class Extraction(BaseModel):
    patient_name: str
    patient_dob: str
    date_of_service: str
    location: str
    clinician: str
    facts: list[ExtractedFact]
    contradictions: list[str]


class Fact(ExtractedFact):
    id: str  # assigned by code, never by the LLM


# --- Stages 4 and 6: narrative and verification ---
class Sentence(BaseModel):
    section: Literal["S", "O", "A"]
    text: str
    fact_ids: list[str]


class Composition(BaseModel):
    sentences: list[Sentence]


class Verdict(BaseModel):
    index: int
    verdict: Literal["supported", "unsupported", "contradicted"]
    reason: str


class Verdicts(BaseModel):
    verdicts: list[Verdict]


# --- Results ---
class Rejection(BaseModel):
    item: str
    reason: str
    stage: str
    category: str = ""


class Note(BaseModel):
    """Everything behind one rendered note; written out as the JSON sidecar."""

    source: str
    segment: Segment
    header: dict[str, str]
    utterances: list[Utterance]
    facts: list[Fact]
    sentences: list[Sentence]
    rejections: list[Rejection]
    verify_items: list[str]
    metrics: dict[str, float]
