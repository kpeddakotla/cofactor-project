import pytest

from scribe.normalize import normalize
from scribe.render import NOT_STATED, build_header, render
from scribe.review import build_verify_items
from scribe.schemas import AsrFlag, Note, Rejection
from tests.helpers.fake_llm import encounter, fact, sentence


@pytest.mark.parametrize(
    ("line", "stated"),
    [
        ("my name's doctor lee right", True),
        ("this is doctor lee's clinic", True),  # possessive
        ("doctor lee’s on call", True),  # curly apostrophe
        ("doctor leeson is here", False),  # a different name
    ],
)
def test_stated_names_survive_possessives(line, stated):
    header = build_header(encounter(1, 1, clinician="doctor lee"), [], normalize(line))
    assert header["Clinician"] == ("doctor lee" if stated else "not stated")
    assert header["Patient Full Name"] == NOT_STATED


@pytest.mark.parametrize("stage", ["facts", "verify"])
def test_a_rejected_diagnosis_is_named_not_just_counted(stage):
    rejections = [
        Rejection(item="Diagnosed with asthma.", reason="r", stage=stage, category="impression"),
        Rejection(item="Likes tea.", reason="r", stage=stage, category="other"),
    ]
    items = build_verify_items([], [], rejections, [], encounter(1, 1), [])
    text = "\n".join(items)
    assert 'Left out, could not be verified (impression): "Diagnosed with asthma."' in text
    # Everything left out is named, with diagnoses first.
    assert text.index("Diagnosed with asthma") < text.index("Likes tea")


@pytest.mark.parametrize(
    ("kind", "expected"),
    [("clinical_visit", 2), ("bad_news_consult", 1), ("administrative", 0), ("screening", 0)],
)
def test_missing_content_depends_on_the_kind_of_encounter(kind, expected):
    items = build_verify_items([], [], [], [], encounter(1, 1, encounter_type=kind), [])
    assert sum("documented" in i for i in items) == expected


def test_minor_transcription_flags_share_one_line():
    flags = [
        AsrFlag(utterance_id=1, heard="sofa", suggested="sulfa"),
        AsrFlag(utterance_id=1, heard="wronged", suggested="rang", clinical=False),
        AsrFlag(utterance_id=1, heard="teh", suggested="the", clinical=False),
    ]
    items = build_verify_items([], [], [], [], encounter(1, 1, encounter_type="screening"), flags)
    assert len(items) == 2 and 'heard "sofa"' in items[0]
    assert items[1] == 'Minor transcription flags: "wronged" -> "rang", "teh" -> "the".'


def test_unconfirmed_content_is_marked_in_the_note():
    plan = fact("Start drug.", "x", [1], category="plan").model_copy(update={"unverified": True})
    note = Note(
        source="s", encounter=encounter(1, 1), header=build_header(encounter(1, 1), [], []),
        utterances=[], facts=[plan], sentences=[], rejections=[], verify_items=[], metrics={},
    )  # fmt: skip
    assert "1. Start drug. [unverified]" in render(note)


def test_history_gets_its_own_paragraph():
    facts = [
        fact("Cough.", "x", [1]),
        fact("Dad had asthma.", "x", [1], category="family_history", id="F2"),
    ]
    note = Note(
        source="s", encounter=encounter(1, 1), header=build_header(encounter(1, 1), [], []),
        utterances=[], facts=facts, rejections=[], verify_items=[], metrics={},
        sentences=[sentence("Cough.", ["F1"]), sentence("Father had asthma.", ["F2"])],
    )  # fmt: skip
    assert "Cough.\n\nFather had asthma." in render(note)


def _note(facts, sentences=(), rejections=(), **encounter_fields):
    visit = encounter(1, 1, **encounter_fields)
    return Note(
        source="s", encounter=visit, header=build_header(visit, list(facts), []), utterances=[],
        facts=list(facts), sentences=list(sentences), rejections=list(rejections),
        verify_items=[], metrics={},
    )  # fmt: skip


def test_verified_facts_no_sentence_carries_are_still_printed():
    facts = [
        fact("Cough.", "x", [1]),
        fact("Sore throat.", "x", [1], id="F2"),
        fact("Annual check-up.", "x", [1], category="chief_complaint", id="F3"),
        fact("Chest clear.", "x", [1], category="exam", id="F4", section="O"),
        fact("Viral illness.", "x", [1], category="impression", assertion="possible", id="F5"),
    ]
    soap = render(_note(facts, [sentence("Reports cough.", ["F1"])])).split("**Items")[0]
    assert soap.index("Reason for visit: Annual check-up.") < soap.index("Reports cough.")
    assert "Sore throat." in soap and "Chest clear." in soap
    assert "Viral illness (possible)." in soap
    assert soap.count("Cough.") == 0  # already carried by its sentence


def test_rejected_safety_items_are_announced_in_the_body():
    rejections = [
        Rejection(item="Ibuprofen.", reason="r", stage="facts", category="medication"),
        Rejection(item="CT scan.", reason="r", stage="facts", category="plan"),
    ]
    soap = render(_note([], rejections=rejections)).split("**Items")[0]
    assert "Medications: 1 item(s) could not be verified" in soap
    assert "1. 1 item(s) could not be verified" in soap
    assert "No plan was documented" not in soap


def test_medications_and_allergies_precede_family_and_social_history():
    facts = [
        fact("Dad had asthma.", "x", [1], category="family_history"),
        fact("Inhaler.", "x", [1], category="medication", id="F2"),
        fact("Latex.", "x", [1], category="allergy", id="F3"),
        fact("Cough.", "x", [1], id="F4"),
    ]
    soap = render(_note(facts))
    order = ["Cough.", "Medications:", "Allergies:", "Dad had asthma."]
    assert [soap.index(t) for t in order] == sorted(soap.index(t) for t in order)


def test_diagnosis_lists_named_conditions_only_with_one_certainty_marker():
    facts = [
        fact("Examination is normal.", "x", [1], category="impression", icd10="Z00.0"),
        fact(
            "This might be asthma.", "x", [1], category="impression", assertion="possible",
            diagnosis="Asthma", icd10="J45", id="F2",
        ),
    ]  # fmt: skip
    header = build_header(encounter(1, 1), facts, [])
    assert header["Diagnosis"] == "(J45 - suggested, verify) Possible: Asthma"


def test_review_list_stays_short():
    facts = [
        fact("Cough.", "x", [1]),
        fact("Latex.", "x", [1], category="allergy", id="F2", asr_heard="latecks",
             asr_suggested="latex"),
        fact("No drug use.", "x", [1], assertion="absent", sensitive=True, id="F3"),
    ]  # fmt: skip
    flags = [AsrFlag(utterance_id=4, heard="lay tex", suggested="latex")]
    items = build_verify_items(
        [], facts, [], [], encounter(1, 1, encounter_type="screening"), flags
    )
    assert (
        items[0]
        == 'Possible mis-transcription (allergy): heard "latecks", "lay tex", likely "latex".'
    )
    assert (
        items[1]
        == "Who said this could not be determined: Latex (and 2 other statement(s), see JSON)."
    )
    assert len(items) == 2  # a denial is not flagged as sensitive
