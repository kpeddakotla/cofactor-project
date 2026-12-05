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
    redact: bool = False  # replace PHI before text reaches the model
    deidentified_output: bool = False  # keep the placeholders in the written notes

    @property
    def has_key(self) -> bool:
        return bool(self.api_key) and self.api_key != PLACEHOLDER_KEY


def is_cloud_model(name: str) -> bool:
    """Ollama "…:cloud" / "…-cloud" models run on remote servers despite the local API."""
    return name.endswith((":cloud", "-cloud"))


def load_settings(
    use_cache: bool = True,
    validate: bool = True,
    provider: str | None = None,
    redact: bool | None = None,
    deidentified_output: bool = False,
) -> Settings:
    load_dotenv(ROOT / ".env")
    provider = provider or os.getenv("SCRIBE_PROVIDER") or "anthropic"
    if provider not in DEFAULT_MODELS:
        raise ValueError(f"unknown provider {provider!r}; use one of {sorted(DEFAULT_MODELS)}")
    model, verify_model = DEFAULT_MODELS[provider]
    model = os.getenv("SCRIBE_MODEL") or model
    # An Ollama user picking one model expects it to validate too.
    fallback = model if provider == "ollama" else verify_model
    verify_model = os.getenv("SCRIBE_VERIFY_MODEL") or fallback
    if redact is None:
        # On whenever text leaves this machine, unless explicitly switched off.
        remote = provider == "anthropic" or any(map(is_cloud_model, (model, verify_model)))
        default = "1" if remote else "0"
        redact = (os.getenv("SCRIBE_REDACT") or default) != "0"
    cache_dir = Path(os.getenv("SCRIBE_CACHE_DIR") or ROOT / ".cache" / "llm")
    return Settings(
        api_key=os.getenv("ANTHROPIC_API_KEY", ""),
        model=model,
        verify_model=verify_model,
        cache_dir=cache_dir if use_cache else None,
        validate=validate,
        provider=provider,
        ollama_host=os.getenv("OLLAMA_HOST") or "http://localhost:11434",
        redact=redact or deidentified_output,
        deidentified_output=deidentified_output,
    )
