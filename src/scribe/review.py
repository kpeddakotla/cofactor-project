"""Build the "Items to Verify Before Signing" list (no LLM). Safety items come first."""

from scribe.grounding import canon
from scribe.schemas import CODE_RENDERED, AsrFlag, Encounter, Fact, Rejection

# Rejected facts in these categories are named in the review list, never just counted.
ALWAYS_NAMED = CODE_RENDERED | {"impression"}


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
    # Flags from the prepare phase that no fact picked up are still worth a look.
    covered = {canon(f.asr_heard) for f in facts if f.asr_heard}
    items += [
        f'Possible mis-transcription: heard "{f.heard}", likely "{f.suggested}" '
        f"(U{f.utterance_id})."
        for f in flags
        if canon(f.heard) not in covered
    ]

    # A rejected diagnosis or safety-critical fact must never disappear silently.
    for r in rejections:
        if r.stage in ("facts", "verify") and r.category in ALWAYS_NAMED:
            items.append(
                f'Left out, could not be verified ({r.category}): "{r.item}" ({r.reason}).'
            )

    items += [f'Removed sentence: "{r.item}" ({r.reason}).' for r in rejections if not r.category]
    items += doubts
    if unsure := [f.text for f in facts if "unclear" in f.speaker]:
        items.append("Who said this could not be determined: " + "; ".join(unsure))

    categories = {f.category for f in facts}
    if encounter.encounter_type != "administrative":
        for category, message in (
            ("allergy", "Allergy status was not documented."),
            ("vital", "No vital signs were documented."),
            ("plan", "No plan was documented."),
        ):
            if category not in categories:
                items.append(message)

    if sensitive := [f.text for f in facts if f.sensitive]:
        items.append(
            "Sensitive content, consider restricting from patient-portal release: "
            + "; ".join(sensitive)
        )

    other_dropped = sum(bool(r.category) and r.category not in ALWAYS_NAMED for r in rejections)
    if other_dropped:
        items.append(
            f"{other_dropped} other extracted statement(s) could not be verified (see JSON)."
        )
    return items
