"""F21.02-H1C-A bounded DNS TXT resolver."""

import socket
import struct
import threading
from dataclasses import dataclass
from pathlib import Path

import pytest

from app.integrations.dns.client import DnsResolutionError, SystemDnsTxtResolver


@dataclass(frozen=True)
class _TxtRecord:
    strings: tuple[bytes, ...]


def _dns_name(name: str) -> bytes:
    return b"".join(
        bytes((len(label),)) + label.encode("ascii")
        for label in name.rstrip(".").split(".")
    ) + b"\x00"


def _txt_rdata(*chunks: bytes) -> bytes:
    return b"".join(bytes((len(chunk),)) + chunk for chunk in chunks)


def _response(
    query: bytes,
    records: list[_TxtRecord],
    *,
    rcode: int = 0,
    owner: str = "verify.example",
) -> bytes:
    query_id = query[:2]
    flags = 0x8180 | rcode
    question = _dns_name("verify.example") + struct.pack("!HH", 16, 1)
    answers = b"".join(
        (b"\xc0\x0c" if owner == "verify.example" else _dns_name(owner))
        + struct.pack("!HHIH", 16, 1, 60, len(_txt_rdata(*record.strings)))
        + _txt_rdata(*record.strings)
        for record in records
    )
    return (
        query_id
        + struct.pack("!HHHHH", flags, 1, len(records), 0, 0)
        + question
        + answers
    )


def _response_with_non_answer_txt(_name: str, query: bytes) -> bytes:
    question = _dns_name("verify.example") + struct.pack("!HH", 16, 1)
    rdata = _txt_rdata(b"wa-domain-verification=attacker")
    record = (
        b"\xc0\x0c"
        + struct.pack("!HHIH", 16, 1, 60, len(rdata))
        + rdata
    )
    return (
        query[:2]
        + struct.pack("!HHHHH", 0x8180, 1, 0, 1, 1)
        + question
        + record
        + record
    )


def test_txt_resolver_normalizes_chunks_and_deduplicates():
    requested: list[str] = []

    def resolve(name: str, query: bytes):
        requested.append(name)
        return _response(
            query,
            [
                _TxtRecord((b"wa-domain-", b"verification=", b"abc")),
                _TxtRecord((b"wa-domain-verification=abc",)),
                _TxtRecord((b"   ",)),
                _TxtRecord((b"unrelated",)),
            ],
        )

    resolver = SystemDnsTxtResolver(query_callable=resolve)
    assert resolver.resolve_txt("verify.example") == (
        "wa-domain-verification=abc",
        "unrelated",
    )
    assert requested == ["verify.example"]


@pytest.mark.parametrize(
    ("exception", "expected"),
    [
        (TimeoutError(), "DNS_TIMEOUT"),
        (OSError(), "DNS_UNAVAILABLE"),
    ],
)
def test_txt_resolver_maps_dns_errors(exception, expected):
    def resolve(name: str, query: bytes):
        raise exception

    resolver = SystemDnsTxtResolver(query_callable=resolve)
    with pytest.raises(DnsResolutionError) as exc_info:
        resolver.resolve_txt("verify.example")
    assert exc_info.value.code == expected


def test_txt_resolver_rejects_invalid_chunk_shapes():
    def resolve(name: str, query: bytes):
        return _response(query, [_TxtRecord((b"\xff",))])

    resolver = SystemDnsTxtResolver(query_callable=resolve)
    with pytest.raises(DnsResolutionError) as exc_info:
        resolver.resolve_txt("verify.example")
    assert exc_info.value.code == "DNS_INVALID_RESPONSE"


def test_txt_resolver_validates_host_and_bounds_output():
    resolver = SystemDnsTxtResolver(query_callable=lambda name, query: b"")
    with pytest.raises(DnsResolutionError) as empty_host:
        resolver.resolve_txt("  ")
    assert empty_host.value.code == "DNS_INVALID_RESPONSE"

    def too_many(name: str, query: bytes):
        return _response(
            query,
            [_TxtRecord((str(index).encode(),)) for index in range(101)],
        )

    with pytest.raises(DnsResolutionError) as too_many_exc:
        SystemDnsTxtResolver(query_callable=too_many).resolve_txt("verify.example")
    assert too_many_exc.value.code == "DNS_INVALID_RESPONSE"


def test_txt_resolver_treats_nxdomain_as_empty():
    resolver = SystemDnsTxtResolver(
        query_callable=lambda name, query: _response(query, [], rcode=3)
    )
    assert resolver.resolve_txt("verify.example") == ()


