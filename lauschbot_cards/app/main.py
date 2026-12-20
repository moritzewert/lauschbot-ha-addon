"""FastAPI entrypoint for the Lauschbot Cards Home Assistant add-on."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from .config import Settings, load_settings
from .covers import (
    CoverPreviewStore,
    backfill_cover_urls,
    card_public_dict,
    find_card,
    ma_configured,
    migrate_and_persist_uids,
    refresh_and_persist_covers,
)
from .ha_client import HomeAssistantClient, HomeAssistantError
from .ha_sync import cards_to_karten, karten_to_cards, merge_karten_into_script
from .ma_client import MusicAssistantClient, MusicAssistantError
from .models import Card, CardCreate, CardUpdate, ReaderUidResponse, ResolveRequest, TestPlayRequest
from .storage import StorageError, cards_file_exists, load_cards, save_cards
from .uid import is_present_uid, normalize_uid, reader_uid_message, uids_equal

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    app_settings = settings or load_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.settings = app_settings
        app.state.http = httpx.AsyncClient(timeout=30.0)
        app.state.cover_previews = CoverPreviewStore()
        app.state.cover_task = None
        try:
            if not cards_file_exists(app_settings.cards_path):
                await _import_from_ha_if_possible(app)
            else:
                # Always migrate hyphenless v1.0.1 UIDs on startup
                migrate_and_persist_uids(app_settings)
        except Exception:  # noqa: BLE001 — first-boot import must not crash startup
            pass
        # Non-blocking cover backfill so a slow/unreachable MA never hangs Ingress
        if ma_configured(app_settings):
            app.state.cover_task = asyncio.create_task(_startup_cover_backfill(app))
        try:
            yield
        finally:
            task = getattr(app.state, "cover_task", None)
            if task is not None and not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
            await app.state.http.aclose()

    app = FastAPI(title="Hörbuch-Karten", lifespan=lifespan)

    def get_settings() -> Settings:
        return app.state.settings

    def preview_store() -> CoverPreviewStore:
        return app.state.cover_previews

    def resolve_cover_url_from_preview(preview_id: str | None) -> str:
        if not preview_id:
            return ""
        url = preview_store().pop(preview_id)
        if not url:
            raise HTTPException(
                status_code=400,
                detail="Cover-Vorschau abgelaufen oder ungültig. Bitte Link erneut auflösen.",
            )
        return url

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
        return [card_public_dict(c) for c in cards]

    @app.post("/api/cards", status_code=201)
    async def create_card(payload: CardCreate) -> dict[str, Any]:
        settings = get_settings()
        uid = normalize_uid(payload.uid)
        if not uid:
            raise HTTPException(status_code=400, detail="UID ist ungültig oder leer.")
        cover_url = resolve_cover_url_from_preview(payload.preview_id)
        card = Card(
            uid=uid,
            media_id=payload.media_id,
            media_type=payload.media_type,
            title=payload.title,
            cover_url=cover_url,
            abs_item_id=payload.abs_item_id,
            source_link=payload.source_link,
            note=payload.note,
            card_number=payload.card_number,
        )
        cards = load_cards(settings.cards_path)
        if find_card(cards, uid):
            raise HTTPException(status_code=409, detail=f"Karte mit UID {uid} existiert bereits.")
        new_cards = [*cards, card]
        await _persist_and_sync(settings, new_cards, app.state.http)
        return card_public_dict(card)

    @app.put("/api/cards/{uid}")
    async def update_card(uid: str, payload: CardUpdate) -> dict[str, Any]:
        settings = get_settings()
        current_uid = normalize_uid(uid)
        if not current_uid:
            raise HTTPException(status_code=400, detail="UID ist ungültig.")
        cards = load_cards(settings.cards_path)
        idx = next((i for i, c in enumerate(cards) if uids_equal(c.uid, current_uid)), None)
        if idx is None:
            raise HTTPException(status_code=404, detail="Karte nicht gefunden.")

        data = cards[idx].model_dump()
        updates = payload.model_dump(exclude_unset=True)
        preview_id = updates.pop("preview_id", None)
        if preview_id is not None:
            data["cover_url"] = resolve_cover_url_from_preview(preview_id)

        if "uid" in updates and updates["uid"] is not None:
            new_uid = normalize_uid(updates["uid"])
            if not new_uid:
                raise HTTPException(status_code=400, detail="Neue UID ist ungültig.")
            if not uids_equal(new_uid, current_uid) and find_card(cards, new_uid):
                raise HTTPException(status_code=409, detail=f"UID {new_uid} bereits vergeben.")
            updates["uid"] = new_uid
        data.update({k: v for k, v in updates.items() if v is not None})
        updated = Card.model_validate(data)
        cards[idx] = updated
        await _persist_and_sync(settings, cards, app.state.http)
        return card_public_dict(updated)

    @app.delete("/api/cards/{uid}")
    async def delete_card(uid: str) -> dict[str, bool]:
        settings = get_settings()
        current_uid = normalize_uid(uid)
        if not current_uid:
            raise HTTPException(status_code=400, detail="UID ist ungültig.")
        cards = load_cards(settings.cards_path)
        new_cards = [c for c in cards if not uids_equal(c.uid, current_uid)]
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

        preview_id = None
        if result.cover_url:
            preview_id = preview_store().put(result.cover_url)
        return {
            "title": result.title,
            "media_id": result.media_id,
            "media_type": result.media_type,
            "has_cover": bool(result.cover_url),
            "preview_id": preview_id,
            "abs_item_id": result.abs_item_id,
            "source_link": result.source_link,
            "provider_uri": result.provider_uri,
            "library_uri": result.library_uri,
        }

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
        # Also index existing cards by normalized UID for separator-tolerant merge
        existing_by_norm = {
            normalize_uid(c.uid) or c.uid: c for c in existing.values()
        }
        merged: list[Card] = []
        for card in imported:
            prev = existing.get(card.uid) or existing_by_norm.get(card.uid)
            if prev:
                merged.append(
                    prev.model_copy(
                        update={
                            "uid": card.uid,
                            "media_id": card.media_id or prev.media_id,
                            "media_type": card.media_type or prev.media_type,
                            "title": card.title or prev.title,
                            "abs_item_id": card.abs_item_id or prev.abs_item_id,
                        }
                    )
                )
            else:
                merged.append(card)
        merged_uids = {normalize_uid(c.uid) or c.uid for c in merged}
        for card in existing.values():
            norm = normalize_uid(card.uid) or card.uid
            if norm not in merged_uids:
                merged.append(card)

        # Backfill covers from MA when configured (import path is user-initiated)
        try:
            merged, _ = await backfill_cover_urls(settings, merged, app.state.http)
        except Exception as exc:  # noqa: BLE001 — import must still succeed without covers
            logger.info("Cover-Backfill nach Import übersprungen: %s", exc)

        try:
            save_cards(settings.cards_path, merged)
        except StorageError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc
        return {
            "imported": len(imported),
            "total": len(merged),
            "cards": [card_public_dict(c) for c in merged],
        }

    @app.post("/api/refresh-covers")
    async def refresh_covers() -> dict[str, Any]:
        settings = get_settings()
        if not ma_configured(settings):
            raise HTTPException(
                status_code=400,
                detail="Music Assistant ist nicht konfiguriert (ma_url / ma_token).",
            )
        try:
            return await refresh_and_persist_covers(settings, app.state.http)
        except StorageError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    @app.post("/api/test-play")
    async def test_play(payload: TestPlayRequest) -> dict[str, Any]:
        settings = get_settings()
        client = HomeAssistantClient(settings, client=app.state.http)

        media_id = payload.media_id
        media_type = payload.media_type
        if payload.uid and (not media_id or not media_type):
            uid = normalize_uid(payload.uid)
            if not uid:
                raise HTTPException(status_code=400, detail="UID ist ungültig.")
            card = find_card(load_cards(settings.cards_path), uid)
            if not card:
                raise HTTPException(status_code=404, detail="Karte nicht gefunden.")
            media_id = media_id or card.media_id
            media_type = media_type or card.media_type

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

    @app.get("/api/cards/{uid}/cover")
    async def card_cover(uid: str) -> Response:
        """Stream a saved card's cover without exposing the tokenized upstream URL."""
        settings = get_settings()
        current_uid = normalize_uid(uid)
        if not current_uid:
            raise HTTPException(status_code=400, detail="UID ist ungültig.")
        card = find_card(load_cards(settings.cards_path), current_uid)
        if not card or not card.cover_url:
            raise HTTPException(status_code=404, detail="Cover nicht gefunden.")
        return await _proxy_cover_url(app.state.http, settings, card.cover_url)

    @app.get("/api/cover-preview/{preview_id}")
    async def cover_preview(preview_id: str) -> Response:
        """Stream a short-lived resolve preview cover by opaque preview_id."""
        settings = get_settings()
        url = preview_store().get(preview_id)
        if not url:
            raise HTTPException(status_code=404, detail="Cover-Vorschau nicht gefunden.")
        return await _proxy_cover_url(app.state.http, settings, url)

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
        try:
            imported, _ = await backfill_cover_urls(
                settings, imported, application.state.http
            )
        except Exception as exc:  # noqa: BLE001
            logger.info("Cover-Backfill beim Erstimport übersprungen: %s", exc)
        save_cards(settings.cards_path, imported)

    return app


