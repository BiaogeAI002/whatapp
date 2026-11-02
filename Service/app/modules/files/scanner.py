"""Malware scanner adapters for private file quarantine."""

from dataclasses import dataclass
from typing import BinaryIO, Literal, Protocol

import clamd  # type: ignore[import-untyped]

ScanStatus = Literal["clean", "infected", "error"]


@dataclass(frozen=True)
class ScanResult:
    status: ScanStatus
    signature: str | None = None
    error_code: str | None = None
    engine: str = "unknown"


class MalwareScanner(Protocol):
    def scan(self, stream: BinaryIO) -> ScanResult: ...


class FakeScanner:
    def __init__(
        self,
        status: ScanStatus,
        *,
        signature: str | None = None,
        error_code: str | None = None,
    ):
        self.status = status
        self.signature = signature
        self.error_code = error_code

    def scan(self, stream: BinaryIO) -> ScanResult:
        stream.read()
        return ScanResult(
            status=self.status,
            signature=self.signature,
            error_code=self.error_code,
            engine="fake",
        )


class ClamAVScanner:
    def __init__(self, *, host: str, port: int = 3310, timeout: float = 20.0):
        self.host = host
        self.port = port
        self.timeout = timeout

    def scan(self, stream: BinaryIO) -> ScanResult:
        try:
            client = clamd.ClamdNetworkSocket(
                host=self.host,
                port=self.port,
                timeout=self.timeout,
            )
            result = client.instream(stream)
            # 只有明确的 OK 才能释放隔离文件；空响应表示未取得扫描结论。
            if result is None:
                return ScanResult(
                    status="error",
                    error_code="FILE_SCAN_INVALID_RESPONSE",
                    engine="clamav",
                )
            values = list(result.values()) if isinstance(result, dict) else [result]
            for value in values:
                if isinstance(value, tuple) and len(value) >= 2:
                    status, signature = value[0], value[1]
                    if status == "OK":
                        return ScanResult(status="clean", engine="clamav")
                    if status == "FOUND":
                        return ScanResult(
                            status="infected",
                            signature=str(signature),
                            engine="clamav",
                        )
                    if status == "ERROR":
                        return ScanResult(
                            status="error",
                            error_code="FILE_SCAN_UNAVAILABLE",
                            engine="clamav",
                        )
            return ScanResult(
                status="error",
                error_code="FILE_SCAN_INVALID_RESPONSE",
                engine="clamav",
            )
        except Exception:
            return ScanResult(
                status="error",
                error_code="FILE_SCAN_UNAVAILABLE",
                engine="clamav",
            )
