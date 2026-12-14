"""`starter`: the command line for Cortensor Starter."""

from __future__ import annotations

import argparse
import json
import os
import sys
import textwrap
from typing import Any

import httpx

from . import OPENMINION_PIN, __version__, ollama
from .paths import StarterPaths, project_paths, use_project_home

WRAP = 92


def _say(text: str = "", indent: int = 0) -> None:
    if not text:
        print()
        return
    prefix = " " * indent
    for paragraph in text.split("\n"):
        print(textwrap.fill(paragraph, WRAP, initial_indent=prefix, subsequent_indent=prefix) if paragraph else "")


def _load_dotenv(paths: StarterPaths) -> None:
    """Read KEY=VALUE lines from .env without overriding the real environment."""
    dotenv = paths.root / ".env"
    if not dotenv.is_file():
        return
    for line in dotenv.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip().strip('"').strip("'")
        if key and value and key not in os.environ:
            os.environ[key] = value


# ---------------------------------------------------------------- init


def cmd_init(args: argparse.Namespace, paths: StarterPaths) -> int:
    from .net import make_client
    from .profiles import describe_profiles, write_config

    tags: list[str] = []
    if not args.offline:
        try:
            with make_client(timeout=5.0) as client:
                tags = ollama.list_models(client)
        except httpx.HTTPError:
            _say("Ollama is not reachable, so the `local` profile is off for now (see `starter doctor`).")
    local_model = args.model or ollama.pick_model(tags)
    profiles = describe_profiles(dict(os.environ), local_model)
    config = write_config(paths, profiles, dict(os.environ), force=args.force)
    _say(f"Wrote {config.relative_to(paths.root)} (OpenMinion {OPENMINION_PIN}, in-process, no daemon).")
    _say()
    for profile in profiles.values():
        state = "ready" if profile.ready else "off"
        model = f" model {profile.model}" if profile.model else ""
        _say(f"  {profile.id:<8}{state:<7}{profile.label}{model}")
        if profile.needs:
            _say(f"needs {profile.needs}", indent=17)
    _say()
    _say("Next: `starter doctor`, then `starter explain \"<an error you hit>\"`.")
    return 0


# ---------------------------------------------------------------- doctor


def cmd_doctor(args: argparse.Namespace, paths: StarterPaths) -> int:
    from .net import make_client
    from .preflight import FAIL, INFO, OK, WARN, DoctorContext, ready_profiles, run_checks

    client = None if args.offline else make_client(timeout=10.0)
    try:
        ctx = DoctorContext(paths=paths, env=dict(os.environ), client=client)
        results = run_checks(ctx)
    finally:
        if client is not None:
            client.close()
    if args.json:
        print(json.dumps([vars(check) for check in results], indent=2, default=str))
        return 1 if any(check.status == FAIL for check in results) else 0
    _say(f"Cortensor Starter {__version__} doctor")
    _say()
    marks = {OK: "ok  ", WARN: "warn", FAIL: "FAIL", INFO: "info"}
    for check in results:
        print(
            textwrap.fill(
                f"{check.name}: {check.detail}",
                WRAP,
                initial_indent=f"{marks.get(check.status, check.status):<5} ",
                subsequent_indent=" " * 6,
            )
        )
        if check.fix:
            _say(f"fix: {check.fix}", indent=6)
        if check.ref:
            _say(f"see: {check.ref}", indent=6)
    fails = sum(check.status == FAIL for check in results)
    warns = sum(check.status == WARN for check in results)
    _say()
    _say(f"{fails} to fix, {warns} warning(s). Ready profiles: {', '.join(ready_profiles(ctx, results))}.")
    return 1 if fails else 0


# ---------------------------------------------------------------- explain


def _cli_approver(assume_yes: bool):
    def approve(tool_name: str, tool_args: dict[str, Any]) -> bool:
        _say()
        _say(f"The agent wants to run `{tool_name}`:")
        if tool_name == "save_report_draft":
            _say(f"title: {tool_args.get('title', '')}", indent=2)
            body = str(tool_args.get("body", "")).strip().splitlines()
            for line in body[:12]:
                _say(line, indent=4)
            if len(body) > 12:
                _say(f"... {len(body) - 12} more line(s)", indent=4)
        else:
            _say(json.dumps(tool_args, indent=2)[:800], indent=2)
        if assume_yes:
            _say("Approved by --yes.")
            return True
        if not sys.stdin.isatty():
            _say("Declined: no terminal to ask (pass --yes to approve writes).")
            return False
        answer = input("Allow it? [y/N] ").strip().lower()
        return answer in {"y", "yes"}

    return approve


