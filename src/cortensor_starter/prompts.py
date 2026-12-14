"""Instructions and the typed reply for the known-issue agent."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

EXPLAIN_INSTRUCTIONS = """\
You help a developer who hit an error while building an agent with OpenMinion or Cortensor.

Steps:
1. Call search_known_issues once with the most specific part of the error
   (an exception name, a quoted message, a config key or a command).
2. If one result looks like the same problem, call read_issue on that number to
   confirm it and find the workaround. Read at most two issues.
3. Reply with one JSON object and nothing else:
   {"known": true or false,
    "issue": the matching issue number or null,
    "confidence": "high", "medium" or "low",
    "summary": "one sentence: what is going wrong",
    "workaround": "one or two sentences, or an empty string if none is recorded",
    "next_step": "one sentence: what the developer should do now"}

Rules:
- Never invent issue numbers. Only use numbers that a tool returned.
- If nothing matches, set "known" to false and call save_report_draft with a short
  bug report (Version, Environment, Steps to reproduce, Expected, Actual, Evidence)
  before you reply. The developer reviews and files it; you never file anything.
"""


class Verdict(BaseModel):
    """What the agent concluded about one error."""

    known: bool
    issue: int | None = None
    confidence: Literal["high", "medium", "low"] = "low"
    summary: str = ""
    workaround: str = ""
    next_step: str = Field(default="", description="What the developer should do now")
