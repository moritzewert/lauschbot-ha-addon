"""Merge playable card data into Home Assistant script config."""

from __future__ import annotations

import copy
from typing import Any

from .models import Card
from .uid import normalize_uid


def karten_entry_from_card(card: Card) -> dict[str, Any]:
    """Build the exact HA `karten` entry shape (no UI-only metadata)."""
    return card.playable_dict()


def cards_to_karten(cards: list[Card]) -> dict[str, dict[str, Any]]:
    return {card.uid: karten_entry_from_card(card) for card in cards}


def karten_to_cards(karten: dict[str, Any] | None) -> list[Card]:
    """Import minimal Card objects from HA script `karten` mapping."""
    if not isinstance(karten, dict):
        return []
    cards: list[Card] = []
    for uid, entry in karten.items():
        if not isinstance(entry, dict):
            continue
        normalized = normalize_uid(str(uid))
        if not normalized:
            continue
        media_type = str(entry.get("media_type") or "track")
        if media_type not in {"audiobook", "album", "playlist", "track"}:
            media_type = "track"
        cards.append(
            Card(
                uid=normalized,
                media_id=str(entry.get("media_id") or ""),
                media_type=media_type,  # type: ignore[arg-type]
                title=str(entry.get("title") or normalized),
                abs_item_id=str(entry.get("abs_item_id") or ""),
            )
        )
    return cards


def merge_karten_into_script(
    script_config: dict[str, Any],
    karten: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """
    Return a deep-copied script config with ONLY
    sequence[0].variables.karten replaced.
    """
    merged = copy.deepcopy(script_config)
    sequence = merged.get("sequence")
    if not isinstance(sequence, list) or not sequence:
        merged["sequence"] = [{"variables": {"karten": copy.deepcopy(karten)}}]
        return merged

    first = sequence[0]
    if not isinstance(first, dict):
        sequence[0] = {"variables": {"karten": copy.deepcopy(karten)}}
        return merged

    variables = first.get("variables")
    if not isinstance(variables, dict):
        first["variables"] = {"karten": copy.deepcopy(karten)}
    else:
        variables["karten"] = copy.deepcopy(karten)
    return merged
