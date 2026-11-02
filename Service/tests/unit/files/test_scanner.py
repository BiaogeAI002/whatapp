"""Malware scanner adapters return explicit, fail-closed results."""

from io import BytesIO

import clamd

from app.modules.files.scanner import ClamAVScanner, FakeScanner


def test_fake_scanner_returns_configured_results():
    assert FakeScanner("clean").scan(BytesIO(b"safe")).status == "clean"
    infected = FakeScanner("infected", signature="Eicar-Test-Signature")
    result = infected.scan(BytesIO(b"test"))
    assert result.status == "infected"
    assert result.signature == "Eicar-Test-Signature"
    assert FakeScanner("error", error_code="SCAN_TIMEOUT").scan(BytesIO()).status == "error"


def test_clamav_scanner_maps_clean_and_infected(monkeypatch):
    class Client:
        def __init__(self, result):
            self.result = result

        def instream(self, stream):
            assert stream.read() == b"bytes"
            return self.result

    monkeypatch.setattr(
        clamd,
        "ClamdNetworkSocket",
        lambda **kwargs: Client({"stream": ("OK", None)}),
    )
    clean = ClamAVScanner(host="clamav", port=3310).scan(BytesIO(b"bytes"))
    assert clean.status == "clean"

    monkeypatch.setattr(
        clamd,
        "ClamdNetworkSocket",
        lambda **kwargs: Client({"stream": ("FOUND", "Eicar-Test-Signature")}),
    )
    infected = ClamAVScanner(host="clamav", port=3310).scan(BytesIO(b"bytes"))
    assert infected.status == "infected"
    assert infected.signature == "Eicar-Test-Signature"


def test_clamav_scanner_is_fail_closed(monkeypatch):
    def fail(**kwargs):
        raise OSError("scanner offline")

    monkeypatch.setattr(clamd, "ClamdNetworkSocket", fail)
    result = ClamAVScanner(host="clamav", port=3310).scan(BytesIO(b"bytes"))
    assert result.status == "error"
    assert result.error_code == "FILE_SCAN_UNAVAILABLE"


def test_clamav_scanner_rejects_empty_response(monkeypatch):
    class Client:
        def instream(self, stream):
            assert stream.read() == b"bytes"
            return None

    monkeypatch.setattr(clamd, "ClamdNetworkSocket", lambda **kwargs: Client())
    result = ClamAVScanner(host="clamav").scan(BytesIO(b"bytes"))
    assert result.status == "error"
    assert result.error_code == "FILE_SCAN_INVALID_RESPONSE"
