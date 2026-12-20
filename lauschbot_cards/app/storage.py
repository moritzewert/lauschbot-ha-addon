"""Atomic persistence for `/data/cards.json`."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from .models import Card


class StorageError(RuntimeError):
    """Raised when cards.json cannot be read or written safely."""


def load_cards(path: Path) -> list[Card]:
    if not path.exists():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise StorageError(f"Karten-Datei konnte nicht gelesen werden: {exc}") from exc

    items = raw.get("cards") if isinstance(raw, dict) else raw
    if not isinstance(items, list):
        raise StorageError("Karten-Datei hat ein ungültiges Format")

    cards: list[Card] = []
    for item in items:
        try:
            cards.append(Card.model_validate(item))
        except Exception as exc:  # noqa: BLE001
            raise StorageError(f"Ungültiger Karteneintrag: {exc}") from exc
    return cards


def save_cards(path: Path, cards: list[Card]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"cards": [card.model_dump() for card in cards]}
    data = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"

    fd: int | None = None
    tmp_name: str | None = None
    try:
        fd, tmp_name = tempfile.mkstemp(
            dir=str(path.parent), prefix=".cards.", suffix=".tmp"
        )
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            fd = None
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
        tmp_name = None
    except OSError as exc:
        raise StorageError(f"Karten-Datei konnte nicht geschrieben werden: {exc}") from exc
    finally:
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass
        if tmp_name and os.path.exists(tmp_name):
            try:
                os.unlink(tmp_name)
            except OSError:
                pass


def cards_file_exists(path: Path) -> bool:
    return path.is_file()
