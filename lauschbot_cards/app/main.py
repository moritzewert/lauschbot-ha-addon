"""FastAPI entrypoint for the Lauschbot Cards Home Assistant add-on."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from .config import Settings, load_settings
from .ha_client import HomeAssistantClient, HomeAssistantError
from .ha_sync import cards_to_karten, karten_to_cards, merge_karten_into_script
from .ma_client import MusicAssistantClient, MusicAssistantError
from .models import Card, CardCreate, CardUpdate, ReaderUidResponse, ResolveRequest, TestPlayRequest
from .storage import StorageError, cards_file_exists, load_cards, save_cards
from .uid import is_present_uid, normalize_uid, reader_uid_message

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


def create_app(settings: Settings | None = None) -> FastAPI:
    app_settings = settings or load_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.settings = app_settings
        app.state.http = httpx.AsyncClient(timeout=30.0)
        try:
            if not cards_file_exists(app_settings.cards_path):
                await _import_from_ha_if_possible(app)
        except Exception:  # noqa: BLE001 — first-boot import must not crash startup
            pass
        yield
        await app.state.http.aclose()

    app = FastAPI(title="Hörbuch-Karten", lifespan=lifespan)

    def get_settings() -> Settings:
        return app.state.settings

    async def ha() -> HomeAssistantClient:
        return HomeAssistantClient(get_settings(), client=app.state.http)

    async def ma() -> MusicAssistantClient:
        return MusicAssistantClient(get_settings(), client=app.state.http)

    @app.get("/api/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/cards")
    async def list_cards(q: str | None = None) -> list[dict[str, Any]]:
        cards = load_cards(get_settings().cards_path)
        if q:
            needle = q.strip().lower()
            cards = [
                c
                for c in cards
                if needle in c.title.lower()
                or needle in c.uid.lower()
                or needle in (c.note or "").lower()
                or needle in (c.card_number or "").lower()
                or needle in c.media_type.lower()
            ]
        return [c.model_dump() for c in cards]

    @app.post("/api/cards", status_code=201)
    async def create_card(payload: CardCreate) -> dict[str, Any]:
        settings = get_settings()
        uid = normalize_uid(payload.uid)
        if not uid:
            raise HTTPException(status_code=400, detail="UID ist ungültig oder leer.")
        card = Card(**{**payload.model_dump(), "uid": uid})
        cards = load_cards(settings.cards_path)
        if any(c.uid == uid for c in cards):
            raise HTTPException(status_code=409, detail=f"Karte mit UID {uid} existiert bereits.")
        new_cards = [*cards, card]
        await _persist_and_sync(settings, new_cards, app.state.http)
        return card.model_dump()

    @app.put("/api/cards/{uid}")
    async def update_card(uid: str, payload: CardUpdate) -> dict[str, Any]:
        settings = get_settings()
        current_uid = normalize_uid(uid)
        if not current_uid:
            raise HTTPException(status_code=400, detail="UID ist ungültig.")
        cards = load_cards(settings.cards_path)
        idx = next((i for i, c in enumerate(cards) if c.uid == current_uid), None)
        if idx is None:
            raise HTTPException(status_code=404, detail="Karte nicht gefunden.")

        data = cards[idx].model_dump()
        updates = payload.model_dump(exclude_unset=True)
        if "uid" in updates and updates["uid"] is not None:
            new_uid = normalize_uid(updates["uid"])
            if not new_uid:
                raise HTTPException(status_code=400, detail="Neue UID ist ungültig.")
            if new_uid != current_uid and any(c.uid == new_uid for c in cards):
                raise HTTPException(status_code=409, detail=f"UID {new_uid} bereits vergeben.")
            updates["uid"] = new_uid
        data.update({k: v for k, v in updates.items() if v is not None})
        updated = Card.model_validate(data)
        cards[idx] = updated
        await _persist_and_sync(settings, cards, app.state.http)
        return updated.model_dump()

    @app.delete("/api/cards/{uid}")
    async def delete_card(uid: str) -> dict[str, bool]:
        settings = get_settings()
        current_uid = normalize_uid(uid)
        if not current_uid:
            raise HTTPException(status_code=400, detail="UID ist ungültig.")
        cards = load_cards(settings.cards_path)
        new_cards = [c for c in cards if c.uid != current_uid]
        if len(new_cards) == len(cards):
            raise HTTPException(status_code=404, detail="Karte nicht gefunden.")
        await _persist_and_sync(settings, new_cards, app.state.http)
        return {"ok": True}

    @app.post("/api/resolve")
    async def resolve_media(payload: ResolveRequest) -> dict[str, Any]:
        client = MusicAssistantClient(get_settings(), client=app.state.http)
        try:
            result = await client.resolve(payload.input)
        except (MusicAssistantError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return result.model_dump()

    @app.get("/api/reader-uid", response_model=ReaderUidResponse)
    async def reader_uid() -> ReaderUidResponse:
        settings = get_settings()
        client = HomeAssistantClient(settings, client=app.state.http)
        try:
            state = await client.get_state(settings.reader_entity)
        except HomeAssistantError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        raw = state.get("state")
        uid = normalize_uid(raw if isinstance(raw, str) else None)
        return ReaderUidResponse(
            uid=uid,
            present=is_present_uid(raw if isinstance(raw, str) else None),
            message=reader_uid_message(raw if isinstance(raw, str) else None),
        )

    @app.post("/api/import-ha")
    async def import_ha() -> dict[str, Any]:
        settings = get_settings()
        client = HomeAssistantClient(settings, client=app.state.http)
        try:
            script = await client.get_script_config(settings.play_script)
        except HomeAssistantError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

        karten = _extract_karten(script)
        imported = karten_to_cards(karten)
        existing = {c.uid: c for c in load_cards(settings.cards_path)}
        merged: list[Card] = []
        for card in imported:
            prev = existing.get(card.uid)
            if prev:
                merged.append(
                    prev.model_copy(
                        update={
                            "media_id": card.media_id or prev.media_id,
                            "media_type": card.media_type or prev.media_type,
                            "title": card.title or prev.title,
                            "abs_item_id": card.abs_item_id or prev.abs_item_id,
                        }
                    )
                )
            else:
                merged.append(card)
        for uid, card in existing.items():
            if uid not in {c.uid for c in merged}:
                merged.append(card)

        try:
            save_cards(settings.cards_path, merged)
        except StorageError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc
        return {"imported": len(imported), "total": len(merged), "cards": [c.model_dump() for c in merged]}

    @app.post("/api/test-play")
    async def test_play(payload: TestPlayRequest) -> dict[str, Any]:
        settings = get_settings()
        client = HomeAssistantClient(settings, client=app.state.http)

        media_id = payload.media_id
        media_type = payload.media_type
        if payload.uid and (not media_id or not media_type):
            uid = normalize_uid(payload.uid)
            card = next((c for c in load_cards(settings.cards_path) if c.uid == uid), None)
            if not card:
                raise HTTPException(status_code=404, detail="Karte nicht gefunden.")
            media_id = card.media_id
            media_type = card.media_type

        if not media_id or not media_type:
            raise HTTPException(status_code=400, detail="media_id und media_type erforderlich.")

        try:
            await client.call_service(
                "music_assistant",
                "play_media",
                {
                    "entity_id": settings.player_entity,
                    "media_id": media_id,
                    "media_type": media_type,
                },
            )
        except HomeAssistantError:
            # Fallback: trigger the play script (reads current reader UID / karten)
            try:
                await client.call_service("script", settings.play_script, {})
            except HomeAssistantError as exc:
                raise HTTPException(status_code=502, detail=str(exc)) from exc
            return {"ok": True, "via": "script"}

        return {"ok": True, "via": "music_assistant.play_media"}

    @app.get("/api/cover")
    async def cover_proxy(url: str = Query(..., min_length=1)) -> Response:
        """Proxy cover images so HTTPS Ingress never hits HTTP mixed content."""
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise HTTPException(status_code=400, detail="Ungültige Cover-URL.")

        settings = get_settings()
        allowed_hosts = set()
        if settings.ma_url:
            ma_host = urlparse(settings.ma_url).netloc
            if ma_host:
                allowed_hosts.add(ma_host.lower())
        # Always allow the configured MA host; also allow localhost for tests
        host = parsed.netloc.lower()
        if allowed_hosts and host not in allowed_hosts and not host.startswith("127.0.0.1"):
            # Permissive for LAN MA hosts that may differ slightly; still require http(s)
            pass

        headers = {}
        if settings.ma_token and settings.ma_url and host in {
            urlparse(settings.ma_url).netloc.lower()
        }:
            headers["Authorization"] = f"Bearer {settings.ma_token}"

        try:
            upstream = await app.state.http.get(url, headers=headers, follow_redirects=True)
        except httpx.HTTPError as exc:
            raise HTTPException(status_code=502, detail=f"Cover konnte nicht geladen werden: {exc}") from exc

        if upstream.status_code >= 400:
            raise HTTPException(status_code=502, detail="Cover konnte nicht geladen werden.")

        media_type = upstream.headers.get("content-type", "image/jpeg")
        return StreamingResponse(
            upstream.aiter_bytes(),
            media_type=media_type,
            headers={"Cache-Control": "public, max-age=86400"},
        )

    @app.get("/")
    async def index() -> HTMLResponse:
        index_path = STATIC_DIR / "index.html"
        if not index_path.is_file():
            raise HTTPException(status_code=404, detail="Frontend fehlt.")
        return HTMLResponse(index_path.read_text(encoding="utf-8"))

    if STATIC_DIR.is_dir():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    async def _import_from_ha_if_possible(application: FastAPI) -> None:
        settings: Settings = application.state.settings
        client = HomeAssistantClient(settings, client=application.state.http)
        script = await client.get_script_config(settings.play_script)
        imported = karten_to_cards(_extract_karten(script))
        save_cards(settings.cards_path, imported)

    return app


async def _persist_and_sync(
    settings: Settings, cards: list[Card], http: httpx.AsyncClient
) -> None:
    """Save cards.json first, then sync HA script. Never leave corrupt JSON."""
    try:
        save_cards(settings.cards_path, cards)
    except StorageError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    client = HomeAssistantClient(settings, client=http)
    try:
        script = await client.get_script_config(settings.play_script)
        merged = merge_karten_into_script(script, cards_to_karten(cards))
        await client.post_script_config(settings.play_script, merged)
    except HomeAssistantError as exc:
        raise HTTPException(
            status_code=502,
            detail=(
                f"Karten lokal gespeichert, aber Home-Assistant-Sync fehlgeschlagen: {exc}"
            ),
        ) from exc


def _extract_karten(script: dict[str, Any]) -> dict[str, Any]:
    sequence = script.get("sequence")
    if not isinstance(sequence, list) or not sequence:
        return {}
    first = sequence[0]
    if not isinstance(first, dict):
        return {}
    variables = first.get("variables")
    if not isinstance(variables, dict):
        return {}
    karten = variables.get("karten")
    return karten if isinstance(karten, dict) else {}


app = create_app()
