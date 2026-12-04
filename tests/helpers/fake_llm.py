"""Offline stand-in for the LLM plus builders for fake stage outputs."""

from scribe.llm import new_usage
from scribe.schemas import (
    Composition,
    ExtractedFact,
    Extraction,
    Segment,
    Segmentation,
    Sentence,
    Verdict,
    Verdicts,
)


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
    return ExtractedFact(**(values | extra))


def sentence(text, fact_ids, section="S"):
    return Sentence(section=section, text=text, fact_ids=fact_ids)


def visit_responses() -> dict:
    """A faithful run over tests/fixtures/synthetic_visit.txt, plus one invented vital (F7)."""
    facts = [
        fact("Cough for 3 days.", "I've had a cough for three days", [2]),
        fact("Denies fever.", "No fever", [4], assertion="absent"),
        fact(
            "Reports a penicillin allergy.",
            "Yes, penicellin",
            [6],
            category="allergy",
            asr_heard="penicellin",
            asr_suggested="penicillin",
        ),
        fact(
            "Grandmother had lung cancer.",
            "My grandma had lung cancer",
            [7],
            category="family_history",
            assertion="family",
        ),
        fact(
            "Probable viral infection.",
            "This is probably a viral infection",
            [8],
            category="impression",
            assertion="possible",
            section="A",
            icd10="B34.9",
        ),
        fact(
            "Start amoxicillin 500 mg twice a day.",
            "We will start amoxicillin 500 mg twice a day",
            [9],
            category="plan",
            section="P",
        ),
        fact("Temperature 101.", "No fever", [4], category="vital", section="O"),
    ]
    extraction = Extraction(
        patient_name="Sam Carter",
        patient_dob="1/1/1990",  # never said, so it must not reach the header
        date_of_service="",
        location="",
        clinician="Dr. Rivera",
        facts=facts,
        contradictions=[],
    )
    composition = Composition(
        sentences=[
            sentence("The patient reports a cough for three days.", ["F1"]),
            sentence("He denies fever.", ["F2"]),
            sentence("His grandmother had lung cancer.", ["F4"]),
            sentence("This is probably a viral infection.", ["F5"], section="A"),
            sentence("He also has right ear pain.", ["F1"]),
        ]
    )
    return {
        Segmentation: Segmentation(
            segments=[Segment(start=1, end=9, encounter_type="clinical_visit", label="cough")]
        ),
        Extraction: extraction,
        Composition: composition,
        Verdicts: Verdicts(
            verdicts=[Verdict(index=i, verdict="supported", reason="ok") for i in range(4)]
        ),
    }
