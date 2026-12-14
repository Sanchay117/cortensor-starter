"""The example agent's one workflow: explain an error.

Paste an error. The agent searches OpenMinion's public tracker, reads the closest
issue, and answers with the known issue and its workaround. When nothing matches it
drafts a bug report in the shape the maintainer triages, and saves it only after you
approve. Every run leaves a receipt. If the model run fails (Portal often does), you
still get the closest known issues from a plain search, so the command stays useful.
"""

from __future__ import annotations

import json
import re
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable

from pydantic import ValidationError

from . import receipts as receipts_mod
from .issues import IssueHit, IssueSource
from .net import make_client
from .paths import StarterPaths, use_project_home
from .profiles import configured_model
from .prompts import EXPLAIN_INSTRUCTIONS, Verdict
from .receipts import Receipt
from .runtime import StarterRuntime
from .tools import ToolLog, build_tools, load_cortensor_notes

Approver = Callable[[str, dict[str, Any]], bool]

# Whole-turn budget per profile. One tool turn makes about 8 model calls on 0.1.26.
TURN_TIMEOUT_SECONDS = {"offline": 60, "local": 900, "portal": 2400, "router": 2400}


@dataclass
class ExplainOutcome:
    receipt: Receipt
    verdict: Verdict | None = None
    reply: str = ""
    fallback_hits: list[IssueHit] = field(default_factory=list)
    fallback_source: str = ""
    drafts: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


_NAME_PREFIX = re.compile(r"^\s*[A-Za-z0-9_.\-]{1,40}:\s+")


def strip_agent_prefix(text: str, agent_name: str) -> str:
    """Drop a leading "<agent>: " that some providers add (openminion#1022)."""
    stripped = text.lstrip()
    if stripped.lower().startswith(f"{agent_name.lower()}:"):
        return stripped[len(agent_name) + 1 :].lstrip()
    return text


def parse_verdict(text: str) -> Verdict | None:
    """Validate the reply as a Verdict, accepting prose around one JSON object."""
    decoder = json.JSONDecoder()
    candidates = [text.strip()]
    for start, char in enumerate(text):
        if char == "{":
            try:
                value, end = decoder.raw_decode(text[start:])
            except json.JSONDecodeError:
                continue
            if isinstance(value, dict):
                candidates.append(text[start : start + end])
                break
    for candidate in candidates:
        try:
            return Verdict.model_validate_json(candidate)
        except ValidationError:
            continue
    return None


def _error_text(exc: BaseException) -> tuple[str, str]:
    code = str(getattr(exc, "code", "") or type(exc).__name__)
    message = str(getattr(exc, "message", "") or exc)
    return code, message[:400]


def explain_error(
    error_text: str,
    *,
    paths: StarterPaths,
    profile: str,
    approve: Approver,
    issue_mode: str = "live",
    session_id: str | None = None,
) -> ExplainOutcome:
    use_project_home(paths)
    from openminion import ProviderError, TurnTimeoutError

    model = configured_model(paths, profile)
    receipt = Receipt(command="explain", profile=profile, model=model, outcome="error")
    outcome = ExplainOutcome(receipt=receipt)
    log = ToolLog()
    started = time.monotonic()

    def approval_callback(tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
        decision = bool(approve(tool_name, dict(args)))
        receipt.approvals.append({"tool": tool_name, "approved": decision, "approval_id": approval_id})
        return decision

    with make_client(timeout=15.0) as client:
        source = IssueSource(client, paths.data, mode=issue_mode)
        tools = build_tools(source, paths.drafts, load_cortensor_notes(paths.data), log)
        result: Any = None
        try:
            with StarterRuntime(paths) as runtime:
                agent = runtime.agent(
                    instructions=EXPLAIN_INSTRUCTIONS,
                    agent_id=profile,
                    tools=tools,
                    # Small local models often answer from memory instead of looking.
                    # Forcing the search first grounds every answer in the tracker.
                    forced_tools=["search_known_issues"],
                    session_id=session_id or f"explain-{uuid.uuid4().hex[:12]}",
                )
                result = agent.run(
                    error_text,
                    approval_callback=approval_callback,
                    timeout_seconds=TURN_TIMEOUT_SECONDS.get(profile, 900),
                )
        except ProviderError as exc:
            receipt.outcome = "provider_error"
            code, message = _error_text(exc)
            receipt.error = f"{code}: {message}"
        except TurnTimeoutError as exc:
            receipt.outcome = "timeout"
            receipt.error = f"turn timed out: {exc}"[:400]
        except Exception as exc:  # noqa: BLE001 - every failure gets a receipt
            receipt.outcome = "error"
            code, message = _error_text(exc)
            receipt.error = f"{code}: {message}"

        if result is not None:
            receipts_mod.from_result(receipt, result)
            outcome.reply = strip_agent_prefix(str(result.text or ""), profile)
            verdict = parse_verdict(outcome.reply)
            outcome.verdict = verdict
            receipt.structured_output = "valid" if verdict else "invalid"
            state = str(getattr(result, "run_state", "") or "completed")
            receipt.outcome = "ok" if state == "completed" else state

        if outcome.verdict is None:
            # The model failed or answered off-format: show the plain search anyway.
            outcome.fallback_hits = source.search(error_text, limit=5)
            outcome.fallback_source = source.last_source
        outcome.notes.extend(source.notes)

    receipt.wall_seconds = round(time.monotonic() - started, 1)
    receipt.tools_used = log.calls
    outcome.drafts = list(log.saved_drafts)
    receipts_mod.append(paths.receipts, receipt)
    return outcome
