"""Offline stand-in for the LLM plus builders for fake stage outputs."""

from scribe.llm import new_usage
from scribe.schemas import Draft, EncounterDraft, Fact, Segment, Sentence, Verdict, Verdicts


class FakeLLM:
    """Returns a canned response per schema type; an Exception instance is raised instead."""

    def __init__(self, responses: dict):
        self.responses = responses
        self.calls: list[tuple[str, str, str]] = []
        self.usage = new_usage()

    def parse(self, system, user, schema, model, effort):
        self.calls.append((schema.__name__, user, model))
        self.usage["calls"] += 1
        response = self.responses[schema]
        if isinstance(response, Exception):
            raise response
        return response


def fact(text, quote, ids, category="symptom", assertion="present", section="S", **extra):
    values = {
        "id": "F1",
        "section": section,
        "category": category,
        "text": text,
        "assertion": assertion,
        "speaker": "patient",
        "utterance_ids": ids,
        "quote": quote,
        "sensitive": False,
        "asr_heard": "",
        "asr_suggested": "",
        "icd10": "",
    }
    return Fact(**(values | extra))


def sentence(text, fact_ids, section="S"):
    return Sentence(section=section, text=text, fact_ids=fact_ids)


def encounter(start, end, facts=(), sentences=(), **header):
    values = {
        "patient_name": "",
        "patient_dob": "",
        "date_of_service": "",
        "location": "",
        "clinician": "",
        "contradictions": [],
    }
    segment = Segment(start=start, end=end, encounter_type="clinical_visit", label="visit")
    return EncounterDraft(
        segment=segment, facts=list(facts), sentences=list(sentences), **(values | header)
    )


def visit_responses() -> dict:
    """A faithful run over tests/fixtures/synthetic_visit.txt, plus an invented vital (F7)
    and an unsupported sentence."""
    facts = [
        fact("Cough for 3 days.", "I've had a cough for three days", [2]),
        fact("Denies fever.", "No fever", [4], assertion="absent", id="F2"),
        fact(
            "Reports a penicillin allergy.",
            "Yes, penicellin",
            [6],
            category="allergy",
            asr_heard="penicellin",
            asr_suggested="penicillin",
            id="F3",
        ),
        fact(
            "Grandmother had lung cancer.",
            "My grandma had lung cancer",
            [7],
            category="family_history",
            assertion="family",
            id="F4",
        ),
        fact(
            "Probable viral infection.",
            "This is probably a viral infection",
            [8],
            category="impression",
            assertion="possible",
            section="A",
            icd10="B34.9",
            id="F5",
        ),
        fact(
            "Start amoxicillin 500 mg twice a day.",
            "We will start amoxicillin 500 mg twice a day",
            [9],
            category="plan",
            section="P",
            id="F6",
        ),
        fact("Temperature 101.", "No fever", [4], category="vital", section="O", id="F7"),
    ]
    sentences = [
        sentence("The patient reports a cough for three days.", ["F1"]),
        sentence("He denies fever.", ["F2"]),
        sentence("His grandmother had lung cancer.", ["F4"]),
        sentence("This is probably a viral infection.", ["F5"], section="A"),
        sentence("He also has right ear pain.", ["F1"]),
    ]
    visit = encounter(
        1,
        9,
        facts,
        sentences,
        patient_name="Sam Carter",
        patient_dob="1/1/1990",  # never said, so it must not reach the header
        clinician="Dr. Rivera",
    )
    return {
        Draft: Draft(encounters=[visit]),
        Verdicts: Verdicts(
            verdicts=[Verdict(index=i, verdict="supported", reason="ok") for i in range(4)]
        ),
    }
