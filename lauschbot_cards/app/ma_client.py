"""Music Assistant HTTP JSON-RPC client."""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import httpx

from .config import Settings
from .ma_parse import ParsedMaRef, parse_ma_input
from .models import MediaType, ResolveResponse

_TYPE_COMMANDS = {
    "album": "music/albums/get_album",
    "audiobook": "music/audiobooks/get_audiobook",
    "playlist": "music/playlists/get_playlist",
    "track": "music/tracks/get_track",
}


class MusicAssistantError(RuntimeError):
    """German-friendly Music Assistant API error."""


class MusicAssistantClient:
    def __init__(self, settings: Settings, client: httpx.AsyncClient | None = None):
        self.settings = settings
        self._client = client
        self._owns_client = client is None

    async def __aenter__(self) -> MusicAssistantClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=30.0)
        return self

    async def __aexit__(self, *args: object) -> None:
        if self._owns_client and self._client is not None:
            await self._client.aclose()

    def _ensure_configured(self) -> None:
        if not self.settings.ma_url:
            raise MusicAssistantError(
                "Music Assistant URL fehlt — bitte ma_url in den Add-on-Optionen setzen."
            )
        if not self.settings.ma_token:
            raise MusicAssistantError(
                "Music Assistant Token fehlt — bitte ma_token in den Add-on-Optionen setzen."
            )

    async def rpc(self, command: str, args: dict[str, Any] | None = None) -> Any:
        self._ensure_configured()
        assert self._client is not None
        payload = {
            "message_id": str(uuid4()),
            "command": command,
            "args": args or {},
        }
        headers = {
            "Authorization": f"Bearer {self.settings.ma_token}",
            "Content-Type": "application/json",
        }
        url = f"{self.settings.ma_url}/api"
        try:
            response = await self._client.post(url, headers=headers, json=payload)
        except httpx.HTTPError as exc:
            raise MusicAssistantError(
                f"Music Assistant nicht erreichbar ({self.settings.ma_url}): {exc}"
            ) from exc

        if response.status_code >= 400:
            raise MusicAssistantError(
                f"Music Assistant API-Fehler ({response.status_code}): {response.text[:300]}"
            )

        try:
            body = response.json()
        except ValueError as exc:
            raise MusicAssistantError("Ungültige JSON-Antwort von Music Assistant") from exc

        if isinstance(body, dict) and body.get("error"):
            err = body["error"]
            message = err if isinstance(err, str) else str(err)
            raise MusicAssistantError(f"Music Assistant: {message}")

        if isinstance(body, dict) and "result" in body:
            return body["result"]
        return body

    async def resolve(self, pasted: str) -> ResolveResponse:
        parsed = parse_ma_input(pasted)
        item = await self._fetch_item(parsed)
        return self._to_resolve_response(item, parsed, pasted)

    async def _fetch_item(self, parsed: ParsedMaRef) -> dict[str, Any]:
        try:
            item = await self.rpc("music/item_by_uri", {"uri": parsed.uri})
            if isinstance(item, dict):
                return item
        except MusicAssistantError:
            pass

        command = _TYPE_COMMANDS.get(parsed.media_type)
        if not command:
            raise MusicAssistantError(
                f"Medientyp '{parsed.media_type}' wird nicht unterstützt."
            )

        item = await self.rpc(
            command,
            {
                "item_id": parsed.item_id,
                "provider_instance_id_or_domain": parsed.provider,
            },
        )
        if not isinstance(item, dict):
            raise MusicAssistantError("Music Assistant lieferte kein Medienelement.")
        return item

    def _to_resolve_response(
        self, item: dict[str, Any], parsed: ParsedMaRef, source: str
    ) -> ResolveResponse:
        media_type = _normalize_media_type(item.get("media_type") or parsed.media_type)
        provider_uri = str(item.get("uri") or parsed.uri)
        library_uri = _prefer_library_uri(item, provider_uri)
        media_id = library_uri or provider_uri
        title = str(item.get("name") or item.get("title") or media_id)
        cover_url = _extract_cover_url(item, self.settings.ma_url)
        abs_item_id = _extract_abs_item_id(item)
        source_link = source.strip() if source.strip().startswith("http") else ""

        return ResolveResponse(
            title=title,
            media_id=media_id,
            media_type=media_type,
            cover_url=cover_url,
            abs_item_id=abs_item_id,
            source_link=source_link,
            provider_uri=provider_uri,
            library_uri=library_uri if library_uri != provider_uri else "",
        )


def _normalize_media_type(value: Any) -> MediaType:
    text = str(value or "track").lower()
    if text in {"audiobook", "album", "playlist", "track"}:
        return text  # type: ignore[return-value]
    mapping = {
        "MediaType.AUDIOBOOK": "audiobook",
        "MediaType.ALBUM": "album",
        "MediaType.PLAYLIST": "playlist",
        "MediaType.TRACK": "track",
    }
    mapped = mapping.get(str(value), "track")
    return mapped  # type: ignore[return-value]


def _prefer_library_uri(item: dict[str, Any], fallback: str) -> str:
    uri = str(item.get("uri") or "")
    if uri.startswith("library://"):
        return uri
    if str(item.get("provider") or "") == "library" and uri:
        return uri

    mappings = item.get("provider_mappings") or []
    if isinstance(mappings, list):
        for mapping in mappings:
            if not isinstance(mapping, dict):
                continue
            mapped_uri = str(mapping.get("uri") or "")
            provider = str(mapping.get("provider_instance") or mapping.get("provider") or "")
            if mapped_uri.startswith("library://") or provider == "library":
                if mapped_uri:
                    return mapped_uri
                item_id = mapping.get("item_id")
                media_type = _normalize_media_type(item.get("media_type"))
                if item_id:
                    return f"library://{media_type}/{item_id}"
    return fallback


def _extract_cover_url(item: dict[str, Any], ma_url: str) -> str:
    metadata = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
    images = metadata.get("images") if isinstance(metadata, dict) else None
    if not images:
        images = item.get("image") or item.get("images")

    candidates: list[str] = []
    if isinstance(images, str):
        candidates.append(images)
    elif isinstance(images, dict):
        for key in ("url", "path", "uri"):
            if images.get(key):
                candidates.append(str(images[key]))
    elif isinstance(images, list):
        for image in images:
            if isinstance(image, str):
                candidates.append(image)
            elif isinstance(image, dict):
                for key in ("url", "path", "uri"):
                    if image.get(key):
                        candidates.append(str(image[key]))
                        break

    if not candidates:
        return ""

    url = candidates[0]
    if url.startswith("http://") or url.startswith("https://"):
        return url
    if url.startswith("/") and ma_url:
        return f"{ma_url.rstrip('/')}{url}"
    return url


def _extract_abs_item_id(item: dict[str, Any]) -> str:
    external_ids = item.get("external_ids") or []
    if isinstance(external_ids, list):
        for entry in external_ids:
            if isinstance(entry, (list, tuple)) and len(entry) >= 2:
                key, value = entry[0], entry[1]
                key_l = str(key).lower()
                if "audiobookshelf" in key_l or key_l in {"abs", "abs_item_id"}:
                    return str(value)
            elif isinstance(entry, dict):
                key = str(entry.get("type") or entry.get("provider") or "").lower()
                value = entry.get("value") or entry.get("id")
                if value and ("audiobookshelf" in key or key in {"abs", "abs_item_id"}):
                    return str(value)

    for key in ("abs_item_id", "audiobookshelf_id"):
        if item.get(key):
            return str(item[key])
    return ""
