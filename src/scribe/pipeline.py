"""Per transcript file:
normalize (code) -> prepare (LLM) -> extract (LLM) -> ground facts (code)
-> write (LLM) -> ground sentences (code) -> validate (optional LLM) -> review and render (code).
"""

from pathlib import Path

from scribe import stages
from scribe.config import Settings
from scribe.grounding import ground_facts, ground_sentences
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

    prep = stages.prepare(llm, settings, utterances)
    labelled, flags, problems = stages.apply_preparation(prep, utterances)
    encounters = prep.encounters
    # Every later step sees only its own encounter's lines, so patients cannot mix.
    scopes = [[u for u in labelled if e.start <= u.id <= e.end] for e in encounters]

    extracted = stages.extract(llm, settings, scopes, encounters, flags)
    grounded = [
        ground_facts(facts, scope) for (facts, _), scope in zip(extracted, scopes, strict=True)
    ]
    facts = [kept for kept, _ in grounded]

    written = stages.write(llm, settings, encounters, facts)
    prose = [ground_sentences(s, f) for s, f in zip(written, facts, strict=True)]
    kept = [(f, sentences) for f, (sentences, _) in zip(facts, prose, strict=True)]
    checked = stages.validate(llm, settings, kept)
    # Usage covers the whole file, since the calls are shared by its encounters.
    usage = {f"file_{k}": round(llm.usage[k] - before[k], 2) for k in before}

    notes = []
    for i, encounter in enumerate(encounters):
        encounter_facts, sentences, removed, doubts = checked[i]
        rejections = grounded[i][1] + prose[i][1] + removed
        scope_ids = {u.id for u in scopes[i]}
        scope_flags = [f for f in flags if f.utterance_id in scope_ids]
        items = problems + build_verify_items(
            extracted[i][1], encounter_facts, rejections, doubts, encounter, scope_flags
        )
        if not settings.validate:
            items.append(
                "Independent validation was skipped: negation, attribution and terminology "
                "were not checked."
            )
        dropped = sum(bool(r.category) for r in rejections)  # only fact rejections have one
        notes.append(
            Note(
                source=source,
                encounter=encounter,
                header=build_header(encounter, encounter_facts, scopes[i]),
                utterances=scopes[i],
                facts=encounter_facts,
                sentences=sentences,
                rejections=rejections,
                verify_items=items,
                metrics=usage
                | {
                    "facts_kept": len(encounter_facts),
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
