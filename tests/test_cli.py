"""The command line, offline: what a new user sees on the first run (no model, no network)."""

from __future__ import annotations

import json

from cortensor_starter.cli import main
from cortensor_starter.paths import StarterPaths

SESSION_ERROR = "ValueError: Session 'cli-run' belongs to target 'api-user', not 'cli-user'"


def test_first_run_offline(project: StarterPaths, capsys):
    assert main(["init", "--offline"]) == 0
    out = capsys.readouterr().out
    assert "in-process, no daemon" in out and "offline" in out

    assert main(["explain", "--profile", "offline", "--offline-issues", SESSION_ERROR]) == 0
    out = capsys.readouterr().out
    assert "Closest known issues (bundled snapshot, no model yet):" in out
    assert "#603" in out
    assert "The wiring works" in out
    assert "explain/check" in out and "(attempt 2)" not in out  # no retries on echo

    assert main(["receipts", "--json"]) == 0
    rows = json.loads(capsys.readouterr().out)
    assert len(rows) == 1 and rows[0]["profile"] == "offline"


def test_explain_needs_init_first(project: StarterPaths, capsys):
    assert main(["explain", "--profile", "offline", "--offline-issues", SESSION_ERROR]) == 2
    assert "starter init" in capsys.readouterr().out


def test_doctor_offline_json_lists_every_check(project: StarterPaths, capsys):
    main(["init", "--offline"])
    capsys.readouterr()
    main(["doctor", "--offline", "--json"])
    checks = json.loads(capsys.readouterr().out)
    names = {check["name"] for check in checks}
    assert {"Python", "Project config"} <= names
    assert all(check["status"] in {"ok", "warn", "fail", "info"} for check in checks)
