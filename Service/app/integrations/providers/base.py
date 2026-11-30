"""Provider boundary shared by connection services and tests."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol


class ProviderError(Exception):
    """Safe provider failure; messages never include credentials or payloads."""

    def __init__(self, code: str, *, http_status: int | None = None):
        super().__init__(code)
        self.code = code
        self.http_status = http_status


@dataclass(frozen=True)
class ProviderEvent:
    event: str
    instance: str
    provider_event_at: datetime
    payload: dict[str, Any]


@dataclass(frozen=True)
class ProviderSendResult:
    external_message_id: str
    status: str | None = None


@dataclass(frozen=True)
class ProviderMedia:
    content: bytes = field(repr=False)
    declared_mime: str
    filename: str | None
    provider_media_type: str


@dataclass(frozen=True)
class ProviderMediaSend:
    content: bytes = field(repr=False)
    filename: str
    mime: str
    media_type: str  # image | document
    caption: str | None = None


@dataclass(frozen=True)
class ProviderTemplateSend:
    """有序类型化文本参数；模板标识是 provider 的 name+locale，不是本地 UUID。"""

    external_id: str
    name: str
    locale: str
    parameters: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class ProviderMessageEvidence:
    external_message_id: str
    statuses: tuple[str, ...]


class ProviderAdapter(Protocol):
    def create_session(self, external_id: str) -> None: ...

    def configure_webhook(
        self, external_id: str, webhook_url: str, webhook_token: str
    ) -> None: ...

    def fetch_qr(self, external_id: str) -> str | None: ...

    def fetch_status(self, external_id: str) -> str: ...

    def revoke_session(self, external_id: str) -> None: ...

    def delete_instance(self, external_id: str) -> bool: ...

    def send_text(
        self,
        external_id: str,
        recipient: str,
        text: str,
    ) -> ProviderSendResult: ...

    def send_media(
        self,
        external_id: str,
        recipient: str,
        media: ProviderMediaSend,
    ) -> ProviderSendResult: ...

    def send_template(
        self,
        external_id: str,
        recipient: str,
        template: ProviderTemplateSend,
    ) -> ProviderSendResult: ...

    def fetch_inbound_media(
        self,
        external_id: str,
        provider_message_id: str,
        *,
        max_bytes: int,
    ) -> ProviderMedia: ...

    def fetch_message_evidence(
        self,
        external_id: str,
        external_message_id: str,
    ) -> ProviderMessageEvidence | None: ...

    def verify_webhook(
        self,
        *,
        headers: dict[str, str],
        payload: dict[str, Any],
        expected_token: str,
    ) -> ProviderEvent: ...
