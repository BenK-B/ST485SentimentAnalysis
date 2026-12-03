from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from necec.schema import Label, UnifiedRecord


def test_unified_record_accepts_nullable_metadata_and_normalizes_utc() -> None:
    record = UnifiedRecord(
        id="record-id",
        source="news",
        published_at="2024-01-02T03:04:05-05:00",
        text="A sample article.",
        fetched_at="2024-01-02T08:04:05Z",
    )

    assert record.outlet is None
    assert record.published_at == datetime(2024, 1, 2, 8, 4, 5, tzinfo=timezone.utc)
    assert record.fetched_at.tzinfo == timezone.utc


@pytest.mark.parametrize(
    "changes",
    [
        {"source": "blog"},
        {"published_at": "2024-01-02T03:04:05"},
        {"fetched_at": "2024-01-02T03:04:05"},
    ],
)
def test_unified_record_rejects_invalid_source_or_naive_timestamp(
    changes: dict[str, str],
) -> None:
    record_data: dict[str, object] = {
        "id": "record-id",
        "source": "news",
        "published_at": "2024-01-02T03:04:05Z",
        "text": "A sample article.",
        "fetched_at": "2024-01-02T03:04:05Z",
    }
    record_data.update(changes)

    with pytest.raises(ValidationError):
        UnifiedRecord.model_validate(record_data)


def test_label_accepts_valid_schema() -> None:
    label = Label(
        relevant=True,
        stance="MIXED",
        aspects=["environment_forest", "jobs_economy"],
        confidence=0.75,
        rationale="The text weighs forest impacts against local employment.",
    )

    assert label.stance == "MIXED"
    assert label.aspects == ["environment_forest", "jobs_economy"]


@pytest.mark.parametrize(
    "changes",
    [
        {"stance": "negative"},
        {"aspects": ["public_opinion"]},
        {"confidence": 1.01},
        {"relevant": "yes"},
        {"unexpected": True},
    ],
)
def test_label_rejects_values_outside_the_contract(changes: dict[str, object]) -> None:
    label_data: dict[str, object] = {
        "relevant": True,
        "stance": "PRO",
        "aspects": ["climate_clean_energy"],
        "confidence": 0.8,
        "rationale": "The text supports the project.",
    }
    label_data.update(changes)

    with pytest.raises(ValidationError):
        Label.model_validate(label_data)
