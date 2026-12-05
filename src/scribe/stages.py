"""The LLM phases: prepare -> extract -> write -> validate. Code checks each one's output."""

from scribe.config import PROMPTS_DIR, Settings
from scribe.grounding import ROLE_TAG, canon, find_words, word_spans, words
from scribe.llm import LLM
from scribe.normalize import render_transcript
from scribe.schemas import (
    CODE_RENDERED,
    AsrFlag,
    Encounter,
    ExtractedFact,
    Extraction,
    Fact,
    Narrative,
    Preparation,
    Rejection,
    Sentence,
    Turn,
    TurnMarker,
    Utterance,
    Verdicts,
)

# Per encounter: kept facts, kept sentences, removed items, doubts for the clinician.
Checked = tuple[list[Fact], list[Sentence], list[Rejection], list[str]]

# How each assertion is stated to the validator, so it can check negation and attribution.
ASSERTION_MEANING = {
    "present": "true of the patient now",
    "absent": "absent: denied or negative",
    "possible": "suspected or possible, not confirmed",
    "historical": "the patient's past history",
    "family": "about a relative, not the patient",
}


REDACTION_NOTE = (
    "\nTokens such as [NAME_A] or [DATE_B] stand for redacted identifiers. Treat each as that "
    "name or value, and copy it exactly, brackets included.\n"
)


def _prompt(name: str) -> str:
    return (PROMPTS_DIR / f"{name}.md").read_text(encoding="utf-8") + REDACTION_NOTE


# --- Phase 1: prepare ---
def prepare(llm: LLM, settings: Settings, utterances: list[Utterance]) -> Preparation:
    result = llm.parse(
        _prompt("prepare"), render_transcript(utterances), Preparation, settings.model, "medium"
    )
    if not result.encounters:
        raise ValueError("the model returned no encounters")
    return result


def locate_turns(text: str, markers: list[TurnMarker]) -> list[Turn]:
    """Turn the model's markers into offsets. If any marker is not in the line, in order,
    the whole line is left unclear rather than guessed."""
    spans = word_spans(text)
    line = [word for word, _, _ in spans]
    turns, begin = [], 0
    for marker in markers:
        index = find_words(line, words(marker.starts_with), begin)
        if index < 0:
            return []
        start = spans[index][1] if index else 0
        while start and not text[start - 1].isspace():  # keep a leading "[" or quote mark
            start -= 1
        turns.append(Turn(start=start, role=marker.role))
        begin = index + 1
    if turns and turns[0].start > 0:  # words before the first marker have no known speaker
        turns.insert(0, Turn(start=0, role="unclear"))
    return turns


def apply_preparation(
    prep: Preparation, utterances: list[Utterance]
) -> tuple[list[Utterance], list[AsrFlag], list[str]]:
    """Attach speaker turns to the unchanged text; keep only ASR flags whose word occurs."""
    markers: dict[int, list[TurnMarker]] = {}
    for marker in prep.turns:
        markers.setdefault(marker.utterance_id, []).append(marker)
    labelled = [
        u.model_copy(update={"turns": locate_turns(u.text, markers.get(u.id, []))})
        for u in utterances
    ]
    by_id = {u.id: u for u in utterances}
    flags = [
        f
        for f in prep.asr_flags
        if f.utterance_id in by_id and canon(f.heard) in canon(by_id[f.utterance_id].text)
    ]
    return labelled, flags, split_problems(prep.encounters, utterances)


def _ranges(ids: list[int]) -> str:
    """[1, 2, 3, 7] -> "U1-U3, U7"."""
    runs: list[list[int]] = []
    for i in ids:
        if runs and i == runs[-1][1] + 1:
            runs[-1][1] = i
        else:
            runs.append([i, i])
    return ", ".join(f"U{a}" if a == b else f"U{a}-U{b}" for a, b in runs)


