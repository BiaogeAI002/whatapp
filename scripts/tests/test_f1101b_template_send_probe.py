import http.client
import json
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

import pytest

from scripts.f1101b_template_send_probe import (
    ProbeConfigurationError,
    build_send_payload,
    run_probe,
)

_TENANT_ID = "11111111-1111-4111-8111-111111111111"
_CONNECTION_ID = "22222222-2222-4222-8222-222222222222"
_APPROVAL_REF = "approval-f11-probe-001"


def _write_arguments(**overrides):
    values = {
        "base_url": "https://provider.invalid",
        "api_key": "probe-secret",
        "instance": "f11-test",
        "test_recipient": "10000000000",
        "template_name": "approved_hello",
        "language": "zh_CN",
        "components": [],
        "allow_provider_write": True,
        "tenant_id": _TENANT_ID,
        "connection_id": _CONNECTION_ID,
        "approval_ref": _APPROVAL_REF,
    }
    values.update(overrides)
    return values


def test_dry_run_builds_safe_payload_without_sending():
    result = run_probe(
        instance="f11-test",
        test_recipient=None,
        template_name="approved_hello",
        language="zh_CN",
        components=[
            {
                "type": "body",
                "parameters": [{"type": "text", "text": "Alice"}],
            }
        ],
        allow_provider_write=False,
    )
    assert result["mode"] == "dry_run"
    assert result["provider_writes_performed"] is False
    assert "Alice" not in str(result)


def test_write_mode_requires_allow_flag():
    with pytest.raises(ProbeConfigurationError, match="allow-provider-write"):
        run_probe(
            instance="f11-test",
            test_recipient="10000000000",
            template_name="approved_hello",
            language="zh_CN",
            components=[],
            allow_provider_write=False,
        )


@pytest.mark.parametrize(
    ("field", "message"),
    [
        ("tenant_id", "tenant ID is required"),
        ("connection_id", "connection ID is required"),
        ("approval_ref", "approval reference is required"),
        ("test_recipient", "controlled test recipient is required"),
        ("base_url", "base URL and API key are required"),
        ("api_key", "base URL and API key are required"),
    ],
)
def test_write_gate_rejects_missing_fields_before_network(
    monkeypatch,
    field,
    message,
):
    def fail_if_network_attempted(*_args, **_kwargs):
        raise AssertionError("network must not be attempted")

    monkeypatch.setattr(urllib.request, "build_opener", fail_if_network_attempted)
    with pytest.raises(ProbeConfigurationError, match=message):
        run_probe(**_write_arguments(**{field: None}))


@pytest.mark.parametrize(
    ("field", "message"),
    [
        ("tenant_id", "tenant ID must be a UUID"),
        ("connection_id", "connection ID must be a UUID"),
        ("test_recipient", "controlled test recipient must be E.164"),
    ],
)
def test_write_gate_rejects_invalid_values_before_network(
    monkeypatch,
    field,
    message,
):
    def fail_if_network_attempted(*_args, **_kwargs):
        raise AssertionError("network must not be attempted")

    monkeypatch.setattr(urllib.request, "build_opener", fail_if_network_attempted)
    with pytest.raises(ProbeConfigurationError, match=message):
        run_probe(**_write_arguments(**{field: "not-valid"}))


def test_payload_uses_name_language_and_components_only():
    assert build_send_payload(
        "approved_hello",
        "zh_CN",
        [{"type": "body", "parameters": []}],
    ) == {
        "name": "approved_hello",
        "language": "zh_CN",
        "components": [{"type": "body", "parameters": []}],
    }


def test_explicit_write_posts_template_and_sanitizes_evidence():
    captured = {}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            captured["path"] = self.path
            captured["api_key"] = self.headers["apikey"]
            length = int(self.headers["Content-Length"])
            captured["body"] = json.loads(self.rfile.read(length))
            data = b'{"key":{"id":"wamid.probe"}}'
            self.send_response(201)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_args):
            return

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        result = run_probe(**_write_arguments(
            base_url=f"http://127.0.0.1:{server.server_port}",
            components=[
                {
                    "type": "body",
                    "parameters": [{"type": "text", "text": "Alice"}],
                }
            ],
        ))
    finally:
        server.shutdown()
    assert captured["path"] == "/message/sendTemplate/f11-test"
    assert captured["api_key"] == "probe-secret"
    assert captured["body"]["number"] == "10000000000"
    assert result["status"] == 201
    assert result["external_message_id_present"] is True
    evidence = json.dumps(result)
    for raw_value in (
        "probe-secret",
        "10000000000",
        "Alice",
        _TENANT_ID,
        _CONNECTION_ID,
        _APPROVAL_REF,
    ):
        assert raw_value not in evidence
    assert result["tenant_sha256_12"]
    assert result["connection_sha256_12"]
    assert result["approval_ref_sha256_12"]


def test_explicit_write_url_encodes_instance_path_segment():
    captured = {}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            captured["path"] = self.path
            length = int(self.headers["Content-Length"])
            self.rfile.read(length)
            data = b'{"key":{"id":"wamid.probe"}}'
            self.send_response(201)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_args):
            return

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        run_probe(**_write_arguments(
            base_url=f"http://127.0.0.1:{server.server_port}",
            instance="tenant/one?mode=write#fragment %",
        ))
    finally:
        server.shutdown()

    assert captured["path"] == (
        "/message/sendTemplate/tenant%2Fone%3Fmode%3Dwrite%23fragment%20%25"
    )


def test_http_error_with_incomplete_read_returns_sanitized_evidence(monkeypatch):
    secret = "probe-secret"
    recipient = "10000000000"
    variable = "Alice"
    raw_response = "raw-provider-body"

    class IncompleteReader:
        def read(self, *_args):
            raise http.client.IncompleteRead(raw_response.encode())

        def close(self):
            return

    error = urllib.error.HTTPError(
        "http://provider.invalid/message/sendTemplate/f11-test",
        502,
        "Bad Gateway",
        hdrs=None,
        fp=IncompleteReader(),
    )

    class FailingOpener:
        def open(self, *_args, **_kwargs):
            raise error

    monkeypatch.setattr(urllib.request, "build_opener", lambda *_args: FailingOpener())

    result = run_probe(**_write_arguments(
        api_key=secret,
        test_recipient=recipient,
        components=[
            {
                "type": "body",
                "parameters": [{"type": "text", "text": variable}],
            }
        ],
    ))

    assert result["mode"] == "provider_write"
    assert result["status"] == 502
    assert result["external_message_id_present"] is False
    assert result["provider_writes_performed"] is True
    evidence = json.dumps(result)
    assert secret not in evidence
    assert recipient not in evidence
    assert variable not in evidence
    assert raw_response not in evidence
    assert _TENANT_ID not in evidence
    assert _CONNECTION_ID not in evidence
    assert _APPROVAL_REF not in evidence
