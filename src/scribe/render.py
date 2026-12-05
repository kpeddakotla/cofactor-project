"""Render a note in the layout of the example SOAP note (ADR 0003). Fixed template, no LLM."""

from scribe.grounding import canon, numbers, words
from scribe.schemas import CODE_RENDERED, Encounter, Fact, Note, Utterance

NOT_STATED = "Not stated in transcript"
EMPTY = {
    "S": "No subjective history was documented in this encounter.",
    "O": "No physical examination or vital signs were documented in this encounter.",
    "A": "No assessment was documented in this encounter.",
}
HEADER_LABELS = (
    "Patient Full Name",
    "Patient Date of Birth",
    "Date of Service",
    "Exact start time and end time",
    "Session Location",
    "Diagnosis",
)
OWN_PARAGRAPH = ("family_history", "social_history")


def _without_s(text: str) -> str:
    """canon() ignoring a trailing 's, so "Dr. Lee's here" still states "Dr. Lee"."""
    return f" {' '.join(w.removesuffix(chr(39) + 's') for w in words(text))} "


def _mark(fact: Fact) -> str:
    return " [unverified]" if fact.unverified else ""


def build_header(
    encounter: Encounter, facts: list[Fact], utterances: list[Utterance]
) -> dict[str, str]:
    transcript = " ".join(u.text for u in utterances)

    def stated(value: str) -> str:
        # Header values are only accepted if they appear verbatim in this encounter.
        return value if value and _without_s(value) in _without_s(transcript) else NOT_STATED

    dob = encounter.patient_dob
    # A real date has digits, or is a redacted date placeholder.
    if not (dob and (numbers(dob) or "[DATE_" in dob) and canon(dob) in canon(transcript)):
        dob = NOT_STATED

    # Only named conditions belong here; normal findings stay in the Assessment.
    diagnoses: dict[str, str] = {}
    for f in facts:
        if f.category == "impression" and f.diagnosis and f.assertion in ("present", "possible"):
            code = f"({f.icd10} - suggested, verify) " if f.icd10 else ""
            prefix = "Possible: " if f.assertion == "possible" else ""
            diagnoses.setdefault(f.diagnosis.lower(), f"{code}{prefix}{f.diagnosis}{_mark(f)}")

    clinician = stated(encounter.clinician)
    location = f"{encounter.location} (inferred, verify)" if encounter.location else NOT_STATED
    return {
        "Patient Full Name": stated(encounter.patient_name),
        "Patient Date of Birth": dob,
        "Date of Service": stated(encounter.date_of_service),
        "Exact start time and end time": NOT_STATED,
        "Session Location": location,
        "Diagnosis": "; ".join(diagnoses.values()) or "Not documented in this encounter",
        "Clinician": clinician if clinician != NOT_STATED else "not stated",
    }


def _unverifiable(note: Note, category: str) -> str:
    """Say in the body that something was left out, so its absence is not read as 'none'."""
    count = sum(r.category == category for r in note.rejections)
    return f"{count} item(s) could not be verified (see below)." if count else ""


def _fact_line(label: str, note: Note, category: str) -> str:
    """Safety-critical content, written directly from verified facts."""
    texts = []
    for f in note.facts:
        if f.category == category:
            heard = f' [heard "{f.asr_heard}", verify]' if f.asr_heard else ""
            texts.append(f"{f.text.rstrip('.')}{heard}{_mark(f)}")
    parts = ["; ".join(texts) + "." if texts else "", _unverifiable(note, category)]
    body = " ".join(p for p in parts if p)
    return f"{label}: {body}" if body else ""


def _home(fact: Fact) -> str:
    """The section a narrative fact belongs to if no sentence carries it."""
    if fact.category in ("exam", "impression"):
        return "O" if fact.category == "exam" else "A"
    return fact.section if fact.section in ("S", "O") else "S"


def _plain(fact: Fact) -> str:
    hedge = " (possible)" if fact.assertion == "possible" else ""
    return f"{fact.text.rstrip('.')}{hedge}{_mark(fact)}."


def _paragraphs(note: Note, key: str) -> dict[str, str]:
    """Narrative by paragraph: "chief", "" (main), family and social history. Verified facts
    that no sentence carries are printed from the fact itself, so nothing silently vanishes."""
    categories = {f.id: f.category for f in note.facts}
    cited = {i for s in note.sentences for i in s.fact_ids}
    groups: dict[str, list[str]] = {"chief": [], "": [], **{name: [] for name in OWN_PARAGRAPH}}

    sentences = [s for s in note.sentences if s.section == key]
    # The reason for the visit leads.
    sentences.sort(key=lambda s: all(categories.get(i) != "chief_complaint" for i in s.fact_ids))
    for sentence in sentences:
        first = categories.get(sentence.fact_ids[0], "")
        groups[first if first in OWN_PARAGRAPH else ""].append(sentence.text)

    for f in note.facts:
        if f.category in CODE_RENDERED or f.id in cited or _home(f) != key:
            continue
        if f.category == "chief_complaint":
            groups["chief"].append(f"Reason for visit: {_plain(f)}")
        else:
            groups[f.category if f.category in OWN_PARAGRAPH else ""].append(_plain(f))
    return {name: " ".join(texts) for name, texts in groups.items()}


def _join(blocks: list[str], key: str) -> str:
    return "\n\n".join(b for b in blocks if b) or EMPTY[key]


def _subjective(note: Note) -> str:
    text = _paragraphs(note, "S")
    blocks = [
        text["chief"],
        text[""],
        _fact_line("Medications", note, "medication"),
        _fact_line("Allergies", note, "allergy"),
        text["family_history"],
        text["social_history"],
    ]
    return _join(blocks, "S")


def _objective(note: Note) -> str:
    vitals = _fact_line("Vital signs", note, "vital")
    blocks = [
        *_paragraphs(note, "O").values(),
        vitals,
        _fact_line("Test results", note, "test_result"),
    ]
    if not vitals and any(blocks) and note.encounter.encounter_type == "clinical_visit":
        blocks.append("Vital signs: none documented.")
    return _join(blocks, "O")


def render(note: Note) -> str:
    """The SOAP note in the example layout, with the review items below the clinician line."""
    assessment = [*_paragraphs(note, "A").values(), _unverifiable(note, "impression")]
    plan = [
        f.text + _mark(f) for f in note.facts if f.category == "plan" and f.assertion != "absent"
    ]
    if missing := _unverifiable(note, "plan"):
        plan.append(missing)
    plan = plan or ["No plan was documented in this encounter."]

    # Two trailing spaces force Markdown line breaks in the header block.
    lines = [f"**{label}:** {note.header[label]}  " for label in HEADER_LABELS]
    lines += ["", "**Subjective:**", "", _subjective(note)]
    lines += ["", "**Objective:**", "", _objective(note)]
    lines += ["", "**Assessment:**", "", _join(assessment, "A")]
    lines += ["", "**Plan:**", ""]
    lines += [f"{i}. {text}" for i, text in enumerate(plan, start=1)]
    lines += [
        "",
        "Clinician Signature: __________________________ Date: __________  ",
        f"Clinician: {note.header['Clinician']}",
        "",
        # A rule keeps the review items visibly apart from the signed SOAP note.
        "---",
        "",
        "**Items to Verify Before Signing:**",
        "",
    ]
    lines += [f"{i}. {text}" for i, text in enumerate(note.verify_items, start=1)] or ["None."]
    return "\n".join(lines) + "\n"
