"""End-to-end run over a synthetic transcript with the LLM faked."""

import json

import pytest

from scribe import cli
from scribe.config import Settings
from scribe.pipeline import process_file
from scribe.schemas import Extraction, Preparation
from tests.helpers.fake_llm import FakeLLM, visit_responses

pytestmark = pytest.mark.integration

SETTINGS = Settings(api_key="", model="main", verify_model="checker", cache_dir=None)


@pytest.fixture
def run(fixtures_dir, tmp_path):
    llm = FakeLLM(visit_responses())
    assert process_file(llm, SETTINGS, fixtures_dir / "synthetic_visit.txt", tmp_path) == []
    note = (tmp_path / "synthetic_visit.md").read_text(encoding="utf-8")
    sidecar = json.loads((tmp_path / "synthetic_visit.json").read_text(encoding="utf-8"))
    return llm, note, sidecar


def test_note_follows_the_example_layout(run):
    _, note, _ = run
    headings = [
        "**Patient Full Name:** Sam Carter",
        "**Patient Date of Birth:** Not stated in transcript",
        "**Date of Service:**",
        "**Exact start time and end time:**",
        "**Session Location:**",
        "**Diagnosis:** (B34.9 - suggested, verify) Possible: Probable viral infection.",
        "**Subjective:**",
        "**Objective:**",
        "**Assessment:**",
        "**Plan:**",
        "1. Start amoxicillin 500 mg twice a day.",
        "Clinician Signature:",
        "Clinician: Dr. Rivera",
        "**Items to Verify Before Signing:**",
    ]
    positions = [note.index(h) for h in headings]
    assert positions == sorted(positions)


def test_invented_content_stays_out_of_the_note_body(run):
    _, note, sidecar = run
    body = note.split("**Items to Verify")[0]
    assert "101" not in body and "right ear" not in body and "Reports fever" not in body
    assert "No physical examination or vital signs" in body
    assert {r["stage"] for r in sidecar["rejections"]} == {"facts", "prose", "verify"}


def test_review_items_sit_below_the_clinician_line_in_one_file(run, tmp_path):
    _, note, _ = run
    soap, review = note.split("**Items to Verify Before Signing:**")
    assert soap.rstrip().endswith("---") and "Clinician: Dr. Rivera" in soap
    assert "Removed sentence" not in soap and "Removed sentence" in review
    assert [p.name for p in tmp_path.glob("*.md")] == ["synthetic_visit.md"]


def test_review_list_surfaces_safety_issues(run):
    review = run[1].split("**Items to Verify Before Signing:**")[1]
    assert "Possible conflict or contradiction: Amoxicillin is planned" in review
    assert 'heard "penicellin"' in review
    assert "sofa" not in review  # the prepare flag that was not in its line was dropped
    assert "could not be verified (vital)" in review


def test_each_planted_error_is_caught_by_the_right_layer(run):
    _, _, sidecar = run
    caught = {(r["stage"], r["item"]) for r in sidecar["rejections"]}
    assert ("facts", "Temperature 101.") in caught  # code: number not in quote
    assert ("prose", "The patient is allergic to penicillin.") in caught  # code: safety-critical
    assert ("verify", "Reports fever.") in caught  # validator: flipped negation
    assert ("verify", "The patient also has right ear pain.") in caught  # validator: invented side


def test_four_llm_calls_per_file_in_phase_order(run):
    llm, _, sidecar = run
    assert [name for name, _, _ in llm.calls] == [
        "Preparation",
        "Extraction",
        "Narrative",
        "Verdicts",
    ]
    assert llm.calls[-1][2] == "checker"
    assert sidecar["metrics"]["file_calls"] == 4


def test_skipping_validation_uses_three_calls_and_says_so(fixtures_dir, tmp_path):
    llm = FakeLLM(visit_responses())
    settings = Settings(api_key="", model="m", verify_model="v", cache_dir=None, validate=False)
    assert process_file(llm, settings, fixtures_dir / "synthetic_visit.txt", tmp_path) == []
    assert len(llm.calls) == 3
    note = (tmp_path / "synthetic_visit.md").read_text(encoding="utf-8")
    assert "validation was skipped" in note


def test_speakers_are_worked_out_by_code_and_shown_to_the_validator(run):
    llm, _, sidecar = run
    cough = next(f for f in sidecar["facts"] if f["id"] == "F1")
    assert cough["speaker"] == "patient"
    assert 'Source quote: "[patient] I\'ve had a cough for three days"' in llm.calls[-1][1]
    assert "could not be determined" not in run[1]


def test_extraction_sees_role_labels(run):
    llm, _, _ = run
    extraction_input = llm.calls[1][1]
    assert "U2 Patient: [patient] I've had a cough" in extraction_input


@pytest.mark.parametrize("failing", [Preparation, Extraction])
def test_a_failing_phase_is_reported_not_raised(fixtures_dir, tmp_path, failing):
    llm = FakeLLM(visit_responses() | {failing: RuntimeError("boom")})
    errors = process_file(llm, SETTINGS, fixtures_dir / "synthetic_visit.txt", tmp_path)
    assert errors == ["synthetic_visit.txt: boom"]


def fake_ner(text):
    return [(name, "PERSON") for name in ("Sam Carter", "Rivera") if name in text]


@pytest.mark.parametrize("deidentified", [False, True])
def test_no_identifier_reaches_a_model(fixtures_dir, tmp_path, deidentified):
    def redacted(responses):
        """The fake answers must quote what the model is actually shown."""
        header = responses[Preparation].encounters[0]
        header.patient_name, header.clinician = "[NAME_A]", "Dr. [NAME_B]"
        responses[Preparation].turns[0].starts_with = "Hi, I'm"
        return responses

    llm = FakeLLM(redacted(visit_responses()))
    settings = Settings(
        api_key="", model="m", verify_model="v", cache_dir=None,
        redact=True, deidentified_output=deidentified,
    )  # fmt: skip
    path = fixtures_dir / "synthetic_visit.txt"
    assert process_file(llm, settings, path, tmp_path, ner=fake_ner) == []

    sent = " ".join(user for _, user, _ in llm.calls)
    assert "Carter" not in sent and "Rivera" not in sent and "[NAME_" in sent
    note = (tmp_path / "synthetic_visit.md").read_text(encoding="utf-8")
    sidecar = (tmp_path / "synthetic_visit.json").read_text(encoding="utf-8")
    assert ("Carter" in note) is (not deidentified)
    assert ("Carter" in sidecar) is (not deidentified)
    assert ("[NAME_" in note) is deidentified


def test_cli_without_key_exits_cleanly(fixtures_dir, monkeypatch, capsys):
    monkeypatch.setattr(cli, "load_settings", lambda **_: SETTINGS)
    assert cli.main(["run", str(fixtures_dir)]) == 2
    assert "ANTHROPIC_API_KEY" in capsys.readouterr().err