def split_problems(encounters: list[Encounter], utterances: list[Utterance]) -> list[str]:
    """Encounters must be in order and cover every utterance exactly once."""
    expected = utterances[0].id
    for encounter in encounters:
        if encounter.start != expected or encounter.end < encounter.start:
            break
        expected = encounter.end + 1
    else:
        if expected == utterances[-1].id + 1:
            return []
    covered = {i for e in encounters for i in range(e.start, e.end + 1)}
    missing = _ranges([u.id for u in utterances if u.id not in covered])
    message = "Encounter boundaries could not be validated; check for mixed or missing visits."
    if missing:
        message += f" Not assigned to any encounter: {missing}."
    return [message]


# --- Phase 2: extract ---
def extract(
    llm: LLM,
    settings: Settings,
    scopes: list[list[Utterance]],
    encounters: list[Encounter],
    flags: list[AsrFlag],
) -> list[tuple[list[ExtractedFact], list[str]]]:
    """One call for the file; each encounter is a separate, numbered section of the input."""
    blocks = []
    for index, (encounter, scope) in enumerate(zip(encounters, scopes, strict=True)):
        ids = {u.id for u in scope}
        hints = [f'U{f.utterance_id}: "{f.heard}" may be "{f.suggested}"' for f in flags]
        hints = [h for h, f in zip(hints, flags, strict=True) if f.utterance_id in ids]
        blocks.append(
            f"=== Encounter {index}: {encounter.encounter_type}, {encounter.label} ===\n"
            + render_transcript(scope, with_roles=True)
            + ("\nPossible mis-transcriptions:\n" + "\n".join(hints) if hints else "")
        )
    result = llm.parse(
        _prompt("extract"), "\n\n".join(blocks), Extraction, settings.model, "medium"
    )

    # Results are matched by index; anything the model mislabels is ignored, not guessed at.
    per_encounter: list[tuple[list[ExtractedFact], list[str]]] = [([], []) for _ in encounters]
    for item in result.encounters:
        if 0 <= item.encounter_index < len(encounters):
            per_encounter[item.encounter_index] = (item.facts, item.contradictions)
    return per_encounter


# --- Phase 3: write ---
def write(
    llm: LLM, settings: Settings, encounters: list[Encounter], facts: list[list[Fact]]
) -> list[list[Sentence]]:
    """The writer sees verified narrative facts only: never the transcript, never the
    safety-critical facts that code prints itself."""
    blocks = []
    for index, (encounter, encounter_facts) in enumerate(zip(encounters, facts, strict=True)):
        lines = [
            f"{f.id} [{f.section}/{f.category}/{f.assertion}] {f.text} | "
            f'"{f.tagged_quote or f.quote}"'
            for f in encounter_facts
            if f.category not in CODE_RENDERED
        ]
        if lines:
            blocks.append(
                f"=== Encounter {index}: {encounter.encounter_type} ===\n" + "\n".join(lines)
            )
    if not blocks:
        return [[] for _ in encounters]

    result = llm.parse(_prompt("write"), "\n\n".join(blocks), Narrative, settings.model, "medium")
    sentences: list[list[Sentence]] = [[] for _ in encounters]
    for item in result.encounters:
        if 0 <= item.encounter_index < len(encounters):
            sentences[item.encounter_index] = item.sentences
    return sentences


# --- Phase 4: validate (optional) ---
def _asr_note(facts: list[Fact]) -> str:
    # Same ASR corrections the writer saw, so a correct fix is not judged unsupported.
    notes = [f'heard "{f.asr_heard}", likely "{f.asr_suggested}"' for f in facts if f.asr_heard]
    return f"\nLikely mis-transcriptions: {'; '.join(notes)}" if notes else ""


def _coverage(index: int, facts: list[Fact], scope: list[Utterance]) -> str:
    claims = "\n".join(f"- {f.text}" for f in facts) or "- (nothing)"
    transcript = render_transcript(scope, with_roles=True)
    header = f"=== Coverage check, encounter {index} ==="
    return f"{header}\nExtracted:\n{claims}\nTranscript:\n{transcript}"


