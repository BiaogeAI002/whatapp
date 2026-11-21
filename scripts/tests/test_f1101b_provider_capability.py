import json
import socket
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

from scripts.f1101b_provider_capability import probe_provider

_DROP_CONNECTION = object()


@contextmanager
def _serve(payloads):
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            requests.append((self.command, self.path, self.headers.get("apikey")))
            body = payloads.get(self.path)
            if body is None:
                self.send_response(404)
                self.end_headers()
                return
            if body is _DROP_CONNECTION:
                self.close_connection = True
                self.connection.shutdown(socket.SHUT_RDWR)
                return
            data = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(200)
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
        yield server, requests
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_probe_uses_only_read_endpoints_and_sanitizes_evidence():
    secret = "provider-secret"
    raw_connection_marker = "raw-connection-payload"
    raw_template_marker = "raw-template-payload"
    instance = "template-instance"
    with _serve(
        {
            f"/instance/connectionState/{instance}": {
                "instance": {"state": "open"},
                "raw": raw_connection_marker,
            },
            f"/template/find/{instance}": {
                "error": "Method not available in the Baileys service",
                "raw": raw_template_marker,
            },
        }
    ) as (server, requests):
        result = probe_provider(
            f"http://127.0.0.1:{server.server_port}",
            secret,
            instance,
        )

    assert requests == [
        ("GET", f"/instance/connectionState/{instance}", secret),
        ("GET", f"/template/find/{instance}", secret),
    ]
    assert result == {
        "instance": instance,
        "connection_state": "open",
        "connection_state_status": 200,
        "template_read_status": 200,
        "template_read": "unsupported",
        "template_send": "unverified",
        "integration": "unknown",
        "provider_writes_performed": False,
    }
    evidence = json.dumps(result)
    assert secret not in evidence
    assert raw_connection_marker not in evidence
    assert raw_template_marker not in evidence


def test_probe_sanitizes_transport_failure():
    secret = "transport-secret"
    instance = "transport-instance"
    with _serve(
        {
            f"/instance/connectionState/{instance}": _DROP_CONNECTION,
            f"/template/find/{instance}": _DROP_CONNECTION,
        }
    ) as (server, requests):
        result = probe_provider(
            f"http://127.0.0.1:{server.server_port}",
            secret,
            instance,
        )

    assert [request[:2] for request in requests] == [
        ("GET", f"/instance/connectionState/{instance}"),
        ("GET", f"/template/find/{instance}"),
    ]
    assert result == {
        "instance": instance,
        "connection_state": None,
        "connection_state_status": 0,
        "template_read_status": 0,
        "template_read": "unverified",
        "template_send": "unverified",
        "integration": "unknown",
        "provider_writes_performed": False,
    }
    assert secret not in json.dumps(result)


def test_probe_marks_non_json_200_as_unverified():
    secret = "malformed-secret"
    raw_template_marker = "raw-non-json-template"
    instance = "malformed-instance"
    with _serve(
        {
            f"/instance/connectionState/{instance}": {
                "instance": {"state": "open"},
            },
            f"/template/find/{instance}": (
                f"<html>{raw_template_marker}</html>".encode()
            ),
        }
    ) as (server, _requests):
        result = probe_provider(
            f"http://127.0.0.1:{server.server_port}",
            secret,
            instance,
        )

    assert result == {
        "instance": instance,
        "connection_state": "open",
        "connection_state_status": 200,
        "template_read_status": 200,
        "template_read": "unverified",
        "template_send": "unverified",
        "integration": "unknown",
        "provider_writes_performed": False,
    }
    evidence = json.dumps(result)
    assert secret not in evidence
    assert raw_template_marker not in evidence


def test_probe_url_encodes_reserved_instance_characters():
    instance = "tenant/one?mode=write#fragment %"
    encoded_instance = "tenant%2Fone%3Fmode%3Dwrite%23fragment%20%25"
    with _serve(
        {
            f"/instance/connectionState/{encoded_instance}": {
                "instance": {"state": "open"},
            },
            f"/template/find/{encoded_instance}": {"data": []},
        }
    ) as (server, requests):
        result = probe_provider(
            f"http://127.0.0.1:{server.server_port}",
            "encoding-secret",
            instance,
        )

    assert result["instance"] == instance
    assert result["template_read"] == "available"
    assert [request[:2] for request in requests] == [
        ("GET", f"/instance/connectionState/{encoded_instance}"),
        ("GET", f"/template/find/{encoded_instance}"),
    ]
