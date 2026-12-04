import pytest

from scribe.normalize import normalize
from scribe.render import NOT_STATED, build_header
from scribe.review import build_verify_items
from scribe.schemas import Rejection
from tests.helpers.fake_llm import encounter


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
    assert "Likes tea" not in text
    assert "1 other extracted statement(s) could not be verified" in text
