"""F21.02-H1C-A bounded DNS TXT resolver."""

from dataclasses import dataclass
import struct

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


def _response(query: bytes, records: list[_TxtRecord], *, rcode: int = 0) -> bytes:
    query_id = query[:2]
    flags = 0x8180 | rcode
    question = _dns_name("verify.example") + struct.pack("!HH", 16, 1)
    answers = b"".join(
        _dns_name("verify.example")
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
