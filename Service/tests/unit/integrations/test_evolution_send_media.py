"""T04-C T5：Evolution `sendMedia` 请求形状与错误映射。"""

import base64
import json

import httpx
import pytest

from app.integrations.providers.base import ProviderError, ProviderMediaSend
from app.integrations.providers.evolution import (
    MEDIA_SEND_TYPES,
    EvolutionAdapter,
)

_BASE_URL = "http://evolution.test"
_API_KEY = "secret-provider-key"
_PNG = b"\x89PNG\r\n\x1a\nT04C"


def _adapter(handler):
    return EvolutionAdapter(
        base_url=_BASE_URL,
        api_key=_API_KEY,
        transport=httpx.MockTransport(handler),
    )


def _media(**overrides) -> ProviderMediaSend:
    payload = {
        "content": _PNG,
        "filename": "photo.png",
        "mime": "image/png",
        "media_type": "image",
        "caption": "附图",
    }
    payload.update(overrides)
    return ProviderMediaSend(**payload)


def test_send_media_payload_and_error_mapping():
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            201,
            json={"key": {"id": "wamid.media"}, "status": "PENDING"},
        )

    result = _adapter(handler).send_media(
        "wa-instance",
        "8613800000000@s.whatsapp.net",
        _media(),
    )

    assert result.external_message_id == "wamid.media"
    assert result.status == "PENDING"
    assert requests[0].url.path == "/message/sendMedia/wa-instance"
    body = json.loads(requests[0].content)
    assert body["number"] == "8613800000000@s.whatsapp.net"
    assert body["mediatype"] == "image"
    assert body["mimetype"] == "image/png"
    assert body["fileName"] == "photo.png"
    assert body["caption"] == "附图"
    assert base64.b64decode(body["media"]) == _PNG


def test_send_media_definite_rejection_exposes_http_status():
    adapter = _adapter(lambda request: httpx.Response(400, json={"message": "no"}))
    with pytest.raises(ProviderError) as exc_info:
        adapter.send_media("wa-instance", "8613800000000", _media())
    assert exc_info.value.http_status == 400
    assert exc_info.value.code == "provider_request_failed_400"


def test_send_media_server_error_is_not_a_definite_rejection():
    adapter = _adapter(lambda request: httpx.Response(503, json={"message": "down"}))
    with pytest.raises(ProviderError) as exc_info:
        adapter.send_media("wa-instance", "8613800000000", _media())
    assert exc_info.value.http_status == 503


def test_send_media_without_caption_omits_the_field():
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(201, json={"key": {"id": "wamid.media"}})

    _adapter(handler).send_media(
        "wa-instance", "8613800000000", _media(caption=None)
    )
    assert "caption" not in json.loads(requests[0].content)


def test_media_send_types_match_the_observed_provider_enum():
    assert MEDIA_SEND_TYPES == ("image", "document", "video", "audio")


def test_send_media_rejects_unknown_media_type_before_any_request():
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(201, json={"key": {"id": "wamid.media"}})

    adapter = _adapter(handler)
    with pytest.raises(ProviderError) as exc_info:
        adapter.send_media("wa-instance", "8613800000000", _media(media_type="sticker"))
    assert exc_info.value.code == "provider_invalid_send_intent"
    assert requests == []
