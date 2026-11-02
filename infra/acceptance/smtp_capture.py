"""Minimal SMTP capture server for isolated acceptance notification tests."""

from __future__ import annotations

import argparse
import os
import socketserver
import time
import uuid
from pathlib import Path

MAX_MESSAGE_BYTES = 1024 * 1024


class CaptureSMTPServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, address: tuple[str, int], message_dir: Path) -> None:
        self.message_dir = message_dir
        self.message_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        super().__init__(address, CaptureSMTPHandler)


class CaptureSMTPHandler(socketserver.StreamRequestHandler):
    server: CaptureSMTPServer

    def _reply(self, value: str) -> None:
        self.wfile.write(f"{value}\r\n".encode("ascii"))
        self.wfile.flush()

    def handle(self) -> None:
        self._reply("220 wa-acceptance-smtp ready")
        while True:
            raw = self.rfile.readline(8192)
            if not raw:
                return
            command = raw.decode("ascii", "replace").strip()
            verb = command.split(" ", 1)[0].upper()
            if verb in {"EHLO", "HELO"}:
                if verb == "EHLO":
                    self.wfile.write(b"250-wa-acceptance-smtp\r\n250 HELP\r\n")
                    self.wfile.flush()
                else:
                    self._reply("250 wa-acceptance-smtp")
            elif verb in {"MAIL", "RCPT", "RSET", "NOOP"}:
                self._reply("250 OK")
            elif verb == "DATA":
                self._handle_data()
            elif verb == "VRFY":
                self._reply("252 Cannot verify")
            elif verb == "QUIT":
                self._reply("221 Bye")
                return
            else:
                self._reply("502 Command not implemented")

    def _handle_data(self) -> None:
        self._reply("354 End data with <CR><LF>.<CR><LF>")
        chunks: list[bytes] = []
        size = 0
        too_large = False
        while True:
            line = self.rfile.readline(65537)
            if not line or line in {b".\r\n", b".\n"}:
                break
            if line.startswith(b".."):
                line = line[1:]
            size += len(line)
            if size > MAX_MESSAGE_BYTES:
                too_large = True
                continue
            chunks.append(line)
        if too_large:
            self._reply("552 Message size exceeded")
            return
        destination = self.server.message_dir / (
            f"{time.time_ns()}-{uuid.uuid4().hex}.eml"
        )
        destination.write_bytes(b"".join(chunks))
        destination.chmod(0o600)
        self._reply("250 Message accepted")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default=os.environ.get("SMTP_CAPTURE_HOST", "0.0.0.0"))
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("SMTP_CAPTURE_PORT", "1025")),
    )
    parser.add_argument(
        "--message-dir",
        type=Path,
        default=Path(os.environ.get("SMTP_CAPTURE_DIR", "/capture")),
    )
    args = parser.parse_args()
    with CaptureSMTPServer((args.host, args.port), args.message_dir) as server:
        server.serve_forever()


if __name__ == "__main__":
    main()
