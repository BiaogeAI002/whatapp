"""Evolution v2.3.7 adapter contract against the observed provider API."""

import json

import httpx
import pytest

from app.integrations.providers.evolution import EvolutionAdapter, ProviderError

_BASE_URL = "http://evolution.test"
_API_KEY = "secret-provider-key"


def _adapter(handler):
    return EvolutionAdapter(
        base_url=_BASE_URL,
        api_key=_API_KEY,
        transport=httpx.MockTransport(handler),
    )


def test_create_session_and_configure_webhook_use_observed_v237_routes():
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/instance/create":
            return httpx.Response(
                201,
                json={"instance": {"instanceName": "wa-connection-1"}},
            )
        if request.url.path == "/webhook/set/wa-connection-1":
            return httpx.Response(201, json={"id": "webhook-1", "enabled": True})
        raise AssertionError(request.url.path)

    adapter = _adapter(handler)
    adapter.create_session("wa-connection-1")
    adapter.configure_webhook(
        "wa-connection-1",
        "https://service.test/api/v1/webhooks/provider/connection-1",
        "webhook-token",
    )

    assert requests[0].headers["apikey"] == _API_KEY
    assert json.loads(requests[0].content) == {
        "instanceName": "wa-connection-1",
        "integration": "WHATSAPP-BAILEYS",
    }
    assert requests[1].headers["apikey"] == _API_KEY
    body = json.loads(requests[1].content)
    assert body["webhook"]["url"].endswith("/webhooks/provider/connection-1")
    assert body["webhook"]["headers"] == {"X-WA-Webhook-Token": "webhook-token"}
    assert "CONNECTION_UPDATE" in body["webhook"]["events"]


def test_fetch_qr_normalizes_data_url_and_status_is_explicit():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/instance/connect/wa-connection-1":
            return httpx.Response(200, json={"base64": "aW1hZ2U=", "count": 1})
        if request.url.path == "/instance/connectionState/wa-connection-1":
            return httpx.Response(200, json={"instance": {"state": "connecting"}})
        raise AssertionError(request.url.path)

    adapter = _adapter(handler)
    assert adapter.fetch_qr("wa-connection-1") == "data:image/png;base64,aW1hZ2U="
    assert adapter.fetch_status("wa-connection-1") == "connecting"


def test_webhook_token_is_checked_and_event_metadata_is_normalized():
    adapter = _adapter(lambda request: httpx.Response(500))
    payload = {
        "event": "connection.update",
        "instance": "wa-connection-1",
        "date_time": "2026-10-22T05:17:58.605Z",
        "apikey": "provider-secret",
        "data": {"state": "open"},
    }

    with pytest.raises(ProviderError, match="invalid webhook token"):
        adapter.verify_webhook(
            headers={"x-wa-webhook-token": "wrong"},
            payload=payload,
            expected_token="expected",
        )

    event = adapter.verify_webhook(
        headers={"x-wa-webhook-token": "expected"},
        payload=payload,
        expected_token="expected",
    )
    assert event.event == "connection.update"
    assert event.provider_event_at.isoformat() == "2026-10-22T05:17:58.605000"
    assert event.payload["apikey"] == "<redacted>"


def test_provider_errors_do_not_echo_api_key():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text=f"upstream rejected {_API_KEY}")

    adapter = _adapter(handler)
    with pytest.raises(ProviderError) as exc_info:
        adapter.create_session("wa-connection-1")
    assert _API_KEY not in str(exc_info.value)
