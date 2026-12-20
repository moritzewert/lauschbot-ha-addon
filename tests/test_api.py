"""FastAPI endpoint tests with mocked HA / MA responses."""

from __future__ import annotations

import json

from app.models import Card
from app.storage import load_cards, save_cards


def test_health(api_client):
    response = api_client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_create_list_update_delete_card_syncs_script(api_client):
    transport = api_client.mock_transport

    created = api_client.post(
        "/api/cards",
        json={
            "uid": "aa:bb:cc:dd",
            "media_id": "library://album/1",
            "media_type": "album",
            "title": "Testalbum",
            "note": "Regal A",
            "card_number": "3",
        },
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["uid"] == "AA-BB-CC-DD"
    assert body["note"] == "Regal A"
    assert "cover_url" not in body
    assert body["has_cover"] is False
    assert body["cover_endpoint"] is None
    assert transport.posted_scripts
    karten = transport.posted_scripts[-1]["sequence"][0]["variables"]["karten"]
    assert karten["AA-BB-CC-DD"]["title"] == "Testalbum"
    assert "note" not in karten["AA-BB-CC-DD"]
    assert transport.posted_scripts[-1]["sequence"][0]["variables"]["keep"] is True
    assert transport.posted_scripts[-1]["alias"] == "Test"

    listed = api_client.get("/api/cards")
    assert listed.status_code == 200
    assert len(listed.json()) == 1
    assert "cover_url" not in listed.json()[0]

    filtered = api_client.get("/api/cards", params={"q": "regal"})
    assert len(filtered.json()) == 1

    updated = api_client.put(
        "/api/cards/AA-BB-CC-DD",
        json={"title": "Neu", "media_type": "album", "media_id": "library://album/1"},
    )
    assert updated.status_code == 200
    assert updated.json()["title"] == "Neu"
    assert (
        transport.posted_scripts[-1]["sequence"][0]["variables"]["karten"]["AA-BB-CC-DD"][
            "title"
        ]
        == "Neu"
    )

    # Lookups accept unhyphenated UIDs
    deleted = api_client.delete("/api/cards/AABBCCDD")
    assert deleted.status_code == 200
    assert transport.posted_scripts[-1]["sequence"][0]["variables"]["karten"] == {}
    assert api_client.get("/api/cards").json() == []


def test_ha_sync_writes_hyphenated_uid_keys(api_client):
    transport = api_client.mock_transport
    created = api_client.post(
        "/api/cards",
        json={
            "uid": "D1779A7B",
            "media_id": "library://audiobook/1",
            "media_type": "audiobook",
            "title": "Hobbit",
        },
    )
    assert created.status_code == 201, created.text
    assert created.json()["uid"] == "D1-77-9A-7B"
    karten = transport.posted_scripts[-1]["sequence"][0]["variables"]["karten"]
    assert "D1-77-9A-7B" in karten
    assert "D1779A7B" not in karten


def test_startup_migrates_hyphenless_v101_uids(settings, mock_transport, data_dir, monkeypatch):
    import httpx
    from fastapi.testclient import TestClient

    from app.main import create_app

    cards_path = data_dir / "cards.json"
    cards_path.write_text(
        json.dumps(
            {
                "cards": [
                    {
                        "uid": "D1779A7B",
                        "media_id": "library://audiobook/1",
                        "media_type": "audiobook",
                        "title": "A",
                        "cover_url": "",
                    },
                    {
                        "uid": "D1-77-9A-7B",
                        "media_id": "library://audiobook/1",
                        "media_type": "audiobook",
                        "title": "A-hyphen",
                        "cover_url": "http://ma.test:8095/img/a.jpg",
                        "note": "keep",
                    },
                    {
                        "uid": "71D1AE4B",
                        "media_id": "library://album/2",
                        "media_type": "album",
                        "title": "B",
                        "cover_url": "",
                    },
                ]
            }
        ),
        encoding="utf-8",
    )

    real_async_client = httpx.AsyncClient

    def _client_factory(*args, **kwargs):
        kwargs = dict(kwargs)
        kwargs.setdefault("transport", mock_transport)
        return real_async_client(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", _client_factory)
    application = create_app(settings)
    with TestClient(application) as client:
        listed = client.get("/api/cards").json()
        uids = sorted(c["uid"] for c in listed)
        assert uids == ["71-D1-AE-4B", "D1-77-9A-7B"]
        hobbit = next(c for c in listed if c["uid"] == "D1-77-9A-7B")
        assert hobbit["note"] == "keep"
        assert hobbit["has_cover"] is True
        assert "cover_url" not in hobbit

    persisted = load_cards(cards_path)
    assert sorted(c.uid for c in persisted) == ["71-D1-AE-4B", "D1-77-9A-7B"]
    assert next(c for c in persisted if c.uid == "D1-77-9A-7B").cover_url.endswith("/img/a.jpg")


def test_reader_uid_empty_and_present(api_client):
    transport = api_client.mock_transport
    transport.reader_state = "unknown"
    empty = api_client.get("/api/reader-uid")
    assert empty.status_code == 200
    assert empty.json()["present"] is False
    assert "Keine Karte" in empty.json()["message"]

    transport.reader_state = "04-a1-b2-c3"
    present = api_client.get("/api/reader-uid")
    assert present.json()["present"] is True
    assert present.json()["uid"] == "04-A1-B2-C3"


def test_resolve_returns_preview_id_not_cover_url(api_client):
    transport = api_client.mock_transport
    tokenized = "http://ma.test:8095/img/cover.jpg?token=super-secret-token"
    transport.ma_items["apple_music://album/1556454389"] = {
        "name": "Demo Album",
        "uri": "library://album/225",
        "media_type": "album",
        "provider": "library",
        "metadata": {"images": [{"url": tokenized}]},
        "external_ids": [],
    }
    response = api_client.post(
        "/api/resolve",
        json={"input": "https://music.example.com/#/albums/apple_music/1556454389"},
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["title"] == "Demo Album"
    assert data["media_id"] == "library://album/225"
    assert data["media_type"] == "album"
    assert data["has_cover"] is True
    assert data["preview_id"]
    assert "cover_url" not in data
    assert "super-secret-token" not in response.text

    preview = api_client.get(f"/api/cover-preview/{data['preview_id']}")
    assert preview.status_code == 200
    assert preview.content == b"fakeimg"

    created = api_client.post(
        "/api/cards",
        json={
            "uid": "C3-68-0A-19",
            "media_id": data["media_id"],
            "media_type": data["media_type"],
            "title": data["title"],
            "preview_id": data["preview_id"],
        },
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["has_cover"] is True
    assert "cover_url" not in body
    assert "super-secret-token" not in created.text

    persisted = load_cards(api_client.app.state.settings.cards_path)
    assert persisted[0].cover_url == tokenized


def test_cards_list_never_leaks_tokenized_cover_url(api_client, settings):
    save_cards(
        settings.cards_path,
        [
            Card(
                uid="71-D1-AE-4B",
                media_id="library://album/1",
                media_type="album",
                title="Secret Cover",
                cover_url="http://ma.test:8095/img/x.jpg?token=leak-me-not",
            )
        ],
    )
    listed = api_client.get("/api/cards")
    assert listed.status_code == 200
    body = listed.json()[0]
    assert body["has_cover"] is True
    assert body["cover_endpoint"] == "./api/cards/71-D1-AE-4B/cover"
    assert "cover_url" not in body
    assert "leak-me-not" not in listed.text
    assert "token=" not in listed.text


def test_card_cover_endpoint_streams_image(api_client, settings):
    save_cards(
        settings.cards_path,
        [
            Card(
                uid="71-D1-AE-4B",
                media_id="library://album/1",
                media_type="album",
                title="Covered",
                cover_url="http://ma.test:8095/img/cover.jpg?token=server-only",
            )
        ],
    )
    # Accept both hyphenated and unhyphenated path UIDs
    for uid in ("71-D1-AE-4B", "71D1AE4B"):
        response = api_client.get(f"/api/cards/{uid}/cover")
        assert response.status_code == 200, response.text
        assert response.content == b"fakeimg"
        assert "image/jpeg" in response.headers.get("content-type", "")


def test_raw_cover_url_proxy_removed(api_client):
    response = api_client.get(
        "/api/cover", params={"url": "http://ma.test:8095/img/cover.jpg?token=nope"}
    )
    assert response.status_code == 404


def test_import_from_home_assistant(api_client):
    transport = api_client.mock_transport
    transport.script["sequence"][0]["variables"]["karten"] = {
        "DEADBEEF": {
            "media_id": "library://audiobook/50",
            "media_type": "audiobook",
            "title": "Hobbit",
            "abs_item_id": "abs-1",
        }
    }
    response = api_client.post("/api/import-ha")
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["imported"] == 1
    assert data["cards"][0]["uid"] == "DE-AD-BE-EF"
    assert data["cards"][0]["abs_item_id"] == "abs-1"
    assert "cover_url" not in data["cards"][0]

    listed = api_client.get("/api/cards").json()
    assert listed[0]["title"] == "Hobbit"


def test_test_play_calls_music_assistant(api_client):
    # seed card
    api_client.post(
        "/api/cards",
        json={
            "uid": "11223344",
            "media_id": "library://playlist/9",
            "media_type": "playlist",
            "title": "Mix",
        },
    )
    response = api_client.post("/api/test-play", json={"uid": "11-22-33-44"})
    assert response.status_code == 200, response.text
    assert response.json()["via"] == "music_assistant.play_media"
    domain, service, data = api_client.mock_transport.services[-1]
    assert domain == "music_assistant"
    assert service == "play_media"
    assert data["media_id"] == "library://playlist/9"
    assert data["entity_id"] == "media_player.test"


def test_test_play_finds_imported_uid_with_separators(api_client):
    """Lookup must accept any separator form against hyphenated stored UIDs."""
    settings = api_client.app.state.settings
    save_cards(
        settings.cards_path,
        [
            Card(
                uid="04-A1-B2-C3",
                media_id="library://album/1",
                media_type="album",
                title="Separated",
            )
        ],
    )
    response = api_client.post("/api/test-play", json={"uid": "04:A1:B2:C3"})
    assert response.status_code == 200, response.text
    assert response.json()["ok"] is True
    domain, service, data = api_client.mock_transport.services[-1]
    assert domain == "music_assistant"
    assert service == "play_media"
    assert data["media_id"] == "library://album/1"


def test_test_play_accepts_media_fields_without_uid_lookup(api_client):
    response = api_client.post(
        "/api/test-play",
        json={
            "media_id": "library://track/42",
            "media_type": "track",
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["via"] == "music_assistant.play_media"
    _, _, data = api_client.mock_transport.services[-1]
    assert data["media_id"] == "library://track/42"