async def _startup_cover_backfill(application: FastAPI) -> None:
    """Background task: fill missing cover_url values without blocking startup."""
    try:
        settings: Settings = application.state.settings
        http: httpx.AsyncClient = application.state.http
        await refresh_and_persist_covers(settings, http)
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001 — never crash the app over covers
        logger.info("Startup-Cover-Backfill fehlgeschlagen: %s", exc)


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


def _resolve_cover_fetch_url(url: str, ma_url: str) -> str | None:
    """
    Accept absolute http(s) cover URLs and relative MA paths
    (e.g. `/imageproxy/<id>` or `imageproxy/<id>`).
    """
    if not url:
        return None
    parsed = urlparse(url)
    if parsed.scheme in {"http", "https"} and parsed.netloc:
        return url
    if parsed.scheme and parsed.scheme not in {"http", "https"}:
        return None
    if not ma_url:
        return None
    base = ma_url.rstrip("/")
    if url.startswith("/"):
        return f"{base}{url}"
    # Relative path without leading slash (imageproxy/…, imageproxy?…)
    if url.startswith("imageproxy/") or url.startswith("imageproxy?"):
        return f"{base}/{url}"
    # Reject other opaque relative strings that aren't clearly MA image paths
    if "/" in url and not url.startswith("//"):
        return f"{base}/{url.lstrip('/')}"
    return None


async def _proxy_cover_url(
    http: httpx.AsyncClient, settings: Settings, url: str
) -> Response:
    resolved = _resolve_cover_fetch_url(url.strip(), settings.ma_url)
    if not resolved:
        raise HTTPException(status_code=400, detail="Ungültige Cover-URL.")

    parsed = urlparse(resolved)
    host = parsed.netloc.lower()
    headers: dict[str, str] = {}
    if settings.ma_token and settings.ma_url:
        ma_host = urlparse(settings.ma_url).netloc.lower()
        if ma_host and host == ma_host:
            headers["Authorization"] = f"Bearer {settings.ma_token}"

    try:
        upstream = await http.get(resolved, headers=headers, follow_redirects=True)
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=502, detail=f"Cover konnte nicht geladen werden: {exc}"
        ) from exc

    if upstream.status_code >= 400:
        raise HTTPException(status_code=502, detail="Cover konnte nicht geladen werden.")

    media_type = upstream.headers.get("content-type", "image/jpeg")
    return StreamingResponse(
        upstream.aiter_bytes(),
        media_type=media_type,
        headers={"Cache-Control": "public, max-age=86400"},
    )


app = create_app()
