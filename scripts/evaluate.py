"""Two light evaluations.

recall:    which must-capture statements (data/gold/<name>.json) appear in a note's facts.
extract:   run only the extraction phase with a real model and score grounding and recall.
validator: how many known-wrong claims the validation model rejects (calls a model).

    python scripts/evaluate.py recall outputs
    python scripts/evaluate.py extract encounter_3 --provider ollama
    python scripts/evaluate.py validator --provider ollama
"""

import argparse
import json
import time
from pathlib import Path

from scribe.config import load_settings
from scribe.grounding import ground_facts, words
from scribe.llm import make_llm
from scribe.normalize import normalize
from scribe.schemas import Encounter, Turn, Verdicts
from scribe.stages import _prompt, extract

GOLD = Path(__file__).resolve().parents[1] / "data" / "gold"
OVERLAP = 0.6  # share of a gold statement's words that one fact quote must contain


def captured(gold_quote: str, fact_quotes: list[str]) -> bool:
    wanted = set(words(gold_quote))
    return any(len(wanted & set(words(q))) >= OVERLAP * len(wanted) for q in fact_quotes)


def recall(folder: Path) -> None:
    for gold_file in sorted(GOLD.glob("encounter_*.json")):
        notes = [
            p
            for p in folder.rglob(f"{gold_file.stem}.json")
            if '"facts"' in p.read_text(encoding="utf-8") and "answers" not in p.parts
        ]
        if not notes:
            continue
        facts = json.loads(notes[0].read_text(encoding="utf-8"))["facts"]
        gold = json.loads(gold_file.read_text(encoding="utf-8"))
        missed = [g["item"] for g in gold if not captured(g["quote"], [f["quote"] for f in facts])]
        print(f"{gold_file.stem}: captured {len(gold) - len(missed)}/{len(gold)}")
        for item in missed:
            print(f"  missed: {item}")


def extraction(name: str, provider: str | None, out: Path) -> None:
    """One single-encounter transcript, extraction only. Speaker turns come from the labels
    where the transcript has them (the patient may be mislabelled); otherwise unclear."""
    settings = load_settings(provider=provider)
    root = GOLD.parents[1]
    utterances = normalize(
        (root / "data" / "raw" / "transcripts" / f"{name}.txt").read_text("utf-8")
    )
    for u in utterances:
        if u.speaker:
            u.turns = [Turn(start=0, role="clinician" if u.speaker.startswith("Dr") else "patient")]
    encounter = Encounter(
        start=1, end=len(utterances), encounter_type="clinical_visit", label=name,
        patient_name="", patient_dob="", date_of_service="", location="", clinician="",
    )  # fmt: skip
    started = time.perf_counter()
    [(raw, contradictions)] = extract(make_llm(settings), settings, [utterances], [encounter], [])
    facts, rejected = ground_facts(raw, utterances)
    gold = json.loads((GOLD / f"{name}.json").read_text(encoding="utf-8"))
    missed = [g["item"] for g in gold if not captured(g["quote"], [f.quote for f in facts])]
    report = {
        "model": settings.model,
        "minutes": round((time.perf_counter() - started) / 60, 1),
        "facts_returned": len(raw),
        "facts_grounded": len(facts),
        "recall": f"{len(gold) - len(missed)}/{len(gold)}",
        "missed": missed,
        "rejected": [f"{r.item} -> {r.reason}" for r in rejected],
        "contradictions": contradictions,
        "facts": [f.model_dump() for f in facts],
    }
    out.mkdir(parents=True, exist_ok=True)
    (out / f"extract_{name}.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "facts"}, indent=2))


def validator(provider: str | None) -> None:
    settings = load_settings(provider=provider)
    cases = json.loads((GOLD / "validator_cases.json").read_text(encoding="utf-8"))
    items = [
        f"Item {i} (fact)\nClaim: {c['claim']}\nRecorded as: {c['recorded']}\n"
        f'Source quote: "{c["quote"]}"'
        for i, c in enumerate(cases)
    ]
    result = make_llm(settings).parse(
        _prompt("validate"), "\n\n".join(items), Verdicts, settings.verify_model, "low"
    )
    got = {v.index: v.verdict for v in result.verdicts}
    wrong = [i for i, c in enumerate(cases) if c["expected"] != "supported"]
    caught = sum(got.get(i) not in ("supported", None) for i in wrong)
    right = [i for i in range(len(cases)) if i not in wrong]
    accepted = sum(got.get(i) == "supported" for i in right)
    print(f"model: {settings.verify_model}")
    print(f"bad claims rejected:  {caught}/{len(wrong)}")
    print(f"good claims accepted: {accepted}/{len(right)}")
    for i, case in enumerate(cases):
        if (got.get(i) == "supported") != (case["expected"] == "supported"):
            print(f"  wrong on: {case['claim']} (got {got.get(i)})")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("recall").add_argument("folder", type=Path)
    commands.add_parser("validator").add_argument("--provider", choices=["anthropic", "ollama"])
    one = commands.add_parser("extract")
    one.add_argument("name", help="e.g. encounter_3 (needs data/gold/<name>.json)")
    one.add_argument("--provider", choices=["anthropic", "ollama"])
    one.add_argument("--out", type=Path, default=Path("outputs-local/eval"))
    args = parser.parse_args()
    if args.command == "recall":
        recall(args.folder)
    elif args.command == "extract":
        extraction(args.name, args.provider, args.out)
    else:
        validator(args.provider)


if __name__ == "__main__":
    main()
