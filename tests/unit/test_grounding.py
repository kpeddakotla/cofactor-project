"""Adversarial tests for the deterministic layer (ADR 0007). Meaning errors are the
validator's job and are tested in test_stages.py and the integration tests."""

import pytest

from scribe.grounding import check_fact, check_sentence, ground_facts, ground_sentences, quote_found
from scribe.normalize import normalize
from scribe.schemas import Extraction, Turn, Utterance
from tests.helpers.fake_llm import fact, sentence, visit_responses


@pytest.fixture
def utterances(read_fixture):
    return normalize(read_fixture("synthetic_visit.txt"))


@pytest.mark.parametrize(
    ("bad", "reason"),
    [
        (fact("Temperature 101.", "No fever", [4]), "number"),
        (fact("Amoxicillin 800 mg.", "start amoxicillin 500 mg", [9]), "number"),
        (fact("Cough for 4 days.", "a cough for three days", [2]), "number"),
        (fact("Cough.", "I've had a cough", [99]), "quote not found"),
        (fact("Cough.", "I've had a cough", [4]), "quote not found"),  # wrong line cited
        (fact("Chest pain.", "I have chest pain", [2]), "quote not found"),
        (fact("Cough.", "I've had a cough", [2], asr_heard="coff"), "mis-transcription"),
    ],
)
def test_corrupted_facts_are_rejected(utterances, bad, reason):
    assert reason in check_fact(bad, utterances)


def test_faithful_facts_pass(utterances):
    facts = visit_responses()[Extraction].encounters[0].facts
    assert [check_fact(f, utterances) for f in facts[:6]] == [None] * 6


def test_spelled_numbers_match_digits(utterances):
    assert check_fact(fact("Cough for 3 days.", "a cough for three days", [2]), utterances) is None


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


def _mixed_line():
    text = "any nausea no i feel fine"
    turns = [Turn(start=0, role="clinician"), Turn(start=text.index("no i"), role="patient")]
    return [Utterance(id=1, text=text, turns=turns)]


@pytest.mark.parametrize(
    ("quote", "speaker", "excerpt"),
    [
        ("i feel fine", "patient", "[patient] i feel fine"),
        ("any nausea", "clinician", "[clinician] any nausea"),
        ("any nausea no", "clinician then patient", "[clinician] any nausea [patient] no"),
    ],
)
def test_speaker_of_a_quote_comes_from_the_turns(quote, speaker, excerpt):
    [kept], _ = ground_facts([fact("x", quote, [1])], _mixed_line())
    assert (kept.speaker, kept.tagged_quote) == (speaker, excerpt)


def test_unlabelled_text_has_an_unclear_speaker(utterances):
    [kept], _ = ground_facts([fact("Cough.", "a cough", [2])], utterances)
    assert kept.speaker == "unclear"


def test_role_tags_copied_into_a_quote_are_ignored():
    [kept], _ = ground_facts([fact("x", "any nausea [patient] no", [1])], _mixed_line())
    assert kept.quote == "any nausea  no" and kept.speaker == "clinician then patient"


def test_quote_may_span_utterances_but_must_match_whole_words(utterances):
    assert quote_found("Any fever? No fever.", utterances, [3, 4])
    assert not quote_found("ough for three days", utterances, [2])


def _facts(*raw):
    return {f"F{i}": f.model_copy(update={"id": f"F{i}"}) for i, f in enumerate(raw, start=1)}


@pytest.mark.parametrize(
    ("text", "ids", "reason"),
    [
        ("Cough for 5 days.", ["F1"], "new number"),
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
