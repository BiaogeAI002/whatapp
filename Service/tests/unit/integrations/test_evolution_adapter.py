"""Evolution v2.3.7 adapter contract against the observed provider API."""

import json

import httpx
import pytest

from app.integrations.providers.base import (
    ProviderError,
    ProviderMessageEvidence,
    ProviderSendResult,
)
from app.integrations.providers.evolution import EvolutionAdapter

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


def test_send_text_uses_observed_route_and_extracts_external_message_id():
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            201,
            json={
                "key": {
                    "id": "wamid.outbound",
                    "remoteJid": "8613800000000@s.whatsapp.net",
                    "fromMe": True,
                },
                "messageType": "conversation",
                "status": "PENDING",
            },
        )

    result = _adapter(handler).send_text(
        "wa-instance",
        "8613800000000@s.whatsapp.net",
        "hello",
    )

    assert result == ProviderSendResult(
        external_message_id="wamid.outbound",
        status="PENDING",
    )
    assert requests[0].url.path == "/message/sendText/wa-instance"
    assert json.loads(requests[0].content) == {
        "number": "8613800000000@s.whatsapp.net",
        "text": "hello",
    }


def test_send_text_without_external_id_is_not_treated_as_accepted():
    adapter = _adapter(lambda request: httpx.Response(201, json={"status": "PENDING"}))
    with pytest.raises(ProviderError) as exc_info:
        adapter.send_text("wa-instance", "8613800000000", "hello")
    assert exc_info.value.code == "provider_invalid_send_response"


def test_send_text_exposes_http_status_for_definite_rejection():
    adapter = _adapter(lambda request: httpx.Response(400, json={"message": "invalid"}))
    with pytest.raises(ProviderError) as exc_info:
        adapter.send_text("wa-instance", "8613800000000", "hello")
    assert exc_info.value.http_status == 400


def test_fetch_message_evidence_queries_exact_id_and_projects_only_statuses():
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "messages": {
                    "total": 1,
                    "records": [
                        {
                            "key": {
                                "id": "wamid.outbound",
                                "fromMe": True,
                                "remoteJid": "8613800000000@s.whatsapp.net",
                            },
                            "pushName": "Sensitive contact",
                            "message": {"conversation": "sensitive body"},
                            "contextInfo": {"participant": "sensitive@s.whatsapp.net"},
                            "MessageUpdate": [
                                {"status": "SERVER_ACK"},
                                {"status": "DELIVERY_ACK"},
                                {"status": "READ"},
                            ],
                        }
                    ],
                }
            },
        )

    evidence = _adapter(handler).fetch_message_evidence(
        "wa-instance",
        "wamid.outbound",
    )

    assert evidence == ProviderMessageEvidence(
        external_message_id="wamid.outbound",
        statuses=("accepted", "delivered", "read"),
    )
    assert requests[0].url.path == "/chat/findMessages/wa-instance"
    assert json.loads(requests[0].content) == {
        "where": {"key": {"id": "wamid.outbound", "fromMe": True}}
    }
    assert "8613800000000" not in repr(evidence)
    assert "sensitive body" not in repr(evidence)


def test_fetch_message_evidence_returns_none_for_empty_provider_result():
    adapter = _adapter(
        lambda request: httpx.Response(
            200,
            json={
                "messages": {
                    "total": 0,
                    "currentPage": 1,
                    "pages": 0,
                    "records": [],
                }
            },
        )
    )

    assert (
        adapter.fetch_message_evidence("wa-instance", "wamid.unknown") is None
    )


def test_fetch_message_evidence_rejects_empty_or_mismatched_lookup():
    calls = 0

    def mismatched_handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(
            200,
            json={
                "messages": {
                    "total": 1,
                    "records": [
                        {
                            "key": {
                                "id": "wamid.other",
                                "fromMe": True,
                            },
                            "MessageUpdate": [{"status": "READ"}],
                        }
                    ],
                }
            },
        )

    adapter = _adapter(mismatched_handler)
    with pytest.raises(ProviderError) as empty_exc:
        adapter.fetch_message_evidence("wa-instance", "")
    assert empty_exc.value.code == "provider_invalid_lookup"
    assert calls == 0

    with pytest.raises(ProviderError) as mismatch_exc:
        adapter.fetch_message_evidence("wa-instance", "wamid.outbound")
    assert mismatch_exc.value.code == "provider_invalid_response"
