"""The cause of a stopped turn, read from OpenMinion's session store."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import asdict
from pathlib import Path

from cortensor_starter import diagnose
from cortensor_starter.receipts import Receipt, from_exception, render

# What OpenMinion 0.1.26 recorded for both Portal attempts on 2026-12-15.
PORTAL_502 = (
    "PROVIDER_ERROR: openai request failed with HTTP 502: Model tool arguments do not match the advertised schema."
)


def make_store(path: Path, rows: list[tuple[str, str, str, dict]]) -> Path:
    con = sqlite3.connect(path)
    con.execute(
        "create table session_events (event_id text, session_id text, seq integer, timestamp text, "
        "event_type text, payload_json text)"
    )
    for i, (session, ts, kind, payload) in enumerate(rows):
        con.execute(
            "insert into session_events values (?, ?, ?, ?, ?, ?)", (f"e{i}", session, i, ts, kind, json.dumps(payload))
        )
    con.commit()
    con.close()
    return path


def test_the_judges_error_is_found_for_this_session_and_turn(tmp_path: Path):
    thread = "explain-abc::conv:explain-abc:75a36fa8"
    db = make_store(
        tmp_path / "sessions.db",
        [
            (thread, "2026-12-15T07:10:00+00:00", "brain.closure_gate.failed", {"error": "an older turn"}),
            (thread, "2026-12-15T07:25:04+00:00", "brain.closure_gate.invalid_structured_output", {"error": "x"}),
            (thread, "2026-12-15T07:25:04+00:00", "brain.closure_gate.failed", {"error": PORTAL_502}),
            (thread, "2026-12-15T07:26:00+00:00", "brain.closure_gate.failed", {"error": PORTAL_502}),
            ("explain-other::conv:x", "2026-12-15T07:30:00+00:00", "brain.closure_gate.failed", {"error": "not ours"}),
        ],
    )
    assert diagnose.closure_gate_errors(db, "explain-abc", "2026-12-15T07:16:01+00:00") == [PORTAL_502]
    assert diagnose.is_portal_schema_502(PORTAL_502)
    assert not diagnose.is_portal_schema_502("PROVIDER_ERROR: openai request failed with HTTP 504")


def test_a_missing_store_or_table_gives_no_cause(tmp_path: Path):
    assert diagnose.closure_gate_errors(tmp_path / "absent.db", "explain-abc", "2026-12-15") == []
    empty = tmp_path / "empty.db"
    sqlite3.connect(empty).close()
    assert diagnose.closure_gate_errors(empty, "explain-abc", "2026-12-15") == []
    assert diagnose.closure_gate_errors(empty, "", "2026-12-15") == []


def test_a_failed_run_keeps_its_ids_and_portals_gateway_id():
    class FakeProviderError(Exception):
        def __init__(self, message: str, details: dict):
            super().__init__(message)
            self.details = details

    # What the Gemma 4 run on Portal raised on Dec 15 (OpenMinion's ids are in its log line).
    exc = FakeProviderError(
        "TIMEOUT: The configured model provider timed out before it could return a decision (openai timeout: "
        "Router pool timed out.). Please retry. Provider request ID: gw-17056169-b27d-4b28-9739-b6a50dd0a9c5.",
        {"run_id": "e83d7da5be0e4d498afb4db590188937", "request_id": "471fb7f05e654099a64da540cfb7c3f2"},
    )
    receipt = from_exception(Receipt(command="explain", profile="portal", model="gemma4", outcome="provider_error"), exc)
    assert receipt.provider_request_id == "gw-17056169-b27d-4b28-9739-b6a50dd0a9c5"
    assert (receipt.run_id, receipt.request_id) == ("e83d7da5be0e4d498afb4db590188937", "471fb7f05e654099a64da540cfb7c3f2")
    assert "provider gw-17056169-b27d-4b28-9739-b6a50dd0a9c5" in render(asdict(receipt))


def test_receipts_show_the_cause():
    text = render({"outcome": "turn_failed", "error": "[act] closure judgment unavailable", "cause": PORTAL_502})
    assert f"  cause: {PORTAL_502}" in text.splitlines()
