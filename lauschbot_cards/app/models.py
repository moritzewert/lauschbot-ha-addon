"""Shared data models for NFC cards."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

MediaType = Literal["audiobook", "album", "playlist", "track"]


class Card(BaseModel):
    uid: str
    media_id: str
    media_type: MediaType
    title: str
    cover_url: str = ""
    abs_item_id: str = ""
    source_link: str = ""
    note: str = ""
    card_number: str = ""

    def playable_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "media_id": self.media_id,
            "media_type": self.media_type,
            "title": self.title,
        }
        if self.media_type == "audiobook" and self.abs_item_id:
            data["abs_item_id"] = self.abs_item_id
        return data


class CardCreate(BaseModel):
    uid: str
    media_id: str
    media_type: MediaType
    title: str
    preview_id: str | None = None
    abs_item_id: str = ""
    source_link: str = ""
    note: str = ""
    card_number: str = ""


class CardUpdate(BaseModel):
    uid: str | None = None
    media_id: str | None = None
    media_type: MediaType | None = None
    title: str | None = None
    preview_id: str | None = None
    abs_item_id: str | None = None
    source_link: str | None = None
    note: str | None = None
    card_number: str | None = None


class ResolveRequest(BaseModel):
    input: str = Field(..., min_length=1)


class ResolveResponse(BaseModel):
    """Internal MA resolve result. Never serialize cover_url to browser clients."""

    title: str
    media_id: str
    media_type: MediaType
    cover_url: str = ""
    abs_item_id: str = ""
    source_link: str = ""
    provider_uri: str = ""
    library_uri: str = ""


class ReaderUidResponse(BaseModel):
    uid: str | None
    message: str
    present: bool


class TestPlayRequest(BaseModel):
    uid: str | None = None
    media_id: str | None = None
    media_type: MediaType | None = None
