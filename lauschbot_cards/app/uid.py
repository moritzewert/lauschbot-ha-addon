"""NFC UID normalization and reader-state helpers."""

from __future__ import annotations

import re

_ABSENT = {"", "unknown", "unavailable", "none", "null"}
_NON_ALNUM = re.compile(r"[^0-9A-Za-z]")


def normalize_uid(raw: str | None) -> str | None:
    """Return a normalized UID or None if no card is present / value is empty."""
    if raw is None:
        return None
    text = str(raw).strip()
    if text.lower() in _ABSENT:
        return None
    cleaned = _NON_ALNUM.sub("", text).upper()
    return cleaned or None


def is_present_uid(raw: str | None) -> bool:
    return normalize_uid(raw) is not None


def reader_uid_message(raw: str | None) -> str:
    """German status message for the current reader entity state."""
    if is_present_uid(raw):
        return f"UID übernommen: {normalize_uid(raw)}"
    return "Keine Karte auf dem Leser erkannt (leer/unknown/unavailable)."
