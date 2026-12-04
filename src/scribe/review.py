"""Build the "Items to Verify Before Signing" list (no LLM). Safety items come first."""

from scribe.grounding import canon, words
from scribe.schemas import CODE_RENDERED, Extraction, Fact, Rejection, Segment

# Allergen -> terms in a plan that would conflict with it.
CONFLICTS = {
    "penicillin": {"penicillin", "amoxicillin", "augmentin", "ampicillin"},
    "sulfa": {"sulfa", "sulfamethoxazole", "bactrim"},
    "morphine": {"morphine"},
}


def allergy_conflicts(facts: list[Fact]) -> list[str]:
    plans = [f for f in facts if f.category == "plan"]
    items = []
    for allergy in (f for f in facts if f.category == "allergy" and f.assertion != "absent"):
        named = set(words(f"{allergy.text} {allergy.asr_suggested}"))
        for allergen, risky in CONFLICTS.items():
            if allergen not in named:
                continue
            for plan in plans:
                if risky & set(words(plan.text)):
                    items.append(f"ALLERGY CONFLICT: {allergen} allergy vs plan '{plan.text}'.")
            if any("antibiotic" in canon(p.text) for p in plans):
                items.append(f"Antibiotics are in the plan and a {allergen} allergy is recorded.")
    return items


def build_verify_items(
    extraction: Extraction,
    facts: list[Fact],
    rejections: list[Rejection],
    doubts: list[str],
    encounter: Segment,
) -> list[str]:
    items = allergy_conflicts(facts)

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

    # A rejected safety-critical fact must never disappear silently.
    for r in rejections:
        if r.stage == "facts" and r.category in CODE_RENDERED:
            items.append(
                f'Left out, could not be verified ({r.category}): "{r.item}" ({r.reason}).'
            )

    items += [f"Possible contradiction: {c}" for c in extraction.contradictions]
    items += [
        f'Removed sentence: "{r.item}" ({r.reason}).' for r in rejections if r.stage != "facts"
    ]
    items += doubts

    categories = {f.category for f in facts}
    if encounter.encounter_type != "administrative":
        for category, message in (
            ("allergy", "Allergy status was not documented."),
            ("vital", "No vital signs were documented."),
            ("plan", "No plan was documented."),
        ):
            if category not in categories:
                items.append(message)
    if encounter.label == "UNVERIFIED SPLIT":
        items.append("Encounter boundaries could not be validated; check for multiple visits.")

    if sensitive := [f.text for f in facts if f.sensitive]:
        items.append(
            "Sensitive content, consider restricting from patient-portal release: "
            + "; ".join(sensitive)
        )

    other_dropped = sum(r.stage == "facts" and r.category not in CODE_RENDERED for r in rejections)
    if other_dropped:
        items.append(f"{other_dropped} other extracted statement(s) failed grounding (see JSON).")
    return items
