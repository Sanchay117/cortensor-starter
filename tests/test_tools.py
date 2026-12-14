"""The example agent's tools, called directly (no model)."""

from __future__ import annotations

from pathlib import Path

import httpx

from cortensor_starter.issues import IssueSource
from cortensor_starter.tools import ToolLog, build_tools, environment_facts, load_cortensor_notes, match_notes

DATA = Path(__file__).resolve().parents[1] / "src" / "cortensor_starter" / "data"


def offline_tools(tmp_path: Path, facts: str = ""):
    client = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(500)))
    source = IssueSource(client, DATA, mode="offline")
    log = ToolLog()
    tools = {t.__name__: t for t in build_tools(source, tmp_path / "drafts", load_cortensor_notes(DATA), log, facts)}
    return tools, log


def test_lookups_are_dated_so_openminion_counts_them_as_live_evidence(tmp_path: Path):
    tools, log = offline_tools(tmp_path)
    found = tools["search_known_issues"]("ValueError: Session 'cli-run' belongs to target 'api-user'")
    assert found["retrieved_at"] and 603 in [issue["number"] for issue in found["issues"]]
    issue = tools["read_issue"](603)
    assert issue["found"] and issue["number"] == 603 and issue["retrieved_at"]
    assert tools["read_issue"](999999)["found"] is False
    assert [call["tool"] for call in log.calls] == ["search_known_issues", "read_issue", "read_issue"]


def test_empty_draft_writes_nothing(tmp_path: Path):
    tools, log = offline_tools(tmp_path)
    reply = tools["save_report_draft"]()
    assert reply.startswith("Not saved")
    assert not (tmp_path / "drafts").exists()
    assert log.saved_drafts == []


def test_draft_gets_the_real_environment_not_the_models_guess(tmp_path: Path):
    facts = environment_facts("RuntimeError: boom", "local", "llama3.1:8b")
    tools, log = offline_tools(tmp_path, facts)
    tools["save_report_draft"](title="Boom on start", body="Summary: it fails.")
    text = Path(log.saved_drafts[0]).read_text(encoding="utf-8")
    assert text.startswith("# Boom on start")
    assert "added by Cortensor Starter, not by the model" in text
    assert "RuntimeError: boom" in text and "`llama3.1:8b`" in text


def test_cortensor_notes_match_on_two_words():
    notes = load_cortensor_notes(DATA)
    assert notes
    portal = match_notes(notes, "Portal request timed out after 480 s with router_error")
    assert portal and portal[0]["id"] == "portal-completion"
    # One shared word ("session") is not enough to attach a note.
    assert match_notes(notes, "ValueError: Session 'cli-run' belongs to target 'api-user'") == []
