"""End-to-end run over a synthetic transcript with the LLM faked."""

import json

import pytest

from scribe import cli
from scribe.config import Settings
from scribe.pipeline import process_file
from scribe.schemas import Draft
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
        "**Items to Verify Before Signing:**",
        "Clinician Signature:",
    ]
    positions = [note.index(h) for h in headings]
    assert positions == sorted(positions)


def test_invented_content_stays_out_of_the_note_body(run):
    _, note, sidecar = run
    body = note.split("**Items to Verify")[0]
    assert "101" not in body and "right ear" not in body
    assert "No physical examination or vital signs" in body
    assert {r["stage"] for r in sidecar["rejections"]} == {"facts", "prose"}


def test_review_list_surfaces_safety_issues(run):
    _, note, _ = run
    review = note.split("**Items to Verify Before Signing:**")[1]
    assert "ALLERGY CONFLICT: penicillin" in review
    assert 'heard "penicellin"' in review
    assert "could not be verified (vital)" in review


def test_exactly_two_llm_calls_per_file(run):
    llm, _, sidecar = run
    assert [name for name, _, _ in llm.calls] == ["Draft", "Verdicts"]
    assert sidecar["metrics"]["file_calls"] == 2


def test_a_failing_draft_is_reported_not_raised(fixtures_dir, tmp_path):
    llm = FakeLLM(visit_responses() | {Draft: RuntimeError("boom")})
    errors = process_file(llm, SETTINGS, fixtures_dir / "synthetic_visit.txt", tmp_path)
    assert errors == ["synthetic_visit.txt: boom"]


def test_cli_without_key_exits_cleanly(fixtures_dir, monkeypatch, capsys):
    monkeypatch.setattr(cli, "load_settings", lambda use_cache: SETTINGS)
    assert cli.main(["run", str(fixtures_dir)]) == 2
    assert "ANTHROPIC_API_KEY" in capsys.readouterr().err
