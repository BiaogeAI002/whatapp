"""出站收件人快照加密；业务正文仍按消息权限保护。"""

import base64
import binascii
import hashlib
import json
import os
from collections.abc import Mapping
from typing import Any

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


def snapshot_context(kind: str, message_id: str) -> str:
    """快照 AAD 的唯一生成处：加解密两侧都必须调它，禁止各自拼串。"""

    if kind == "template":
        return f"message-template:{message_id}"
    if kind == "recipient":
        return f"message-recipient:{message_id}"
    raise MessageSecretError(f"unknown snapshot kind: {kind}")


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


def _template_key(settings: Settings) -> bytes:
    """模板发送快照独立密钥用途，与收件人快照不同源。"""
    return hashlib.sha256(
        f"f06.02c-template-snapshot:{settings.signing_secret}".encode()
    ).digest()


def encrypt_template_snapshot(
    payload: Mapping[str, Any],
    *,
    context: str,
    settings: Settings,
) -> str:
    if not payload or not context:
        raise MessageSecretError("template snapshot requires value and context")
    serialized = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    nonce = os.urandom(12)
    ciphertext = AESGCM(_template_key(settings)).encrypt(
        nonce,
        serialized.encode(),
        context.encode(),
    )
    encoded = base64.urlsafe_b64encode(nonce + ciphertext).decode("ascii")
    return f"{_VERSION}:{encoded}"


def decrypt_template_snapshot(
    envelope: str,
    *,
    context: str,
    settings: Settings,
) -> dict[str, Any]:
    try:
        version, encoded = envelope.split(":", 1)
        if version != _VERSION:
            raise ValueError
        payload = base64.urlsafe_b64decode(encoded.encode("ascii"))
        if len(payload) < 29:
            raise ValueError
        cleartext = AESGCM(_template_key(settings)).decrypt(
            payload[:12],
            payload[12:],
            context.encode(),
        )
        decoded = json.loads(cleartext.decode())
        if not isinstance(decoded, dict):
            raise ValueError
        return decoded
    except (ValueError, TypeError, UnicodeError, binascii.Error, InvalidTag) as exc:
        raise MessageSecretError("template snapshot is invalid") from exc
