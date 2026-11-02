"""Domain-separated encryption for short-lived notification payloads."""

import base64
import binascii
import json
import secrets
from collections.abc import Mapping
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.core.config import Settings

_PREFIX = "enc:v1:"


class NotificationSecretError(ValueError):
    """A notification envelope is malformed or bound to another delivery."""


class NotificationSecretStore:
    def __init__(self, secret: str) -> None:
        if not secret:
            raise NotificationSecretError("notification encryption secret is required")
        self._key = HKDF(
            algorithm=hashes.SHA256(),
            length=32,
            salt=b"wa-notification-v1",
            info=b"payload-encryption",
        ).derive(secret.encode("utf-8"))

    @classmethod
    def from_settings(cls, settings: Settings) -> "NotificationSecretStore":
        return cls(settings.signing_secret)

    def encrypt(
        self,
        payload: Mapping[str, Any],
        *,
        tenant_id: str,
        delivery_id: str,
    ) -> str:
        nonce = secrets.token_bytes(12)
        cleartext = json.dumps(
            dict(payload),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        ciphertext = AESGCM(self._key).encrypt(
            nonce,
            cleartext,
            self._context(tenant_id, delivery_id),
        )
        return (
            f"{_PREFIX}{self._b64(nonce)}:"
            f"{self._b64(ciphertext)}"
        )

    def decrypt(
        self,
        envelope: str,
        *,
        tenant_id: str,
        delivery_id: str,
    ) -> dict[str, Any]:
        parts = envelope.split(":", 4)
        if len(parts) != 4 or f"{parts[0]}:{parts[1]}" != "enc:v1":
            raise NotificationSecretError("notification envelope is malformed")
        try:
            nonce = self._unb64(parts[2])
            ciphertext = self._unb64(parts[3])
            cleartext = AESGCM(self._key).decrypt(
                nonce,
                ciphertext,
                self._context(tenant_id, delivery_id),
            )
            payload = json.loads(cleartext)
        except (InvalidTag, ValueError, TypeError, json.JSONDecodeError) as exc:
            raise NotificationSecretError(
                "notification payload cannot be decrypted"
            ) from exc
        if not isinstance(payload, dict):
            raise NotificationSecretError("notification payload must be an object")
        return payload

    @staticmethod
    def _context(tenant_id: str, delivery_id: str) -> bytes:
        return f"wa-notification:v1:{tenant_id}:{delivery_id}".encode()

    @staticmethod
    def _b64(value: bytes) -> str:
        return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")

    @staticmethod
    def _unb64(value: str) -> bytes:
        try:
            return base64.b64decode(
                value + "=" * (-len(value) % 4),
                altchars=b"-_",
                validate=True,
            )
        except (ValueError, binascii.Error) as exc:
            raise NotificationSecretError(
                "notification envelope encoding is invalid"
            ) from exc
