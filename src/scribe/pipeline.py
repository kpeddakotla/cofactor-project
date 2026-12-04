"""Per transcript: normalize (code) -> draft (LLM) -> ground (code) -> verify (LLM) -> render."""

from pathlib import Path

from scribe import stages
from scribe.config import Settings
from scribe.grounding import ground
from scribe.llm import LLM
from scribe.normalize import normalize
from scribe.render import build_header, render
from scribe.review import build_verify_items
from scribe.schemas import Note


def build_notes(llm: LLM, settings: Settings, source: str, raw: str) -> list[Note]:
    utterances = normalize(raw)
    if not utterances:
        raise ValueError("empty transcript")
    before = dict(llm.usage)

    result = stages.draft(llm, settings, utterances)
    problems = stages.split_problems(result, utterances)

    # Each encounter is grounded only against its own lines, so patients cannot mix.
    scopes = [
        [u for u in utterances if e.segment.start <= u.id <= e.segment.end]
        for e in result.encounters
    ]
    grounded = [ground(e, scope) for e, scope in zip(result.encounters, scopes, strict=True)]
    checked = stages.verify(llm, settings, [(s, f) for f, s, _ in grounded])
    # Usage covers the whole file, since both calls are shared by its encounters.
    usage = {f"file_{k}": round(llm.usage[k] - before[k], 2) for k in before}

    notes = []
    for encounter, scope, (facts, _, rejected), (sentences, removed, doubts) in zip(
        result.encounters, scopes, grounded, checked, strict=True
    ):
        rejections = rejected + removed
        dropped = sum(r.stage == "facts" for r in rejections)
        notes.append(
            Note(
                source=source,
                segment=encounter.segment,
                header=build_header(encounter, facts, scope),
                utterances=scope,
                facts=facts,
                sentences=sentences,
                rejections=rejections,
                verify_items=problems
                + build_verify_items(
                    encounter.contradictions, facts, rejections, doubts, encounter.segment
                ),
                metrics=usage
                | {
                    "facts_kept": len(facts),
                    "facts_dropped": dropped,
                    "sentences_removed": len(rejections) - dropped,
                },
            )
        )
    return notes


def process_file(llm: LLM, settings: Settings, path: Path, out_dir: Path) -> list[str]:
    """Write one note per encounter. Returns error messages so one file cannot stop the batch."""
    try:
        notes = build_notes(llm, settings, path.name, path.read_text(encoding="utf-8"))
        out_dir.mkdir(parents=True, exist_ok=True)
        for number, note in enumerate(notes, start=1):
            name = path.stem if len(notes) == 1 else f"{path.stem}_part{number}"
            (out_dir / f"{name}.md").write_text(render(note), encoding="utf-8")
            (out_dir / f"{name}.json").write_text(note.model_dump_json(indent=2), encoding="utf-8")
    except Exception as error:
        return [f"{path.name}: {error}"]
    return []
