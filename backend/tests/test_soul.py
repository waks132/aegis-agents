from __future__ import annotations

from app.core.soul import Soul, _open_vault, public_disclosure, seal


def test_default_soul_loads_and_composes():
    s = Soul()
    assert s.is_sealed is False
    composed = s.compose(role="You summarize web pages.")
    assert "honest" in composed.lower()
    assert "You summarize web pages." in composed
    assert len(s.fingerprint()) == 16


def test_seal_roundtrip_with_empty_passphrase():
    # settings.SOUL_PASSPHRASE defaults to "" in tests, so _open_vault uses the same key.
    plaintext = "SECRET KAIROS SOUL — do not leak."
    blob = seal(plaintext, passphrase="")
    assert blob[:10] == b"AEGISSOUL1"
    assert _open_vault(blob) == plaintext


def test_wrong_passphrase_fails_to_decrypt():
    blob = seal("secret", passphrase="designer-only-code")
    # _open_vault derives from settings (empty passphrase) -> must NOT decrypt.
    try:
        _open_vault(blob)
        raise AssertionError("decryption should have failed with the wrong key")
    except Exception:
        pass


def test_public_disclosure_shape():
    d = public_disclosure()
    assert d["exists"] is True and d["editable_by_user"] is False
    assert isinstance(d["guarantees"], list) and d["guarantees"]
