"""契约形状：错误体 {"error":{...},"trace_id"}；trace_id == X-Request-ID 头。"""

from starlette.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def make_client():
    return TestClient(create_app(Settings(app_env="test")))


def test_404_error_body_wrapped_with_trace_id():
    client = make_client()
    resp = client.get("/no-such-route")
    assert resp.status_code == 404
    body = resp.json()
    assert set(body) == {"error", "trace_id"}
    assert set(body["error"]) == {"code", "message", "details"}
    assert body["error"]["code"] == "RESOURCE_NOT_FOUND"
    assert "message" in body["error"]
    assert body["trace_id"] == resp.headers["X-Request-ID"]


def test_404_wrapped_for_post_json_body():
    client = make_client()
    resp = client.post("/no-such-route", json={"a": 1})
    body = resp.json()
    assert body["error"]["code"] == "RESOURCE_NOT_FOUND"  # 未知路由仍 404
