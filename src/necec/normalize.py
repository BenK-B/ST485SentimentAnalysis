"""Transform source-specific mappings into unified NECEC records."""

import hashlib
from collections.abc import Mapping
from datetime import datetime
from typing import Optional

from necec.schema import Source, UnifiedRecord


def normalize_record(
    raw_record: Mapping[str, object],
    source: Source,
    fetched_at: datetime,
) -> UnifiedRecord:
    """Validate and normalize one raw source record."""
    url = _optional_string(raw_record.get("url"), "url")
    if url is not None:
        url = url.strip() or None

    source_id = _optional_string(raw_record.get("source_id"), "source_id")
    identity = url or (source_id.strip() if source_id is not None else None)
    if not identity:
        raise ValueError("raw record must contain a non-empty url or source_id")

    published_at = raw_record.get("published_at")
    if published_at is None:
        raise ValueError("raw record must contain published_at")

    text = raw_record.get("text")
    if not isinstance(text, str):
        raise TypeError("raw record text must be a string")

    record_id = hashlib.sha1(f"{source}:{identity}".encode("utf-8")).hexdigest()
    return UnifiedRecord.model_validate(
        {
            "id": record_id,
            "source": source,
            "outlet": _optional_string(raw_record.get("outlet"), "outlet"),
            "url": url,
            "published_at": published_at,
            "title": _optional_string(raw_record.get("title"), "title"),
            "text": text,
            "author_hash": _optional_string(raw_record.get("author_hash"), "author_hash"),
            "parent_id": _optional_string(raw_record.get("parent_id"), "parent_id"),
            "fetched_at": fetched_at,
        }
    )


def _optional_string(value: object, field_name: str) -> Optional[str]:
    if value is not None and not isinstance(value, str):
        raise TypeError(f"raw record {field_name} must be a string or None")
    return value
