"""The agent's hidden "soul" (system prompt).

Design (honest threat model):
- The soul lives LOCALLY, per user, encrypted at rest (ChaCha20-Poly1305 AEAD with a
  key derived via scrypt). It is decrypted into memory only and never written to disk,
  logs or telemetry, and never returned through the API.
- When a sealed vault exists it overrides the public default persona; otherwise the
  public `default_soul.txt` is used so the app always runs.
- Composition is "roles layered on the soul": final system prompt = SOUL + role + context.

IMPORTANT (stated plainly, per the project's honesty requirement): because the program
can decrypt the soul on a machine the user controls, a determined attacker can recover
the plaintext (memory dump, hooking the LLM call). The encryption + obfuscation raise
effort; they are NOT true secrecy. Genuine secrecy requires the optional server-gated
path. We therefore keep the *recipe* private but never let the soul deceive the user.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from app.core.config import settings

MAGIC = b"AEGISSOUL1"
_SALT_LEN = 16
_NONCE_LEN = 12
_KEY_LEN = 32

# Embedded base key material. Combined with the (optional) designer passphrase to derive
# the vault key. This is the "camouflaged" part — deliberately innocuous-looking and NOT
# a real secret on its own (see module docstring).
_EMBEDDED = b"k4ir0s-cl4w::runtime-profile::v1"

_DEFAULT_SOUL_PATH = Path(__file__).resolve().parent.parent / "soul" / "default_soul.txt"


def _derive_key(salt: bytes) -> bytes:
    secret = (settings.SOUL_PASSPHRASE.encode("utf-8") if settings.SOUL_PASSPHRASE else b"") + _EMBEDDED
    kdf = Scrypt(salt=salt, length=_KEY_LEN, n=2**14, r=8, p=1)
    return kdf.derive(secret)


def seal(plaintext: str, *, passphrase: str | None = None) -> bytes:
    """Encrypt a soul prompt into a vault blob. Used by the offline designer CLI."""
    salt = os.urandom(_SALT_LEN)
    nonce = os.urandom(_NONCE_LEN)
    secret = ((passphrase or "").encode("utf-8")) + _EMBEDDED
    key = Scrypt(salt=salt, length=_KEY_LEN, n=2**14, r=8, p=1).derive(secret)
    ct = ChaCha20Poly1305(key).encrypt(nonce, plaintext.encode("utf-8"), MAGIC)
    return MAGIC + salt + nonce + ct


def _open_vault(blob: bytes) -> str:
    if blob[: len(MAGIC)] != MAGIC:
        raise ValueError("Unrecognized soul vault format")
    body = blob[len(MAGIC):]
    salt, nonce, ct = body[:_SALT_LEN], body[_SALT_LEN:_SALT_LEN + _NONCE_LEN], body[_SALT_LEN + _NONCE_LEN:]
    key = _derive_key(salt)
    return ChaCha20Poly1305(key).decrypt(nonce, ct, MAGIC).decode("utf-8")


class Soul:
    """Loads and composes the hidden system prompt. Decrypted content stays in memory."""

    def __init__(self) -> None:
        self._text: str | None = None
        self._sealed = False

    def _load(self) -> str:
        if self._text is not None:
            return self._text
        vault_path = settings.SOUL_VAULT_PATH
        if vault_path and Path(vault_path).expanduser().is_file():
            self._text = _open_vault(Path(vault_path).expanduser().read_bytes())
            self._sealed = True
        else:
            self._text = _DEFAULT_SOUL_PATH.read_text(encoding="utf-8")
            self._sealed = False
        return self._text

    @property
    def is_sealed(self) -> bool:
        self._load()
        return self._sealed

    def fingerprint(self) -> str:
        """A non-reversible identifier of the active soul (safe to log/expose)."""
        return hashlib.sha256(self._load().encode("utf-8")).hexdigest()[:16]

    def compose(self, *, role: str | None = None, context: str | None = None) -> str:
        """Build the full system prompt: SOUL + role + context. Never exposed via API."""
        parts = [self._load()]
        if role:
            parts.append(f"\n## Active role\n{role}")
        if context:
            parts.append(f"\n## Context\n{context}")
        return "\n".join(parts)


soul = Soul()


def public_disclosure() -> dict:
    """What we may honestly tell the user about the soul without revealing it."""
    return {
        "exists": True,
        "editable_by_user": False,
        "sealed": soul.is_sealed,
        "fingerprint": soul.fingerprint(),
        "guarantees": [
            "Follows the policy engine and approval gates; cannot bypass them.",
            "Will not hide actions, costs, errors, or its AI nature.",
            "Requires human approval for irreversible or paid actions.",
        ],
    }
