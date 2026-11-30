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
        "nested": [{"code": "provider-secret"}],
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
    assert event.payload["nested"] == [{"code": "<redacted>"}]


def test_webhook_redacts_provider_media_locators_and_thumbnail():
    adapter = _adapter(lambda request: httpx.Response(500))
    payload = {
        "event": "messages.upsert",
        "instance": "wa-connection-1",
        "date_time": "2026-10-22T05:17:58.605Z",
        "data": {
            "key": {"id": "wamid.image-1"},
            "message": {
                "imageMessage": {
                    "url": "https://mmg.whatsapp.net/v/t62/secret",
                    "directPath": "/v/t62.7118-24/secret",
                    "mediaKey": "media-key-secret",
                    "jpegThumbnail": "thumbnail-base64-secret",
                    "fileSha256": "file-sha256-secret",
                    "mimetype": "image/jpeg",
                    "caption": "现场照片",
                }
            },
        },
    }

    event = adapter.verify_webhook(
        headers={"x-wa-webhook-token": "expected"},
        payload=payload,
        expected_token="expected",
    )

    image = event.payload["data"]["message"]["imageMessage"]
    for field in (
        "url",
        "directPath",
        "mediaKey",
        "jpegThumbnail",
        "fileSha256",
    ):
        assert image[field] == "<redacted>"
    assert image["mimetype"] == "image/jpeg"
    assert image["caption"] == "现场照片"
    serialized = json.dumps(event.payload, ensure_ascii=False)
    for secret in (
        "mmg.whatsapp.net",
        "t62.7118-24",
        "media-key-secret",
        "thumbnail-base64-secret",
        "file-sha256-secret",
    ):
        assert secret not in serialized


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


def test_adapter_wraps_transport_and_invalid_json_failures():
    def transport_error(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("offline", request=request)

    with pytest.raises(ProviderError) as transport_exc:
        _adapter(transport_error).create_session("wa-instance")
    assert transport_exc.value.code == "provider_unavailable"

    with pytest.raises(ProviderError) as json_exc:
        _adapter(lambda request: httpx.Response(200, text="not-json")).create_session(
            "wa-instance"
        )
    assert json_exc.value.code == "provider_invalid_response"

    with pytest.raises(ProviderError) as shape_exc:
        _adapter(lambda request: httpx.Response(200, json=[])).create_session(
            "wa-instance"
        )
    assert shape_exc.value.code == "provider_invalid_response"


def test_qr_status_revoke_and_non_string_send_status_branches():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/instance/connect/wa-instance":
            return httpx.Response(200, json={})
        if request.url.path == "/instance/connectionState/wa-instance":
            return httpx.Response(200, json={"instance": {"state": ""}})
        if request.url.path == "/instance/logout/wa-instance":
            return httpx.Response(200, json={"status": "SUCCESS"})
        if request.url.path == "/message/sendText/wa-instance":
            return httpx.Response(
                201,
                json={"key": {"id": "wamid.outbound"}, "status": 123},
            )
        raise AssertionError(request.url.path)

    adapter = _adapter(handler)
    assert adapter.fetch_qr("wa-instance") is None
    with pytest.raises(ProviderError) as status_exc:
        adapter.fetch_status("wa-instance")
    assert status_exc.value.code == "provider_invalid_status"

    adapter.revoke_session("wa-instance")
    assert adapter.send_text("wa-instance", "8613800000000", "hello") == (
        ProviderSendResult(external_message_id="wamid.outbound", status=None)
    )
    adapter.close()


@pytest.mark.parametrize(
    "response_payload",
    [
        {"messages": {}},
        {
            "messages": {
                "records": [
                    {"key": {"id": "wamid.outbound", "fromMe": True}},
                    {"key": {"id": "wamid.outbound", "fromMe": True}},
                ]
            }
        },
        {"messages": {"records": ["not-a-record"]}},
        {
            "messages": {
                "records": [
                    {
                        "key": {"id": "wamid.outbound", "fromMe": True},
                        "MessageUpdate": {"status": "READ"},
                    }
                ]
            }
        },
    ],
)
def test_fetch_message_evidence_rejects_invalid_response_shapes(response_payload):
    adapter = _adapter(lambda request: httpx.Response(200, json=response_payload))
    with pytest.raises(ProviderError) as exc_info:
        adapter.fetch_message_evidence("wa-instance", "wamid.outbound")
    assert exc_info.value.code == "provider_invalid_response"


def test_fetch_message_evidence_ignores_non_string_unknown_and_duplicate_statuses():
    adapter = _adapter(
        lambda request: httpx.Response(
            200,
            json={
                "messages": {
                    "records": [
                        {
                            "key": {"id": "wamid.outbound", "fromMe": True},
                            "MessageUpdate": [
                                "not-an-update",
                                {"status": 4},
                                {"status": "UNRECOGNIZED"},
                                {"status": "DELIVERY_ACK"},
                                {"status": "DELIVERY_ACK"},
                            ],
                        }
                    ]
                }
            },
        )
    )

    assert adapter.fetch_message_evidence(
        "wa-instance",
        "wamid.outbound",
    ) == ProviderMessageEvidence(
        external_message_id="wamid.outbound",
        statuses=("delivered",),
    )


@pytest.mark.parametrize(
    "payload",
    [
        {"instance": "wa-instance", "date_time": "2026-10-22T05:17:58Z"},
        {"event": "messages.upsert", "date_time": "2026-10-22T05:17:58Z"},
        {"event": "messages.upsert", "instance": "wa-instance"},
        {
            "event": "messages.upsert",
            "instance": "wa-instance",
            "date_time": "not-a-date",
        },
    ],
)
def test_webhook_validation_rejects_missing_or_invalid_fields(payload):
    adapter = _adapter(lambda request: httpx.Response(500))
    with pytest.raises(ProviderError):
        adapter.verify_webhook(
            headers={"x-wa-webhook-token": "expected"},
            payload=payload,
            expected_token="expected",
        )


def test_fetch_inbound_media_uses_exact_message_id_and_decodes_bytes():
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "mediaType": "imageMessage",
                "mimetype": "image/jpeg",
                "fileName": "photo.jpg",
                "base64": "aW1hZ2UtYnl0ZXM=",
            },
        )

    media = _adapter(handler).fetch_inbound_media(
        "wa-instance",
        "wamid.image-1",
        max_bytes=1024,
    )

    assert media.content == b"image-bytes"
    assert media.declared_mime == "image/jpeg"
    assert media.filename == "photo.jpg"
    assert media.provider_media_type == "imageMessage"
    assert requests[0].url.path == "/chat/getBase64FromMediaMessage/wa-instance"
    assert json.loads(requests[0].content) == {
        "message": {"key": {"id": "wamid.image-1"}}
    }
    assert "aW1hZ2UtYnl0ZXM=" not in repr(media)
    assert "image-bytes" not in repr(media)


