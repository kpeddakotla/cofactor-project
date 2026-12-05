"""Two light evaluations.

recall:    which must-capture statements (data/gold/<name>.json) appear in a note's facts.
validator: how many known-wrong claims the validation model rejects (calls a model).

    python scripts/evaluate.py recall outputs
    python scripts/evaluate.py validator --provider ollama
"""

import argparse
import json
from pathlib import Path

from scribe.config import load_settings
from scribe.grounding import words
from scribe.llm import make_llm
from scribe.schemas import Verdicts
from scribe.stages import _prompt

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
    args = parser.parse_args()
    recall(args.folder) if args.command == "recall" else validator(args.provider)


if __name__ == "__main__":
    main()
