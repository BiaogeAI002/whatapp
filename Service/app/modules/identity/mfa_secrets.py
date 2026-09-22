"""Versioned AES-GCM envelopes for TOTP secrets stored in identity rows."""

import base64
import binascii
import re
import secrets
from collections.abc import Mapping

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import Settings

_KEY_ID = re.compile(r"^[a-z0-9-]{1,32}$")
_PREFIX = "enc:v1:"


class SecretKeyError(ValueError):
    """A configured key or encrypted MFA value cannot be safely used."""


def _decode_key(value: str) -> bytes:
    try:
        key = base64.b64decode(value + "=" * (-len(value) % 4), altchars=b"-_", validate=True)
    except (ValueError, binascii.Error) as exc:
        raise SecretKeyError("MFA encryption key is not valid base64") from exc
    if len(key) != 32:
        raise SecretKeyError("MFA encryption keys must decode to 32 bytes")
    return key


def _b64encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


def _b64decode(value: str) -> bytes:
    try:
        return base64.b64decode(value + "=" * (-len(value) % 4), altchars=b"-_", validate=True)
    except (ValueError, binascii.Error) as exc:
        raise SecretKeyError("MFA encrypted value is malformed") from exc


class SecretKeyring:
    """Encrypt with the active key and decrypt/rotate envelopes by their key ID."""

    def __init__(self, keys: Mapping[str, str], *, active_key_id: str) -> None:
        if not keys or active_key_id not in keys:
            raise SecretKeyError("active MFA encryption key is not configured")
        self._keys: dict[str, bytes] = {}
        for key_id, encoded_key in keys.items():
            if not _KEY_ID.fullmatch(key_id):
                raise SecretKeyError("MFA encryption key ID is invalid")
            self._keys[key_id] = _decode_key(encoded_key)
        self.active_key_id = active_key_id

    @classmethod
    def from_settings(cls, settings: Settings) -> "SecretKeyring":
        if not settings.mfa_active_key_id:
            raise SecretKeyError("active MFA encryption key is not configured")
        return cls(
            settings.mfa_encryption_keys,
            active_key_id=settings.mfa_active_key_id,
        )

    def encrypt(self, plaintext: str, *, context: str) -> str:
        if not context:
            raise SecretKeyError("MFA encryption context is required")
        nonce = secrets.token_bytes(12)
        aad = f"wa-mfa:v1:{context}".encode()
        ciphertext = AESGCM(self._keys[self.active_key_id]).encrypt(
            nonce, plaintext.encode("utf-8"), aad
        )
        envelope = f"{_PREFIX}{self.active_key_id}:{_b64encode(nonce)}:{_b64encode(ciphertext)}"
        if len(envelope) > 255:
            raise SecretKeyError("MFA encrypted value exceeds database column length")
        return envelope

    def decrypt(self, envelope: str, *, context: str) -> str:
        parts = envelope.split(":", 4)
        if len(parts) != 5 or ":".join(parts[:2]) != "enc:v1":
            raise SecretKeyError("MFA encrypted value has an unsupported format")
        _, _, key_id, nonce_text, ciphertext_text = parts
        key = self._keys.get(key_id)
        if key is None:
            raise SecretKeyError("MFA encryption key is unavailable")
        nonce = _b64decode(nonce_text)
        ciphertext = _b64decode(ciphertext_text)
        if len(nonce) != 12 or len(ciphertext) < 16:
            raise SecretKeyError("MFA encrypted value is malformed")
        try:
            cleartext = AESGCM(key).decrypt(
                nonce,
                ciphertext,
                f"wa-mfa:v1:{context}".encode(),
            )
            return cleartext.decode("utf-8")
        except (InvalidTag, UnicodeDecodeError) as exc:
            raise SecretKeyError("MFA encrypted value failed authentication") from exc

    def rotate(self, envelope: str, *, context: str) -> str:
        """Re-encrypt a value under the active key while retaining context binding."""
        plaintext = self.decrypt(envelope, context=context)
        if self.key_id(envelope) == self.active_key_id:
            return envelope
        return self.encrypt(plaintext, context=context)

    @staticmethod
    def key_id(envelope: str) -> str:
        parts = envelope.split(":", 4)
        if len(parts) != 5 or ":".join(parts[:2]) != "enc:v1":
            raise SecretKeyError("MFA encrypted value has an unsupported format")
        return parts[2]
