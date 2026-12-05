"""LLM backends with structured output, a shared disk cache and usage totals.

Anthropic is the real backend; Ollama is a local stand-in for development without a key.
"""

import hashlib
import json
import time
import urllib.error
import urllib.request
from pathlib import Path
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


class CachedLLM:
    """Disk cache keyed on everything that affects the answer; subclasses implement _call."""

    def __init__(self, cache_dir: Path | None):
        self.cache_dir = cache_dir
        self.usage = new_usage()

    def parse(self, system: str, user: str, schema: type[T], model: str, effort: str) -> T:
        # Any change to the model, prompt, input or schema produces a new cache key.
        key_parts = [model, effort, system, user, json.dumps(schema.model_json_schema())]
        key = hashlib.sha256("\x00".join(key_parts).encode()).hexdigest()
        path = self.cache_dir / f"{key}.json" if self.cache_dir else None
        if path and path.exists():
            self.usage["cache_hits"] += 1
            return schema.model_validate_json(path.read_text(encoding="utf-8"))

        started = time.perf_counter()
        result = self._call(system, user, schema, model, effort)
        self.usage["calls"] += 1
        self.usage["seconds"] += time.perf_counter() - started
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(result.model_dump_json(), encoding="utf-8")
        return result

    def _call(self, system: str, user: str, schema: type[T], model: str, effort: str) -> T:
        raise NotImplementedError


class AnthropicLLM(CachedLLM):
    def __init__(self, settings: Settings, client: anthropic.Anthropic | None = None):
        if client is None and not settings.has_key:
            raise LLMError("ANTHROPIC_API_KEY is not set. Add your key to .env (see .env.example).")
        super().__init__(settings.cache_dir)
        self.client = client or anthropic.Anthropic(api_key=settings.api_key)

    def _call(self, system: str, user: str, schema: type[T], model: str, effort: str) -> T:
        # Server-side fallback reroutes safety-classifier refusals; Haiku does not support it.
        fallback = (
            {}
            if "haiku" in model
            else {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
        )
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

        self.usage["input_tokens"] += response.usage.input_tokens
        self.usage["output_tokens"] += response.usage.output_tokens
        if response.stop_reason in ("refusal", "max_tokens") or response.parsed_output is None:
            raise LLMError(f"no usable output (stop_reason={response.stop_reason})")
        return response.parsed_output


def _server_message(error: urllib.error.HTTPError) -> str:
    """The explanation Ollama sends with a failed request, if any."""
    try:
        return f" {json.loads(error.read())['error']}"
    except (ValueError, KeyError, TypeError, OSError):
        return ""


class OllamaLLM(CachedLLM):
    """Local models through Ollama's native chat API, constrained to the JSON schema.
    Effort is ignored. Quality is well below Claude; use it to exercise the pipeline only."""

    def __init__(self, settings: Settings, timeout: float = 1800, opener=urllib.request.urlopen):
        super().__init__(settings.cache_dir)
        self.url = settings.ollama_host.rstrip("/") + "/api/chat"
        self.timeout = timeout
        self.opener = opener

    def _call(self, system: str, user: str, schema: type[T], model: str, effort: str) -> T:
        body = {
            "model": model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "format": schema.model_json_schema(),
            "stream": False,
            "think": False,  # reasoning traces only slow down a local test run
            # Ollama's default context is too small for a transcript; a needlessly large one
            # pushes the model off a small GPU. About 3 characters per token, plus the reply.
            "options": {
                "temperature": 0,
                "num_ctx": 16384 if (len(system) + len(user)) // 3 < 8000 else 32768,
            },
        }
        request = urllib.request.Request(
            self.url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}
        )
        try:
            with self.opener(request, timeout=self.timeout) as response:
                data = json.loads(response.read())
        except urllib.error.HTTPError as error:
            hint = {
                401: " Cloud models need an Ollama account. Run: ollama signin",
                402: " This model needs usage credits or a plan on your Ollama account.",
                403: " Your Ollama account may not have access to this model.",
                404: f" Run: ollama pull {model}",
            }.get(error.code, "")
            detail = _server_message(error)
            raise LLMError(f"Ollama returned HTTP {error.code}.{hint}{detail}") from error
        except urllib.error.URLError as error:
            raise LLMError(
                f"Ollama is not reachable at {self.url}. Install it from ollama.com and start it."
            ) from error

        self.usage["input_tokens"] += data.get("prompt_eval_count", 0)
        self.usage["output_tokens"] += data.get("eval_count", 0)
        if data.get("done_reason") == "length":
            raise LLMError("Ollama output was cut off (context or length limit)")
        try:
            return schema.model_validate_json(data["message"]["content"])
        except ValueError as error:
            raise LLMError(
                f"Ollama returned output that does not match the schema: {error}"
            ) from error


def make_llm(settings: Settings) -> CachedLLM:
    if settings.provider == "ollama":
        return OllamaLLM(settings)
    return AnthropicLLM(settings)
