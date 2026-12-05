"""PHI redaction with a stub NER, so no model download is needed."""

import pytest

from scribe.redact import RedactionError, Redactor, load_ner

TEXT = (
    "Hi Sam Carter, I'm Dr. Rivera. Born July 31st, 1997, MRN: AB12345. "
    "Call 555-123-4567 or sam@example.com. Sam lives in Boston and Mr small waited."
)
SECRETS = ["Carter", "Rivera", "July 31st", "1997", "AB12345", "555-123", "sam@example", "Boston"]


def stub_ner(text):
    found = [("Sam Carter", "PERSON"), ("Boston", "GPE"), ("today", "DATE")]
    return [(s, label) for s, label in found if s in text]


@pytest.fixture
def redactor():
    return Redactor(stub_ner)


def test_identifiers_are_removed_and_restored_exactly(redactor):
    [clean] = redactor.redact([TEXT])
    assert not [s for s in [*SECRETS, "small", "Sam "] if s in clean]
    assert redactor.restore(clean) == TEXT


def test_placeholders_are_consistent_and_carry_no_digits(redactor):
    first, second = redactor.redact(["Sam Carter is here.", "Sam Carter left."])
    assert first.split()[0] == second.split()[0] == "[NAME_A]"
    assert not any(c.isdigit() for c in "".join(redactor.originals))


def test_clinical_numbers_and_relative_dates_are_kept(redactor):
    text = "Pain 7 out of 10 for two weeks, BP 120/80, take 500 mg tomorrow, i miss it"
    assert redactor.redact([text]) == [text]


def test_missing_model_fails_closed():
    with pytest.raises(RedactionError, match="spacy download"):
        load_ner("no_such_model")


def test_real_model_finds_a_name():
    try:
        ner = load_ner()
    except RedactionError:
        pytest.skip("NER model not installed")
    [clean] = Redactor(ner).redact(["My name is Kelsey Layman and I live in Boston."])
    assert "Layman" not in clean and "Boston" not in clean
