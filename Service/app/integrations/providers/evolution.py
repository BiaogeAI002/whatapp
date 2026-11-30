"""Evolution API v2.3.7 adapter pinned by DEC04 Phase A evidence."""

import base64
import binascii
import hmac
import json
from datetime import datetime
from typing import Any

import httpx

from app.integrations.providers.base import (
    ProviderError,
    ProviderEvent,
    ProviderMedia,
    ProviderMediaSend,
    ProviderMessageEvidence,
    ProviderSendResult,
    ProviderTemplateSend,
)

_WEBHOOK_EVENTS = [
    "INSTANCE_CREATE",
    "QRCODE_UPDATED",
    "CONNECTION_UPDATE",
    "MESSAGES_UPSERT",
    "MESSAGES_UPDATE",
    "SEND_MESSAGE",
    "SEND_MESSAGE_UPDATE",
    "LOGOUT_INSTANCE",
    "STATUS_INSTANCE",
]
# Provider media locators also act as fetch credentials; never persist them in
# the Inbox, logs, or DTOs. Keep mimetype/caption available for normalization.
_REDACTED_KEYS = {
    "apikey",
    "authorization",
    "base64",
    "code",
    "directpath",
    "filesha256",
    "jpegthumbnail",
    "mediakey",
    "pairingcode",
    "qrcode",
    "url",
}
_MAX_MEDIA_RESPONSE_OVERHEAD = 64 * 1024
# Evolution v2.3.7 `POST /message/sendMedia/{instance}` 的 mediatype 闭集：
# 实测 2026-11-25，非法值返回 400 `mediatype is not one of enum values:
# image,document,video,audio`；本适配器目前只产出 image/document。
# 来源 evidence/t04c-probe/2026-11-25-sendmedia-endpoint-presence.md。
MEDIA_SEND_TYPES = ("image", "document", "video", "audio")
_MESSAGE_EVIDENCE_STATUS = {
    "PENDING": "accepted",
    "SERVER_ACK": "accepted",
    "1": "accepted",
    "2": "accepted",
    "DELIVERY_ACK": "delivered",
    "3": "delivered",
    "READ": "read",
    "PLAYED": "read",
    "4": "read",
    "ERROR": "failed",
    "FAILED": "failed",
    "0": "failed",
}


