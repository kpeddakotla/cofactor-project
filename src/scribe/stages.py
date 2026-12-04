"""The four LLM stages. Each one's output is checked by code before it is used."""

from scribe.config import PROMPTS_DIR, Settings
from scribe.grounding import check_fact, check_sentence
from scribe.llm import LLM
from scribe.normalize import render_transcript
from scribe.schemas import (
    CODE_RENDERED,
    Composition,
    Extraction,
    Fact,
    Rejection,
    Segment,
    Segmentation,
    Sentence,
    Utterance,
    Verdicts,
)


def _prompt(name: str) -> str:
    return (PROMPTS_DIR / f"{name}.md").read_text(encoding="utf-8")


def valid_segments(segments: list[Segment], utterances: list[Utterance]) -> bool:
    """Segments must be in order and cover every utterance exactly once."""
    expected = utterances[0].id
    for segment in segments:
        if segment.start != expected or segment.end < segment.start:
            return False
        expected = segment.end + 1
    return expected == utterances[-1].id + 1


def segment(llm: LLM, settings: Settings, utterances: list[Utterance]) -> list[Segment]:
    result = llm.parse(
        _prompt("segment"), render_transcript(utterances), Segmentation, settings.model, "low"
    )
    if valid_segments(result.segments, utterances):
        return result.segments
    # Fail safe: keep the whole file as one encounter and tell the clinician.
    return [
        Segment(
            start=utterances[0].id,
            end=utterances[-1].id,
            encounter_type="clinical_visit",
            label="UNVERIFIED SPLIT",
        )
    ]


def extract(
    llm: LLM, settings: Settings, utterances: list[Utterance], encounter: Segment
) -> tuple[Extraction, list[Fact], list[Rejection]]:
    user = f"Encounter type: {encounter.encounter_type}\n\n{render_transcript(utterances)}"
    extraction = llm.parse(_prompt("extract"), user, Extraction, settings.model, "medium")

    facts, rejections = [], []
    for number, raw in enumerate(extraction.facts, start=1):
        if reason := check_fact(raw, utterances):
            rejections.append(
                Rejection(item=raw.text, reason=reason, stage="facts", category=raw.category)
            )
        else:
            facts.append(Fact(id=f"F{number}", **raw.model_dump()))
    return extraction, facts, rejections


def compose(
    llm: LLM, settings: Settings, facts: list[Fact], encounter: Segment
) -> tuple[list[Sentence], list[Rejection]]:
    narrative = [f for f in facts if f.category not in CODE_RENDERED]
    if not narrative:
        return [], []
    lines = [
        f'{f.id} [{f.section}/{f.category}/{f.assertion}] {f.text} | quote: "{f.quote}"'
        for f in narrative
    ]
    user = f"Encounter type: {encounter.encounter_type}\n\n" + "\n".join(lines)
    composition = llm.parse(_prompt("compose"), user, Composition, settings.model, "medium")

    by_id = {f.id: f for f in narrative}
    sentences, rejections = [], []
    for sentence in composition.sentences:
        if reason := check_sentence(sentence, by_id):
            rejections.append(Rejection(item=sentence.text, reason=reason, stage="prose"))
        else:
            sentences.append(sentence)
    return sentences, rejections


def verify(
    llm: LLM, settings: Settings, sentences: list[Sentence], facts: list[Fact]
) -> tuple[list[Sentence], list[Rejection], list[str]]:
    """Independent check on a second model. Returns (kept, removed, doubts to review)."""
    if not sentences:
        return [], [], []
    by_id = {f.id: f for f in facts}
    # Each item carries only its own source quotes, never the rest of the note.
    items = []
    for index, sentence in enumerate(sentences):
        quotes = " / ".join(f'"{by_id[i].quote}"' for i in sentence.fact_ids)
        items.append(f"Item {index}\nSentence: {sentence.text}\nSource quotes: {quotes}")
    result = llm.parse(
        _prompt("verify"), "\n\n".join(items), Verdicts, settings.verify_model, "low"
    )

    verdicts = {v.index: v for v in result.verdicts}
    kept, removed, doubts = [], [], []
    for index, sentence in enumerate(sentences):
        verdict = verdicts.get(index)
        if verdict and verdict.verdict == "contradicted":
            removed.append(Rejection(item=sentence.text, reason=verdict.reason, stage="verify"))
            continue
        kept.append(sentence)
        if verdict is None:
            doubts.append(f'Not checked by the verifier: "{sentence.text}"')
        elif verdict.verdict == "unsupported":
            doubts.append(f'Possibly unsupported: "{sentence.text}" ({verdict.reason})')
    return kept, removed, doubts
