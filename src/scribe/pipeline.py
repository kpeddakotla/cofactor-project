"""Run the stages for each transcript and write the note plus its JSON sidecar."""

from pathlib import Path

from scribe import stages
from scribe.config import Settings
from scribe.llm import LLM
from scribe.normalize import normalize
from scribe.render import build_header, render
from scribe.review import build_verify_items
from scribe.schemas import Note, Segment, Utterance


def build_note(
    llm: LLM, settings: Settings, source: str, utterances: list[Utterance], encounter: Segment
) -> Note:
    before = dict(llm.usage)
    scope = [u for u in utterances if encounter.start <= u.id <= encounter.end]

    extraction, facts, dropped = stages.extract(llm, settings, scope, encounter)
    sentences, prose_rejected = stages.compose(llm, settings, facts, encounter)
    sentences, verify_rejected, doubts = stages.verify(llm, settings, sentences, facts)

    rejections = dropped + prose_rejected + verify_rejected
    metrics = {k: round(llm.usage[k] - before[k], 2) for k in before}
    metrics |= {"facts_kept": len(facts), "facts_dropped": len(dropped)}
    metrics |= {"sentences_removed": len(prose_rejected) + len(verify_rejected)}
    return Note(
        source=source,
        segment=encounter,
        header=build_header(extraction, facts, scope),
        utterances=scope,
        facts=facts,
        sentences=sentences,
        rejections=rejections,
        verify_items=build_verify_items(extraction, facts, rejections, doubts, encounter),
        metrics=metrics,
    )


def process_file(llm: LLM, settings: Settings, path: Path, out_dir: Path) -> list[str]:
    """Write one note per encounter. Returns error messages; one failure does not stop others."""
    utterances = normalize(path.read_text(encoding="utf-8"))
    if not utterances:
        return [f"{path.name}: empty transcript"]
    try:
        encounters = stages.segment(llm, settings, utterances)
    except Exception as error:
        return [f"{path.name}: segmentation failed: {error}"]

    errors = []
    out_dir.mkdir(parents=True, exist_ok=True)
    for number, encounter in enumerate(encounters, start=1):
        name = path.stem if len(encounters) == 1 else f"{path.stem}_part{number}"
        try:
            note = build_note(llm, settings, path.name, utterances, encounter)
        except Exception as error:
            errors.append(f"{name}: {error}")
            continue
        (out_dir / f"{name}.md").write_text(render(note), encoding="utf-8")
        (out_dir / f"{name}.json").write_text(note.model_dump_json(indent=2), encoding="utf-8")
    return errors
