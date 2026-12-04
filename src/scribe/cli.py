"""Command line entry point: python -m scribe run <file-or-folder> --out outputs/"""

import argparse
import re
import sys
from pathlib import Path

from scribe.config import load_settings
from scribe.llm import AnthropicLLM, LLMError
from scribe.pipeline import process_file


def _natural_key(path: Path) -> list:
    return [int(p) if p.isdigit() else p for p in re.split(r"(\d+)", path.name)]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="scribe")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="turn transcripts into SOAP notes")
    run.add_argument("input", type=Path, help="a transcript file or a folder of .txt files")
    run.add_argument("--out", type=Path, default=Path("outputs"))
    run.add_argument("--no-cache", action="store_true", help="ignore cached LLM responses")
    run.add_argument(
        "--no-validate", action="store_true", help="skip the independent validation call"
    )
    args = parser.parse_args(argv)

    if not args.input.exists():
        print(f"error: {args.input} does not exist", file=sys.stderr)
        return 2
    files = (
        sorted(args.input.glob("*.txt"), key=_natural_key) if args.input.is_dir() else [args.input]
    )
    if not files:
        print(f"error: no .txt files in {args.input}", file=sys.stderr)
        return 2

    settings = load_settings(use_cache=not args.no_cache, validate=not args.no_validate)
    try:
        llm = AnthropicLLM(settings)
    except LLMError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    errors = []
    for path in files:
        print(f"processing {path.name} ...")
        errors += process_file(llm, settings, path, args.out)

    print(", ".join(f"{k}={v:g}" for k, v in llm.usage.items()))
    for message in errors:
        print(f"error: {message}", file=sys.stderr)
    return 1 if errors else 0
