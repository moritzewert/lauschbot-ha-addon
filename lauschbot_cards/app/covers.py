"""Cover URL backfill, UID migration, and safe public card serialization."""

from __future__ import annotations

import logging
import secrets
import time
from typing import Any
import httpx

from .config import Settings
from .ma_client import MusicAssistantClient, MusicAssistantError
from .models import Card
from .storage import StorageError, load_cards, save_cards
from .uid import normalize_uid, uids_equal

logger = logging.getLogger(__name__)

# In-memory cover previews for unsaved resolve results (never sent to the browser).
_PREVIEW_TTL_SECONDS = 600.0


class CoverPreviewStore:
    """Opaque preview_id → cover_url map with TTL."""

    def __init__(self, ttl_seconds: float = _PREVIEW_TTL_SECONDS) -> None:
        self._ttl = ttl_seconds
        self._items: dict[str, tuple[str, float]] = {}

    def put(self, cover_url: str) -> str:
        self._purge()
        preview_id = secrets.token_urlsafe(18)
        self._items[preview_id] = (cover_url, time.monotonic())
        return preview_id

    def get(self, preview_id: str) -> str | None:
        self._purge()
        item = self._items.get(preview_id)
        return item[0] if item else None

    def pop(self, preview_id: str) -> str | None:
        self._purge()
        item = self._items.pop(preview_id, None)
        return item[0] if item else None

    def _purge(self) -> None:
        now = time.monotonic()
        expired = [key for key, (_, ts) in self._items.items() if now - ts > self._ttl]
        for key in expired:
            self._items.pop(key, None)


def ma_configured(settings: Settings) -> bool:
    return bool(settings.ma_url and settings.ma_token)


def card_public_dict(card: Card) -> dict[str, Any]:
    """Serialize a card for API responses without leaking tokenized cover URLs."""
    data = card.model_dump(exclude={"cover_url"})
    has_cover = bool(card.cover_url)
    data["has_cover"] = has_cover
    data["cover_endpoint"] = (
        f"./api/cards/{card.uid}/cover" if has_cover else None
    )
    return data


def migrate_card_uids(cards: list[Card]) -> tuple[list[Card], bool]:
    """
    Canonicalize UIDs to hyphenated XX-XX-XX-XX and dedupe.

    Migrates hyphenless v1.0.1 UIDs (e.g. ``D1779A7B`` → ``D1-77-9A-7B``).
    When both forms exist, keep a single merged card under the canonical UID.
    """
    changed = False
    by_uid: dict[str, Card] = {}
    order: list[str] = []

    for card in cards:
        uid = normalize_uid(card.uid) or card.uid
        if uid != card.uid:
            changed = True
            card = card.model_copy(update={"uid": uid})

        existing = by_uid.get(uid)
        if existing is None:
            by_uid[uid] = card
            order.append(uid)
            continue

        changed = True
        by_uid[uid] = _merge_duplicate_cards(existing, card)

    return [by_uid[uid] for uid in order], changed


def normalize_card_uids(cards: list[Card]) -> tuple[list[Card], bool]:
    """Normalize UID separators. Returns (cards, changed)."""
    return migrate_card_uids(cards)


def _merge_duplicate_cards(primary: Card, secondary: Card) -> Card:
    """Prefer non-empty fields; primary wins ties."""
    data = primary.model_dump()
    for key, value in secondary.model_dump().items():
        if key == "uid":
            continue
        if not data.get(key) and value:
            data[key] = value
    return Card.model_validate(data)


def find_card(cards: list[Card], uid: str) -> Card | None:
    """Find a card by UID, tolerant of separator differences."""
    return next((c for c in cards if uids_equal(c.uid, uid)), None)


def migrate_and_persist_uids(settings: Settings) -> list[Card]:
    """Load cards.json, migrate hyphenless UIDs, persist when changed."""
    cards = load_cards(settings.cards_path)
    migrated, changed = migrate_card_uids(cards)
    if changed:
        save_cards(settings.cards_path, migrated)
    return migrated


async def backfill_cover_urls(
    settings: Settings,
    cards: list[Card],
    http: httpx.AsyncClient,
) -> tuple[list[Card], int]:
    """
    Fill empty cover_url fields by resolving each card's media_id via MA.

    Returns (updated_cards, number_of_covers_filled). Skips when MA is not
    configured. Per-card MA failures are ignored so one bad URI cannot block
    the rest.
    """
    cards, _ = migrate_card_uids(cards)
    if not ma_configured(settings):
        return cards, 0

    client = MusicAssistantClient(settings, client=http)
    updated = 0
    result: list[Card] = []
    for card in cards:
        if card.cover_url or not card.media_id:
            result.append(card)
            continue
        try:
            resolved = await client.resolve(card.media_id)
        except (MusicAssistantError, ValueError) as exc:
            logger.info("Cover für %s nicht geladen: %s", card.uid, exc)
            result.append(card)
            continue
        if resolved.cover_url:
            result.append(card.model_copy(update={"cover_url": resolved.cover_url}))
            updated += 1
        else:
            result.append(card)
    return result, updated


async def refresh_and_persist_covers(
    settings: Settings,
    http: httpx.AsyncClient,
) -> dict[str, Any]:
    """Load cards.json, backfill missing covers, persist if anything changed."""
    cards = load_cards(settings.cards_path)
    cards, uids_changed = migrate_card_uids(cards)
    updated_cards, filled = await backfill_cover_urls(settings, cards, http)
    if filled or uids_changed:
        try:
            save_cards(settings.cards_path, updated_cards)
        except StorageError:
            raise
    return {
        "updated": filled,
        "total": len(updated_cards),
        "cards": [card_public_dict(c) for c in updated_cards],
        "skipped": not ma_configured(settings),
    }
