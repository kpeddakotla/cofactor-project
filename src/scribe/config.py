"""Settings read from the environment (and .env)."""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
PROMPTS_DIR = ROOT / "prompts"
PLACEHOLDER_KEY = "your-api-key-here"


@dataclass(frozen=True)
class Settings:
    api_key: str
    model: str
    verify_model: str
    cache_dir: Path | None
    validate: bool = True

    @property
    def has_key(self) -> bool:
        return bool(self.api_key) and self.api_key != PLACEHOLDER_KEY


def load_settings(use_cache: bool = True, validate: bool = True) -> Settings:
    load_dotenv(ROOT / ".env")
    cache_dir = Path(os.getenv("SCRIBE_CACHE_DIR") or ROOT / ".cache" / "llm")
    return Settings(
        api_key=os.getenv("ANTHROPIC_API_KEY", ""),
        model=os.getenv("SCRIBE_MODEL") or "claude-opus-5-5",
        verify_model=os.getenv("SCRIBE_VERIFY_MODEL") or "claude-haiku-5-5",
        cache_dir=cache_dir if use_cache else None,
        validate=validate,
    )
