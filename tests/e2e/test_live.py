"""Real API smoke test: pytest -m live (needs ANTHROPIC_API_KEY in .env; costs a few cents)."""

import pytest

from scribe.config import load_settings
from scribe.llm import AnthropicLLM
from scribe.pipeline import process_file

pytestmark = pytest.mark.live


def test_synthetic_visit_end_to_end(fixtures_dir, tmp_path):
    settings = load_settings(use_cache=False)
    if not settings.has_key:
        pytest.skip("ANTHROPIC_API_KEY is not set")
    llm = AnthropicLLM(settings)

    assert process_file(llm, settings, fixtures_dir / "synthetic_visit.txt", tmp_path) == []

    note = (tmp_path / "synthetic_visit.md").read_text(encoding="utf-8")
    for heading in ("**Subjective:**", "**Objective:**", "**Assessment:**", "**Plan:**"):
        assert heading in note
    assert "Items to Verify Before Signing" in note
    assert "penicellin" in note  # the raw mis-transcription is shown to the clinician
    assert llm.usage["calls"] == 4
