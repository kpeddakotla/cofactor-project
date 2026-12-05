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
    [("clinical_visit", 3), ("bad_news_consult", 1), ("administrative", 0), ("screening", 0)],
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
