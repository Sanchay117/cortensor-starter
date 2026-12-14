from __future__ import annotations

from pathlib import Path

import httpx

from cortensor_starter.issues import IssueIndex, IssueSource, keywords, load_snapshot

DATA = Path(__file__).resolve().parents[1] / "src" / "cortensor_starter" / "data"
SESSION_ERROR = "ValueError: Session 'cli-run' belongs to target 'api-user', not 'cli-user'"


def test_keywords_prefer_identifiers_and_drop_noise():
    words = keywords("Traceback (most recent call last): ValueError: provider_retry_max_attempts is ignored for the Portal")
    assert words[0] == "provider_retry_max_attempts"
    assert "traceback" not in words and "the" not in words


def test_snapshot_is_bundled_and_finds_the_session_ownership_bug():
    index = load_snapshot(DATA)
    assert len(index.issues) > 300
    hits = index.search(SESSION_ERROR, limit=5)
    assert 603 in [hit.number for hit in hits]


def test_index_ranks_rare_terms_above_common_ones():
    index = IssueIndex(
        [
            {"number": 1, "title": "provider error on startup", "body": "provider provider", "labels": []},
            {"number": 2, "title": "NO_PROXY bracketed IPv6 crash", "body": "no_proxy parse fails", "labels": []},
        ]
    )
    assert index.search("crash when NO_PROXY has a bracketed entry")[0].number == 2


def _mock_client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_live_search_parses_github_items():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/search/issues"
        assert "repo:openminion/openminion" in request.url.params["q"]
        return httpx.Response(
            200,
            json={"items": [{"number": 603, "title": "session ownership", "state": "open",
                             "html_url": "https://github.com/openminion/openminion/issues/603",
                             "labels": [{"name": "area:runtime"}], "updated_at": "2026-12-01"}]},
        )

    source = IssueSource(_mock_client(handler), DATA, mode="live")
    hits = source.search(SESSION_ERROR)
    assert [hit.number for hit in hits] == [603]
    assert hits[0].labels == ["area:runtime"]
    assert source.last_source == "live"


def test_live_failure_falls_back_to_snapshot():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"message": "API rate limit exceeded"})

    source = IssueSource(_mock_client(handler), DATA, mode="live")
    hits = source.search(SESSION_ERROR)
    assert source.last_source == "snapshot"
    assert 603 in [hit.number for hit in hits]
    assert source.notes and "snapshot" in source.notes[0]


def test_reading_a_search_hit_needs_no_second_request():
    requests: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request.url.path)
        if request.url.path == "/search/issues":
            return httpx.Response(
                200,
                json={"items": [{"number": 603, "title": "session ownership", "state": "open",
                                 "html_url": "https://github.com/openminion/openminion/issues/603",
                                 "labels": [], "body": "ValueError: Session 'cli-run' belongs to target"}]},
            )
        return httpx.Response(403, json={"message": "API rate limit exceeded"})

    source = IssueSource(_mock_client(handler), DATA, mode="live")
    source.search(SESSION_ERROR)
    detail = source.get(603)
    assert detail is not None and detail.source == "live" and "belongs to target" in detail.body
    assert requests == ["/search/issues"]  # the read came from the search response


def test_read_issue_from_snapshot_in_offline_mode():
    source = IssueSource(_mock_client(lambda r: httpx.Response(500)), DATA, mode="offline")
    detail = source.get(603)
    assert detail is not None and detail.source == "snapshot"
    assert "603" in detail.as_text()
