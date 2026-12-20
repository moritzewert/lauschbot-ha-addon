"""NFC UID normalization and reader-state helpers."""

from __future__ import annotations

import re

_ABSENT = {"", "unknown", "unavailable", "none", "null"}
_NON_ALNUM = re.compile(r"[^0-9A-Za-z]")
_HEX_ONLY = re.compile(r"^[0-9A-F]+$")


def normalize_uid(raw: str | None) -> str | None:
    """
    Canonicalize an NFC UID.

    Home Assistant's ESPHome RC522 sensor reports uppercase hex byte-pairs
    joined by hyphens (e.g. ``D1-77-9A-7B``). Any common separator form
    (``71d1ae4b``, ``71:D1:AE:4B``, ``71 D1 AE 4B``) is normalized to that
    hyphenated uppercase shape.

    Unusual non-even-hex strings are returned as clean uppercase alnum
    without silently inventing a broken hyphenation.
    """
    if raw is None:
        return None
    text = str(raw).strip()
    if text.lower() in _ABSENT:
        return None
    cleaned = _NON_ALNUM.sub("", text).upper()
    if not cleaned:
        return None
    if _HEX_ONLY.fullmatch(cleaned) and len(cleaned) % 2 == 0 and len(cleaned) >= 2:
        return "-".join(cleaned[i : i + 2] for i in range(0, len(cleaned), 2))
    return cleaned


def uids_equal(a: str | None, b: str | None) -> bool:
    """True when both values normalize to the same canonical UID."""
    left = normalize_uid(a)
    right = normalize_uid(b)
    if left is None or right is None:
        return False
    return left == right


def is_present_uid(raw: str | None) -> bool:
    return normalize_uid(raw) is not None


def reader_uid_message(raw: str | None) -> str:
    """German status message for the current reader entity state."""
    if is_present_uid(raw):
        return f"UID übernommen: {normalize_uid(raw)}"
    return "Keine Karte auf dem Leser erkannt (leer/unknown/unavailable)."