def validate(
    llm: LLM,
    settings: Settings,
    encounters: list[tuple[list[Fact], list[Sentence]]],
    scopes: list[list[Utterance]] | None = None,
) -> list[Checked]:
    """Independent meaning check of every fact and sentence against only its own quotes,
    in one call on a smaller model. Fails closed: an item without a verdict is flagged."""
    if not settings.validate:
        return [(facts, sentences, [], []) for facts, sentences in encounters]

    items = []
    for facts, sentences in encounters:
        by_id = {f.id: f for f in facts}
        for f in facts:
            items.append(
                f"Item {len(items)} (fact)\nClaim: {f.text}\n"
                f"Recorded as: {ASSERTION_MEANING[f.assertion]}\n"
                f'Source quote: "{f.tagged_quote or f.quote}"{_asr_note([f])}'
                + (f"\nAlso listed as the diagnosis: {f.diagnosis}" if f.diagnosis else "")
            )
        for sentence in sentences:
            cited = [by_id[i] for i in sentence.fact_ids]
            quotes = " / ".join(f'"{f.tagged_quote or f.quote}"' for f in cited)
            items.append(
                f"Item {len(items)} (sentence)\nClaim: {sentence.text}\n"
                f"Source quotes: {quotes}{_asr_note(cited)}"
            )

    # The same call also looks for clinically relevant statements nothing captured.
    coverage = [
        _coverage(i, facts, scope)
        for i, ((facts, _), scope) in enumerate(zip(encounters, scopes or [], strict=False))
    ]
    verdicts, missed = {}, []
    if items or coverage:
        try:
            result = llm.parse(
                _prompt("validate"),
                "\n\n".join(items + coverage),
                Verdicts,
                settings.verify_model,
                "low",
            )
            verdicts = {v.index: v for v in result.verdicts}
            missed = result.missed
        except Exception as error:
            print(f"warning: validation failed, items left unchecked: {error}")

    results, index = [], 0
    for number, (facts, sentences) in enumerate(encounters):
        kept_facts, kept_sentences, removed, doubts = [], [], [], []
        for f in facts:
            verdict = verdicts.get(index)
            index += 1
            if verdict and verdict.verdict == "contradicted":
                removed.append(
                    Rejection(
                        item=f.text, reason=verdict.reason, stage="verify", category=f.category
                    )
                )
                continue
            confirmed = verdict is not None and verdict.verdict == "supported"
            kept_facts.append(f.model_copy(update={"unverified": not confirmed}))
            if verdict is None:
                doubts.append(f'Not checked by the validator ({f.category}): "{f.text}"')
            elif verdict.verdict == "unsupported":
                doubts.append(f'Possibly unsupported ({f.category}): "{f.text}" ({verdict.reason})')

        kept_ids = {f.id for f in kept_facts}
        for sentence in sentences:
            verdict = verdicts.get(index)
            index += 1
            if not set(sentence.fact_ids) <= kept_ids:
                reason = "cites a fact the validator rejected"
                removed.append(Rejection(item=sentence.text, reason=reason, stage="verify"))
            elif verdict and verdict.verdict != "supported":
                # Nothing unproven stays in the note body; the review list shows what was cut.
                reason = f"{verdict.verdict}: {verdict.reason}"
                removed.append(Rejection(item=sentence.text, reason=reason, stage="verify"))
            else:
                kept_sentences.append(sentence)
                if verdict is None:
                    doubts.append(f'Not checked by the validator: "{sentence.text}"')
        if scopes:
            transcript = canon(" ".join(u.text for u in scopes[number]))
            for m in missed:
                quote = ROLE_TAG.sub("", m.quote)
                # Only shown if the quote really is in this encounter; never added to the note.
                if m.encounter_index == number and words(quote) and canon(quote) in transcript:
                    doubts.append(f'Possibly missed: {m.summary.rstrip(".")} ("{quote.strip()}")')
        results.append((kept_facts, kept_sentences, removed, doubts))
    return results
