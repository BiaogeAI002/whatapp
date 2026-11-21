import json
import socket
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

import pytest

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
    business_id = "business-secret"
    raw_connection_marker = "raw-connection-payload"
    raw_template_marker = "raw-template-payload"
    instance = "template-instance"
    with _serve(
        {
            "/instance/fetchInstances": [
                {
                    "instance": {
                        "instanceName": f"{instance}-backup",
                        "integration": "WHATSAPP-BAILEYS",
                        "businessId": "decoy-business-id",
                    }
                },
                {
                    "instance": {
                        "instanceName": instance,
                        "integration": "WHATSAPP-BUSINESS",
                        "businessId": business_id,
                    }
                },
            ],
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
        ("GET", "/instance/fetchInstances", secret),
        ("GET", f"/instance/connectionState/{instance}", secret),
        ("GET", f"/template/find/{instance}", secret),
    ]
    assert result == {
        "instance": instance,
        "instance_fetch_status": 200,
        "connection_state": "open",
        "connection_state_status": 200,
        "template_read_status": 200,
        "template_read": "unsupported",
        "template_send": "unverified",
        "integration": "WHATSAPP-BUSINESS",
        "business_id_present": True,
        "provider_writes_performed": False,
    }
    evidence = json.dumps(result)
    assert secret not in evidence
    assert business_id not in evidence
    assert "decoy-business-id" not in evidence
    assert raw_connection_marker not in evidence
    assert raw_template_marker not in evidence


def test_probe_extracts_top_level_instance_records():
    secret = "top-level-secret"
    business_id = "top-level-business-secret"
    instance = "wave2-business-instance"
    with _serve(
        {
            "/instance/fetchInstances": [
                {
                    "name": f"{instance}-backup",
                    "integration": "WHATSAPP-BAILEYS",
                    "businessId": "decoy-top-level-business-id",
                },
                {
                    "name": instance,
                    "integration": "WHATSAPP-BUSINESS",
                    "businessId": business_id,
                },
            ],
            f"/instance/connectionState/{instance}": {
                "instance": {"state": "open"},
            },
            f"/template/find/{instance}": {"data": []},
        }
    ) as (server, _requests):
        result = probe_provider(
            f"http://127.0.0.1:{server.server_port}",
            secret,
            instance,
        )

    assert result["integration"] == "WHATSAPP-BUSINESS"
    assert result["business_id_present"] is True
    evidence = json.dumps(result)
    assert secret not in evidence
    assert business_id not in evidence
    assert "decoy-top-level-business-id" not in evidence


def test_probe_sanitizes_transport_failure():
    secret = "transport-secret"
    instance = "transport-instance"
    with _serve(
        {
            "/instance/fetchInstances": _DROP_CONNECTION,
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
        ("GET", "/instance/fetchInstances"),
        ("GET", f"/instance/connectionState/{instance}"),
        ("GET", f"/template/find/{instance}"),
    ]
    assert result == {
        "instance": instance,
        "instance_fetch_status": 0,
        "connection_state": None,
        "connection_state_status": 0,
        "template_read_status": 0,
        "template_read": "unverified",
        "template_send": "unverified",
        "integration": None,
        "business_id_present": None,
        "provider_writes_performed": False,
    }
    assert secret not in json.dumps(result)


def test_probe_marks_non_json_200_as_unverified():
    secret = "malformed-secret"
    raw_template_marker = "raw-non-json-template"
    instance = "malformed-instance"
    with _serve(
        {
            "/instance/fetchInstances": [
                {
                    "instance": {
                        "instanceName": instance,
                        "integration": "WHATSAPP-BAILEYS",
                        "businessId": None,
                    }
                }
            ],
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
        "instance_fetch_status": 200,
        "connection_state": "open",
        "connection_state_status": 200,
        "template_read_status": 200,
        "template_read": "unverified",
        "template_send": "unverified",
        "integration": "WHATSAPP-BAILEYS",
        "business_id_present": False,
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
            "/instance/fetchInstances": [
                {
                    "instance": {
                        "instanceName": instance,
                        "integration": "WHATSAPP-BAILEYS",
                    }
                }
            ],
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
        ("GET", "/instance/fetchInstances"),
        ("GET", f"/instance/connectionState/{encoded_instance}"),
        ("GET", f"/template/find/{encoded_instance}"),
    ]


def test_ambiguous_template_object_is_unverified():
    instance = "ambiguous-template-instance"
    with _serve(
        {
            "/instance/fetchInstances": [
                {
                    "instance": {
                        "instanceName": instance,
                        "integration": "WHATSAPP-BUSINESS",
                        "businessId": "business-id",
                    }
                }
            ],
            f"/instance/connectionState/{instance}": {
                "instance": {"state": "open"},
            },
            f"/template/find/{instance}": {
                "templates": [],
                "status": "success",
            },
        }
    ) as (server, _requests):
        result = probe_provider(
            f"http://127.0.0.1:{server.server_port}",
            "ambiguous-secret",
            instance,
        )

    assert result["template_read_status"] == 200
    assert result["template_read"] == "unverified"


@pytest.mark.parametrize(
    "template_payload",
    [
        [],
        {"data": [{"name": "approved_hello"}]},
    ],
)
def test_template_read_accepts_expected_list_shapes(template_payload):
    instance = "template-list-instance"
    with _serve(
        {
            "/instance/fetchInstances": [
                {
                    "instance": {
                        "instanceName": instance,
                        "integration": "WHATSAPP-BUSINESS",
                        "businessId": "business-id",
                    }
                }
            ],
            f"/instance/connectionState/{instance}": {
                "instance": {"state": "open"},
            },
            f"/template/find/{instance}": template_payload,
        }
    ) as (server, _requests):
        result = probe_provider(
            f"http://127.0.0.1:{server.server_port}",
            "list-secret",
            instance,
        )

    assert result["template_read"] == "available"
