"""Render a note in the layout of the example SOAP note (ADR 0003). Fixed template, no LLM."""

from scribe.grounding import canon, numbers, words
from scribe.schemas import Encounter, Fact, Note, Utterance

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

    diagnoses = []
    for f in facts:
        if f.category == "impression" and f.assertion in ("present", "possible"):
            code = f"({f.icd10} - suggested, verify) " if f.icd10 else ""
            prefix = "Possible: " if f.assertion == "possible" else ""
            diagnoses.append(f"{code}{prefix}{f.text}{_mark(f)}")

    clinician = stated(encounter.clinician)
    location = f"{encounter.location} (inferred, verify)" if encounter.location else NOT_STATED
    return {
        "Patient Full Name": stated(encounter.patient_name),
        "Patient Date of Birth": dob,
        "Date of Service": stated(encounter.date_of_service),
        "Exact start time and end time": NOT_STATED,
        "Session Location": location,
        "Diagnosis": "; ".join(diagnoses) or "Not documented in this encounter",
        "Clinician": clinician if clinician != NOT_STATED else "not stated",
    }


def _fact_line(label: str, facts: list[Fact], categories: tuple[str, ...]) -> str:
    """Safety-critical content, written directly from verified facts."""
    texts = []
    for f in facts:
        if f.category in categories:
            heard = f' [heard "{f.asr_heard}", verify]' if f.asr_heard else ""
            texts.append(f"{f.text.rstrip('.')}{heard}{_mark(f)}")
    return f"{label}: {'; '.join(texts)}." if texts else ""


def _paragraphs(note: Note, key: str) -> list[str]:
    """Family and social history get their own paragraph; sentence order is kept."""
    categories = {f.id: f.category for f in note.facts}
    groups: dict[str, list[str]] = {"": [], "family_history": [], "social_history": []}
    for sentence in note.sentences:
        if sentence.section == key:
            first = categories.get(sentence.fact_ids[0], "")
            groups[first if first in groups else ""].append(sentence.text)
    return [" ".join(texts) for texts in groups.values() if texts]


def _section(note: Note, key: str, extra: list[str]) -> str:
    blocks = [b for b in [*_paragraphs(note, key), *extra] if b]
    return "\n\n".join(blocks) or EMPTY[key]


def render(note: Note, review_file: str = "") -> str:
    """The SOAP note alone. Review items live on their own page (render_review)."""
    facts = note.facts
    subjective = [
        _fact_line("Medications", facts, ("medication",)),
        _fact_line("Allergies", facts, ("allergy",)),
    ]
    objective = [
        _fact_line("Vital signs", facts, ("vital",)),
        _fact_line("Test results", facts, ("test_result",)),
    ]
    plan = [f.text + _mark(f) for f in facts if f.category == "plan" and f.assertion != "absent"]
    plan = plan or ["No plan was documented in this encounter."]

    # Two trailing spaces force Markdown line breaks in the header block.
    lines = [f"**{label}:** {note.header[label]}  " for label in HEADER_LABELS]
    for title, key, extra in (("Subjective", "S", subjective), ("Objective", "O", objective)):
        lines += ["", f"**{title}:**", "", _section(note, key, extra)]
    lines += ["", "**Assessment:**", "", _section(note, "A", [])]
    lines += ["", "**Plan:**", ""]
    lines += [f"{i}. {text}" for i, text in enumerate(plan, start=1)]
    lines += [
        "",
        "Clinician Signature: __________________________ Date: __________  ",
        f"Clinician: {note.header['Clinician']}",
        "",
    ]
    if review_file and note.verify_items:
        # One pointer, so the review page cannot be overlooked at signing.
        count = len(note.verify_items)
        lines += [f"*Before signing, check {count} item(s) in [{review_file}]({review_file}).*", ""]
    return "\n".join(lines)


def render_review(note: Note, note_file: str) -> str:
    name = note.header["Patient Full Name"]
    lines = [
        "**Items to Verify Before Signing:**",
        "",
        f"Note: [{note_file}]({note_file})  ",
        f"Patient: {name}",
        "",
    ]
    lines += [f"{i}. {text}" for i, text in enumerate(note.verify_items, start=1)] or ["None."]
    return "\n".join(lines) + "\n"
