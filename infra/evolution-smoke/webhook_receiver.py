"""Evolution 冒烟环境的最小 webhook 接收器。

只负责把原始 JSON 逐行追加到共享卷并返回 200，供 Phase A 核对事件字段；
不包含业务解析或持久化，正式实现的验签、限流和 Inbox 在 T03 后端完成。
"""

import json
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer

EVENT_LOG = "/events/events.jsonl"
_SECRET_KEYS = {
    "apikey",
    "authorization",
    "base64",
    "code",
    "pairingcode",
    "password",
    "qrcode",
    "secret",
    "token",
}


def redact(value: object) -> object:
    """保留事件结构用于契约核对，同时移除凭据和二维码明文。"""

    if isinstance(value, dict):
        return {
            key: "<redacted>" if key.lower() in _SECRET_KEYS else redact(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redact(item) for item in value]
    return value


class Handler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler 协议
        length = int(self.headers.get("content-length", "0"))
        raw = self.rfile.read(length)
        try:
            payload = json.loads(raw or b"null")
        except json.JSONDecodeError:
            payload = {"_invalid_json": raw.decode("utf-8", errors="replace")}

        record = {
            "received_at": datetime.now(UTC).isoformat(),
            "path": self.path,
            "headers": {
                key: value
                for key, value in self.headers.items()
                if key.lower() in {"content-type", "x-evolution-event", "x-evolution-apikey"}
            },
            "payload": redact(payload),
        }
        with open(EVENT_LOG, "a", encoding="utf-8") as stream:
            stream.write(json.dumps(record, ensure_ascii=False) + "\n")

        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"ok":true}')

    def log_message(self, format: str, *args: object) -> None:
        return


if __name__ == "__main__":
    HTTPServer(("0.0.0.0", 8300), Handler).serve_forever()
