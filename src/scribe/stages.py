"""The two LLM calls: draft everything, then verify independently. Code grounds in between."""

from scribe.config import PROMPTS_DIR, Settings
from scribe.llm import LLM
from scribe.normalize import render_transcript
from scribe.schemas import Draft, Fact, Rejection, Sentence, Utterance, Verdicts

# One encounter's grounded sentences and facts.
Grounded = tuple[list[Sentence], list[Fact]]
# Per encounter: kept sentences, removed sentences, doubts for the clinician.
Checked = tuple[list[Sentence], list[Rejection], list[str]]


def _prompt(name: str) -> str:
    return (PROMPTS_DIR / f"{name}.md").read_text(encoding="utf-8")


def draft(llm: LLM, settings: Settings, utterances: list[Utterance]) -> Draft:
    result = llm.parse(
        _prompt("draft"), render_transcript(utterances), Draft, settings.model, "medium"
    )
    if not result.encounters:
        raise ValueError("the model returned no encounters")
    return result


def split_problems(result: Draft, utterances: list[Utterance]) -> list[str]:
    """Encounters must be in order and cover every utterance exactly once."""
    expected = utterances[0].id
    for encounter in result.encounters:
        segment = encounter.segment
        if segment.start != expected or segment.end < segment.start:
            break
        expected = segment.end + 1
    else:
        if expected == utterances[-1].id + 1:
            return []
    covered = {i for e in result.encounters for i in range(e.segment.start, e.segment.end + 1)}
    missing = [f"U{u.id}" for u in utterances if u.id not in covered]
    message = "Encounter boundaries could not be validated; check for mixed or missing visits."
    if missing:
        message += f" Not assigned to any encounter: {', '.join(missing)}."
    return [message]


def verify(llm: LLM, settings: Settings, encounters: list[Grounded]) -> list[Checked]:
    """One call on a second model for the whole file. Fails closed: an unchecked sentence
    is flagged for the clinician."""
    items = []
    for sentences, facts in encounters:
        by_id = {f.id: f for f in facts}
        for sentence in sentences:
            # Each item carries only its own source quotes, never the rest of the note.
            quotes = " / ".join(f'"{by_id[i].quote}"' for i in sentence.fact_ids)
            items.append(f"Item {len(items)}\nSentence: {sentence.text}\nSource quotes: {quotes}")

    verdicts = {}
    if items:
        try:
            result = llm.parse(
                _prompt("verify"), "\n\n".join(items), Verdicts, settings.verify_model, "low"
            )
            verdicts = {v.index: v for v in result.verdicts}
        except Exception as error:
            print(f"warning: verification failed, sentences left unchecked: {error}")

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
                doubts.append(f'Not checked by the verifier: "{sentence.text}"')
            elif verdict.verdict == "unsupported":
                doubts.append(f'Possibly unsupported: "{sentence.text}" ({verdict.reason})')
        results.append((kept, removed, doubts))
    return results
