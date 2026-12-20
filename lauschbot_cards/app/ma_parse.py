"""Parse Music Assistant frontend URLs and raw media URIs."""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import unquote, urlparse

_PLURAL_TO_TYPE = {
    "albums": "album",
    "album": "album",
    "audiobooks": "audiobook",
    "audiobook": "audiobook",
    "playlists": "playlist",
    "playlist": "playlist",
    "tracks": "track",
    "track": "track",
    "artists": "artist",
    "artist": "artist",
    "radios": "radio",
    "radio": "radio",
    "podcasts": "podcast",
    "podcast": "podcast",
}

_URI_RE = re.compile(
    r"^(?P<provider>[a-zA-Z0-9_.-]+)://(?P<media_type>[a-zA-Z0-9_]+)/(?P<item_id>.+)$"
)


@dataclass(frozen=True)
class ParsedMaRef:
    provider: str
    media_type: str
    item_id: str
    uri: str


def parse_ma_input(text: str) -> ParsedMaRef:
    """Parse a pasted MA frontend URL, hash path, or raw media URI."""
    raw = (text or "").strip()
    if not raw:
        raise ValueError("Eingabe ist leer")

    uri_match = _URI_RE.match(raw)
    if uri_match:
        provider = uri_match.group("provider")
        media_type = uri_match.group("media_type")
        item_id = unquote(uri_match.group("item_id"))
        return ParsedMaRef(
            provider=provider,
            media_type=media_type,
            item_id=item_id,
            uri=f"{provider}://{media_type}/{item_id}",
        )

    hash_path = _extract_hash_path(raw)
    if hash_path:
        return _parse_hash_path(hash_path)

    raise ValueError("Eingabe ist ungültig — erwartete Music-Assistant-URL oder URI")


def _extract_hash_path(text: str) -> str | None:
    if text.startswith("#/"):
        return text[1:]
    if text.startswith("/#/"):
        return text[2:]

    parsed = urlparse(text)
    fragment = parsed.fragment or ""
    if fragment.startswith("/"):
        return fragment
    if "#/" in text:
        return text.split("#", 1)[1]
    return None


def _parse_hash_path(hash_path: str) -> ParsedMaRef:
    path = hash_path.lstrip("/")
    parts = [unquote(p) for p in path.split("/") if p]
    if len(parts) < 3:
        raise ValueError("Eingabe ist ungültig — erwartete Music-Assistant-URL oder URI")

    plural = parts[0].lower()
    media_type = _PLURAL_TO_TYPE.get(plural)
    if not media_type:
        raise ValueError("Eingabe ist ungültig — erwartete Music-Assistant-URL oder URI")

    provider = parts[1]
    item_id = "/".join(parts[2:])
    if not provider or not item_id:
        raise ValueError("Eingabe ist ungültig — erwartete Music-Assistant-URL oder URI")

    return ParsedMaRef(
        provider=provider,
        media_type=media_type,
        item_id=item_id,
        uri=f"{provider}://{media_type}/{item_id}",
    )
