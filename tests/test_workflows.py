"""The explain workflow: reply parsing, and the full wiring on the echo provider (no model)."""

from __future__ import annotations

import json

import pytest

from cortensor_starter import receipts
from cortensor_starter.paths import StarterPaths
from cortensor_starter.profiles import describe_profiles, write_config
from cortensor_starter.workflows import explain_error, parse_verdict, strip_agent_prefix

SESSION_ERROR = "ValueError: Session 'cli-run' belongs to target 'api-user', not 'cli-user'"


def test_strip_agent_prefix_only_drops_the_agent_name():
    assert strip_agent_prefix("local: Order A-104 is ready.", "local") == "Order A-104 is ready."
    assert strip_agent_prefix("Note: keep this", "local") == "Note: keep this"


def test_parse_verdict_accepts_prose_around_the_json():
    text = 'Here is my answer:\n{"known": true, "issue": 603, "confidence": "high", "summary": "s"}\nThanks.'
    verdict = parse_verdict(text)
    assert verdict is not None and verdict.issue == 603 and verdict.known


def test_parse_verdict_rejects_non_answers():
    assert parse_verdict("I couldn't provide a grounded current general answer.") is None
    assert parse_verdict('{"issue": 603}') is None  # "known" is required


@pytest.fixture
def offline_project(project: StarterPaths) -> StarterPaths:
    write_config(project, describe_profiles({}, local_model=None), {}, force=False)
    return project


def test_explain_runs_end_to_end_on_the_echo_provider(offline_project: StarterPaths):
    approvals: list[str] = []

    def approve(tool_name: str, args: dict) -> bool:
        approvals.append(tool_name)
        return False

    outcome = explain_error(
        SESSION_ERROR,
        paths=offline_project,
        profile="offline",
        approve=approve,
        issue_mode="offline",
    )
    # Echo cannot answer in the agreed format, so the plain search still helps.
    assert outcome.verdict is None
    assert 603 in [hit.number for hit in outcome.fallback_hits]
    assert outcome.fallback_source == "snapshot"
    # Every run leaves a receipt, even one that produced nothing useful.
    rows = receipts.load(offline_project.receipts)
    assert len(rows) == 1
    assert rows[0]["profile"] == "offline" and rows[0]["command"] == "explain"
    assert rows[0]["structured_output"] in {"invalid", "n/a"}
    assert json.dumps(rows[0])  # serializable
    assert not outcome.drafts  # nothing is written without approval
