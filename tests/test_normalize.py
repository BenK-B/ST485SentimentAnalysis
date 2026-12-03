import hashlib
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from necec.normalize import normalize_record


def test_normalize_record_uses_url_and_ignores_raw_author() -> None:
    published_at = "2024-01-02T03:04:05-05:00"
    fetched_at = datetime(2024, 1, 2, 8, 4, 5, tzinfo=timezone.utc)
    raw_record = {
        "url": "https://example.com/article",
        "source_id": "fallback-id",
        "outlet": "Example News",
        "published_at": published_at,
        "title": "Article title",
        "text": "Article text.",
        "author": "raw-user-name",
        "author_hash": "salted-hash",
        "parent_id": None,
    }

    record = normalize_record(raw_record, source="news", fetched_at=fetched_at)

    assert record.id == hashlib.sha1(b"news:https://example.com/article").hexdigest()
    assert record.published_at == datetime(2024, 1, 2, 8, 4, 5, tzinfo=timezone.utc)
    assert record.outlet == "Example News"
    assert record.author_hash == "salted-hash"
    assert "author" not in record.model_dump()


def test_normalize_record_falls_back_to_source_id_and_allows_empty_text() -> None:
    fetched_at = datetime(2024, 1, 2, tzinfo=timezone.utc)
    raw_record = {
        "source_id": "reddit-comment-123",
        "published_at": "2024-01-02T03:04:05Z",
        "text": "",
    }

    record = normalize_record(raw_record, source="reddit", fetched_at=fetched_at)

    assert record.id == hashlib.sha1(b"reddit:reddit-comment-123").hexdigest()
    assert record.url is None
    assert record.title is None
    assert record.text == ""


def test_normalize_record_requires_url_or_source_id() -> None:
    raw_record = {
        "published_at": "2024-01-02T03:04:05Z",
        "text": "Article text.",
    }
    fetched_at = datetime(2024, 1, 2, tzinfo=timezone.utc)

    with pytest.raises(ValueError, match="url or source_id"):
        normalize_record(raw_record, source="news", fetched_at=fetched_at)


@pytest.mark.parametrize(
    "published_at",
    [None, "not-a-date", datetime(2024, 1, 2)],
)
def test_normalize_record_rejects_missing_invalid_or_naive_publication_time(
    published_at: object,
) -> None:
    raw_record = {
        "source_id": "source-123",
        "published_at": published_at,
        "text": "Article text.",
    }
    fetched_at = datetime(2024, 1, 2, tzinfo=timezone.utc)

    with pytest.raises((ValueError, ValidationError)):
        normalize_record(raw_record, source="news", fetched_at=fetched_at)


def test_normalize_record_rejects_non_string_text() -> None:
    raw_record = {
        "source_id": "source-123",
        "published_at": "2024-01-02T03:04:05Z",
        "text": 123,
    }
    fetched_at = datetime(2024, 1, 2, tzinfo=timezone.utc)

    with pytest.raises(TypeError, match="text must be a string"):
        normalize_record(raw_record, source="news", fetched_at=fetched_at)


def test_normalize_record_rejects_unsupported_source() -> None:
    raw_record = {
        "source_id": "source-123",
        "published_at": "2024-01-02T03:04:05Z",
        "text": "Article text.",
    }
    fetched_at = datetime(2024, 1, 2, tzinfo=timezone.utc)

    with pytest.raises(ValidationError):
        normalize_record(raw_record, source="blog", fetched_at=fetched_at)


def test_normalize_record_rejects_naive_fetched_at() -> None:
    raw_record = {
        "source_id": "source-123",
        "published_at": "2024-01-02T03:04:05Z",
        "text": "Article text.",
    }

    with pytest.raises(ValidationError):
        normalize_record(
            raw_record,
            source="news",
            fetched_at=datetime(2024, 1, 2),
        )
