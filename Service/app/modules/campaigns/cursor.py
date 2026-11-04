"""Opaque campaign list cursor for F11.01-A."""

import base64
import binascii
import hashlib
import json
import uuid

from app.core.errors import INVALID_REQUEST
from app.modules.identity.services.common import ServiceError

_VERSION = 1


def _fingerprint(tenant_id: str) -> str:
    return hashlib.sha256(tenant_id.encode()).hexdigest()


def encode_campaign_cursor(anchor_id: str, tenant_id: str) -> str:
    payload = json.dumps(
        {"v": _VERSION, "anchor": anchor_id, "filters": _fingerprint(tenant_id)},
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    return base64.urlsafe_b64encode(payload).decode().rstrip("=")


def decode_campaign_cursor(cursor: str, tenant_id: str) -> tuple[str, str]:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        raw = base64.b64decode(padded.encode(), altchars=b"-_", validate=True)
        payload = json.loads(raw)
        if payload.get("v") != _VERSION or payload.get("filters") != _fingerprint(tenant_id):
            raise ValueError
        return str(uuid.UUID(payload["anchor"])), payload["filters"]
    except (binascii.Error, ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
        raise ServiceError(INVALID_REQUEST, "cursor 无效", status_code=400) from exc
