import logging

import pytest

from necec.config import configure_logging


def test_configure_logging_accepts_named_level(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, object]] = []
    monkeypatch.setattr(logging, "basicConfig", lambda **kwargs: calls.append(kwargs))

    configure_logging("debug")

    assert calls == [
        {
            "level": logging.DEBUG,
            "format": "%(asctime)s %(levelname)s %(name)s: %(message)s",
        }
    ]


def test_configure_logging_rejects_unknown_level() -> None:
    with pytest.raises(ValueError, match="Unknown logging level"):
        configure_logging("verbose")
