"""Build the "Items to Verify Before Signing" list (no LLM). Safety items come first."""

from scribe.grounding import canon
from scribe.schemas import CODE_RENDERED, AsrFlag, Encounter, Fact, Rejection

# Categories that are always named individually and listed first.
CRITICAL = CODE_RENDERED | {"impression"}

# What a note is expected to contain, by kind of encounter. Missing vital signs are stated in
# the Objective section instead of being repeated here.
EXPECTED = {
    "clinical_visit": ("allergy", "plan"),
    "bad_news_consult": ("plan",),
}
MISSING = {
    "allergy": "Allergy status was not documented.",
    "plan": "No plan was documented.",
}


def _quoted(values: list[str]) -> str:
    return ", ".join(f'"{v}"' for v in dict.fromkeys(values))


def _transcription_items(facts: list[Fact], flags: list[AsrFlag]) -> tuple[list[str], str]:
    """One item per suspected term, safety-critical first; trivial ones share a single line."""
    terms: dict[str, dict] = {}

    def entry(suggested: str) -> dict:
        key = canon(suggested)
        return terms.setdefault(
            key, {"suggested": suggested, "heard": [], "categories": [], "lines": []}
        )

    for f in facts:
        if f.asr_heard:
            term = entry(f.asr_suggested)
            term["heard"].append(f.asr_heard)
            term["categories"].append(f.category)

    covered = {canon(f.asr_heard) for f in facts if f.asr_heard}
    unused = [f for f in flags if canon(f.heard) not in covered]
    for flag in unused:
        if flag.clinical or canon(flag.suggested) in terms:
            term = entry(flag.suggested)
            term["heard"].append(flag.heard)
            term["lines"].append(f"U{flag.utterance_id}")

    items = []
    for term in sorted(terms.values(), key=lambda t: not CRITICAL & set(t["categories"])):
        kinds = ", ".join(dict.fromkeys(term["categories"]))
        label = f" ({kinds})" if kinds else ""
        where = "" if kinds else f" ({', '.join(term['lines'])})"
        items.append(
            f"Possible mis-transcription{label}: heard {_quoted(term['heard'])}, "
            f'likely "{term["suggested"]}"{where}.'
        )
    minor = [
        f'"{f.heard}" -> "{f.suggested}"'
        for f in unused
        if not f.clinical and canon(f.suggested) not in terms
    ]
    return items, "Minor transcription flags: " + ", ".join(minor) + "." if minor else ""


def _speaker_item(facts: list[Fact]) -> list[str]:
    unsure = [f for f in facts if "unclear" in f.speaker]
    if not unsure:
        return []
    named = [f.text.rstrip(".") for f in unsure if f.category in CRITICAL]
    others = len(unsure) - len(named)
    if not named:
        return [f"Who said this could not be determined for {others} statement(s) (see JSON)."]
    rest = f" (and {others} other statement(s), see JSON)" if others else ""
    return [f"Who said this could not be determined: {'; '.join(named)}{rest}."]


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
    transcription, minor = _transcription_items(facts, flags)
    items += transcription

    # Everything left out is named, diagnoses and safety-critical facts first.
    left_out = sorted(
        (r for r in rejections if r.category), key=lambda r: r.category not in CRITICAL
    )
    items += [
        f'Left out, could not be verified ({r.category}): "{r.item}" ({r.reason}).'
        for r in left_out
    ]
    items += [f'Removed sentence: "{r.item}" ({r.reason}).' for r in rejections if not r.category]
    items += doubts
    items += _speaker_item(facts)

    # A rejected item is already listed above, so it is not also reported as undocumented.
    categories = {f.category for f in facts} | {r.category for r in rejections}
    items += [MISSING[c] for c in EXPECTED.get(encounter.encounter_type, ()) if c not in categories]

    # Only disclosed sensitive content; a plain denial is not worth restricting.
    if sensitive := [f.text.rstrip(".") for f in facts if f.sensitive and f.assertion != "absent"]:
        items.append(
            "Sensitive content, consider restricting from patient-portal release: "
            + "; ".join(sensitive)
            + "."
        )
    if minor:
        items.append(minor)
    return items
