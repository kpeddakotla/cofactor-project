"""Thin wrapper over the Anthropic SDK: structured output, disk cache and usage totals."""

import hashlib
import json
import time
from typing import Protocol, TypeVar

import anthropic
from pydantic import BaseModel

from scribe.config import Settings

T = TypeVar("T", bound=BaseModel)


class LLMError(RuntimeError):
    pass


class LLM(Protocol):
    usage: dict[str, float]

    def parse(self, system: str, user: str, schema: type[T], model: str, effort: str) -> T: ...


def new_usage() -> dict[str, float]:
    return {"calls": 0, "cache_hits": 0, "input_tokens": 0, "output_tokens": 0, "seconds": 0.0}


class AnthropicLLM:
    def __init__(self, settings: Settings, client: anthropic.Anthropic | None = None):
        if client is None and not settings.has_key:
            raise LLMError("ANTHROPIC_API_KEY is not set. Add your key to .env (see .env.example).")
        self.client = client or anthropic.Anthropic(api_key=settings.api_key)
        self.cache_dir = settings.cache_dir
        self.usage = new_usage()

    def parse(self, system: str, user: str, schema: type[T], model: str, effort: str) -> T:
        # Any change to the model, prompt, input or schema produces a new cache key.
        key_parts = [model, effort, system, user, json.dumps(schema.model_json_schema())]
        key = hashlib.sha256("\x00".join(key_parts).encode()).hexdigest()
        path = self.cache_dir / f"{key}.json" if self.cache_dir else None
        if path and path.exists():
            self.usage["cache_hits"] += 1
            return schema.model_validate_json(path.read_text(encoding="utf-8"))

        # Server-side fallback reroutes safety-classifier refusals; Haiku does not support it.
        fallback = (
            {}
            if "haiku" in model
            else {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
        )
        started = time.perf_counter()
        # Streaming avoids HTTP timeouts on large structured responses.
        with self.client.beta.messages.stream(
            model=model,
            max_tokens=64000,
            system=system,
            messages=[{"role": "user", "content": user}],
            output_format=schema,
            output_config={"effort": effort},
            **fallback,
        ) as stream:
            response = stream.get_final_message()

        self.usage["calls"] += 1
        self.usage["input_tokens"] += response.usage.input_tokens
        self.usage["output_tokens"] += response.usage.output_tokens
        self.usage["seconds"] += time.perf_counter() - started

        if response.stop_reason in ("refusal", "max_tokens") or response.parsed_output is None:
            raise LLMError(f"no usable output (stop_reason={response.stop_reason})")
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(response.parsed_output.model_dump_json(), encoding="utf-8")
        return response.parsed_output
