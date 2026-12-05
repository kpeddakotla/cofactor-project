"""Per transcript file:
normalize (code) -> redact PHI (local) -> prepare (LLM) -> extract (LLM) -> ground facts (code)
-> write (LLM) -> ground sentences (code) -> validate (optional LLM) -> review and render (code).
"""

from pathlib import Path

from scribe import stages
from scribe.config import Settings
from scribe.grounding import ground_facts, ground_sentences
from scribe.llm import LLM
from scribe.normalize import normalize
from scribe.redact import Ner, Redactor, load_ner
from scribe.render import build_header, render, render_review
from scribe.review import build_verify_items
from scribe.schemas import Note, Utterance


def redact_utterances(redactor: Redactor, utterances: list[Utterance]) -> list[Utterance]:
    count = len(utterances)
    texts = redactor.redact([u.text for u in utterances] + [u.speaker for u in utterances])
    return [
        u.model_copy(update={"text": texts[i], "speaker": texts[count + i]})
        for i, u in enumerate(utterances)
    ]


def restore_note(redactor: Redactor, note: Note) -> Note:
    """Put the identifiers back, locally. Turn offsets are recomputed for the longer text."""
    restored = Note.model_validate(redactor.restore_data(note.model_dump()))
    for before, after in zip(note.utterances, restored.utterances, strict=True):
        for old, new in zip(before.turns, after.turns, strict=True):
            new.start = len(redactor.restore(before.text[: old.start]))
    return restored


def build_notes(
    llm: LLM, settings: Settings, source: str, raw: str, ner: Ner | None = None
) -> list[Note]:
    utterances = normalize(raw)
    if not utterances:
        raise ValueError("empty transcript")
    redactor = None
    if settings.redact:
        # Everything after this line, including prompts and the cache, sees placeholders only.
        redactor = Redactor(ner or load_ner())
        utterances = redact_utterances(redactor, utterances)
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
    checked = stages.validate(llm, settings, kept, scopes)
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
        if redactor and settings.deidentified_output:
            items.append("Identifiers are redacted in this copy.")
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
    if redactor and not settings.deidentified_output:
        notes = [restore_note(redactor, note) for note in notes]
    return notes


def process_file(
    llm: LLM, settings: Settings, path: Path, out_dir: Path, ner: Ner | None = None
) -> list[str]:
    """Write a note, review page and JSON per encounter. Errors are returned, not raised."""
    try:
        notes = build_notes(llm, settings, path.name, path.read_text(encoding="utf-8"), ner)
        out_dir.mkdir(parents=True, exist_ok=True)
        for number, note in enumerate(notes, start=1):
            name = path.stem if len(notes) == 1 else f"{path.stem}_part{number}"
            review = f"{name}_review.md"
            (out_dir / f"{name}.md").write_text(render(note, review), encoding="utf-8")
            (out_dir / review).write_text(render_review(note, f"{name}.md"), encoding="utf-8")
            (out_dir / f"{name}.json").write_text(note.model_dump_json(indent=2), encoding="utf-8")
    except Exception as error:
        return [f"{path.name}: {error}"]
    return []
