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


def test_write_mode_requires_explicit_recipient_and_flag():
    with pytest.raises(ProbeConfigurationError, match="test recipient"):
        run_probe(
            instance="f11-test",
            test_recipient=None,
            template_name="approved_hello",
            language="zh_CN",
            components=[],
            allow_provider_write=True,
        )
    with pytest.raises(ProbeConfigurationError, match="allow-provider-write"):
        run_probe(
            instance="f11-test",
            test_recipient="10000000000",
            template_name="approved_hello",
            language="zh_CN",
            components=[],
            allow_provider_write=False,
        )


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
        result = run_probe(
            base_url=f"http://127.0.0.1:{server.server_port}",
            api_key="probe-secret",
            instance="f11-test",
            test_recipient="10000000000",
            template_name="approved_hello",
            language="zh_CN",
            components=[
                {
                    "type": "body",
                    "parameters": [{"type": "text", "text": "Alice"}],
                }
            ],
            allow_provider_write=True,
        )
    finally:
        server.shutdown()
    assert captured["path"] == "/message/sendTemplate/f11-test"
    assert captured["api_key"] == "probe-secret"
    assert captured["body"]["number"] == "10000000000"
    assert result["status"] == 201
    assert result["external_message_id_present"] is True
    assert "probe-secret" not in json.dumps(result)
    assert "10000000000" not in json.dumps(result)
    assert "Alice" not in json.dumps(result)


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

    result = run_probe(
        base_url="http://provider.invalid",
        api_key=secret,
        instance="f11-test",
        test_recipient=recipient,
        template_name="approved_hello",
        language="zh_CN",
        components=[
            {
                "type": "body",
                "parameters": [{"type": "text", "text": variable}],
            }
        ],
        allow_provider_write=True,
    )

    assert result["mode"] == "provider_write"
    assert result["status"] == 502
    assert result["external_message_id_present"] is False
    assert result["provider_writes_performed"] is True
    evidence = json.dumps(result)
    assert secret not in evidence
    assert recipient not in evidence
    assert variable not in evidence
    assert raw_response not in evidence
