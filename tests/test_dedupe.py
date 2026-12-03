import logging
from datetime import datetime, timezone

import pytest

from necec.dedupe import deduplicate_records
from necec.schema import UnifiedRecord


def make_record(record_id: str, text: str) -> UnifiedRecord:
    timestamp = datetime(2024, 1, 1, tzinfo=timezone.utc)
    return UnifiedRecord(
        id=record_id,
        source="news",
        published_at=timestamp,
        text=text,
        fetched_at=timestamp,
    )


def test_deduplicate_records_keeps_first_exact_and_near_duplicate(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    base_words = [f"word{index}" for index in range(40)]
    near_words = base_words.copy()
    near_words[20] = "replacement"
    records = [
        make_record("first", " ".join(base_words)),
        make_record("exact", "  ".join(base_words).upper()),
        make_record("near", " ".join(near_words)),
        make_record("different", "a distinct article about a completely separate topic"),
        make_record("empty-one", ""),
        make_record("empty-two", ""),
    ]

    deduplicated = deduplicate_records(records)

    assert [record.id for record in deduplicated] == [
        "first",
        "different",
        "empty-one",
        "empty-two",
    ]
    assert "Duplicate cluster retained first-seen record first" in caplog.text


def test_deduplicate_records_uses_exact_matching_for_short_text() -> None:
    records = [
        make_record("first", "a short text"),
        make_record("similar", "a short note"),
        make_record("exact", "A SHORT TEXT"),
    ]

    deduplicated = deduplicate_records(records)

    assert [record.id for record in deduplicated] == ["first", "similar"]


@pytest.mark.parametrize("threshold", [0.0, -0.1, 1.1])
def test_deduplicate_records_rejects_invalid_threshold(threshold: float) -> None:
    with pytest.raises(ValueError, match="similarity_threshold"):
        deduplicate_records([], similarity_threshold=threshold)