def _redact(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: "<redacted>" if key.lower() in _REDACTED_KEYS else _redact(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_redact(item) for item in value]
    return value


_DELETE_SUCCESS_STATUS = {"success", "deleted", "ok", "done"}


def _explicit_delete_success(value: dict[str, Any]) -> bool:
    """只认响应里显式声明的成功；空响应或含糊 200 一律不算。"""

    if value.get("deleted") is True:
        return True
    status = value.get("status")
    if isinstance(status, bool):
        return status
    if isinstance(status, str) and status.strip().lower() in _DELETE_SUCCESS_STATUS:
        return True
    return False


class EvolutionAdapter:
    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        transport: httpx.BaseTransport | None = None,
        timeout_seconds: float = 10.0,
    ) -> None:
        self._client = httpx.Client(
            base_url=base_url.rstrip("/"),
            headers={"apikey": api_key},
            transport=transport,
            timeout=timeout_seconds,
        )

    def close(self) -> None:
        self._client.close()

    def _request(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        try:
            response = self._client.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            raise ProviderError("provider_unavailable") from exc
        if response.status_code >= 400:
            raise ProviderError(
                f"provider_request_failed_{response.status_code}",
                http_status=response.status_code,
            )
        try:
            value = response.json()
        except ValueError as exc:
            raise ProviderError("provider_invalid_response") from exc
        if not isinstance(value, dict):
            raise ProviderError("provider_invalid_response")
        return value

    def create_session(self, external_id: str) -> None:
        self._request(
            "POST",
            "/instance/create",
            json={
                "instanceName": external_id,
                "integration": "WHATSAPP-BAILEYS",
            },
        )

    def configure_webhook(
        self, external_id: str, webhook_url: str, webhook_token: str
    ) -> None:
        self._request(
            "POST",
            f"/webhook/set/{external_id}",
            json={
                "webhook": {
                    "enabled": True,
                    "url": webhook_url,
                    "headers": {"X-WA-Webhook-Token": webhook_token},
                    "byEvents": False,
                    "base64": False,
                    "events": _WEBHOOK_EVENTS,
                }
            },
        )

    def fetch_qr(self, external_id: str) -> str | None:
        response = self._request("GET", f"/instance/connect/{external_id}")
        base64_value = response.get("base64")
        if not isinstance(base64_value, str) or not base64_value:
            return None
        if base64_value.startswith("data:"):
            return base64_value
        return f"data:image/png;base64,{base64_value}"

    def fetch_status(self, external_id: str) -> str:
        response = self._request("GET", f"/instance/connectionState/{external_id}")
        instance = response.get("instance")
        state = instance.get("state") if isinstance(instance, dict) else None
        if not isinstance(state, str) or not state:
            raise ProviderError("provider_invalid_status")
        return state

    def revoke_session(self, external_id: str) -> None:
        self._request("DELETE", f"/instance/logout/{external_id}")

    def delete_instance(self, external_id: str) -> bool:
        """Delete the provider instance; True only on explicit provider confirmation.

        上游删除语义未核实（DEC04/DEC12）：本方法只在
        `capabilities.remote_delete == "supported"` 时被调用。2xx 且响应显式声明
        成功才返回 True；2xx 无成功声明返回 False（调用方记 unknown）。
        """
        value = self._request("DELETE", f"/instance/delete/{external_id}")
        return _explicit_delete_success(value)

    def send_text(
        self,
        external_id: str,
        recipient: str,
        text: str,
    ) -> ProviderSendResult:
        response = self._request(
            "POST",
            f"/message/sendText/{external_id}",
            json={"number": recipient, "text": text},
        )
        key = response.get("key")
        message_id = key.get("id") if isinstance(key, dict) else None
        status = response.get("status")
        if not isinstance(message_id, str) or not message_id:
            raise ProviderError("provider_invalid_send_response")
        return ProviderSendResult(
            external_message_id=message_id,
            status=status if isinstance(status, str) else None,
        )

    def send_media(
        self,
        external_id: str,
        recipient: str,
        media: ProviderMediaSend,
    ) -> ProviderSendResult:
        if not external_id or not recipient or not media.content:
            raise ProviderError("provider_invalid_send_intent")
        if media.media_type not in MEDIA_SEND_TYPES:
            raise ProviderError("provider_invalid_send_intent")
        payload: dict[str, Any] = {
            "number": recipient,
            "mediatype": media.media_type,
            "mimetype": media.mime,
            "fileName": media.filename,
            "media": base64.b64encode(media.content).decode(),
        }
        if media.caption:
            payload["caption"] = media.caption
        response = self._request(
            "POST",
            f"/message/sendMedia/{external_id}",
            json=payload,
        )
        key = response.get("key")
        message_id = key.get("id") if isinstance(key, dict) else None
        status = response.get("status")
        if not isinstance(message_id, str) or not message_id:
            raise ProviderError("provider_invalid_send_response")
        return ProviderSendResult(
            external_message_id=message_id,
            status=status if isinstance(status, str) else None,
        )

    def send_template(
        self,
        external_id: str,
        recipient: str,
        template: ProviderTemplateSend,
    ) -> ProviderSendResult:
        # v2.3.7 首发实例是 WHATSAPP-BAILEYS，模板发送只有 Business loader 可用，
        # 实测 unsupported；本适配器必须明确不支持，绝不返回 mock 成功。
        raise ProviderError("provider_capability_unsupported")

    def fetch_inbound_media(
        self,
        external_id: str,
        provider_message_id: str,
        *,
        max_bytes: int,
    ) -> ProviderMedia:
        if not external_id or not provider_message_id or max_bytes <= 0:
            raise ProviderError("provider_invalid_lookup")
        max_encoded = ((max_bytes + 2) // 3) * 4
        max_response_bytes = max_encoded + _MAX_MEDIA_RESPONSE_OVERHEAD
        body = bytearray()
        try:
            # 媒体响应包含接近 10 MiB 的 base64；先检查声明长度，再按块累积
            # 实际字节，超限时在 JSON/base64 解码前终止，避免无界响应占满内存。
            with self._client.stream(
                "POST",
                f"/chat/getBase64FromMediaMessage/{external_id}",
                json={"message": {"key": {"id": provider_message_id}}},
            ) as response:
                if response.status_code >= 400:
                    raise ProviderError(
                        f"provider_request_failed_{response.status_code}",
                        http_status=response.status_code,
                    )
                declared_length = response.headers.get("content-length")
                if (
                    declared_length is not None
                    and declared_length.isdigit()
                    and int(declared_length) > max_response_bytes
                ):
                    raise ProviderError("provider_media_too_large")
                for chunk in response.iter_bytes():
                    if len(body) + len(chunk) > max_response_bytes:
                        raise ProviderError("provider_media_too_large")
                    body.extend(chunk)
        except ProviderError:
            raise
        except httpx.HTTPError as exc:
            raise ProviderError("provider_unavailable") from exc
        try:
            response = json.loads(body)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ProviderError("provider_invalid_response") from exc
        if not isinstance(response, dict):
            raise ProviderError("provider_invalid_response")
        encoded = response.get("base64")
        declared_mime = response.get("mimetype")
        filename = response.get("fileName")
        media_type = response.get("mediaType")
        if not isinstance(encoded, str) or not encoded:
            raise ProviderError("provider_invalid_response")
        if not isinstance(declared_mime, str) or not declared_mime:
            raise ProviderError("provider_invalid_response")
        if not isinstance(media_type, str) or not media_type:
            raise ProviderError("provider_invalid_response")
        if filename is not None and not isinstance(filename, str):
            raise ProviderError("provider_invalid_response")
        if len(encoded) > max_encoded:
            raise ProviderError("provider_media_too_large")
        try:
            content = base64.b64decode(encoded, validate=True)
        except (ValueError, binascii.Error) as exc:
            raise ProviderError("provider_invalid_media") from exc
        if not content or len(content) > max_bytes:
            raise ProviderError("provider_media_too_large")
        normalized_mime = declared_mime.strip().lower()
        if (
            not normalized_mime
            or len(normalized_mime) > 100
            or any(ord(char) < 32 for char in normalized_mime)
        ):
            raise ProviderError("provider_invalid_response")
        return ProviderMedia(
            content=content,
            declared_mime=normalized_mime,
            filename=filename,
            provider_media_type=media_type,
        )

    def fetch_message_evidence(
        self,
        external_id: str,
        external_message_id: str,
    ) -> ProviderMessageEvidence | None:
        """按精确外部消息 ID 读取回执状态，并丢弃供应商响应中的正文与联系人字段。"""

        if not external_id or not external_message_id:
            raise ProviderError("provider_invalid_lookup")
        response = self._request(
            "POST",
            f"/chat/findMessages/{external_id}",
            json={
                "where": {
                    "key": {
                        "id": external_message_id,
                        "fromMe": True,
                    }
                }
            },
        )
        messages = response.get("messages")
        records = messages.get("records") if isinstance(messages, dict) else None
        if not isinstance(records, list):
            raise ProviderError("provider_invalid_response")
        if not records:
            return None
        if len(records) != 1 or not isinstance(records[0], dict):
            raise ProviderError("provider_invalid_response")

        record = records[0]
        key = record.get("key")
        if (
            not isinstance(key, dict)
            or key.get("id") != external_message_id
            or key.get("fromMe") is not True
        ):
            raise ProviderError("provider_invalid_response")

        updates = record.get("MessageUpdate")
        if updates is None:
            updates = []
        if not isinstance(updates, list):
            raise ProviderError("provider_invalid_response")
        statuses: list[str] = []
        for update in updates:
            raw_status = update.get("status") if isinstance(update, dict) else None
            if not isinstance(raw_status, str):
                continue
            normalized = _MESSAGE_EVIDENCE_STATUS.get(raw_status.strip().upper())
            if normalized is not None and normalized not in statuses:
                statuses.append(normalized)
        return ProviderMessageEvidence(
            external_message_id=external_message_id,
            statuses=tuple(statuses),
        )

    def verify_webhook(
        self,
        *,
        headers: dict[str, str],
        payload: dict[str, Any],
        expected_token: str,
    ) -> ProviderEvent:
        provided = headers.get("x-wa-webhook-token", "")
        if not hmac.compare_digest(provided, expected_token):
            raise ProviderError("invalid webhook token")
        event = payload.get("event")
        instance = payload.get("instance")
        event_at = payload.get("date_time")
        if not isinstance(event, str) or not event:
            raise ProviderError("invalid webhook payload")
        if not isinstance(instance, str) or not instance:
            raise ProviderError("invalid webhook payload")
        if not isinstance(event_at, str) or not event_at:
            raise ProviderError("invalid webhook payload")
        try:
            timestamp = datetime.fromisoformat(event_at.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ProviderError("invalid webhook timestamp") from exc
        return ProviderEvent(
            event=event,
            instance=instance,
            provider_event_at=timestamp.replace(tzinfo=None),
            payload=_redact(payload),
        )