def test_txt_resolver_ignores_txt_records_for_other_owners():
    resolver = SystemDnsTxtResolver(
        query_callable=lambda name, query: _response(
            query,
            [_TxtRecord((b"wa-domain-verification=attacker",))],
            owner="other.example",
        )
    )
    assert resolver.resolve_txt("verify.example") == ()


def test_txt_resolver_ignores_authority_and_additional_txt_records():
    resolver = SystemDnsTxtResolver(query_callable=_response_with_non_answer_txt)

    assert resolver.resolve_txt("verify.example") == ()


def test_txt_resolver_rejects_response_for_different_question():
    def resolve(name: str, query: bytes) -> bytes:
        response = _response(query, [])
        expected = _dns_name("verify.example")
        return response.replace(expected, _dns_name("attacker.test"), 1)

    with pytest.raises(DnsResolutionError) as exc_info:
        SystemDnsTxtResolver(query_callable=resolve).resolve_txt("verify.example")

    assert exc_info.value.code == "DNS_INVALID_RESPONSE"


def test_txt_resolver_performs_real_udp_query():
    server = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    server.bind(("127.0.0.1", 0))
    server.settimeout(2)
    port = int(server.getsockname()[1])

    def serve():
        request, source = server.recvfrom(4096)
        server.sendto(
            _response(
                request,
                [_TxtRecord((b"wa-domain-verification=udp",))],
            ),
            source,
        )
        server.close()

    thread = threading.Thread(target=serve)
    thread.start()
    try:
        assert SystemDnsTxtResolver(
            nameservers=("127.0.0.1",),
            port=port,
            timeout_seconds=1,
        ).resolve_txt("verify.example") == ("wa-domain-verification=udp",)
    finally:
        thread.join(timeout=2)


def test_txt_resolver_reads_system_nameservers(monkeypatch):
    monkeypatch.setattr(
        Path,
        "read_text",
        lambda self, encoding=None: (
            "nameserver 192.0.2.1\nnameserver 192.0.2.2\n"
            "nameserver 192.0.2.1\n"
        ),
    )
    seen: dict[str, object] = {}

    class Resolver(SystemDnsTxtResolver):
        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            seen["nameservers"] = self._nameservers

    Resolver(query_callable=lambda name, query: _response(query, []))
    assert seen["nameservers"] == ("192.0.2.1", "192.0.2.2")


@pytest.mark.parametrize(
    "packet",
    [
        b"",
        b"\x00\x00" + b"\x00" * 10,
        b"\x00\x01" + struct.pack("!HHHHH", 0x8180, 0, 0, 0, 0),
        b"\x00\x01" + struct.pack("!HHHHH", 0x8380, 0, 0, 0, 0),
        b"\x00\x01" + struct.pack("!HHHHH", 0x8182, 0, 0, 0, 0),
        b"\x00\x01" + struct.pack("!HHHHH", 0x8380, 0, 0, 0, 0),
    ],
)
def test_txt_resolver_rejects_malformed_or_failed_dns_responses(packet):
    resolver = SystemDnsTxtResolver(query_callable=lambda name, query: packet)
    with pytest.raises(DnsResolutionError):
        resolver.resolve_txt("verify.example")


def test_txt_resolver_rejects_invalid_host_labels():
    resolver = SystemDnsTxtResolver(query_callable=lambda name, query: b"")
    with pytest.raises(DnsResolutionError) as exc_info:
        resolver.resolve_txt("a..example")
    assert exc_info.value.code == "DNS_INVALID_RESPONSE"


@pytest.mark.parametrize(
    "body",
    [
        b"",
        b"\x00",
        b"\x00" + struct.pack("!HH", 16, 1) + b"\x00\x00\x10",
        (
            b"\x00"
            + struct.pack("!HH", 16, 1)
            + b"\x00\x00\x10\x00\x01\x00\x00\x00\x3c\x00\x05x"
        ),
    ],
)
def test_txt_parser_rejects_truncated_question_and_answer_regions(body):
    def resolve(name: str, query: bytes):
        return query[:2] + struct.pack("!HHHHH", 0x8180, 1, 1, 0, 0) + body

    with pytest.raises(DnsResolutionError) as exc_info:
        SystemDnsTxtResolver(query_callable=resolve).resolve_txt("verify.example")
    assert exc_info.value.code == "DNS_INVALID_RESPONSE"


def test_txt_resolver_reports_unavailable_when_resolv_conf_is_unreadable(monkeypatch):
    def unreadable(self, encoding=None):
        raise OSError("missing")

    monkeypatch.setattr(Path, "read_text", unreadable)
    with pytest.raises(DnsResolutionError) as exc_info:
        SystemDnsTxtResolver().resolve_txt("verify.example")
    assert exc_info.value.code == "DNS_UNAVAILABLE"
