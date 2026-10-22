"""Provider boundary shared by connection services and tests."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol


class ProviderError(Exception):
    """Safe provider failure; messages never include credentials or payloads."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class ProviderEvent:
    event: str
    instance: str
    provider_event_at: datetime
    payload: dict[str, Any]


class ProviderAdapter(Protocol):
    def create_session(self, external_id: str) -> None: ...

    def configure_webhook(
        self, external_id: str, webhook_url: str, webhook_token: str
    ) -> None: ...

    def fetch_qr(self, external_id: str) -> str | None: ...

    def fetch_status(self, external_id: str) -> str: ...

    def revoke_session(self, external_id: str) -> None: ...

    def verify_webhook(
        self,
        *,
        headers: dict[str, str],
        payload: dict[str, Any],
        expected_token: str,
    ) -> ProviderEvent: ...