def cmd_explain(args: argparse.Namespace, paths: StarterPaths) -> int:
    from .receipts import render
    from .workflows import explain_error

    error_text = " ".join(args.error).strip()
    if error_text in {"", "-"}:
        error_text = sys.stdin.read().strip()
    if not error_text:
        _say("Paste the error text: `starter explain \"ValueError: ...\"` or pipe it in with `-`.")
        return 2
    if not paths.config.is_file():
        _say("No project config yet. Run `starter init` first.")
        return 2
    _say(f"Asking the `{args.profile}` profile about: {error_text[:160]}")
    outcome = explain_error(
        error_text,
        paths=paths,
        profile=args.profile,
        approve=_cli_approver(args.yes),
        issue_mode="offline" if args.offline_issues else "live",
        session_id=args.session,
    )
    _say()
    verdict = outcome.verdict
    if verdict is not None:
        if verdict.known and verdict.issue:
            _say(f"Known issue: #{verdict.issue} ({verdict.confidence} confidence)")
            _say(f"https://github.com/openminion/openminion/issues/{verdict.issue}", indent=2)
        else:
            _say(f"No known issue matched ({verdict.confidence} confidence).")
        if verdict.summary:
            _say(f"What is going wrong: {verdict.summary}")
        if verdict.workaround:
            _say(f"Workaround: {verdict.workaround}")
        if verdict.next_step:
            _say(f"Next step: {verdict.next_step}")
    else:
        if outcome.reply:
            _say("The agent answered off-format:")
            _say(outcome.reply[:1200], indent=2)
        else:
            _say(f"The model run did not finish ({outcome.receipt.outcome}).")
        if outcome.fallback_hits:
            _say()
            _say(f"Closest known issues from a plain search ({outcome.fallback_source}):")
            for hit in outcome.fallback_hits:
                _say(hit.line(), indent=2)
    for draft in outcome.drafts:
        _say(f"Draft saved: {os.path.relpath(draft, paths.root)} (review it, then file it yourself)")
    for note in outcome.notes:
        _say(f"note: {note}")
    _say()
    _say("Receipt:")
    _say(render(json.loads(outcome.receipt.to_json())), indent=2)
    return 0 if outcome.receipt.outcome == "ok" else 1


# ---------------------------------------------------------------- receipts


def cmd_receipts(args: argparse.Namespace, paths: StarterPaths) -> int:
    from .receipts import load, render

    records = load(paths.receipts)
    if not records:
        _say("No receipts yet. Run `starter explain \"...\"` first.")
        return 0
    shown = records[-args.last :]
    if args.json:
        print(json.dumps(shown, indent=2))
        return 0
    for record in shown:
        _say(render(record))
        _say()
    ok = [r for r in records if r.get("outcome") == "ok"]
    if ok:
        avg_calls = sum(r.get("llm_calls", 0) for r in ok) / len(ok)
        avg_tokens = sum(r.get("input_tokens", 0) for r in ok) / len(ok)
        _say(
            f"{len(records)} turn(s), {len(ok)} ok. Average per ok turn: {avg_calls:.1f} model calls, "
            f"{avg_tokens:,.0f} tokens in."
        )
    return 0


# ---------------------------------------------------------------- trial


def cmd_trial(args: argparse.Namespace, paths: StarterPaths) -> int:
    from .net import make_client
    from .receipts import Receipt, append, render
    from .trial import TRIAL_URL, run_trial

    _say(f"Sending one keyless request to {TRIAL_URL}")
    _say("The public router allows 1 trial request per 15 minutes, and it can take up to 5 minutes.")
    with make_client(timeout=15.0) as client:
        result = run_trial(client)
    outcome = "ok" if result.status == 200 and result.text else ("timeout" if result.status == 504 else "error")
    receipt = Receipt(
        command="trial",
        profile="router-trial",
        model="trial-session",
        outcome=outcome,
        provider="cortensor-router",
        request_id=result.task_id,
        wall_seconds=result.seconds,
        llm_calls=1,
        error=result.error or ("" if result.status == 200 else f"HTTP {result.status}"),
    )
    append(paths.receipts, receipt)
    _say()
    if outcome == "ok":
        _say(f"Answer: {result.text[:200]}")
    _say(render(json.loads(receipt.to_json())), indent=2)
    return 0 if outcome == "ok" else 1


# ---------------------------------------------------------------- main


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="starter",
        description="Cortensor Starter: an OpenMinion agent on local Gemma 4, Cortensor Portal or your router.",
    )
    parser.add_argument("--version", action="version", version=f"cortensor-starter {__version__} (openminion {OPENMINION_PIN})")
    sub = parser.add_subparsers(dest="command", required=True)

    init = sub.add_parser("init", help="write the project-local OpenMinion config and profiles")
    init.add_argument("--force", action="store_true", help="rebuild the config from `openminion config init`")
    init.add_argument("--model", help="local Ollama model to use (default: best pulled tool-calling model)")
    init.add_argument("--offline", action="store_true", help="do not contact Ollama")
    init.set_defaults(func=cmd_init)

    doctor = sub.add_parser("doctor", help="check the first-run traps, with fixes")
    doctor.add_argument("--offline", action="store_true", help="skip network checks")
    doctor.add_argument("--json", action="store_true", help="print machine-readable results")
    doctor.set_defaults(func=cmd_doctor)

    explain = sub.add_parser("explain", help="ask the agent whether an error is a known OpenMinion or Cortensor issue")
    explain.add_argument("error", nargs="*", help="the error text, or - to read it from stdin")
    explain.add_argument("--profile", default="local", choices=["local", "portal", "router", "offline"])
    explain.add_argument("--yes", action="store_true", help="approve the draft write without asking")
    explain.add_argument("--offline-issues", action="store_true", help="search the bundled issue snapshot, not GitHub")
    explain.add_argument("--session", help="OpenMinion session id to continue")
    explain.set_defaults(func=cmd_explain)

    receipts = sub.add_parser("receipts", help="show what each turn cost: calls, tokens, time, ids")
    receipts.add_argument("--last", type=int, default=5)
    receipts.add_argument("--json", action="store_true")
    receipts.set_defaults(func=cmd_receipts)

    trial = sub.add_parser("trial", help="send one keyless request to the public Cortensor router trial route")
    trial.set_defaults(func=cmd_trial)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    paths = project_paths()
    _load_dotenv(paths)
    # OpenMinion logs every tool registration and migration at INFO. Keep the
    # terminal readable; OPENMINION_LOG_LEVEL=INFO brings them back.
    os.environ.setdefault("OPENMINION_LOG_LEVEL", "WARNING")
    use_project_home(paths)
    return int(args.func(args, paths) or 0)


if __name__ == "__main__":
    raise SystemExit(main())
