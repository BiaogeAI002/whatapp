import json
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

from scripts.f1101b_provider_capability import probe_provider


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
            data = json.dumps(body).encode()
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
