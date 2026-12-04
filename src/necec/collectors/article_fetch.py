"""Fetch public article text while honoring robots.txt and access restrictions."""

import argparse
import json
import logging
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Mapping, Optional, Set
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx
import trafilatura

from necec.collectors._http import RequestThrottle, request_with_retries
from necec.collectors.gdelt_news import USER_AGENT
from necec.config import RAW_DATA_DIR, configure_logging

logger = logging.getLogger(__name__)
RETRYABLE_STATUSES = {"network_error", "robots_unavailable"}


def fetch_article(
    discovery: Mapping[str, object],
    *,
    client: httpx.Client,
    throttle: Optional[RequestThrottle] = None,
    max_retries: int = 3,
    sleep: Callable[[float], None] = time.sleep,
) -> Dict[str, object]:
    """Fetch one public article, returning empty text when access is not allowed."""
    url = discovery.get("url")
    if not isinstance(url, str) or not _is_http_url(url):
        raise ValueError("discovery record must contain an absolute HTTP(S) url")

    request_throttle = throttle or RequestThrottle(1.0, sleep=sleep)
    robots_status = _robots_block_status(
        url,
        client,
        request_throttle,
        max_retries,
        sleep,
    )
    if robots_status is not None:
        return _fallback_record(discovery, robots_status)

    try:
        response = request_with_retries(
            client,
            "GET",
            url,
            throttle=request_throttle,
            headers={"User-Agent": USER_AGENT},
            max_retries=max_retries,
            sleep=sleep,
        )
    except httpx.TransportError as error:
        logger.warning("Article request failed (%s)", type(error).__name__)
        return _fallback_record(discovery, "network_error")

    if response.status_code != 200:
        status = "redirect_not_followed" if 300 <= response.status_code < 400 else (
            f"http_{response.status_code}"
        )
        logger.info("Article fetch returned HTTP %s", response.status_code)
        return _fallback_record(discovery, status)
    content_type = response.headers.get("Content-Type", "").lower()
    if "text/html" not in content_type and "application/xhtml+xml" not in content_type:
        logger.info("Article response was not HTML")
        return _fallback_record(discovery, "non_html")

    text = trafilatura.extract(
        response.text,
        url=url,
        include_comments=False,
        include_tables=False,
    )
    result = dict(discovery)
    result["text"] = text.strip() if isinstance(text, str) else ""
    result["fetched_at"] = datetime.now(timezone.utc).isoformat()
    metadata = trafilatura.extract_metadata(response.text, default_url=url)
    if metadata is not None:
        _apply_metadata(result, metadata)
    result["fetch_status"] = "fetched" if result["text"] else "no_text"
    result["retryable"] = False
    if result["fetch_status"] == "no_text":
        logger.info("Article text extraction returned no text")
    return result


def collect_articles(
    discoveries: Iterable[Mapping[str, object]],
    output_dir: Path = RAW_DATA_DIR / "news",
    *,
    client: httpx.Client,
    throttle: Optional[RequestThrottle] = None,
    max_retries: int = 3,
    sleep: Callable[[float], None] = time.sleep,
) -> List[Dict[str, object]]:
    """Append fetched records and resume by skipping terminally processed URLs."""
    request_throttle = throttle or RequestThrottle(1.0, sleep=sleep)
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / "articles.jsonl"
    checkpoint_path = output_dir / "article_fetch_checkpoint.json"
    completed_urls = _read_completed_urls(output_path)
    attempted_this_run: Set[str] = set()
    added_records: List[Dict[str, object]] = []
    terminal_count = len(completed_urls)

    with output_path.open("a", encoding="utf-8") as output_file:
        for discovery in discoveries:
            url = discovery.get("url")
            if not isinstance(url, str) or not _is_http_url(url):
                raise ValueError("every discovery record must contain an absolute HTTP(S) url")
            if url in completed_urls or url in attempted_this_run:
                continue
            attempted_this_run.add(url)

            record = fetch_article(
                discovery,
                client=client,
                throttle=request_throttle,
                max_retries=max_retries,
                sleep=sleep,
            )
            json.dump(record, output_file, ensure_ascii=False)
            output_file.write("\n")
            output_file.flush()
            added_records.append(record)
            if not _is_retryable_status(str(record["fetch_status"])):
                completed_urls.add(url)
                terminal_count += 1
            _write_checkpoint(checkpoint_path, url, terminal_count)

    return added_records


