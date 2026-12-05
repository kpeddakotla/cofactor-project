import pytest

from scribe import stages
from scribe.config import Settings
from scribe.normalize import normalize, render_transcript
from scribe.schemas import (
    AsrFlag,
    EncounterFacts,
    EncounterNarrative,
    Extraction,
    Narrative,
    Omission,
    Preparation,
    TurnMarker,
    Utterance,
    Verdict,
    Verdicts,
)
from tests.helpers.fake_llm import FakeLLM, encounter, fact, fake_validator, sentence

SETTINGS = Settings(api_key="", model="main", verify_model="small", cache_dir=None)
UTTERANCES = normalize("A: one\nB: I take sofa pills\nA: three")


MIXED = "whether this could be cancer god i didn't expect that"


def _markers(*turns):
    return [TurnMarker(utterance_id=1, starts_with=s, role=r) for s, r in turns]


def test_two_speakers_in_one_line_are_separated_without_changing_text():
    markers = _markers(("whether this could", "clinician"), ("god i didn't", "patient"))
    turns = stages.locate_turns(MIXED, markers)
    utterance = Utterance(id=1, text=MIXED, turns=turns)

    assert render_transcript([utterance], with_roles=True) == (
        "U1 [clinician] whether this could be cancer [patient] god i didn't expect that"
    )
    assert utterance.text == MIXED


@pytest.mark.parametrize(
    "turns",
    [
        [("something else", "patient")],  # words not in the line
        [("god i", "patient"), ("whether this", "clinician")],  # out of order
        [("", "patient")],
    ],
)
def test_a_bad_marker_leaves_the_line_unclear(turns):
    assert stages.locate_turns(MIXED, _markers(*turns)) == []


def test_words_before_the_first_marker_are_unclear():
    turns = stages.locate_turns(MIXED, _markers(("god i", "patient")))
    assert [(t.start, t.role) for t in turns] == [(0, "unclear"), (MIXED.index("god"), "patient")]


def test_bracketed_note_stays_whole_when_it_opens_a_turn():
    text = "open wide [Complies] good"
    turns = stages.locate_turns(
        text, _markers(("open wide", "clinician"), ("Complies", "patient"), ("good", "clinician"))
    )
    assert text[turns[1].start : turns[2].start].strip() == "[Complies]"


def test_preparation_keeps_only_flags_found_in_their_line():
    prep = Preparation(
        turns=[TurnMarker(utterance_id=99, starts_with="x", role="patient")],
        encounters=[encounter(1, 3)],
        asr_flags=[
            AsrFlag(utterance_id=2, heard="sofa", suggested="sulfa"),
            AsrFlag(utterance_id=1, heard="sofa", suggested="sulfa"),  # wrong line
            AsrFlag(utterance_id=7, heard="x", suggested="y"),  # no such line
        ],
    )
    labelled, flags, problems = stages.apply_preparation(prep, UTTERANCES)
    assert [u.turns for u in labelled] == [[], [], []]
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
    return [fact("Cough.", "a cough", [1])], [sentence(t, ["F1"]) for t in texts]


def test_validate_checks_facts_and_sentences_in_one_call_on_the_small_model():
    # Items are numbered facts first, then sentences, across all encounters.
    verdicts = Verdicts(
        verdicts=[
            Verdict(index=0, verdict="supported", reason="ok"),  # fact, encounter 1
            Verdict(index=1, verdict="supported", reason="ok"),
            Verdict(index=2, verdict="contradicted", reason="flipped"),
            Verdict(index=3, verdict="supported", reason="ok"),  # fact, encounter 2
            Verdict(index=4, verdict="unsupported", reason="adds detail"),
        ]
    )
    llm = FakeLLM({Verdicts: verdicts})

    first, second = stages.validate(
        llm, SETTINGS, [_grounded("kept", "wrong"), _grounded("doubtful", "skipped")]
    )

    assert [s.text for s in first[1]] == ["kept"]
    assert [r.item for r in first[2]] == ["wrong"]
    # Unsupported sentences leave the note too; unchecked ones stay and are flagged.
    assert [s.text for s in second[1]] == ["skipped"]
    assert [(r.item, r.reason) for r in second[2]] == [("doubtful", "unsupported: adds detail")]
    assert len(second[3]) == 1 and "Not checked" in second[3][0]
    assert len(llm.calls) == 1 and llm.calls[0][2] == "small"


