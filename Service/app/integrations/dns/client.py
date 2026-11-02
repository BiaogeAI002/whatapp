"""Minimal standard-library DNS TXT client for domain ownership verification."""

import secrets
import socket
import struct
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Protocol

_DNS_TYPE_TXT = 16
_DNS_CLASS_IN = 1
_MAX_RESPONSE_BYTES = 4096
_MAX_TXT_RECORDS = 100
_MAX_TXT_VALUE_CHARS = 1024


class DnsResolutionError(Exception):
    """A bounded DNS failure that does not include queried TXT values."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class DnsTxtResolver(Protocol):
    def resolve_txt(self, host: str) -> tuple[str, ...]: ...


def _encode_name(host: str) -> bytes:
    cleaned = host.strip().rstrip(".")
    if not cleaned or len(cleaned) > 253:
        raise DnsResolutionError("DNS_INVALID_RESPONSE")
    encoded = bytearray()
    for label in cleaned.split("."):
        raw = label.encode("idna")
        if not raw or len(raw) > 63:
            raise DnsResolutionError("DNS_INVALID_RESPONSE")
        encoded.append(len(raw))
        encoded.extend(raw)
    encoded.append(0)
    return bytes(encoded)


def _build_query(host: str, query_id: int) -> bytes:
    return (
        struct.pack("!HHHHHH", query_id, 0x0100, 1, 0, 0, 0)
        + _encode_name(host)
        + struct.pack("!HH", _DNS_TYPE_TXT, _DNS_CLASS_IN)
    )


def _read_name(message: bytes, offset: int) -> tuple[str, int]:
    labels: list[str] = []
    cursor = offset
    next_offset: int | None = None
    visited: set[int] = set()
    while True:
        if cursor >= len(message):
            raise DnsResolutionError("DNS_INVALID_RESPONSE")
        length = message[cursor]
        if length & 0xC0 == 0xC0:
            if cursor + 1 >= len(message):
                raise DnsResolutionError("DNS_INVALID_RESPONSE")
            pointer = ((length & 0x3F) << 8) | message[cursor + 1]
            if pointer in visited or pointer >= len(message):
                raise DnsResolutionError("DNS_INVALID_RESPONSE")
            visited.add(pointer)
            if next_offset is None:
                next_offset = cursor + 2
            cursor = pointer
            continue
        cursor += 1
        if length == 0:
            return (
                ".".join(labels),
                next_offset if next_offset is not None else cursor,
            )
        if length & 0xC0 or cursor + length > len(message):
            raise DnsResolutionError("DNS_INVALID_RESPONSE")
        try:
            labels.append(message[cursor : cursor + length].decode("ascii"))
        except UnicodeDecodeError as exc:
            raise DnsResolutionError("DNS_INVALID_RESPONSE") from exc
        cursor += length


def _parse_txt_rdata(rdata: bytes) -> str:
    chunks: list[bytes] = []
    cursor = 0
    while cursor < len(rdata):
        length = rdata[cursor]
        cursor += 1
        if cursor + length > len(rdata):
            raise DnsResolutionError("DNS_INVALID_RESPONSE")
        chunks.append(rdata[cursor : cursor + length])
        cursor += length
    try:
        return b"".join(chunks).decode("utf-8").strip()
    except UnicodeDecodeError as exc:
        raise DnsResolutionError("DNS_INVALID_RESPONSE") from exc


def _parse_response(
    message: bytes,
    query_id: int,
    expected_host: str,
) -> tuple[str, ...]:
    if len(message) < 12:
        raise DnsResolutionError("DNS_INVALID_RESPONSE")
    response_id, flags, question_count, answer_count, authority_count, extra_count = (
        struct.unpack("!HHHHHH", message[:12])
    )
    if response_id != query_id or not flags & 0x8000:
        raise DnsResolutionError("DNS_INVALID_RESPONSE")
    if flags & 0x0200:
        raise DnsResolutionError("DNS_UNAVAILABLE")
    response_code = flags & 0x000F
    if response_code == 3:
        return ()
    if response_code != 0:
        raise DnsResolutionError("DNS_UNAVAILABLE")

    offset = 12
    questions: list[tuple[str, int, int]] = []
    for _ in range(question_count):
        question_name, offset = _read_name(message, offset)
        if offset + 4 > len(message):
            raise DnsResolutionError("DNS_INVALID_RESPONSE")
        question_type, question_class = struct.unpack("!HH", message[offset : offset + 4])
        questions.append((question_name.rstrip(".").lower(), question_type, question_class))
        offset += 4

    values: list[str] = []
    normalized_host = expected_host.rstrip(".").lower()
    if questions != [(normalized_host, _DNS_TYPE_TXT, _DNS_CLASS_IN)]:
        raise DnsResolutionError("DNS_INVALID_RESPONSE")
    for index in range(answer_count + authority_count + extra_count):
        owner, offset = _read_name(message, offset)
        if offset + 10 > len(message):
            raise DnsResolutionError("DNS_INVALID_RESPONSE")
        record_type, record_class, _ttl, data_length = struct.unpack(
            "!HHIH",
            message[offset : offset + 10],
        )
        offset += 10
        if offset + data_length > len(message):
            raise DnsResolutionError("DNS_INVALID_RESPONSE")
        rdata = message[offset : offset + data_length]
        offset += data_length
        if index >= answer_count or (
            owner.rstrip(".").lower() != normalized_host
            or record_type != _DNS_TYPE_TXT
            or record_class != _DNS_CLASS_IN
        ):
            continue
        value = _parse_txt_rdata(rdata)
        if not value:
            continue
        if len(value) > _MAX_TXT_VALUE_CHARS:
            raise DnsResolutionError("DNS_INVALID_RESPONSE")
        if value not in values:
            values.append(value)
        if len(values) > _MAX_TXT_RECORDS:
            raise DnsResolutionError("DNS_INVALID_RESPONSE")
    return tuple(values)


def _system_nameservers() -> tuple[str, ...]:
    try:
        lines = Path("/etc/resolv.conf").read_text(encoding="utf-8").splitlines()
    except OSError:
        return ()
    nameservers = []
    for line in lines:
        parts = line.split()
        if len(parts) >= 2 and parts[0] == "nameserver" and parts[1] not in nameservers:
            nameservers.append(parts[1])
    return tuple(nameservers)


def _udp_query(nameserver: str, port: int, timeout_seconds: float, packet: bytes) -> bytes:
    addresses = socket.getaddrinfo(
        nameserver,
        port,
        type=socket.SOCK_DGRAM,
        proto=socket.IPPROTO_UDP,
    )
    if not addresses:
        raise OSError("nameserver address unavailable")
    family, socktype, protocol, _canonical_name, address = addresses[0]
    with socket.socket(family, socktype, protocol) as sock:
        sock.settimeout(timeout_seconds)
        # 连接 socket 只接受配置 nameserver 的响应，避免仅凭 ID 信任伪造包。
        sock.connect(address)
        sock.send(packet)
        response = sock.recv(_MAX_RESPONSE_BYTES)
        return response


class SystemDnsTxtResolver:
    """Resolve TXT records by UDP with explicit nameserver, port and timeout bounds."""

    def __init__(
        self,
        *,
        nameservers: Iterable[str] = (),
        port: int = 53,
        timeout_seconds: float = 5.0,
        query_callable: Callable[[str, bytes], bytes] | None = None,
    ) -> None:
        configured = tuple(name.strip() for name in nameservers if name.strip())
        self._nameservers = configured or _system_nameservers()
        self._port = port
        self._timeout_seconds = timeout_seconds
        self._query_callable = query_callable

    def _query(self, host: str, packet: bytes) -> bytes:
        if self._query_callable is not None:
            return self._query_callable(host, packet)
        last_error: DnsResolutionError | None = None
        for nameserver in self._nameservers:
            try:
                return _udp_query(
                    nameserver,
                    self._port,
                    self._timeout_seconds,
                    packet,
                )
            except TimeoutError:
                last_error = DnsResolutionError("DNS_TIMEOUT")
            except OSError:
                last_error = DnsResolutionError("DNS_UNAVAILABLE")
        raise last_error or DnsResolutionError("DNS_UNAVAILABLE")

    def resolve_txt(self, host: str) -> tuple[str, ...]:
        query_id = secrets.randbits(16)
        try:
            packet = _build_query(host, query_id)
            normalized_host = host.strip().rstrip(".")
            response = self._query(normalized_host, packet)
            return _parse_response(response, query_id, normalized_host)
        except DnsResolutionError:
            raise
        except TimeoutError as exc:
            raise DnsResolutionError("DNS_TIMEOUT") from exc
        except OSError as exc:
            raise DnsResolutionError("DNS_UNAVAILABLE") from exc
        except (UnicodeError, ValueError, struct.error) as exc:
            raise DnsResolutionError("DNS_INVALID_RESPONSE") from exc
