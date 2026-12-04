"""Adversarial tests: each deliberately corrupted LLM output must be caught (ADR 0004)."""

import pytest

from scribe.grounding import check_fact, check_sentence, ground_facts, ground_sentences, quote_found
from scribe.normalize import normalize
from scribe.schemas import Extraction
from tests.helpers.fake_llm import fact, sentence, visit_responses


@pytest.fixture
def utterances(read_fixture):
    return normalize(read_fixture("synthetic_visit.txt"))


@pytest.mark.parametrize(
    ("bad", "reason"),
    [
        (fact("Temperature 101.", "No fever", [4]), "number"),
        (fact("Reports fever.", "No fever", [4]), "negation"),
        (fact("Denies cough.", "I've had a cough", [2], assertion="absent"), "no negation"),
        (fact("Right ear is red.", "Your left ear looks red", [8]), "side"),
        (fact("Amoxicillin 800 mg.", "start amoxicillin 500 mg", [9]), "number"),
        (fact("Takes ibuprofen.", "I've had a cough", [2]), "drug"),
        (fact("History of lung cancer.", "My grandma had lung cancer", [7], "history"), "relative"),
        (fact("Cough.", "I've had a cough", [99]), "quote not found"),
        (fact("Chest pain.", "I have chest pain", [2]), "quote not found"),
        (fact("Cough.", "I've had a cough", [2], asr_heard="coff"), "mis-transcription"),
    ],
)
def test_corrupted_facts_are_rejected(utterances, bad, reason):
    assert reason in check_fact(bad, utterances)


def test_faithful_facts_pass(utterances):
    facts = visit_responses()[Extraction].encounters[0].facts
    assert [check_fact(f, utterances) for f in facts[:6]] == [None] * 6


def test_sentences_citing_rejected_facts_are_dropped(utterances):
    facts, rejected = ground_facts(
        [
            fact("Temperature 101.", "No fever", [4]),
            fact("Cough.", "a cough", [2], id="F2"),
            fact("Cough.", "a cough", [2], id="F3"),
            fact("Fever.", "a cough", [2], id="F3"),
        ],
        utterances,
    )
    assert [f.id for f in facts] == ["F2"]
    assert sum(r.reason == "duplicate fact id" for r in rejected) == 2

    kept, _ = ground_sentences(
        [sentence("Temperature was 101.", ["F1"]), sentence("Cough.", ["F2"])], facts
    )
    assert [s.text for s in kept] == ["Cough."]


def test_quote_may_span_utterances_but_must_match_whole_words(utterances):
    assert quote_found("Any fever? No fever.", utterances, [3, 4])
    assert not quote_found("ough for three days", utterances, [2])


def _facts(*raw):
    return {f"F{i}": f.model_copy(update={"id": f"F{i}"}) for i, f in enumerate(raw, start=1)}


@pytest.mark.parametrize(
    ("text", "ids", "reason"),
    [
        ("Cough for 5 days.", ["F1"], "new number"),
        ("Right-sided cough.", ["F1"], "new side"),
        ("Cough treated with morphine.", ["F1"], "new drug"),
        ("Denies cough.", ["F1"], "adds a negation"),
        ("Reports fever.", ["F2"], "drops the negation"),
        ("Takes Benadryl.", ["F3"], "safety-critical"),
        ("Cough.", ["F9"], "unknown facts"),
        ("Cough.", [], "cites no facts"),
    ],
)
def test_corrupted_sentences_are_rejected(text, ids, reason):
    facts = _facts(
        fact("Cough for 3 days.", "a cough for three days", [2]),
        fact("Denies fever.", "No fever", [4], assertion="absent"),
        fact("Takes Benadryl.", "I take Benadryl", [2], category="medication"),
    )
    assert reason in check_sentence(sentence(text, ids), facts)
