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
Role = Literal["patient", "clinician", "relative", "other", "unclear"]
EncounterType = Literal[
    "clinical_visit", "exam_only", "screening", "bad_news_consult", "administrative"
]

# Rendered by code straight from verified facts; the writing LLM never sees them.
CODE_RENDERED: set[str] = {"medication", "allergy", "vital", "test_result", "plan"}


class Turn(BaseModel):
    start: int  # character offset in the utterance text where this speaker begins
    role: Role


class Utterance(BaseModel):
    id: int
    speaker: str = ""  # label as written in the transcript, possibly wrong or missing
    text: str  # never modified after normalization; all grounding checks run against it
    turns: list[Turn] = []  # speaker turns from the prepare phase; empty means unclear


# --- Phase 1, prepare: labels keyed to line ids; the text itself is never rewritten ---
class TurnMarker(BaseModel):
    utterance_id: int
    starts_with: str  # first few words of the turn, copied exactly
    role: Role


class AsrFlag(BaseModel):
    utterance_id: int
    heard: str  # exactly as transcribed
    suggested: str
    clinical: bool = True  # could it change clinical meaning?


class Encounter(BaseModel):
    start: int
    end: int
    encounter_type: EncounterType
    label: str
    patient_name: str
    patient_dob: str
    date_of_service: str
    location: str
    clinician: str


class Preparation(BaseModel):
    turns: list[TurnMarker]
    encounters: list[Encounter]
    asr_flags: list[AsrFlag]


# --- Phase 2, extract ---
class ExtractedFact(BaseModel):
    id: str  # unique within the encounter; sentences cite it
    section: Section
    category: Category
    text: str
    assertion: Assertion
    utterance_ids: list[int]
    quote: str
    sensitive: bool
    asr_heard: str  # suspected mis-transcription as it appears in the quote, else ""
    asr_suggested: str  # proposed correction, else ""
    icd10: str  # only for impression facts, else ""
    diagnosis: str = ""  # short name of an abnormal or suspected condition, else ""


class Fact(ExtractedFact):
    """A fact after grounding. Who spoke is worked out by code from the turns, not claimed."""

    speaker: str = "unclear"
    tagged_quote: str = ""  # the quote with a [role] tag before each speaker's words
    unverified: bool = False  # the validator did not confirm it; marked in the note


class EncounterFacts(BaseModel):
    encounter_index: int
    facts: list[ExtractedFact]
    contradictions: list[str]


class Extraction(BaseModel):
    encounters: list[EncounterFacts]


# --- Phase 3, write: from verified facts only ---
class Sentence(BaseModel):
    section: Literal["S", "O", "A"]
    text: str
    fact_ids: list[str]


class EncounterNarrative(BaseModel):
    encounter_index: int
    sentences: list[Sentence]


class Narrative(BaseModel):
    encounters: list[EncounterNarrative]


# --- Phase 4, validate (optional, smaller model) ---
class Verdict(BaseModel):
    index: int
    verdict: Literal["supported", "unsupported", "contradicted"]
    reason: str


class Omission(BaseModel):
    encounter_index: int
    quote: str  # copied from the transcript; checked by code before it is shown
    summary: str


class Verdicts(BaseModel):
    verdicts: list[Verdict]
    missed: list[Omission] = []


# --- Results ---
class Rejection(BaseModel):
    item: str
    reason: str
    stage: str
    category: str = ""


class Note(BaseModel):
    """Everything behind one rendered note; written out as the JSON sidecar."""

    source: str
    encounter: Encounter
    header: dict[str, str]
    utterances: list[Utterance]
    facts: list[Fact]
    sentences: list[Sentence]
    rejections: list[Rejection]
    verify_items: list[str]
    metrics: dict[str, float]
