"""Discover NECEC-related news URLs through the official GDELT DOC API."""

import argparse
import json
import logging
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Mapping, Optional, Set, Tuple

import httpx

from necec.collectors._http import RequestThrottle, request_with_retries
from necec.config import RAW_DATA_DIR, configure_logging

GDELT_API_URL = "https://api.gdeltproject.org/api/v2/doc/doc"
USER_AGENT = (
    "NECEC Sentiment Analysis research pipeline/0.1 "
    "(https://github.com/BenK-B/ST485SentimentAnalysis)"
)
DEFAULT_SEARCH_TERMS = (
    "New England Clean Energy Connect",
    "NECEC",
    "CMP corridor",
    "Central Maine Power corridor",
    "Hydro-Québec Maine",
    "Question 1 corridor",
    "western Maine transmission line",
)
MAX_GDELT_RECORDS = 250
MIN_GDELT_START = timedelta(days=89)
logger = logging.getLogger(__name__)


def collect_gdelt_news(
    search_terms: Iterable[str],
    start_datetime: datetime,
    end_datetime: datetime,
    output_dir: Path = RAW_DATA_DIR / "news",
    *,
    client: httpx.Client,
    throttle: Optional[RequestThrottle] = None,
    max_records: int = MAX_GDELT_RECORDS,
    max_retries: int = 3,
    sleep: Callable[[float], None] = time.sleep,
) -> List[Dict[str, object]]:
    """Append new GDELT discovery records and resume completed search terms."""
    start_utc, end_utc = _validate_time_range(start_datetime, end_datetime)
    if max_records < 1 or max_records > MAX_GDELT_RECORDS:
        raise ValueError("max_records must be between 1 and 250")
    terms = _clean_terms(search_terms)
    request_throttle = throttle or RequestThrottle(1.0, sleep=sleep)
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / "gdelt_discovery.jsonl"
    checkpoint_path = output_dir / "gdelt_checkpoint.json"
    seen_urls = _read_urls(output_path)
    completed_queries = _read_completed_queries(checkpoint_path)
    added_records: List[Dict[str, object]] = []
    date_key = f"{start_utc.isoformat()}|{end_utc.isoformat()}"

    with output_path.open("a", encoding="utf-8") as output_file:
        for term in terms:
            query_key = f"{date_key}|{term}"
            if query_key in completed_queries:
                continue

            response = request_with_retries(
                client,
                "GET",
                GDELT_API_URL,
                throttle=request_throttle,
                params={
                    "query": f'"{term}"',
                    "mode": "ArtList",
                    "format": "json",
                    "maxrecords": str(max_records),
                    "sort": "DateAsc",
                    "startdatetime": start_utc.strftime("%Y%m%d%H%M%S"),
                    "enddatetime": end_utc.strftime("%Y%m%d%H%M%S"),
                },
                headers={"User-Agent": USER_AGENT},
                max_retries=max_retries,
                sleep=sleep,
            )
            response.raise_for_status()
            articles = _parse_articles(response.json())
            if len(articles) == max_records:
                logger.warning(
                    "GDELT returned the %s-record limit for term %r; "
                    "narrow the date range to avoid missing results",
                    max_records,
                    term,
                )

            term_added_count = 0
            for article in articles:
                record = _make_discovery_record(article, term)
                if record is None:
                    continue
                url = record["url"]
                if not isinstance(url, str) or url in seen_urls:
                    continue
                json.dump(record, output_file, ensure_ascii=False)
                output_file.write("\n")
                output_file.flush()
                seen_urls.add(url)
                added_records.append(record)
                term_added_count += 1

            completed_queries.add(query_key)
            _write_checkpoint(checkpoint_path, completed_queries)
            logger.info(
                "Completed GDELT search term %r; added %s records",
                term,
                term_added_count,
            )

    return added_records


def _validate_time_range(start: datetime, end: datetime) -> Tuple[datetime, datetime]:
    if start.tzinfo is None or start.utcoffset() is None:
        raise ValueError("start_datetime must include a timezone")
    if end.tzinfo is None or end.utcoffset() is None:
        raise ValueError("end_datetime must include a timezone")
    start_utc = start.astimezone(timezone.utc)
    end_utc = end.astimezone(timezone.utc)
    now = datetime.now(timezone.utc)
    if start_utc >= end_utc:
        raise ValueError("start_datetime must be earlier than end_datetime")
    if end_utc > now:
        raise ValueError("end_datetime must not be in the future")
    if start_utc < now - MIN_GDELT_START:
        raise ValueError("GDELT DOC API supports searches only within the last three months")
    return start_utc, end_utc


def _clean_terms(search_terms: Iterable[str]) -> List[str]:
    terms: List[str] = []
    for term in search_terms:
        if not isinstance(term, str) or not term.strip():
            raise ValueError("search terms must be non-empty strings")
        normalized_term = term.strip()
        if normalized_term not in terms:
            terms.append(normalized_term)
    if not terms:
        raise ValueError("at least one search term is required")
    return terms


