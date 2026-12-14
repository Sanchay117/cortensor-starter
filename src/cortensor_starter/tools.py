"""The example agent's tools.

Two read-only lookups run without asking. The one write, saving a bug-report draft,
is a plain `@tool` with no `min_scope`, so OpenMinion's default action policy asks for
confirmation through the run's `approval_callback` before it runs.

The lookups return small dicts with a `retrieved_at` time: OpenMinion's freshness
check counts dated tool output as live evidence, and the model reads the fields.
"""

from __future__ import annotations

import json
import platform
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path
from typing import Any

from openminion import tool

from .issues import IssueSource, keywords


@dataclass
class ToolLog:
    """What the tools did during one run, for the receipt."""

    calls: list[dict[str, Any]] = field(default_factory=list)
    saved_drafts: list[str] = field(default_factory=list)
    issue_texts: dict[int, str] = field(default_factory=dict)  # title and full body of each issue read

    def add(self, name: str, **details: Any) -> None:
        self.calls.append({"tool": name, **details})


def load_cortensor_notes(data_dir: Path) -> list[dict[str, Any]]:
    path = data_dir / "cortensor_notes.json"
    if not path.is_file():
        return []
    return list(json.loads(path.read_text(encoding="utf-8")).get("notes", []))


def match_notes(notes: list[dict[str, Any]], query: str, limit: int = 2) -> list[dict[str, Any]]:
    terms = set(keywords(query, limit=12))
    scored = []
    for note in notes:
        words = {word.lower() for word in note.get("keywords", [])}
        score = len(terms & words)
        if score >= 2 or (score == 1 and len(terms) <= 2):
            scored.append((score, note))
    scored.sort(key=lambda pair: -pair[0])
    return [note for _, note in scored[:limit]]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _slug(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:60] or "report"


def _source_label(source: IssueSource) -> str:
    return "live GitHub search" if source.last_source == "live" else "bundled snapshot of the tracker"


def environment_facts(error_text: str, profile: str, model: str) -> str:
    """The facts a bug report needs that the model must not guess."""
    try:
        openminion_version = metadata.version("openminion")
    except metadata.PackageNotFoundError:
        openminion_version = "not installed"
    return "\n".join(
        [
            "## Environment (added by Cortensor Starter, not by the model)",
            f"- OpenMinion {openminion_version}",
            f"- Python {platform.python_version()}, {platform.platform()}",
            f"- Profile `{profile}`, model `{model}`",
            "",
            "## Error as pasted",
            "```",
            error_text.strip()[:2000],
            "```",
        ]
    )


def build_tools(
    source: IssueSource,
    drafts_dir: Path,
    notes: list[dict[str, Any]],
    log: ToolLog,
    facts: str = "",
) -> list:
    """Make the three tools, bound to one issue source and one drafts folder."""

    @tool(min_scope="READ_ONLY", idempotent=True)
    def search_known_issues(query: str) -> dict:
        """Search OpenMinion's public issue tracker and Cortensor notes for a problem.

        Pass the most specific part of the error: an exception name, a message, a
        config key or a command. Returns the closest issues with number, state,
        labels and link.
        """
        hits = source.search(query, limit=5)
        matched = match_notes(notes, query)
        log.add("search_known_issues", query=query, hits=[hit.number for hit in hits], source=source.last_source)
        return {
            "retrieved_at": _now(),
            "source": _source_label(source),
            "issues": [
                {"number": hit.number, "title": hit.title, "state": hit.state, "labels": hit.labels, "url": hit.url}
                for hit in hits
            ],
            "cortensor_notes": [
                {"title": note["title"], "detail": note["detail"], "source": note["source"]} for note in matched
            ],
        }

    @tool(min_scope="READ_ONLY", idempotent=True)
    def read_issue(number: int) -> dict:
        """Read one OpenMinion issue by number: title, state, labels and the report text."""
        detail = source.get(number)
        log.add("read_issue", number=number, found=detail is not None, source=source.last_source)
        if detail is None:
            return {"retrieved_at": _now(), "found": False, "number": number}
        log.issue_texts[int(detail.number)] = f"{detail.title}\n{detail.body}"
        return {
            "retrieved_at": _now(),
            "source": _source_label(source),
            "found": True,
            "number": detail.number,
            "title": detail.title,
            "state": detail.state,
            "labels": detail.labels,
            "url": detail.url,
            "body": detail.body[:1800],
        }

    @tool
    def save_report_draft(title: str = "", body: str = "") -> str:
        """Save a new bug report draft to reports/drafts/ for the developer to review and file.

        Use only when no known issue matches. Give a title and a body with: Summary,
        Steps to reproduce, Expected, Actual. The tool adds the version and environment.
        """
        if not title.strip() or not body.strip():
            # OpenMinion asks for approval before it validates arguments, so an empty call
            # can be approved. Writing nothing makes that harmless.
            log.add("save_report_draft", refused="empty title or body")
            return "Not saved: call save_report_draft again with a title and a body."
        drafts_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        path = drafts_dir / f"{stamp}-{_slug(title)}.md"
        text = f"# {title.strip()}\n\n{body.strip()}\n"
        if facts:
            text += f"\n{facts}\n"
        path.write_text(text, encoding="utf-8")
        log.add("save_report_draft", path=str(path))
        log.saved_drafts.append(str(path))
        return f"Saved draft to {path}"

    return [search_known_issues, read_issue, save_report_draft]
