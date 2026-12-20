"""Shared, bounded HTTP retry and pacing helpers for collectors."""

import logging
import time
from typing import Callable, Mapping, Optional

import httpx

logger = logging.getLogger(__name__)


class RequestThrottle:
    """Apply a fixed delay between requests made by one collector run."""

    def __init__(
        self,
        interval_seconds: float,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if interval_seconds < 0:
            raise ValueError("interval_seconds must not be negative")
        self.interval_seconds = interval_seconds
        self._sleep = sleep
        self._has_requested = False

    def wait(self) -> None:
        if self._has_requested and self.interval_seconds:
            self._sleep(self.interval_seconds)
        self._has_requested = True


def request_with_retries(
    client: httpx.Client,
    method: str,
    url: str,
    *,
    throttle: RequestThrottle,
    params: Optional[Mapping[str, str]] = None,
    headers: Optional[Mapping[str, str]] = None,
    max_retries: int = 3,
    sleep: Callable[[float], None] = time.sleep,
) -> httpx.Response:
    """Retry transport errors, HTTP 429, and HTTP 5xx with bounded backoff."""
    if max_retries < 0:
        raise ValueError("max_retries must not be negative")

    for attempt in range(max_retries + 1):
        throttle.wait()
        try:
            response = client.request(method, url, params=params, headers=headers)
        except httpx.TransportError as error:
            if attempt == max_retries:
                raise
            delay = min(2.0 ** attempt, 30.0)
            logger.warning(
                "Transient transport failure (%s); retrying in %.1f seconds",
                type(error).__name__,
                delay,
            )
            sleep(delay)
            continue

        if response.status_code != 429 and not 500 <= response.status_code <= 599:
            return response
        if attempt == max_retries:
            return response

        delay = _retry_delay(response, attempt)
        logger.info(
            "Transient HTTP status %s; retrying in %.1f seconds",
            response.status_code,
            delay,
        )
        sleep(delay)

    raise RuntimeError("HTTP retry loop exited unexpectedly")


def _retry_delay(response: httpx.Response, attempt: int) -> float:
    retry_after = response.headers.get("Retry-After")
    if retry_after is not None:
        try:
            return max(0.0, float(retry_after))
        except ValueError:
            pass
    return min(2.0 ** attempt, 30.0)