def _parse_articles(payload: object) -> List[Mapping[str, object]]:
    if not isinstance(payload, dict) or not isinstance(payload.get("articles"), list):
        raise ValueError("GDELT response must contain an articles list")
    articles: List[Mapping[str, object]] = []
    for article in payload["articles"]:
        if isinstance(article, dict):
            articles.append(article)
        else:
            logger.warning("Skipping malformed GDELT article entry")
    return articles


def _make_discovery_record(
    article: Mapping[str, object],
    search_term: str,
) -> Optional[Dict[str, object]]:
    url = article.get("url")
    if not isinstance(url, str) or not url.startswith(("http://", "https://")):
        logger.warning("Skipping GDELT article without an HTTP(S) URL")
        return None

    title = article.get("title")
    domain = article.get("domain")
    seen_at_raw = article.get("seendate")
    published_at = _parse_gdelt_date(seen_at_raw) if isinstance(seen_at_raw, str) else None
    if published_at is None:
        logger.warning("GDELT article has no parseable seendate: %s", url)

    return {
        "source": "news",
        "source_id": url,
        "url": url,
        "outlet": domain if isinstance(domain, str) else None,
        "title": title if isinstance(title, str) else None,
        "published_at": published_at,
        "published_at_source": "gdelt_seendate_proxy" if published_at else None,
        "gdelt_seendate": seen_at_raw if isinstance(seen_at_raw, str) else None,
        "search_term": search_term,
        "text": "",
        "fetched_at": datetime.now(timezone.utc).isoformat(),
    }


def _parse_gdelt_date(value: str) -> Optional[str]:
    try:
        parsed = datetime.strptime(value, "%Y%m%dT%H%M%SZ")
    except ValueError:
        return None
    return parsed.replace(tzinfo=timezone.utc).isoformat()


def _read_urls(path: Path) -> Set[str]:
    urls: Set[str] = set()
    if not path.exists():
        return urls
    with path.open(encoding="utf-8") as input_file:
        for line_number, line in enumerate(input_file, start=1):
            try:
                record = json.loads(line)
            except json.JSONDecodeError as error:
                raise ValueError(f"Invalid JSON in {path} at line {line_number}") from error
            if not isinstance(record, dict) or not isinstance(record.get("url"), str):
                raise ValueError(f"Invalid discovery record in {path} at line {line_number}")
            urls.add(record["url"])
    return urls


def _read_completed_queries(path: Path) -> Set[str]:
    if not path.exists():
        return set()
    with path.open(encoding="utf-8") as checkpoint_file:
        checkpoint = json.load(checkpoint_file)
    if not isinstance(checkpoint, dict) or not isinstance(
        checkpoint.get("completed_queries"), list
    ):
        raise ValueError(f"Invalid GDELT checkpoint: {path}")
    completed = checkpoint["completed_queries"]
    if not all(isinstance(query, str) for query in completed):
        raise ValueError(f"Invalid GDELT checkpoint entries: {path}")
    return set(completed)


def _write_checkpoint(path: Path, completed_queries: Set[str]) -> None:
    temporary_path = path.with_name(path.name + ".tmp")
    with temporary_path.open("w", encoding="utf-8") as checkpoint_file:
        json.dump({"completed_queries": sorted(completed_queries)}, checkpoint_file)
        checkpoint_file.write("\n")
        checkpoint_file.flush()
    temporary_path.replace(path)


def _parse_date_argument(value: Optional[str], default: datetime) -> datetime:
    if value is None:
        return default
    try:
        parsed_date = datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError as error:
        raise argparse.ArgumentTypeError("dates must use YYYY-MM-DD format") from error
    return datetime.combine(parsed_date, datetime.min.time(), tzinfo=timezone.utc)


def main() -> None:
    """Run the GDELT discovery collector from the command line."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", help="inclusive UTC date (YYYY-MM-DD), default: 30 days ago")
    parser.add_argument("--end", help="inclusive UTC date (YYYY-MM-DD), default: today")
    parser.add_argument(
        "--term",
        action="append",
        help="search phrase; may be supplied more than once (defaults to project terms)",
    )
    parser.add_argument("--output-dir", type=Path, default=RAW_DATA_DIR / "news")
    args = parser.parse_args()
    configure_logging()

    now = datetime.now(timezone.utc)
    start_default = now - timedelta(days=30)
    try:
        start_datetime = _parse_date_argument(args.start, start_default)
        end_datetime = _parse_date_argument(args.end, now)
    except argparse.ArgumentTypeError as error:
        parser.error(str(error))
    if args.end is not None:
        end_datetime += timedelta(days=1)
        end_datetime = min(end_datetime, now)

    with httpx.Client(timeout=20.0) as client:
        collect_gdelt_news(
            args.term or DEFAULT_SEARCH_TERMS,
            start_datetime,
            end_datetime,
            args.output_dir,
            client=client,
            throttle=RequestThrottle(1.0),
        )


if __name__ == "__main__":
    main()
