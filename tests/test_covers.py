"""Cover extraction, proxy, and backfill tests."""

from __future__ import annotations

import json

from app.covers import migrate_card_uids
from app.ma_client import _extract_cover_url
from app.models import Card
from app.storage import load_cards


def test_extract_cover_url_absolute_http():
    item = {
        "metadata": {
            "images": [{"url": "http://cdn.example/cover.jpg", "provider": "http"}]
        }
    }
    assert _extract_cover_url(item, "http://ma.test:8095") == "http://cdn.example/cover.jpg"


def test_extract_cover_url_relative_path_prefixed_with_ma_url():
    item = {"metadata": {"images": [{"path": "/imageproxy/abc123"}]}}
    assert (
        _extract_cover_url(item, "http://ma.test:8095")
        == "http://ma.test:8095/imageproxy/abc123"
    )


def test_extract_cover_url_proxy_id():
    item = {
        "metadata": {
            "images": [
                {
                    "provider": "audiobookshelf",
                    "path": "item/xyz/cover",
                    "proxy_id": "deadbeef",
                }
            ]
        }
    }
    assert (
        _extract_cover_url(item, "http://ma.test:8095")
        == "http://ma.test:8095/imageproxy/deadbeef"
    )


def test_extract_cover_url_top_level_image_string():
    item = {"image": "https://cdn.example/a.jpg"}
    assert _extract_cover_url(item, "http://ma.test:8095") == "https://cdn.example/a.jpg"


def test_extract_cover_url_provider_image_path_without_slash():
    item = {
        "metadata": {
            "images": [{"path": "providers/audiobookshelf/cover.jpg", "provider": "file"}]
        }
    }
    url = _extract_cover_url(item, "http://ma.test:8095")
    assert url.startswith("http://ma.test:8095/")
    assert "providers/audiobookshelf/cover.jpg" in url


def test_migrate_card_uids_hyphenates_and_dedupes():
    cards = [
        Card(
            uid="D1779A7B",
            media_id="library://audiobook/1",
            media_type="audiobook",
            title="A",
        ),
        Card(
            uid="D1-77-9A-7B",
            media_id="library://audiobook/1",
            media_type="audiobook",
            title="A2",
            cover_url="http://ma.test:8095/img/a.jpg?token=x",
            note="kept",
        ),
    ]
    migrated, changed = migrate_card_uids(cards)
    assert changed is True
    assert len(migrated) == 1
    assert migrated[0].uid == "D1-77-9A-7B"
    assert migrated[0].note == "kept"
    assert migrated[0].cover_url.endswith("token=x")


def test_card_cover_endpoint(api_client, settings):
    from app.storage import save_cards

    save_cards(
        settings.cards_path,
        [
            Card(
                uid="AA-BB-CC-DD",
                media_id="library://album/1",
                media_type="album",
                title="T",
                cover_url="http://ma.test:8095/img/cover.jpg",
            )
        ],
    )
    response = api_client.get("/api/cards/AABBCCDD/cover")
    assert response.status_code == 200
    assert response.content == b"fakeimg"


def test_cover_preview_relative_imageproxy_path(api_client):
    transport = api_client.mock_transport
    transport.cover_paths["/imageproxy/rel123"] = b"rel-cover"
    transport.ma_items["library://album/9"] = {
        "name": "Rel",
        "uri": "library://album/9",
        "media_type": "album",
        "provider": "library",
        "metadata": {"images": [{"path": "/imageproxy/rel123"}]},
    }

    resolved = api_client.post("/api/resolve", json={"input": "library://album/9"})
    assert resolved.status_code == 200, resolved.text
    preview_id = resolved.json()["preview_id"]
    assert preview_id
    assert "cover_url" not in resolved.json()

    preview = api_client.get(f"/api/cover-preview/{preview_id}")
    assert preview.status_code == 200, preview.text
    assert preview.content == b"rel-cover"
    assert transport.last_cover_request_headers.get("authorization") == "Bearer ma-secret"


def test_refresh_covers_backfills_missing_urls(api_client, settings):
    transport = api_client.mock_transport
    # Seed card without cover
    api_client.post(
        "/api/cards",
        json={
            "uid": "AABBCCDD",
            "media_id": "library://audiobook/50",
            "media_type": "audiobook",
            "title": "Hobbit",
        },
    )
    transport.ma_items["library://audiobook/50"] = {
        "name": "Hobbit",
        "uri": "library://audiobook/50",
        "media_type": "audiobook",
        "provider": "library",
        "metadata": {
            "images": [{"path": "/imageproxy/hobbit", "provider": "audiobookshelf"}]
        },
    }

    response = api_client.post("/api/refresh-covers")
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["updated"] == 1
    assert data["total"] == 1
    assert data["cards"][0]["has_cover"] is True
    assert "cover_url" not in data["cards"][0]

    persisted = load_cards(settings.cards_path)
    assert persisted[0].cover_url == "http://ma.test:8095/imageproxy/hobbit"
    assert persisted[0].uid == "AA-BB-CC-DD"


def test_import_ha_backfills_covers_when_ma_configured(api_client, settings):
    transport = api_client.mock_transport
    transport.script["sequence"][0]["variables"]["karten"] = {
        "DE:AD:BE:EF": {
            "media_id": "library://album/225",
            "media_type": "album",
            "title": "Abbey Road",
        }
    }
    transport.ma_items["library://album/225"] = {
        "name": "Abbey Road",
        "uri": "library://album/225",
        "media_type": "album",
        "provider": "library",
        "metadata": {"images": [{"url": "http://ma.test:8095/img/abbey.jpg"}]},
    }

    response = api_client.post("/api/import-ha")
    assert response.status_code == 200, response.text
    cards = response.json()["cards"]
    assert len(cards) == 1
    assert cards[0]["uid"] == "DE-AD-BE-EF"
    assert cards[0]["has_cover"] is True
    assert "cover_url" not in cards[0]
    assert load_cards(settings.cards_path)[0].cover_url.endswith("/img/abbey.jpg")


def test_startup_backfills_covers_nonblocking(
    settings, mock_transport, data_dir, monkeypatch
):
    """Lifespan should backfill empty covers when MA is configured."""
    import time

    import httpx
    from fastapi.testclient import TestClient

    from app.main import create_app

    cards_path = data_dir / "cards.json"
    cards_path.write_text(
        json.dumps(
            {
                "cards": [
                    {
                        "uid": "11223344",
                        "media_id": "library://playlist/9",
                        "media_type": "playlist",
                        "title": "Mix",
                        "cover_url": "",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    mock_transport.ma_items["library://playlist/9"] = {
        "name": "Mix",
        "uri": "library://playlist/9",
        "media_type": "playlist",
        "provider": "library",
        "metadata": {"images": [{"path": "/imageproxy/mix"}]},
    }

    real_async_client = httpx.AsyncClient

    def _client_factory(*args, **kwargs):
        kwargs = dict(kwargs)
        kwargs.setdefault("transport", mock_transport)
        return real_async_client(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", _client_factory)
    application = create_app(settings)
    with TestClient(application) as client:
        listed = None
        for _ in range(50):
            listed = client.get("/api/cards").json()
            if listed and listed[0].get("has_cover"):
                break
            time.sleep(0.05)
        assert listed is not None
        assert listed[0]["has_cover"] is True
        assert "cover_url" not in listed[0]
        assert listed[0]["uid"] == "11-22-33-44"
        assert load_cards(cards_path)[0].cover_url == "http://ma.test:8095/imageproxy/mix"
