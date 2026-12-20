"""Tests for Music Assistant URL / URI parsing."""

import pytest

from app.ma_parse import ParsedMaRef, parse_ma_input


def test_parse_raw_library_audiobook_uri():
    result = parse_ma_input("library://audiobook/50")
    assert result == ParsedMaRef(
        provider="library",
        media_type="audiobook",
        item_id="50",
        uri="library://audiobook/50",
    )


def test_parse_raw_library_album_uri():
    result = parse_ma_input("library://album/225")
    assert result.uri == "library://album/225"
    assert result.media_type == "album"
    assert result.item_id == "225"


def test_parse_raw_provider_album_uri():
    result = parse_ma_input("apple_music://album/1556454389")
    assert result == ParsedMaRef(
        provider="apple_music",
        media_type="album",
        item_id="1556454389",
        uri="apple_music://album/1556454389",
    )


def test_parse_frontend_album_url():
    result = parse_ma_input(
        "https://music.example.com/#/albums/apple_music/1556454389"
    )
    assert result.provider == "apple_music"
    assert result.media_type == "album"
    assert result.item_id == "1556454389"
    assert result.uri == "apple_music://album/1556454389"


def test_parse_frontend_audiobook_library_url():
    result = parse_ma_input(
        "https://music.example.com/#/audiobooks/library/50"
    )
    assert result.uri == "library://audiobook/50"
    assert result.media_type == "audiobook"
    assert result.provider == "library"


def test_parse_frontend_playlist_with_provider_instance_id():
    result = parse_ma_input(
        "https://music.example.com/#/playlists/"
        "apple_music--qMC7rHnb/pl.b83587e0f4084ba29b33395b7e7320c9"
    )
    assert result.provider == "apple_music--qMC7rHnb"
    assert result.media_type == "playlist"
    assert result.item_id == "pl.b83587e0f4084ba29b33395b7e7320c9"
    assert (
        result.uri
        == "apple_music--qMC7rHnb://playlist/pl.b83587e0f4084ba29b33395b7e7320c9"
    )


def test_parse_frontend_tracks_url():
    result = parse_ma_input(
        "http://192.168.1.10:8095/#/tracks/spotify/abc123"
    )
    assert result.uri == "spotify://track/abc123"
    assert result.media_type == "track"


def test_parse_whitespace_and_empty_rejected():
    with pytest.raises(ValueError, match="leer"):
        parse_ma_input("   ")


def test_parse_invalid_url_rejected():
    with pytest.raises(ValueError, match="ungültig"):
        parse_ma_input("https://music.example.com/#/settings")


def test_parse_accepts_hash_only_path():
    result = parse_ma_input("#/albums/library/99")
    assert result.uri == "library://album/99"
