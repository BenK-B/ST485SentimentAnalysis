from typing import List

import httpx
import pytest

from necec.collectors._http import RequestThrottle, request_with_retries


def test_request_with_retries_retries_server_errors() -> None:
    statuses = [503, 200]
    delays: List[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(statuses.pop(0), request=request)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        response = request_with_retries(
            client,
            "GET",
            "https://example.test/resource",
            throttle=RequestThrottle(0),
            max_retries=1,
            sleep=delays.append,
        )

    assert response.status_code == 200
    assert delays == [1.0]


def test_request_with_retries_rejects_negative_retry_count() -> None:
    with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200))) as client:
        with pytest.raises(ValueError, match="max_retries"):
            request_with_retries(
                client,
                "GET",
                "https://example.test/resource",
                throttle=RequestThrottle(0),
                max_retries=-1,
            )
