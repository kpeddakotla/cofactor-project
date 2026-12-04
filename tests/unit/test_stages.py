import pytest

from scribe import stages
from scribe.config import Settings
from scribe.normalize import normalize
from scribe.schemas import Draft, Verdict, Verdicts
from tests.helpers.fake_llm import FakeLLM, encounter, fact, sentence

SETTINGS = Settings(api_key="", model="main", verify_model="checker", cache_dir=None)
UTTERANCES = normalize("A: one\nB: two\nA: three")


def test_valid_split_has_no_problems():
    draft = Draft(encounters=[encounter(1, 1), encounter(2, 3)])
    assert stages.split_problems(draft, UTTERANCES) == []


@pytest.mark.parametrize(
    ("ranges", "missing"),
    [
        ([(1, 2)], "U3"),  # misses the end
        ([(1, 2), (2, 3)], None),  # overlaps
        ([(2, 3), (1, 1)], None),  # out of order
    ],
)
def test_invalid_split_is_flagged(ranges, missing):
    draft = Draft(encounters=[encounter(start, end) for start, end in ranges])
    [problem] = stages.split_problems(draft, UTTERANCES)
    assert "boundaries" in problem
    assert missing is None or missing in problem


def _grounded(*texts):
    return [sentence(t, ["F1"]) for t in texts], [fact("Cough.", "a cough", [1])]


def test_verify_checks_all_encounters_in_one_call():
    verdicts = Verdicts(
        verdicts=[
            Verdict(index=0, verdict="supported", reason="ok"),
            Verdict(index=1, verdict="contradicted", reason="flipped"),
            Verdict(index=2, verdict="unsupported", reason="adds detail"),
        ]
    )
    llm = FakeLLM({Verdicts: verdicts})

    first, second = stages.verify(
        llm, SETTINGS, [_grounded("kept", "wrong"), _grounded("doubtful", "skipped")]
    )

    assert [s.text for s in first[0]] == ["kept"]
    assert [r.item for r in first[1]] == ["wrong"]
    assert [s.text for s in second[0]] == ["doubtful", "skipped"]
    assert len(second[2]) == 2 and "Not checked" in second[2][1]
    assert len(llm.calls) == 1 and llm.calls[0][2] == "checker"


def test_verify_failure_flags_every_sentence():
    llm = FakeLLM({Verdicts: RuntimeError("down")})
    [(kept, removed, doubts)] = stages.verify(llm, SETTINGS, [_grounded("a", "b")])
    assert len(kept) == 2 and removed == [] and all("Not checked" in d for d in doubts)
