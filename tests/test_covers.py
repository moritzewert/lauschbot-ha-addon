"""Cover extraction, proxy, and backfill tests."""

from __future__ import annotations

import json

from app.ma_client import _extract_cover_url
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


def test_cover_proxy_absolute_url(api_client):
    response = api_client.get(
        "/api/cover", params={"url": "http://ma.test:8095/img/cover.jpg"}
    )
    assert response.status_code == 200
    assert response.content == b"fakeimg"


def test_cover_proxy_relative_imageproxy_path(api_client):
    transport = api_client.mock_transport
    transport.cover_paths["/imageproxy/rel123"] = b"rel-cover"

    response = api_client.get("/api/cover", params={"url": "/imageproxy/rel123"})
    assert response.status_code == 200, response.text
    assert response.content == b"rel-cover"
    assert transport.last_cover_request_headers.get("authorization") == "Bearer ma-secret"


def test_cover_proxy_imageproxy_without_leading_slash(api_client):
    transport = api_client.mock_transport
    transport.cover_paths["/imageproxy/noslash"] = b"noslash"

    response = api_client.get("/api/cover", params={"url": "imageproxy/noslash"})
    assert response.status_code == 200, response.text
    assert response.content == b"noslash"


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
            "cover_url": "",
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
    assert data["cards"][0]["cover_url"] == "http://ma.test:8095/imageproxy/hobbit"

    persisted = load_cards(settings.cards_path)
    assert persisted[0].cover_url == "http://ma.test:8095/imageproxy/hobbit"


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
    assert cards[0]["uid"] == "DEADBEEF"  # normalized on import
    assert cards[0]["cover_url"] == "http://ma.test:8095/img/abbey.jpg"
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
            if listed and listed[0].get("cover_url"):
                break
            time.sleep(0.05)
        assert listed is not None
        assert listed[0]["cover_url"] == "http://ma.test:8095/imageproxy/mix"
