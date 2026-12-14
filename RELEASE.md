# Release Notes - Cortensor Starter

## v0.1.0 - 2026-12-14
- First release for Cortensor Hackathon #5, pinned to `openminion==0.1.26`.
- `starter init`: project-local OpenMinion config built with `openminion config init`, four agents (`offline`, `local`, `portal`, `router`), in-process runtime, no daemon; the local model runs as a `<model>-ctx8k` variant (same weights, no download) unless you pass `--keep-window`.
- `starter doctor`: 12 first-run checks, each with a fix and an upstream issue link where one exists (stray daemon #603, unpulled default model, Ollama's default context window #725, bracketed NO_PROXY #834, router session 1 #1133, Portal health #888).
- `starter explain`: known-issue agent over OpenMinion's public tracker. The search runs in code first (live GitHub search, bundled snapshot of 381 issues as fallback); a check turn reads the best match as short fields and answers in six labeled lines; the code checks the issue numbers, the quoted evidence and whether the issue reports the workaround failing; when nothing is confirmed, a draft turn in the same session writes a bug report only after you approve.
- `starter receipts`: one JSON line per agent turn with route, model, model calls by purpose, tokens, time, run and request ids, approvals, match and errors.
- `starter trial`: one keyless request to the public Cortensor router trial route.
- Nine repro scripts (`make repros`) and issue drafts and comments for OpenMinion in `upstream/FINDINGS.md`.
- 73 offline tests, a live test for the local profile (`make live`), and GitHub Actions CI on Python 3.11 and 3.12.
