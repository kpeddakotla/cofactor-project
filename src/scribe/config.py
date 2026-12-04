"""Settings read from the environment (and .env)."""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
PROMPTS_DIR = ROOT / "prompts"
PLACEHOLDER_KEY = "your-api-key-here"
DEFAULT_MODELS = {
    "anthropic": ("claude-opus-5-5", "claude-haiku-5-5"),
    "ollama": ("qwen3:8b", "qwen3:8b"),  # local stand-in while no API key is available
}


@dataclass(frozen=True)
class Settings:
    api_key: str
    model: str
    verify_model: str
    cache_dir: Path | None
    validate: bool = True
    provider: str = "anthropic"
    ollama_host: str = "http://localhost:11434"

    @property
    def has_key(self) -> bool:
        return bool(self.api_key) and self.api_key != PLACEHOLDER_KEY


def load_settings(
    use_cache: bool = True, validate: bool = True, provider: str | None = None
) -> Settings:
    load_dotenv(ROOT / ".env")
    provider = provider or os.getenv("SCRIBE_PROVIDER") or "anthropic"
    if provider not in DEFAULT_MODELS:
        raise ValueError(f"unknown provider {provider!r}; use one of {sorted(DEFAULT_MODELS)}")
    model, verify_model = DEFAULT_MODELS[provider]
    cache_dir = Path(os.getenv("SCRIBE_CACHE_DIR") or ROOT / ".cache" / "llm")
    return Settings(
        api_key=os.getenv("ANTHROPIC_API_KEY", ""),
        model=os.getenv("SCRIBE_MODEL") or model,
        verify_model=os.getenv("SCRIBE_VERIFY_MODEL") or verify_model,
        cache_dir=cache_dir if use_cache else None,
        validate=validate,
        provider=provider,
        ollama_host=os.getenv("OLLAMA_HOST") or "http://localhost:11434",
    )
