from unittest.mock import MagicMock

import pytest

from scribe.config import PLACEHOLDER_KEY, Settings
from scribe.llm import AnthropicLLM, LLMError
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
