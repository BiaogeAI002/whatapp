import json
import logging

from app.core import request_id


def test_default_request_id_is_dash():
    token = request_id.request_id_var.set("-")  # 还原默认
    try:
        assert request_id.get_request_id() == "-"
    finally:
        request_id.request_id_var.reset(token)


def test_set_and_get_roundtrip():
    token = request_id.set_request_id("req-123")
    try:
        assert request_id.get_request_id() == "req-123"
    finally:
        request_id.request_id_var.reset(token)


def test_set_returns_token_restorable():
    default = request_id.request_id_var.get()
    token = request_id.set_request_id("outer")
    try:
        assert request_id.get_request_id() == "outer"
    finally:
        request_id.request_id_var.reset(token)
    assert request_id.request_id_var.get() == default


def test_json_formatter_includes_request_id():
    from app.core.logging import JsonFormatter

    formatter = JsonFormatter()
    record = logging.LogRecord("x", logging.INFO, "f.py", 3, "事务已提交", None, None)

    payload = json.loads(formatter.format(record))

    assert payload["level"] == "INFO"
    assert payload["msg"] == "Unstructured log message omitted"
    assert "request_id" in payload
    assert "ts" in payload


def test_configure_logging_is_idempotent():
    from app.core import logging as logmod

    logmod.configure_logging()
    first_handlers = list(logging.getLogger().handlers)
    logmod.configure_logging()
    assert list(logging.getLogger().handlers) == first_handlers
