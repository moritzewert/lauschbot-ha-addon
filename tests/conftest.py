"""Shared pytest fixtures."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    return tmp_path


@pytest.fixture
def options_file(data_dir: Path) -> Path:
    path = data_dir / "options.json"
    path.write_text(
        json.dumps(
            {
                "ma_url": "http://ma.test:8095",
                "ma_token": "ma-secret",
                "reader_entity": "sensor.test_reader",
                "play_script": "test_play_script",
                "player_entity": "media_player.test",
            }
        ),
        encoding="utf-8",
    )
    return path


@pytest.fixture
def settings(data_dir: Path, options_file: Path, monkeypatch: pytest.MonkeyPatch) -> Settings:
    monkeypatch.setenv("SUPERVISOR_TOKEN", "supervisor-secret")
    monkeypatch.setenv("SUPERVISOR_CORE_API", "http://ha.test/api")
    monkeypatch.setenv("OPTIONS_PATH", str(options_file))
    monkeypatch.setenv("DATA_DIR", str(data_dir))
    # Pre-create empty cards file so lifespan skips HA import on startup
    (data_dir / "cards.json").write_text('{"cards": []}\n', encoding="utf-8")
    return Settings(
        ma_url="http://ma.test:8095",
        ma_token="ma-secret",
        reader_entity="sensor.test_reader",
        play_script="test_play_script",
        player_entity="media_player.test",
        data_dir=data_dir,
        supervisor_token="supervisor-secret",
        supervisor_core_api="http://ha.test/api",
    )


class MockTransport(httpx.AsyncBaseTransport):
    """Route outbound HA/MA calls to in-memory handlers."""

    def __init__(self) -> None:
        self.script = {
            "alias": "Test",
            "mode": "single",
            "sequence": [
                {
                    "variables": {"karten": {}, "keep": True},
                    "action": "music_assistant.play_media",
                }
            ],
        }
        self.reader_state = "unknown"
        self.ma_items: dict[str, dict] = {}
        self.posted_scripts: list[dict] = []
        self.services: list[tuple[str, str, dict]] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        method = request.method.upper()

        if url.startswith("http://ha.test/api/states/"):
            return httpx.Response(
                200,
                json={"entity_id": "sensor.test_reader", "state": self.reader_state},
            )

        if url.endswith("/config/script/config/test_play_script"):
            if method == "GET":
                return httpx.Response(200, json=self.script)
            if method == "POST":
                body = json.loads(request.content.decode())
                self.script = body
                self.posted_scripts.append(body)
                return httpx.Response(200, json={})

        if "/services/" in url and method == "POST":
            parts = url.split("/services/")[-1].split("/")
            domain, service = parts[0], parts[1]
            data = json.loads(request.content.decode()) if request.content else {}
            self.services.append((domain, service, data))
            return httpx.Response(200, json=[])

        if url == "http://ma.test:8095/api" and method == "POST":
            payload = json.loads(request.content.decode())
            command = payload.get("command")
            args = payload.get("args") or {}
            if command == "music/item_by_uri":
                uri = args.get("uri")
                item = self.ma_items.get(uri)
                if not item:
                    return httpx.Response(
                        200, json={"message_id": "1", "error": "not found"}
                    )
                return httpx.Response(200, json={"message_id": "1", "result": item})
            return httpx.Response(
                200, json={"message_id": "1", "error": "unknown command"}
            )

        if url.startswith("http://ma.test:8095/img/"):
            return httpx.Response(
                200, content=b"fakeimg", headers={"content-type": "image/jpeg"}
            )

        return httpx.Response(404, json={"error": f"unhandled {method} {url}"})


@pytest.fixture
def mock_transport() -> MockTransport:
    return MockTransport()


@pytest.fixture
def api_client(settings: Settings, mock_transport: MockTransport):
    application = create_app(settings)
    with TestClient(application) as test_client:
        import asyncio

        old = application.state.http

        async def _swap() -> None:
            await old.aclose()
            application.state.http = httpx.AsyncClient(
                transport=mock_transport, timeout=30.0
            )

        asyncio.run(_swap())
        test_client.mock_transport = mock_transport  # type: ignore[attr-defined]
        yield test_client

        async def _close() -> None:
            await application.state.http.aclose()

        asyncio.run(_close())
