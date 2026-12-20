"""FastAPI endpoint tests with mocked HA / MA responses."""

from __future__ import annotations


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
            "cover_url": "http://ma.test:8095/img/1.jpg",
            "note": "Regal A",
            "card_number": "3",
        },
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["uid"] == "AABBCCDD"
    assert body["note"] == "Regal A"
    assert transport.posted_scripts
    karten = transport.posted_scripts[-1]["sequence"][0]["variables"]["karten"]
    assert karten["AABBCCDD"]["title"] == "Testalbum"
    assert "note" not in karten["AABBCCDD"]
    assert transport.posted_scripts[-1]["sequence"][0]["variables"]["keep"] is True
    assert transport.posted_scripts[-1]["alias"] == "Test"

    listed = api_client.get("/api/cards")
    assert listed.status_code == 200
    assert len(listed.json()) == 1

    filtered = api_client.get("/api/cards", params={"q": "regal"})
    assert len(filtered.json()) == 1

    updated = api_client.put(
        "/api/cards/AABBCCDD",
        json={"title": "Neu", "media_type": "album", "media_id": "library://album/1"},
    )
    assert updated.status_code == 200
    assert updated.json()["title"] == "Neu"
    assert (
        transport.posted_scripts[-1]["sequence"][0]["variables"]["karten"]["AABBCCDD"][
            "title"
        ]
        == "Neu"
    )

    deleted = api_client.delete("/api/cards/AABBCCDD")
    assert deleted.status_code == 200
    assert transport.posted_scripts[-1]["sequence"][0]["variables"]["karten"] == {}
    assert api_client.get("/api/cards").json() == []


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
    assert present.json()["uid"] == "04A1B2C3"


def test_resolve_via_music_assistant(api_client):
    transport = api_client.mock_transport
    transport.ma_items["apple_music://album/1556454389"] = {
        "name": "Demo Album",
        "uri": "library://album/225",
        "media_type": "album",
        "provider": "library",
        "metadata": {"images": [{"url": "http://ma.test:8095/img/cover.jpg"}]},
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
    assert data["cover_url"].endswith("/img/cover.jpg")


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
    assert data["cards"][0]["uid"] == "DEADBEEF"
    assert data["cards"][0]["abs_item_id"] == "abs-1"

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
    response = api_client.post("/api/test-play", json={"uid": "11223344"})
    assert response.status_code == 200, response.text
    assert response.json()["via"] == "music_assistant.play_media"
    domain, service, data = api_client.mock_transport.services[-1]
    assert domain == "music_assistant"
    assert service == "play_media"
    assert data["media_id"] == "library://playlist/9"
    assert data["entity_id"] == "media_player.test"


def test_test_play_finds_imported_uid_with_separators(api_client):
    """Imported HA UIDs may keep separators; lookup must normalize both sides."""
    from app.models import Card
    from app.storage import save_cards

    settings = api_client.app.state.settings
    save_cards(
        settings.cards_path,
        [
            Card(
                uid="04:A1:B2:C3",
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


def test_cover_proxy(api_client):
    response = api_client.get(
        "/api/cover", params={"url": "http://ma.test:8095/img/cover.jpg"}
    )
    assert response.status_code == 200
    assert response.content == b"fakeimg"
    assert "image/jpeg" in response.headers.get("content-type", "")
