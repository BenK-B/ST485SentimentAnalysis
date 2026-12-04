import json
from datetime import datetime, timezone
from pathlib import Path
from typing import List

import httpx
import pytest

from necec.collectors._http import RequestThrottle
from necec.collectors.article_fetch import collect_articles, fetch_article

FIXTURES = Path(__file__).parent / "fixtures"
DISCOVERY = {
    "source": "news",
    "source_id": "https://news.example/story",
    "url": "https://news.example/story",
    "outlet": None,
    "title": None,
    "published_at": "2026-12-02T12:00:00+00:00",
    "published_at_source": "gdelt_seendate_proxy",
    "text": "",
}


def test_collect_articles_extracts_text_and_resumes(tmp_path: Path) -> None:
    html = (FIXTURES / "article.html").read_text(encoding="utf-8")
    robots = (FIXTURES / "robots_allow.txt").read_text(encoding="utf-8")
    requests: List[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text=robots)
        return httpx.Response(
            200,
            text=html,
            headers={"Content-Type": "text/html; charset=utf-8"},
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        first_run = collect_articles(
            [DISCOVERY],
            tmp_path,
            client=client,
            throttle=RequestThrottle(0),
            sleep=lambda _: None,
        )
        second_run = collect_articles(
            [DISCOVERY],
            tmp_path,
            client=client,
            throttle=RequestThrottle(0),
            sleep=lambda _: None,
        )

    assert len(requests) == 2
    assert requests[0].headers["User-Agent"].startswith("NECEC Sentiment Analysis")
    assert second_run == []
    assert first_run[0]["fetch_status"] == "fetched"
    assert "Maine residents discussed" in first_run[0]["text"]
    assert first_run[0]["published_at"] == "2026-12-02T00:00:00+00:00"
    assert first_run[0]["published_at_source"] == "article_metadata"
    assert first_run[0]["fetched_at"] is not None
    saved = json.loads((tmp_path / "articles.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert saved["fetch_status"] == "fetched"
    checkpoint = json.loads(
        (tmp_path / "article_fetch_checkpoint.json").read_text(encoding="utf-8")
    )
    assert checkpoint["last_processed_url"] == DISCOVERY["url"]


def test_fetch_article_does_not_fetch_when_robots_disallows_url() -> None:
    requests: List[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, text="User-agent: *\nDisallow: /\n")

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = fetch_article(
            DISCOVERY,
            client=client,
            throttle=RequestThrottle(0),
            sleep=lambda _: None,
        )

    assert len(requests) == 1
    assert requests[0].url.path == "/robots.txt"
    assert result["fetch_status"] == "robots_disallowed"
    assert result["text"] == ""


def test_collect_articles_keeps_metadata_and_retries_transient_failures(
    tmp_path: Path,
) -> None:
    responses = [503, 200]
    robots = (FIXTURES / "robots_allow.txt").read_text(encoding="utf-8")
    html = (FIXTURES / "article.html").read_text(encoding="utf-8")

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text=robots)
        status = responses.pop(0)
        if status == 503:
            return httpx.Response(status)
        return httpx.Response(
            status,
            text=html,
            headers={"Content-Type": "text/html; charset=utf-8"},
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        failed_attempt = collect_articles(
            [DISCOVERY],
            tmp_path,
            client=client,
            throttle=RequestThrottle(0),
            max_retries=0,
        )
        retry = collect_articles(
            [DISCOVERY],
            tmp_path,
            client=client,
            throttle=RequestThrottle(0),
            sleep=lambda _: None,
        )

    assert failed_attempt[0]["fetch_status"] == "http_503"
    assert failed_attempt[0]["retryable"] is True
    assert failed_attempt[0]["url"] == DISCOVERY["url"]
    assert failed_attempt[0]["published_at"] == DISCOVERY["published_at"]
    assert failed_attempt[0]["text"] == ""
    assert retry[0]["fetch_status"] == "fetched"
    assert retry[0]["published_at"] == datetime(2026, 12, 2, tzinfo=timezone.utc).isoformat()


def test_fetch_article_rejects_non_http_urls() -> None:
    invalid_discovery = dict(DISCOVERY, url="file:///tmp/article.html")
    with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200))) as client:
        with pytest.raises(ValueError, match="HTTP"):
            fetch_article(
                invalid_discovery,
                client=client,
                throttle=RequestThrottle(0),
            )
