"""Tests for HA script karten merge / sync helpers."""

from app.ha_sync import (
    cards_to_karten,
    karten_entry_from_card,
    karten_to_cards,
    merge_karten_into_script,
)
from app.models import Card


def test_karten_entry_audiobook_includes_abs_item_id():
    card = Card(
        uid="AA-BB-CC-DD",
        media_id="library://audiobook/50",
        media_type="audiobook",
        title="Der Hobbit",
        abs_item_id="abs-123",
        cover_url="http://ma/cover.jpg",
        note="Regal 1",
    )
    entry = karten_entry_from_card(card)
    assert entry == {
        "media_id": "library://audiobook/50",
        "media_type": "audiobook",
        "title": "Der Hobbit",
        "abs_item_id": "abs-123",
    }
    assert "cover_url" not in entry
    assert "note" not in entry


def test_karten_entry_audiobook_omits_empty_abs_item_id():
    card = Card(
        uid="AA-BB-CC-DD",
        media_id="library://audiobook/50",
        media_type="audiobook",
        title="Der Hobbit",
        abs_item_id="",
    )
    entry = karten_entry_from_card(card)
    assert "abs_item_id" not in entry


def test_karten_entry_album_shape():
    card = Card(
        uid="11-22-33-44",
        media_id="library://album/225",
        media_type="album",
        title="Abbey Road",
    )
    assert karten_entry_from_card(card) == {
        "media_id": "library://album/225",
        "media_type": "album",
        "title": "Abbey Road",
    }


def test_merge_karten_preserves_rest_of_script():
    script = {
        "alias": "Karte abspielen",
        "mode": "single",
        "sequence": [
            {
                "variables": {
                    "karten": {"OLD": {"media_id": "x", "media_type": "album", "title": "Old"}},
                    "other": 1,
                },
                "action": "music_assistant.play_media",
            },
            {"delay": {"seconds": 1}},
        ],
        "description": "keep me",
    }
    new_karten = {
        "AA-BB-CC-DD": {
            "media_id": "library://album/1",
            "media_type": "album",
            "title": "Neu",
        }
    }
    merged = merge_karten_into_script(script, new_karten)
    assert merged["alias"] == "Karte abspielen"
    assert merged["description"] == "keep me"
    assert merged["sequence"][0]["variables"]["other"] == 1
    assert merged["sequence"][0]["variables"]["karten"] == new_karten
    assert merged["sequence"][0]["action"] == "music_assistant.play_media"
    assert merged["sequence"][1] == {"delay": {"seconds": 1}}
    # Original must not be mutated
    assert "OLD" in script["sequence"][0]["variables"]["karten"]


def test_merge_creates_sequence_variables_when_missing():
    script = {"sequence": [{"action": "script.turn_on"}]}
    merged = merge_karten_into_script(
        script, {"U1": {"media_id": "a", "media_type": "track", "title": "t"}}
    )
    assert merged["sequence"][0]["variables"]["karten"]["U1"]["title"] == "t"
    assert merged["sequence"][0]["action"] == "script.turn_on"


def test_cards_to_karten_and_import_roundtrip_metadata():
    cards = [
        Card(
            uid="AA-BB",
            media_id="library://album/1",
            media_type="album",
            title="A",
            cover_url="http://cover",
            note="n1",
            card_number="7",
            source_link="https://music.example.com/#/albums/library/1",
        )
    ]
    karten = cards_to_karten(cards)
    assert karten["AA-BB"]["title"] == "A"
    assert "cover_url" not in karten["AA-BB"]

    imported = karten_to_cards(
        {
            "CCDD": {
                "media_id": "library://audiobook/9",
                "media_type": "audiobook",
                "title": "B",
                "abs_item_id": "z",
            }
        }
    )
    assert imported[0].uid == "CC-DD"
    assert imported[0].abs_item_id == "z"
    assert imported[0].cover_url == ""


def test_karten_to_cards_normalizes_uid_to_hyphenated():
    imported = karten_to_cards(
        {
            "04:a1:b2:c3": {
                "media_id": "library://album/1",
                "media_type": "album",
                "title": "A",
            },
            "D1779A7B": {
                "media_id": "library://audiobook/2",
                "media_type": "audiobook",
                "title": "B",
            },
        }
    )
    uids = {c.uid for c in imported}
    assert uids == {"04-A1-B2-C3", "D1-77-9A-7B"}


def test_cards_to_karten_uses_hyphenated_keys():
    karten = cards_to_karten(
        [
            Card(
                uid="D1-77-9A-7B",
                media_id="library://audiobook/1",
                media_type="audiobook",
                title="Hobbit",
            )
        ]
    )
    assert list(karten.keys()) == ["D1-77-9A-7B"]
