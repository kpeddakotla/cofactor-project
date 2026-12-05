"""Command line entry point: python -m scribe run <file-or-folder> [--provider ollama]"""

import argparse
import re
import sys
from pathlib import Path

from scribe.config import load_settings
from scribe.llm import LLMError, make_llm
from scribe.pipeline import process_file
from scribe.redact import RedactionError, load_ner


def _natural_key(path: Path) -> list:
    return [int(p) if p.isdigit() else p for p in re.split(r"(\d+)", path.name)]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="scribe")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="turn transcripts into SOAP notes")
    run.add_argument("input", type=Path, help="a transcript file or a folder of .txt files")
    run.add_argument(
        "--out", type=Path, help="default: outputs/ (anthropic) or outputs-local/ (ollama)"
    )
    run.add_argument(
        "--provider",
        choices=["anthropic", "ollama"],
        help="overrides SCRIBE_PROVIDER; ollama runs a local model, no key needed",
    )
    run.add_argument("--no-cache", action="store_true", help="ignore cached LLM responses")
    run.add_argument(
        "--no-validate", action="store_true", help="skip the independent validation call"
    )
    run.add_argument(
        "--no-redact",
        action="store_true",
        help="send identifiers to the model (only if there is no PHI or an agreement covers it)",
    )
    run.add_argument(
        "--deidentified-output", action="store_true", help="keep placeholders in the written notes"
    )
    args = parser.parse_args(argv)
    if args.no_redact and args.deidentified_output:
        parser.error("--deidentified-output needs redaction; remove --no-redact")

    if not args.input.exists():
        print(f"error: {args.input} does not exist", file=sys.stderr)
        return 2
    files = (
        sorted(args.input.glob("*.txt"), key=_natural_key) if args.input.is_dir() else [args.input]
    )
    if not files:
        print(f"error: no .txt files in {args.input}", file=sys.stderr)
        return 2

    settings = load_settings(
        use_cache=not args.no_cache,
        validate=not args.no_validate,
        provider=args.provider,
        redact=False if args.no_redact else None,
        deidentified_output=args.deidentified_output,
    )
    # Local-model notes go to a separate, uncommitted folder so they never mix with real ones.
    out = args.out or Path("outputs-local" if settings.provider == "ollama" else "outputs")
    try:
        llm = make_llm(settings)
        ner = load_ner() if settings.redact else None  # loaded once; fail before any call
    except (LLMError, RedactionError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    errors = []
    for path in files:
        redaction = "on" if settings.redact else "OFF"
        print(
            f"processing {path.name} with {settings.provider} ({settings.model}), "
            f"PHI redaction {redaction} ..."
        )
        errors += process_file(llm, settings, path, out, ner)

    print(", ".join(f"{k}={v:g}" for k, v in llm.usage.items()))
    for message in errors:
        print(f"error: {message}", file=sys.stderr)
    return 1 if errors else 0
