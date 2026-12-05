"""Offline stand-in for the LLM plus builders for fake stage outputs."""

import re

from scribe.llm import new_usage
from scribe.schemas import (
    AsrFlag,
    Encounter,
    EncounterFacts,
    EncounterNarrative,
    Extraction,
    Fact,
    Narrative,
    Preparation,
    Sentence,
    TurnMarker,
    Verdict,
    Verdicts,
)


class FakeLLM:
    """Returns a canned response per schema type. An Exception is raised instead; a callable
    is called with the user message, so a fake validator can judge what it is sent."""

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
        return response(user) if callable(response) else response


def fact(text, quote, ids, category="symptom", assertion="present", section="S", **extra):
    values = {
        "id": "F1",
        "section": section,
        "category": category,
        "text": text,
        "assertion": assertion,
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


def encounter(start, end, **header):
    values = {
        "encounter_type": "clinical_visit",
        "label": "visit",
        "patient_name": "",
        "patient_dob": "",
        "date_of_service": "",
        "location": "",
        "clinician": "",
    }
    return Encounter(start=start, end=end, **(values | header))


def visit_responses() -> dict:
    """A faithful run over tests/fixtures/synthetic_visit.txt, plus deliberate errors:
    an invented vital (F7, caught by code), a flipped negation (F8, caught by the validator),
    a sentence adding a side (validator) and one citing a safety-critical fact (code)."""
    openings = [
        ("Hi, I'm", "clinician"),
        ("I've had", "patient"),
        ("Any fever", "clinician"),
        ("No fever", "patient"),
        ("Do you", "clinician"),
        ("Yes, penicellin", "patient"),
        ("My grandma", "patient"),
        ("Your left", "clinician"),
        ("We will", "clinician"),
    ]
    preparation = Preparation(
        turns=[
            TurnMarker(utterance_id=i, starts_with=start, role=role)
            for i, (start, role) in enumerate(openings, start=1)
        ],
        encounters=[
            encounter(
                1,
                9,
                label="cough",
                patient_name="Sam Carter",
                patient_dob="1/1/1990",  # never said, so it must not reach the header
                clinician="Dr. Rivera",
            )
        ],
        asr_flags=[
            AsrFlag(utterance_id=6, heard="penicellin", suggested="penicillin"),
            AsrFlag(utterance_id=2, heard="sofa", suggested="sulfa"),  # not in U2: dropped
        ],
    )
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
            diagnosis="Viral infection",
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
        # Passes the code checks (real quote, no numbers) but means the opposite of its quote.
        fact("Reports fever.", "No fever", [4], id="F8"),
    ]
    sentences = [
        sentence("The patient reports a cough for three days.", ["F1"]),
        sentence("The patient denies fever.", ["F2"]),
        sentence("The patient's grandmother had lung cancer.", ["F4"]),
        sentence("This is probably a viral infection.", ["F5"], section="A"),
        sentence("The patient also has right ear pain.", ["F1"]),
        sentence("The patient is allergic to penicillin.", ["F3"]),
    ]
    return {
        Preparation: preparation,
        Extraction: Extraction(
            encounters=[
                EncounterFacts(
                    encounter_index=0,
                    facts=facts,
                    contradictions=[
                        "Amoxicillin is planned despite a reported penicillin allergy."
                    ],
                )
            ]
        ),
        Narrative: Narrative(
            encounters=[EncounterNarrative(encounter_index=0, sentences=sentences)]
        ),
        Verdicts: fake_validator(PLANTED_MEANING_ERRORS),
    }


# Claims a careful validator would contradict: wrong negation and an invented side.
PLANTED_MEANING_ERRORS = ("Claim: Reports fever.", "right ear")


def fake_validator(wrong: tuple[str, ...] = ()):
    """Contradicts any item containing one of `wrong`, supports the rest."""

    def judge(user: str) -> Verdicts:
        verdicts = []
        for block in user.split("\n\n"):
            if not block.startswith("Item "):  # coverage sections
                continue
            index = int(re.match(r"Item (\d+)", block).group(1))
            bad = any(w in block for w in wrong)
            verdict = "contradicted" if bad else "supported"
            verdicts.append(Verdict(index=index, verdict=verdict, reason="planted"))
        return Verdicts(verdicts=verdicts)

    return judge
