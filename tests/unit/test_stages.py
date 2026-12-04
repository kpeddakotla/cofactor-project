import pytest

from scribe import stages
from scribe.config import Settings
from scribe.normalize import normalize
from scribe.schemas import (
    AsrFlag,
    EncounterFacts,
    EncounterNarrative,
    Extraction,
    Narrative,
    Preparation,
    SpeakerLabel,
    Verdict,
    Verdicts,
)
from tests.helpers.fake_llm import FakeLLM, encounter, fact, sentence

SETTINGS = Settings(api_key="", model="main", verify_model="small", cache_dir=None)
UTTERANCES = normalize("A: one\nB: I take sofa pills\nA: three")


def test_preparation_labels_without_changing_text():
    prep = Preparation(
        speakers=[SpeakerLabel(id=1, role="clinician"), SpeakerLabel(id=99, role="patient")],
        encounters=[encounter(1, 3)],
        asr_flags=[
            AsrFlag(utterance_id=2, heard="sofa", suggested="sulfa"),
            AsrFlag(utterance_id=1, heard="sofa", suggested="sulfa"),  # wrong line
            AsrFlag(utterance_id=7, heard="x", suggested="y"),  # no such line
        ],
    )
    labelled, flags, problems = stages.apply_preparation(prep, UTTERANCES)
    assert [u.role for u in labelled] == ["clinician", "unclear", "unclear"]
    assert [u.text for u in labelled] == [u.text for u in UTTERANCES]
    assert [(f.utterance_id, f.heard) for f in flags] == [(2, "sofa")]
    assert problems == []


@pytest.mark.parametrize(
    ("ranges", "missing"),
    [
        ([(1, 2)], "U3"),  # misses the end
        ([(1, 2), (2, 3)], None),  # overlaps
        ([(2, 3), (1, 1)], None),  # out of order
    ],
)
def test_invalid_split_is_flagged(ranges, missing):
    [problem] = stages.split_problems([encounter(s, e) for s, e in ranges], UTTERANCES)
    assert "boundaries" in problem
    assert missing is None or missing in problem


def test_extract_sends_each_encounter_separately_and_ignores_bad_indices():
    encounters = [encounter(1, 1, label="first"), encounter(2, 3, label="second")]
    scopes = [UTTERANCES[:1], UTTERANCES[1:]]
    flags = [AsrFlag(utterance_id=2, heard="sofa", suggested="sulfa")]
    result = Extraction(
        encounters=[
            EncounterFacts(encounter_index=1, facts=[fact("x", "y", [2])], contradictions=["c"]),
            EncounterFacts(encounter_index=5, facts=[fact("z", "z", [1])], contradictions=[]),
        ]
    )
    llm = FakeLLM({Extraction: result})

    per_encounter = stages.extract(llm, SETTINGS, scopes, encounters, flags)

    assert [len(f) for f, _ in per_encounter] == [0, 1]
    assert per_encounter[1][1] == ["c"]
    sent = llm.calls[0][1]
    assert "=== Encounter 0" in sent and "=== Encounter 1" in sent
    assert '"sofa" may be "sulfa"' in sent.split("=== Encounter 1")[1]


def test_writer_never_sees_transcript_or_safety_critical_facts():
    facts = [
        fact("Cough.", "a cough", [1]),
        fact("Takes Benadryl.", "I take Benadryl", [2], category="medication", id="F2"),
    ]
    narrative = Narrative(
        encounters=[EncounterNarrative(encounter_index=0, sentences=[sentence("Cough.", ["F1"])])]
    )
    llm = FakeLLM({Narrative: narrative})

    [sentences] = stages.write(llm, SETTINGS, [encounter(1, 3)], [facts])

    sent = llm.calls[0][1]
    assert "F1" in sent and "Benadryl" not in sent and "U1" not in sent
    assert [s.text for s in sentences] == ["Cough."]


def test_write_is_skipped_when_there_is_nothing_to_narrate():
    llm = FakeLLM({})
    assert stages.write(llm, SETTINGS, [encounter(1, 3)], [[]]) == [[]]
    assert llm.calls == []


def _grounded(*texts):
    return [sentence(t, ["F1"]) for t in texts], [fact("Cough.", "a cough", [1])]


def test_validate_checks_all_encounters_in_one_call_on_the_small_model():
    verdicts = Verdicts(
        verdicts=[
            Verdict(index=0, verdict="supported", reason="ok"),
            Verdict(index=1, verdict="contradicted", reason="flipped"),
            Verdict(index=2, verdict="unsupported", reason="adds detail"),
        ]
    )
    llm = FakeLLM({Verdicts: verdicts})

    first, second = stages.validate(
        llm, SETTINGS, [_grounded("kept", "wrong"), _grounded("doubtful", "skipped")]
    )

    assert [s.text for s in first[0]] == ["kept"]
    assert [r.item for r in first[1]] == ["wrong"]
    assert [s.text for s in second[0]] == ["doubtful", "skipped"]
    assert len(second[2]) == 2 and "Not checked" in second[2][1]
    assert len(llm.calls) == 1 and llm.calls[0][2] == "small"


def test_validator_sees_asr_corrections_for_cited_facts():
    facts = [fact("Meningitis.", "menitis", [1], asr_heard="menitis", asr_suggested="meningitis")]
    llm = FakeLLM({Verdicts: Verdicts(verdicts=[])})
    stages.validate(llm, SETTINGS, [([sentence("Possible meningitis.", ["F1"])], facts)])
    assert 'heard "menitis", likely "meningitis"' in llm.calls[0][1]


def test_validate_failure_flags_every_sentence():
    llm = FakeLLM({Verdicts: RuntimeError("down")})
    [(kept, removed, doubts)] = stages.validate(llm, SETTINGS, [_grounded("a", "b")])
    assert len(kept) == 2 and removed == [] and all("Not checked" in d for d in doubts)


def test_validate_can_be_switched_off():
    llm = FakeLLM({})
    settings = Settings(api_key="", model="m", verify_model="v", cache_dir=None, validate=False)
    [(kept, removed, doubts)] = stages.validate(llm, settings, [_grounded("a")])
    assert len(kept) == 1 and removed == doubts == [] and llm.calls == []
