"""Shared paths and logging configuration."""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Optional

PROJECT_ROOT: Path = Path(__file__).resolve().parents[2]
DATA_DIR: Path = Path(os.getenv("NECEC_DATA_DIR", str(PROJECT_ROOT / "data"))).expanduser()
RAW_DATA_DIR: Path = DATA_DIR / "raw"
PROCESSED_DATA_DIR: Path = DATA_DIR / "processed"
GOLD_DATA_DIR: Path = DATA_DIR / "gold"


def configure_logging(level: Optional[str] = None) -> None:
    """Configure standard-library logging using the supplied or environment level."""
    configured_level = (level or os.getenv("NECEC_LOG_LEVEL", "INFO")).upper()
    numeric_level = logging.getLevelName(configured_level)
    if not isinstance(numeric_level, int):
        raise ValueError(f"Unknown logging level: {configured_level}")

    logging.basicConfig(
        level=numeric_level,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
