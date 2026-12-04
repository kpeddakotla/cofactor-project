"""The LLM phases: prepare -> extract -> write -> validate. Code checks each one's output."""

from scribe.config import PROMPTS_DIR, Settings
from scribe.grounding import canon
from scribe.llm import LLM
from scribe.normalize import render_transcript
from scribe.schemas import (
    CODE_RENDERED,
    AsrFlag,
    Encounter,
    Extraction,
    Fact,
    Narrative,
    Preparation,
    Rejection,
    Sentence,
    Utterance,
    Verdicts,
)

# Per encounter: kept sentences, removed sentences, doubts for the clinician.
Checked = tuple[list[Sentence], list[Rejection], list[str]]


def _prompt(name: str) -> str:
    return (PROMPTS_DIR / f"{name}.md").read_text(encoding="utf-8")


# --- Phase 1: prepare ---
def prepare(llm: LLM, settings: Settings, utterances: list[Utterance]) -> Preparation:
    result = llm.parse(
        _prompt("prepare"), render_transcript(utterances), Preparation, settings.model, "low"
    )
    if not result.encounters:
        raise ValueError("the model returned no encounters")
    return result


def apply_preparation(
    prep: Preparation, utterances: list[Utterance]
) -> tuple[list[Utterance], list[AsrFlag], list[str]]:
    """Attach roles to the unchanged text and keep only ASR flags whose word really occurs."""
    roles = {s.id: s.role for s in prep.speakers}
    labelled = [u.model_copy(update={"role": roles.get(u.id, "unclear")}) for u in utterances]
    by_id = {u.id: u for u in utterances}
    flags = [
        f
        for f in prep.asr_flags
        if f.utterance_id in by_id and canon(f.heard) in canon(by_id[f.utterance_id].text)
    ]
    return labelled, flags, split_problems(prep.encounters, utterances)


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
    missing = [f"U{u.id}" for u in utterances if u.id not in covered]
    message = "Encounter boundaries could not be validated; check for mixed or missing visits."
    if missing:
        message += f" Not assigned to any encounter: {', '.join(missing)}."
    return [message]


# --- Phase 2: extract ---
def extract(
    llm: LLM,
    settings: Settings,
    scopes: list[list[Utterance]],
    encounters: list[Encounter],
    flags: list[AsrFlag],
) -> list[tuple[list[Fact], list[str]]]:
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
    per_encounter: list[tuple[list[Fact], list[str]]] = [([], []) for _ in encounters]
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
            f'{f.id} [{f.section}/{f.category}/{f.assertion}/{f.speaker}] {f.text} | "{f.quote}"'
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
def validate(
    llm: LLM, settings: Settings, encounters: list[tuple[list[Sentence], list[Fact]]]
) -> list[Checked]:
    """One call on a smaller model for the whole file. Fails closed: a sentence without a
    verdict is flagged for the clinician."""
    if not settings.validate:
        return [(sentences, [], []) for sentences, _ in encounters]

    items = []
    for sentences, facts in encounters:
        by_id = {f.id: f for f in facts}
        for sentence in sentences:
            # Each item carries only its own source quotes, never the rest of the note.
            cited = [by_id[i] for i in sentence.fact_ids]
            quotes = " / ".join(f'"{f.quote}"' for f in cited)
            item = f"Item {len(items)}\nSentence: {sentence.text}\nSource quotes: {quotes}"
            # Same ASR corrections the writer saw, so a correct fix is not judged unsupported.
            asr = [
                f'heard "{f.asr_heard}", likely "{f.asr_suggested}"' for f in cited if f.asr_heard
            ]
            items.append(f"{item}\nLikely mis-transcriptions: {'; '.join(asr)}" if asr else item)

    verdicts = {}
    if items:
        try:
            result = llm.parse(
                _prompt("validate"), "\n\n".join(items), Verdicts, settings.verify_model, "low"
            )
            verdicts = {v.index: v for v in result.verdicts}
        except Exception as error:
            print(f"warning: validation failed, sentences left unchecked: {error}")

    results, index = [], 0
    for sentences, _ in encounters:
        kept, removed, doubts = [], [], []
        for sentence in sentences:
            verdict = verdicts.get(index)
            index += 1
            if verdict and verdict.verdict == "contradicted":
                removed.append(Rejection(item=sentence.text, reason=verdict.reason, stage="verify"))
                continue
            kept.append(sentence)
            if verdict is None:
                doubts.append(f'Not checked by the validator: "{sentence.text}"')
            elif verdict.verdict == "unsupported":
                doubts.append(f'Possibly unsupported: "{sentence.text}" ({verdict.reason})')
        results.append((kept, removed, doubts))
    return results
