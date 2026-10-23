"""出站收件人快照加密；业务正文仍按消息权限保护。"""

import base64
import binascii
import hashlib
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import Settings

_VERSION = "v1"


class MessageSecretError(Exception):
    """收件人快照无法安全加解密。"""


def _key(settings: Settings) -> bytes:
    return hashlib.sha256(
        f"f06.02a-recipient:{settings.signing_secret}".encode()
    ).digest()


def encrypt_recipient_snapshot(
    recipient: str,
    *,
    context: str,
    settings: Settings,
) -> str:
    if not recipient or not context:
        raise MessageSecretError("recipient snapshot requires value and context")
    nonce = os.urandom(12)
    ciphertext = AESGCM(_key(settings)).encrypt(
        nonce,
        recipient.encode(),
        context.encode(),
    )
    encoded = base64.urlsafe_b64encode(nonce + ciphertext).decode("ascii")
    return f"{_VERSION}:{encoded}"


def decrypt_recipient_snapshot(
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
        raise MessageSecretError("recipient snapshot is invalid") from exc
