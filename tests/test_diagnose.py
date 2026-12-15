"""The cause of a stopped turn, read from OpenMinion's session store."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from cortensor_starter import diagnose
from cortensor_starter.receipts import render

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


def test_receipts_show_the_cause():
    text = render({"outcome": "turn_failed", "error": "[act] closure judgment unavailable", "cause": PORTAL_502})
    assert f"  cause: {PORTAL_502}" in text.splitlines()
