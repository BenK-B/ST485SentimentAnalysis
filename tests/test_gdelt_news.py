import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import List

import httpx
import pytest

from necec.collectors._http import RequestThrottle
from necec.collectors.gdelt_news import collect_gdelt_news

FIXTURES = Path(__file__).parent / "fixtures"


def test_collect_gdelt_news_appends_and_resumes_without_duplicate_urls(
    tmp_path: Path,
) -> None:
    fixture = json.loads((FIXTURES / "gdelt_response.json").read_text(encoding="utf-8"))
    requests: List[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=fixture)

    now = datetime.now(timezone.utc)
    start = now - timedelta(days=1)
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        first_run = collect_gdelt_news(
            ["NECEC", "NECEC corridor"],
            start,
            now,
            tmp_path,
            client=client,
            throttle=RequestThrottle(0),
            sleep=lambda _: None,
        )
        second_run = collect_gdelt_news(
            ["NECEC", "NECEC corridor"],
            start,
            now,
            tmp_path,
            client=client,
            throttle=RequestThrottle(0),
            sleep=lambda _: None,
        )

    assert len(requests) == 2
    assert len(first_run) == 2
    assert second_run == []
    assert first_run[0]["published_at"] == "2026-12-02T12:00:00+00:00"
    assert first_run[0]["published_at_source"] == "gdelt_seendate_proxy"
    assert first_run[0]["text"] == ""
    saved_records = [
        json.loads(line)
        for line in (tmp_path / "gdelt_discovery.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert len(saved_records) == 2
    checkpoint = json.loads((tmp_path / "gdelt_checkpoint.json").read_text(encoding="utf-8"))
    assert len(checkpoint["completed_queries"]) == 2


def test_collect_gdelt_news_rejects_api_dates_outside_supported_window(
    tmp_path: Path,
) -> None:
    now = datetime.now(timezone.utc)
    start = now - timedelta(days=100)
    with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200))) as client:
        with pytest.raises(ValueError, match="last three months"):
            collect_gdelt_news(
                ["NECEC"],
                start,
                now,
                tmp_path,
                client=client,
                throttle=RequestThrottle(0),
            )


def test_collect_gdelt_news_raises_for_api_failure(tmp_path: Path) -> None:
    now = datetime.now(timezone.utc)
    start = now - timedelta(days=1)
    with httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(503))
    ) as client:
        with pytest.raises(httpx.HTTPStatusError):
            collect_gdelt_news(
                ["NECEC"],
                start,
                now,
                tmp_path,
                client=client,
                throttle=RequestThrottle(0),
                max_retries=0,
            )
