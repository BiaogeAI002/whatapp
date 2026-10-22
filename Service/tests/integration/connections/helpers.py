"""Shared API05 integration fixtures for CRUD and lifecycle tests."""

from datetime import datetime

from app.integrations.providers.base import ProviderError, ProviderEvent

ORIGIN = {"Origin": "http://testserver"}


def headers(csrf: str, key: str, **extra: str) -> dict[str, str]:
    return {
        **ORIGIN,
        "X-CSRF-Token": csrf,
        "Idempotency-Key": key,
        **extra,
    }


def configure(client) -> None:
    settings = client.app.state.settings
    object.__setattr__(settings, "evolution_base_url", "http://evolution.test")
    object.__setattr__(settings, "evolution_api_key", "provider-secret")
    object.__setattr__(settings, "evolution_webhook_token", "webhook-secret")
    object.__setattr__(settings, "public_service_base_url", "http://service.test")


class FakeAdapter:
    def __init__(self):
        self.created: list[str] = []
        self.webhooks: list[tuple[str, str, str]] = []
        self.qr_count = 0
        self.revoked: list[str] = []
        self.status = "active"

    def create_session(self, external_id: str) -> None:
        self.created.append(external_id)

    def configure_webhook(
        self, external_id: str, webhook_url: str, webhook_token: str
    ) -> None:
        self.webhooks.append((external_id, webhook_url, webhook_token))

    def fetch_qr(self, external_id: str) -> str:
        self.qr_count += 1
        return f"data:image/png;base64,qr-{self.qr_count}"

    def fetch_status(self, external_id: str) -> str:
        return self.status

    def revoke_session(self, external_id: str) -> None:
        self.revoked.append(external_id)

    def verify_webhook(
        self,
        *,
        headers: dict[str, str],
        payload: dict,
        expected_token: str,
    ) -> ProviderEvent:
        if headers.get("x-wa-webhook-token") != expected_token:
            raise ProviderError("invalid webhook token")
        return ProviderEvent(
            event=payload["event"],
            instance=payload["instance"],
            provider_event_at=datetime(2026, 10, 22, 5, 17, 58),
            payload=payload,
        )


def setup_connection(client, seed_operator, fake: FakeAdapter):
    tenant, csrf = seed_operator(
        codes=(
            "connections.read",
            "connections.create",
            "connections.update",
            "connections.revoke",
        )
    )
    configure(client)
    client.app.state.provider_adapter_factory = lambda settings: fake
    provider = client.post(
        "/api/v1/provider-configs",
        json={"name": "Evolution", "provider": "evolution"},
        headers=headers(csrf, "provider-create-123456"),
    )
    assert provider.status_code == 201, provider.text
    connection = client.post(
        "/api/v1/connections",
        json={
            "name": "Main",
            "provider_config_id": provider.json()["data"]["id"],
        },
        headers=headers(csrf, "connection-create-123456"),
    )
    assert connection.status_code == 201, connection.text
    return tenant, csrf, connection.json()["data"]["id"]
