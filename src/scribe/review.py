"""Build the "Items to Verify Before Signing" list (no LLM). Safety items come first."""

from scribe.grounding import canon
from scribe.schemas import CODE_RENDERED, AsrFlag, Encounter, Fact, Rejection

# Left-out facts in these categories are listed before the others.
ALWAYS_FIRST = CODE_RENDERED | {"impression"}

# What a note is expected to contain, by kind of encounter.
EXPECTED = {
    "clinical_visit": ("allergy", "vital", "plan"),
    "bad_news_consult": ("plan",),
}
MISSING = {
    "allergy": "Allergy status was not documented.",
    "vital": "No vital signs were documented.",
    "plan": "No plan was documented.",
}


def build_verify_items(
    contradictions: list[str],
    facts: list[Fact],
    rejections: list[Rejection],
    doubts: list[str],
    encounter: Encounter,
    flags: list[AsrFlag],
) -> list[str]:
    # Conflicts and contradictions (including treatment vs allergy) come first.
    items = [f"Possible conflict or contradiction: {c}" for c in contradictions]

    # Suspected mis-transcriptions: allergies and medications first, raw text always shown.
    suspects = sorted(
        (f for f in facts if f.asr_heard),
        key=lambda f: f.category not in ("allergy", "medication"),
    )
    items += [
        f'Possible mis-transcription ({f.category}): heard "{f.asr_heard}", '
        f'likely "{f.asr_suggested}".'
        for f in suspects
    ]
    # Prepare-phase flags no fact picked up: clinical ones individually, the rest on one line.
    covered = {canon(f.asr_heard) for f in facts if f.asr_heard}
    unused = [f for f in flags if canon(f.heard) not in covered]
    items += [
        f'Possible mis-transcription: heard "{f.heard}", likely "{f.suggested}" '
        f"(U{f.utterance_id})."
        for f in unused
        if f.clinical
    ]

    # Everything left out is named, diagnoses and safety-critical facts first.
    left_out = sorted(
        (r for r in rejections if r.category), key=lambda r: r.category not in ALWAYS_FIRST
    )
    items += [
        f'Left out, could not be verified ({r.category}): "{r.item}" ({r.reason}).'
        for r in left_out
    ]
    items += [f'Removed sentence: "{r.item}" ({r.reason}).' for r in rejections if not r.category]
    items += doubts
    if unsure := [f.text.rstrip(".") for f in facts if "unclear" in f.speaker]:
        items.append("Who said this could not be determined: " + "; ".join(unsure) + ".")

    categories = {f.category for f in facts}
    items += [MISSING[c] for c in EXPECTED.get(encounter.encounter_type, ()) if c not in categories]

    if sensitive := [f.text.rstrip(".") for f in facts if f.sensitive]:
        items.append(
            "Sensitive content, consider restricting from patient-portal release: "
            + "; ".join(sensitive)
            + "."
        )
    if minor := [f'"{f.heard}" -> "{f.suggested}"' for f in unused if not f.clinical]:
        items.append("Minor transcription flags: " + ", ".join(minor) + ".")
    return items
