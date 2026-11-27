"""401 未认证必拒：keyword 监控 / 命中 / 扫描 / 基线 5 格（M 面会话，v8 口径）。

用例对象来自扫描器 `401.missing`（基线 24cdae8，脚本 sha256
``0512cacad50892deaed0b2fcd3c43e122236a5abed94b5cb49409624e0edc669``）：

    GET  /api/v1/keyword-monitor/summary
    GET  /api/v1/keyword-hits
    POST /api/v1/keyword-view-baselines
    POST /api/v1/keyword-scans
    GET  /api/v1/keyword-scans/{param}

判据：无 M 会话 Cookie → 401 + `AUTH_REQUIRED` + 无 `data`、`details is None`。

写法约束：
- 5 个 handler 的 `dependencies=[Depends(M_SESSION)]` 是 `auto_error=False`，
  401 来自 handler 第一句 `_member_context()` → `_actor()`（`identity/api.py:245`）。
  所以请求体必须形状合法、路径参数合法 UUID——否则 FastAPI 的 422 会先于 handler 返回。
- `keyword-hits` 的 `content_query` 在权限判定后会再抛 403（缺 `messages.read`），
  负向不带该参数，确保只落「未认证」这一道门。
- `POST keyword-scans` 的 body 有 `to_at > from_at` 校验，构造合法窗口。
- URL 与方法写在调用点（f-string 只放裸变量），`status_code` 断言在用例体内。
"""

import uuid

SCAN_ID = str(uuid.uuid4())
FROM_AT = "2026-11-27T00:00:00"
TO_AT = "2026-11-27T23:59:59"


def _assert_auth_body(response) -> None:
    payload = response.json()
    assert payload["error"]["code"] == "AUTH_REQUIRED", payload
    assert "data" not in payload, payload
    assert payload["error"]["details"] is None, payload


def test_keyword_monitor_summary_requires_session(client):
    response = client.get("/api/v1/keyword-monitor/summary")
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_list_keyword_hits_requires_session(client):
    response = client.get("/api/v1/keyword-hits")
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_capture_keyword_baseline_requires_session(client):
    response = client.post("/api/v1/keyword-view-baselines")
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_create_keyword_scan_requires_session(client):
    response = client.post(
        "/api/v1/keyword-scans",
        json={"mode": "range", "from_at": FROM_AT, "to_at": TO_AT},
    )
    assert response.status_code == 401, response.text
    _assert_auth_body(response)


def test_get_keyword_scan_requires_session(client):
    response = client.get(f"/api/v1/keyword-scans/{SCAN_ID}")
    assert response.status_code == 401, response.text
    _assert_auth_body(response)
