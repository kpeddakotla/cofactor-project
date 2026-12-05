import io
import json
import urllib.error
from unittest.mock import MagicMock

import pytest

from scribe.config import PLACEHOLDER_KEY, Settings, load_settings
from scribe.llm import AnthropicLLM, LLMError, OllamaLLM, make_llm
from scribe.schemas import Verdicts


def _settings(tmp_path, key=""):
    return Settings(api_key=key, model="m", verify_model="v", cache_dir=tmp_path)


def _client(parsed, stop_reason="end_turn"):
    client = MagicMock()
    response = client.beta.messages.stream.return_value.__enter__.return_value
    message = response.get_final_message.return_value
    message.parsed_output = parsed
    message.stop_reason = stop_reason
    message.usage.input_tokens = 10
    message.usage.output_tokens = 5
    return client


@pytest.mark.parametrize("key", ["", PLACEHOLDER_KEY])
def test_missing_or_placeholder_key_is_a_clear_error(tmp_path, key):
    with pytest.raises(LLMError, match="ANTHROPIC_API_KEY"):
        AnthropicLLM(_settings(tmp_path, key))


def test_second_identical_call_is_served_from_cache(tmp_path):
    client = _client(Verdicts(verdicts=[]))
    llm = AnthropicLLM(_settings(tmp_path), client=client)
    for _ in range(2):
        llm.parse("system", "user", Verdicts, "m", "low")
    assert client.beta.messages.stream.call_count == 1
    assert (llm.usage["calls"], llm.usage["cache_hits"], llm.usage["input_tokens"]) == (1, 1, 10)


def test_refusal_raises_and_is_not_cached(tmp_path):
    llm = AnthropicLLM(_settings(tmp_path), client=_client(None, "refusal"))
    with pytest.raises(LLMError, match="refusal"):
        llm.parse("system", "user", Verdicts, "m", "low")
    assert not list(tmp_path.iterdir())


# --- Ollama backend (local stand-in), HTTP stubbed ---
class _Response:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return json.dumps(self.payload).encode()


def _ollama(tmp_path, outcome):
    sent = []

    def opener(request, timeout):
        sent.append(json.loads(request.data))
        if isinstance(outcome, Exception):
            raise outcome
        return _Response(outcome)

    settings = Settings(api_key="", model="m", verify_model="v", cache_dir=tmp_path)
    return OllamaLLM(settings, opener=opener), sent


def test_ollama_returns_schema_output_and_counts_tokens(tmp_path):
    payload = {"message": {"content": '{"verdicts": []}'}, "prompt_eval_count": 7, "eval_count": 3}
    llm, sent = _ollama(tmp_path, payload)

    assert llm.parse("system", "user", Verdicts, "qwen3:8b", "low") == Verdicts(verdicts=[])
    assert sent[0]["format"] == Verdicts.model_json_schema()
    assert sent[0]["options"]["num_ctx"] == 16384
    llm.parse("system", "x" * 60000, Verdicts, "qwen3:8b", "low")
    assert sent[1]["options"]["num_ctx"] == 32768
    assert (llm.usage["input_tokens"], llm.usage["output_tokens"]) == (14, 6)  # two calls


@pytest.mark.parametrize(
    ("outcome", "message"),
    [
        (urllib.error.URLError("refused"), "not reachable"),
        (urllib.error.HTTPError("u", 404, "missing", {}, io.BytesIO()), "ollama pull qwen3:8b"),
        (urllib.error.HTTPError("u", 401, "no", {}, io.BytesIO()), "ollama signin"),
        ({"message": {"content": "not json"}}, "does not match the schema"),
        ({"message": {"content": "{}"}, "done_reason": "length"}, "cut off"),
    ],
)
def test_ollama_failures_are_clear_errors(tmp_path, outcome, message):
    llm, _ = _ollama(tmp_path, outcome)
    with pytest.raises(LLMError, match=message):
        llm.parse("system", "user", Verdicts, "qwen3:8b", "low")
    assert not list(tmp_path.iterdir())


def test_make_llm_picks_ollama_without_a_key(tmp_path):
    settings = Settings(api_key="", model="m", verify_model="v", cache_dir=None, provider="ollama")
    assert isinstance(make_llm(settings), OllamaLLM)


@pytest.mark.parametrize(
    ("provider", "model", "redacted"),
    [
        ("ollama", "qwen3:4b", False),  # stays on this machine
        ("ollama", "kimi-k3.1-pro:cloud", True),
        ("ollama", "gpt-oss:120b-cloud", True),
        ("anthropic", "claude-opus-5-5", True),
    ],
)
def test_redaction_is_on_whenever_text_leaves_the_machine(monkeypatch, provider, model, redacted):
    monkeypatch.setenv("SCRIBE_MODEL", model)
    monkeypatch.delenv("SCRIBE_VERIFY_MODEL", raising=False)
    monkeypatch.delenv("SCRIBE_REDACT", raising=False)
    settings = load_settings(provider=provider)
    assert settings.redact is redacted
    if provider == "ollama":
        assert settings.verify_model == model


def test_ollama_error_includes_the_servers_explanation(tmp_path):
    body = io.BytesIO(b'{"error": "Add usage credits"}')
    llm, _ = _ollama(tmp_path, urllib.error.HTTPError("u", 402, "pay", {}, body))
    with pytest.raises(LLMError, match="needs usage credits or a plan.*Add usage credits"):
        llm.parse("system", "user", Verdicts, "m:cloud", "low")
