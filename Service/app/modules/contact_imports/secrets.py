"""Authenticated encryption for valid import phone snapshots."""

import base64
import binascii
import hashlib
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import Settings

_VERSION = "v1"


class ImportSecretError(Exception):
    """The import phone envelope cannot be safely read."""


def _key(settings: Settings) -> bytes:
    return hashlib.sha256(
        f"f10.01a-import-phone:{settings.signing_secret}".encode()
    ).digest()


def encrypt_import_phone(
    phone: str,
    *,
    context: str,
    settings: Settings,
) -> str:
    if not phone or not context:
        raise ImportSecretError("import phone encryption requires value and context")
    nonce = os.urandom(12)
    ciphertext = AESGCM(_key(settings)).encrypt(
        nonce,
        phone.encode(),
        context.encode(),
    )
    encoded = base64.urlsafe_b64encode(nonce + ciphertext).decode("ascii")
    return f"{_VERSION}:{encoded}"


def decrypt_import_phone(
    envelope: str,
    *,
    context: str,
    settings: Settings,
) -> str:
    try:
        version, encoded = envelope.split(":", 1)
        if version != _VERSION:
            raise ValueError
        payload = base64.urlsafe_b64decode(encoded.encode("ascii"))
        if len(payload) < 29:
            raise ValueError
        cleartext = AESGCM(_key(settings)).decrypt(
            payload[:12],
            payload[12:],
            context.encode(),
        )
        return cleartext.decode()
    except (ValueError, UnicodeError, binascii.Error, InvalidTag) as exc:
        raise ImportSecretError("import phone envelope is invalid") from exc
