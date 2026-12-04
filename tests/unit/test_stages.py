import pytest

from scribe import stages
from scribe.config import Settings
from scribe.normalize import normalize
from scribe.schemas import Fact, Segment, Segmentation, Verdict, Verdicts
from tests.helpers.fake_llm import FakeLLM, fact, sentence

SETTINGS = Settings(api_key="", model="main", verify_model="checker", cache_dir=None)
UTTERANCES = normalize("A: one\nB: two\nA: three")


def _segment(start, end):
    return Segment(start=start, end=end, encounter_type="clinical_visit", label="x")


@pytest.mark.parametrize(
    "segments",
    [
        [_segment(1, 2)],  # misses the end
        [_segment(1, 2), _segment(2, 3)],  # overlaps
        [_segment(2, 3), _segment(1, 1)],  # out of order
        [],
    ],
)
def test_invalid_split_falls_back_to_one_flagged_encounter(segments):
    llm = FakeLLM({Segmentation: Segmentation(segments=segments)})
    result = stages.segment(llm, SETTINGS, UTTERANCES)
    assert [(s.start, s.end, s.label) for s in result] == [(1, 3, "UNVERIFIED SPLIT")]


def test_verify_removes_contradicted_and_fails_closed_on_missing_verdicts():
    facts = [Fact(id="F1", **fact("Cough.", "a cough", [1]).model_dump())]
    sentences = [sentence(t, ["F1"]) for t in ("kept", "wrong", "doubtful", "skipped")]
    verdicts = Verdicts(
        verdicts=[
            Verdict(index=0, verdict="supported", reason="ok"),
            Verdict(index=1, verdict="contradicted", reason="flipped"),
            Verdict(index=2, verdict="unsupported", reason="adds detail"),
        ]
    )
    llm = FakeLLM({Verdicts: verdicts})

    kept, removed, doubts = stages.verify(llm, SETTINGS, sentences, facts)

    assert [s.text for s in kept] == ["kept", "doubtful", "skipped"]
    assert [r.item for r in removed] == ["wrong"]
    assert len(doubts) == 2 and "Not checked" in doubts[1]
    assert llm.calls[0][2] == "checker"
