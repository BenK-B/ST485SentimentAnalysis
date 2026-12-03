"""Pydantic models for normalized records and NECEC stance labels."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

Source = Literal["news", "reddit", "docket", "youtube", "bluesky", "letter"]
Stance = Literal["PRO", "ANTI", "NEUTRAL", "MIXED"]
Aspect = Literal[
    "environment_forest",
    "electricity_cost",
    "jobs_economy",
    "cmp_trust",
    "quebec_foreign_power",
    "climate_clean_energy",
    "referendum_legal",
]


class UnifiedRecord(BaseModel):
    """A normalized public-text record with source metadata."""

    model_config = ConfigDict(extra="forbid")

    id: str
    source: Source
    outlet: Optional[str] = None
    url: Optional[str] = None
    published_at: datetime
    title: Optional[str] = None
    text: str
    author_hash: Optional[str] = None
    parent_id: Optional[str] = None
    fetched_at: datetime

    @field_validator("published_at", "fetched_at")
    @classmethod
    def convert_to_utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("timestamps must include a timezone")
        return value.astimezone(timezone.utc)


class Label(BaseModel):
    """A validated relevance, stance, aspect, and confidence annotation."""

    model_config = ConfigDict(extra="forbid", strict=True)

    relevant: bool
    stance: Stance
    aspects: list[Aspect]
    confidence: float = Field(ge=0, le=1)
    rationale: str
