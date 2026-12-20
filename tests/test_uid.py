"""Tests for NFC UID reading / validation helpers."""

from app.uid import is_present_uid, normalize_uid, reader_uid_message


def test_normalize_uid_strips_and_uppercases():
    assert normalize_uid("  aa:bb:cc:dd  ") == "AABBCCDD"
    assert normalize_uid("04-a1-b2-c3") == "04A1B2C3"


def test_normalize_uid_rejects_empty_unknown_unavailable():
    assert normalize_uid("") is None
    assert normalize_uid("   ") is None
    assert normalize_uid("unknown") is None
    assert normalize_uid("unavailable") is None
    assert normalize_uid("None") is None
    assert normalize_uid("null") is None


def test_normalize_uid_keeps_valid_hexish_tokens():
    assert normalize_uid("04A1B2C3D4") == "04A1B2C3D4"
    assert normalize_uid("card-42") == "CARD42"


def test_is_present_uid():
    assert is_present_uid("04A1B2C3") is True
    assert is_present_uid("unknown") is False
    assert is_present_uid(None) is False
    assert is_present_uid("") is False


def test_reader_uid_message_german():
    assert "keine Karte" in reader_uid_message(None).lower() or "Keine" in reader_uid_message(
        None
    )
    msg = reader_uid_message("unknown")
    assert "Keine Karte" in msg or "keine Karte" in msg.lower()