@pytest.mark.parametrize(
    ("claim", "quote", "options"),
    [
        ("Reports fever.", "No fever", {}),  # flipped negation
        ("Right ear is red.", "Your left ear looks red", {}),  # wrong side
        ("Takes ibuprofen.", "I took aspirin", {"category": "medication"}),  # wrong drug
        ("History of lung cancer.", "My grandma had lung cancer", {"assertion": "historical"}),
    ],
)
def test_contradicted_fact_is_removed_with_its_sentences(claim, quote, options):
    facts = [fact(claim, quote, [1], **options), fact("Cough.", "a cough", [1], id="F2")]
    sentences = [sentence("From F1.", ["F1"]), sentence("From F2.", ["F2"])]
    llm = FakeLLM({Verdicts: fake_validator((f"Claim: {claim}",))})

    [(kept_facts, kept_sentences, removed, _)] = stages.validate(
        llm, SETTINGS, [(facts, sentences)]
    )

    assert [f.id for f in kept_facts] == ["F2"]
    assert [s.text for s in kept_sentences] == ["From F2."]
    assert {r.item for r in removed} == {claim, "From F1."}


def test_validator_is_told_how_each_fact_is_recorded():
    facts = [
        fact("Grandmother had lung cancer.", "My grandma had lung cancer", [1], assertion="family")
    ]
    llm = FakeLLM({Verdicts: Verdicts(verdicts=[])})
    stages.validate(llm, SETTINGS, [(facts, [])])
    assert "about a relative, not the patient" in llm.calls[0][1]


def test_validator_sees_asr_corrections_for_cited_facts():
    facts = [fact("Meningitis.", "menitis", [1], asr_heard="menitis", asr_suggested="meningitis")]
    llm = FakeLLM({Verdicts: Verdicts(verdicts=[])})
    stages.validate(llm, SETTINGS, [(facts, [sentence("Possible meningitis.", ["F1"])])])
    assert 'heard "menitis", likely "meningitis"' in llm.calls[0][1]


def test_validate_failure_flags_every_item():
    llm = FakeLLM({Verdicts: RuntimeError("down")})
    [(facts, kept, removed, doubts)] = stages.validate(llm, SETTINGS, [_grounded("a", "b")])
    assert len(facts) == 1 and len(kept) == 2 and removed == []
    assert len(doubts) == 3 and all("Not checked" in d for d in doubts)


def test_omissions_are_flagged_only_when_their_quote_is_real():
    verdicts = Verdicts(
        verdicts=[],
        missed=[
            Omission(encounter_index=0, quote="two", summary="Asked about surgery."),
            Omission(encounter_index=0, quote="never said", summary="Invented."),
            Omission(encounter_index=4, quote="two", summary="Wrong encounter."),
        ],
    )
    llm = FakeLLM({Verdicts: verdicts})
    scope = normalize("A: one\nB: two")

    [(_, _, _, doubts)] = stages.validate(llm, SETTINGS, [([], [])], [scope])

    assert doubts == ['Possibly missed: Asked about surgery ("two")']
    assert "=== Coverage check, encounter 0 ===" in llm.calls[0][1]


def test_validate_can_be_switched_off():
    llm = FakeLLM({})
    settings = Settings(api_key="", model="m", verify_model="v", cache_dir=None, validate=False)
    [(facts, kept, removed, doubts)] = stages.validate(llm, settings, [_grounded("a")])
    assert len(facts) == len(kept) == 1 and removed == doubts == [] and llm.calls == []


def test_unassigned_lines_are_reported_as_ranges():
    lines = normalize("\n".join(f"A: line {i}." for i in range(1, 8)))
    [problem] = stages.split_problems([encounter(1, 2), encounter(6, 6)], lines)
    assert "U3-U5, U7" in problem