def _robots_block_status(
    url: str,
    client: httpx.Client,
    throttle: RequestThrottle,
    max_retries: int,
    sleep: Callable[[float], None],
) -> Optional[str]:
    parts = urlsplit(url)
    robots_url = f"{parts.scheme}://{parts.netloc}/robots.txt"
    try:
        response = request_with_retries(
            client,
            "GET",
            robots_url,
            throttle=throttle,
            headers={"User-Agent": USER_AGENT},
            max_retries=max_retries,
            sleep=sleep,
        )
    except httpx.TransportError as error:
        logger.warning(
            "robots.txt request failed (%s); refusing article fetch",
            type(error).__name__,
        )
        return "robots_unavailable"

    if response.status_code == 404:
        return None
    if response.status_code != 200:
        logger.info("robots.txt returned HTTP %s; refusing article fetch", response.status_code)
        if (
            response.status_code == 429
            or response.status_code >= 500
            or 300 <= response.status_code < 400
        ):
            return "robots_unavailable"
        return "robots_disallowed"

    parser = RobotFileParser()
    parser.set_url(robots_url)
    parser.parse(response.text.splitlines())
    return None if parser.can_fetch(USER_AGENT, url) else "robots_disallowed"


def _is_http_url(url: str) -> bool:
    parts = urlsplit(url)
    return (
        parts.scheme in ("http", "https")
        and bool(parts.hostname)
        and parts.username is None
        and parts.password is None
    )


def _fallback_record(
    discovery: Mapping[str, object],
    status: str,
) -> Dict[str, object]:
    record = dict(discovery)
    record["text"] = ""
    record["fetched_at"] = datetime.now(timezone.utc).isoformat()
    record["fetch_status"] = status
    record["retryable"] = _is_retryable_status(status)
    return record


def _apply_metadata(record: Dict[str, object], metadata: object) -> None:
    title = getattr(metadata, "title", None)
    if not record.get("title") and isinstance(title, str):
        record["title"] = title
    site_name = getattr(metadata, "sitename", None)
    if not record.get("outlet") and isinstance(site_name, str):
        record["outlet"] = site_name
    date_value = getattr(metadata, "date", None)
    published_at = _parse_metadata_date(date_value) if isinstance(date_value, str) else None
    if published_at is not None:
        record["published_at"] = published_at
        record["published_at_source"] = "article_metadata"


def _parse_metadata_date(value: str) -> Optional[str]:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).isoformat()


def _is_retryable_status(status: str) -> bool:
    return status in RETRYABLE_STATUSES or status == "http_429" or status.startswith("http_5")


def _read_completed_urls(path: Path) -> Set[str]:
    url_status: Dict[str, str] = {}
    if not path.exists():
        return set()
    with path.open(encoding="utf-8") as input_file:
        for line_number, line in enumerate(input_file, start=1):
            try:
                record = json.loads(line)
            except json.JSONDecodeError as error:
                raise ValueError(f"Invalid JSON in {path} at line {line_number}") from error
            if (
                not isinstance(record, dict)
                or not isinstance(record.get("url"), str)
                or not isinstance(record.get("fetch_status"), str)
            ):
                raise ValueError(f"Invalid fetched article in {path} at line {line_number}")
            url_status[record["url"]] = record["fetch_status"]
    return {
        url for url, status in url_status.items() if not _is_retryable_status(status)
    }


def _write_checkpoint(path: Path, url: str, completed_count: int) -> None:
    temporary_path = path.with_name(path.name + ".tmp")
    with temporary_path.open("w", encoding="utf-8") as checkpoint_file:
        json.dump(
            {
                "last_processed_url": url,
                "completed_count": completed_count,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            },
            checkpoint_file,
        )
        checkpoint_file.write("\n")
        checkpoint_file.flush()
    temporary_path.replace(path)


def _read_discoveries(path: Path) -> List[Dict[str, object]]:
    records: List[Dict[str, object]] = []
    with path.open(encoding="utf-8") as input_file:
        for line_number, line in enumerate(input_file, start=1):
            try:
                record = json.loads(line)
            except json.JSONDecodeError as error:
                raise ValueError(f"Invalid JSON in {path} at line {line_number}") from error
            if not isinstance(record, dict):
                raise ValueError(f"Invalid discovery record in {path} at line {line_number}")
            records.append(record)
    return records


def main() -> None:
    """Fetch articles listed in the GDELT discovery JSONL file."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input",
        type=Path,
        default=RAW_DATA_DIR / "news" / "gdelt_discovery.jsonl",
        help="GDELT discovery JSONL input",
    )
    parser.add_argument("--output-dir", type=Path, default=RAW_DATA_DIR / "news")
    args = parser.parse_args()
    configure_logging()

    with httpx.Client(timeout=20.0) as client:
        collect_articles(
            _read_discoveries(args.input),
            args.output_dir,
            client=client,
            throttle=RequestThrottle(1.0),
        )


if __name__ == "__main__":
    main()