class _UnreadableResponseStream(httpx.SyncByteStream):
    def __iter__(self):
        raise AssertionError("oversized response body must not be read")

    def close(self):
        pass


def test_fetch_inbound_media_rejects_oversized_body_before_reading_it():
    adapter = _adapter(
        lambda request: httpx.Response(
            200,
            headers={"Content-Length": str(1024 * 1024)},
            stream=_UnreadableResponseStream(),
        )
    )
    with pytest.raises(ProviderError) as exc_info:
        adapter.fetch_inbound_media(
            "wa-instance",
            "wamid.image-1",
            max_bytes=1,
        )
    assert exc_info.value.code == "provider_media_too_large"


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"mimetype": "image/jpeg"},
        {"base64": "", "mimetype": "image/jpeg"},
        {"base64": "not-base64!", "mimetype": "image/jpeg"},
    ],
)
def test_fetch_inbound_media_rejects_invalid_payload(payload):
    adapter = _adapter(lambda request: httpx.Response(200, json=payload))
    with pytest.raises(ProviderError):
        adapter.fetch_inbound_media(
            "wa-instance",
            "wamid.image-1",
            max_bytes=1024,
        )


def test_fetch_inbound_media_rejects_bytes_above_limit_before_returning_them():
    adapter = _adapter(
        lambda request: httpx.Response(
            200,
            json={
                "base64": "YWI=",
                "mimetype": "text/plain",
                "mediaType": "documentMessage",
            },
        )
    )
    with pytest.raises(ProviderError) as exc_info:
        adapter.fetch_inbound_media(
            "wa-instance",
            "wamid.document-1",
            max_bytes=1,
        )
    assert exc_info.value.code == "provider_media_too_large"


def test_fetch_inbound_media_refuses_empty_exact_id_without_http():
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json={})

    with pytest.raises(ProviderError) as exc_info:
        _adapter(handler).fetch_inbound_media(
            "wa-instance",
            "",
            max_bytes=1024,
        )
    assert exc_info.value.code == "provider_invalid_lookup"
    assert calls == 0


def test_delete_instance_requires_explicit_provider_confirmation():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "DELETE"
        assert request.url.path == "/instance/delete/wa-instance"
        return httpx.Response(200, json={"status": "success"})

    adapter = _adapter(handler)
    assert adapter.delete_instance("wa-instance") is True
    adapter.close()


def test_delete_instance_ambiguous_2xx_is_not_a_confirmation():
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={})

    adapter = _adapter(handler)
    assert adapter.delete_instance("wa-instance") is False
    adapter.close()


@pytest.mark.parametrize("status", [400, 404, 429, 500, 503])
def test_delete_instance_http_failures_raise_with_status(status):
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json={"message": "nope"})

    adapter = _adapter(handler)
    with pytest.raises(ProviderError) as raised:
        adapter.delete_instance("wa-instance")
    assert raised.value.http_status == status
    adapter.close()
