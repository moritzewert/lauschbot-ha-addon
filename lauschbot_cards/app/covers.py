"""Cover URL backfill from Music Assistant by media_id."""

from __future__ import annotations

import logging
from typing import Any

import httpx

from .config import Settings
from .ma_client import MusicAssistantClient, MusicAssistantError
from .models import Card
from .storage import StorageError, load_cards, save_cards
from .uid import normalize_uid

logger = logging.getLogger(__name__)


def ma_configured(settings: Settings) -> bool:
    return bool(settings.ma_url and settings.ma_token)


def normalize_card_uids(cards: list[Card]) -> tuple[list[Card], bool]:
    """Normalize UID separators (e.g. 04:A1 → 04A1). Returns (cards, changed)."""
    changed = False
    result: list[Card] = []
    for card in cards:
        uid = normalize_uid(card.uid) or card.uid
        if uid != card.uid:
            result.append(card.model_copy(update={"uid": uid}))
            changed = True
        else:
            result.append(card)
    return result, changed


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
    cards, _ = normalize_card_uids(cards)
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
    cards, uids_changed = normalize_card_uids(cards)
    updated_cards, filled = await backfill_cover_urls(settings, cards, http)
    if filled or uids_changed:
        try:
            save_cards(settings.cards_path, updated_cards)
        except StorageError:
            raise
    return {
        "updated": filled,
        "total": len(updated_cards),
        "cards": [c.model_dump() for c in updated_cards],
        "skipped": not ma_configured(settings),
    }
