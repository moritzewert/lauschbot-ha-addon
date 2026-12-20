"""Tests for NFC UID reading / validation helpers."""

from app.uid import is_present_uid, normalize_uid, reader_uid_message, uids_equal


def test_normalize_uid_canonicalizes_to_hyphenated_uppercase_pairs():
    assert normalize_uid("  aa:bb:cc:dd  ") == "AA-BB-CC-DD"
    assert normalize_uid("04-a1-b2-c3") == "04-A1-B2-C3"
    assert normalize_uid("71d1ae4b") == "71-D1-AE-4B"
    assert normalize_uid("71 D1 AE 4B") == "71-D1-AE-4B"
    assert normalize_uid("D1-77-9A-7B") == "D1-77-9A-7B"
    assert normalize_uid("C3-68-0A-19") == "C3-68-0A-19"
    assert normalize_uid("04a1b2c3d4e5f6") == "04-A1-B2-C3-D4-E5-F6"


def test_normalize_uid_rejects_empty_unknown_unavailable():
    assert normalize_uid("") is None
    assert normalize_uid("   ") is None
    assert normalize_uid("unknown") is None
    assert normalize_uid("unavailable") is None
    assert normalize_uid("None") is None
    assert normalize_uid("null") is None


def test_normalize_uid_keeps_unusual_non_even_hex_uppercase():
    # Odd-length hex: do not invent a broken hyphenation
    assert normalize_uid("ABC") == "ABC"
    # Non-hex alnum tokens stay clean uppercase (no silent corruption)
    assert normalize_uid("card-42") == "CARD42"
    assert normalize_uid("04A1B2C3D") == "04A1B2C3D"


def test_normalize_uid_migrates_v101_hyphenless():
    assert normalize_uid("D1779A7B") == "D1-77-9A-7B"
    assert normalize_uid("71D1AE4B") == "71-D1-AE-4B"


def test_uids_equal_ignores_separators():
    assert uids_equal("D1-77-9A-7B", "D1779A7B") is True
    assert uids_equal("71:d1:ae:4b", "71-D1-AE-4B") is True
    assert uids_equal("AABB", "CCDD") is False
    assert uids_equal(None, "AABB") is False
    assert uids_equal("unknown", "AABB") is False


def test_is_present_uid():
    assert is_present_uid("04A1B2C3") is True
    assert is_present_uid("04-A1-B2-C3") is True
    assert is_present_uid("unknown") is False
    assert is_present_uid(None) is False
    assert is_present_uid("") is False


def test_reader_uid_message_german():
    assert "keine Karte" in reader_uid_message(None).lower() or "Keine" in reader_uid_message(
        None
    )
    msg = reader_uid_message("unknown")
    assert "Keine Karte" in msg or "keine Karte" in msg.lower()
    assert "71-D1-AE-4B" in reader_uid_message("71d1ae4b")
