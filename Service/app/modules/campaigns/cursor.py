"""Opaque campaign recipient-preview cursor for F11.01-A."""

import base64
import binascii
import hashlib
import json
import uuid

from app.core.errors import INVALID_REQUEST
from app.modules.identity.services.common import ServiceError

_PREVIEW_VERSION = 1


def _recipient_preview_fingerprint(
    *,
    tenant_id: str,
    campaign_id: str,
    config_hash: str,
    contact_id: str | None,
) -> str:
    return hashlib.sha256(
        json.dumps(
            {
                "tenant": tenant_id,
                "campaign": campaign_id,
                "config": config_hash,
                "contact": contact_id,
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()


def encode_recipient_preview_cursor(
    anchor_id: str,
    *,
    tenant_id: str,
    campaign_id: str,
    config_hash: str,
    contact_id: str | None,
) -> str:
    payload = json.dumps(
        {
            "v": _PREVIEW_VERSION,
            "anchor": anchor_id,
            "filters": _recipient_preview_fingerprint(
                tenant_id=tenant_id,
                campaign_id=campaign_id,
                config_hash=config_hash,
                contact_id=contact_id,
            ),
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    return base64.urlsafe_b64encode(payload).decode().rstrip("=")


def decode_recipient_preview_cursor(
    cursor: str,
    *,
    tenant_id: str,
    campaign_id: str,
    config_hash: str,
    contact_id: str | None,
) -> str:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        raw = base64.b64decode(padded.encode(), altchars=b"-_", validate=True)
        payload = json.loads(raw)
        expected = _recipient_preview_fingerprint(
            tenant_id=tenant_id,
            campaign_id=campaign_id,
            config_hash=config_hash,
            contact_id=contact_id,
        )
        if payload.get("v") != _PREVIEW_VERSION or payload.get("filters") != expected:
            raise ValueError
        return str(uuid.UUID(payload["anchor"]))
    except (binascii.Error, ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
        raise ServiceError(INVALID_REQUEST, "cursor 无效", status_code=400) from exc


# --- F11.03 活动报告明细游标：绑定 tenant+campaign+status，锚点 (contact_id, step) ---

_REPORT_VERSION = 1


def _recipient_report_fingerprint(
    *,
    tenant_id: str,
    campaign_id: str,
    status: str | None,
) -> str:
    return hashlib.sha256(
        json.dumps(
            {
                "tenant": tenant_id,
                "campaign": campaign_id,
                "status": status or "",
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()


def encode_recipient_report_cursor(
    contact_id: str,
    step: int,
    *,
    tenant_id: str,
    campaign_id: str,
    status: str | None,
) -> str:
    payload = json.dumps(
        {
            "v": _REPORT_VERSION,
            "anchor": {"contact": contact_id, "step": step},
            "filters": _recipient_report_fingerprint(
                tenant_id=tenant_id,
                campaign_id=campaign_id,
                status=status,
            ),
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    return base64.urlsafe_b64encode(payload).decode().rstrip("=")


def decode_recipient_report_cursor(
    cursor: str,
    *,
    tenant_id: str,
    campaign_id: str,
    status: str | None,
) -> tuple[str, int]:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        raw = base64.b64decode(padded.encode(), altchars=b"-_", validate=True)
        payload = json.loads(raw)
        expected = _recipient_report_fingerprint(
            tenant_id=tenant_id,
            campaign_id=campaign_id,
            status=status,
        )
        if payload.get("v") != _REPORT_VERSION or payload.get("filters") != expected:
            raise ValueError
        anchor = payload["anchor"]
        return str(uuid.UUID(anchor["contact"])), int(anchor["step"])
    except (binascii.Error, ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
        raise ServiceError(INVALID_REQUEST, "cursor 无效", status_code=400) from exc
