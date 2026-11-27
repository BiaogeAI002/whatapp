"""401 未认证必拒：announcements（v6 口径，方法逐条对 lock）。

用例表来自 v6 扫描器（main 366814d，脚本 sha256 7e2fc22f…）：

    TMPDIR=/var/tmp python3 scripts/check_negative_coverage_status.py --json
    → 401.missing 里 /api/v1/announcements 的 5 条：
      POST /announcements、GET /announcements/organizations、GET /announcements/{param}、
      PATCH /announcements/{param}、DELETE /announcements/{param}

判据：401 + `AUTH_REQUIRED` + 无 `data` 键、`details` 为 None。
请求体/路径参数保持**合法形状**：非法形状会先被判 422，走不到 `_actor`（认证在 handler 内）。
响应先赋值给变量、`status_code` 断言写在用例体内——扫描器按数据流绑定，写进 helper 或
直接 `assert client.get(...).status_code` 都不会被计入（v4/v5/v6 三次实测）。
"""

ABSENT_ORG_ID = "00000000-0000-4000-8000-0000000000aa"
ABSENT_ANNOUNCEMENT_IDS = [
    "00000000-0000-4000-8000-000000000000",
    "3f1c0f3e-9a4b-4c2d-8e7f-5a6b7c8d9e0f",
]
IDEMPOTENCY_KEY = "qa2-401-announcements-0001"


def _assert_auth_error_body(response, method: str, path: str) -> None:
    payload = response.json()
    assert payload["error"]["code"] == "AUTH_REQUIRED", (method, path, payload)
    assert "data" not in payload, (method, path, payload)
    assert payload["error"]["details"] is None, (method, path, payload)


def test_list_organizations_requires_session(client):
    path = "/api/v1/announcements/organizations"
    response = client.get(path)
    assert response.status_code == 401, ("GET", path, response.text)
    _assert_auth_error_body(response, "GET", path)


def test_create_requires_session(client):
    path = "/api/v1/announcements"
    response = client.post(
        path,
        json={"title": "未认证公告", "body": "不应落库", "organization_ids": [ABSENT_ORG_ID]},
        headers={"Idempotency-Key": IDEMPOTENCY_KEY},
    )
    assert response.status_code == 401, ("POST", path, response.text)
    _assert_auth_error_body(response, "POST", path)


def test_detail_requires_session(client):
    path = f"/api/v1/announcements/{ABSENT_ANNOUNCEMENT_IDS[0]}"
    response = client.get(path)
    assert response.status_code == 401, ("GET", path, response.text)
    _assert_auth_error_body(response, "GET", path)


def test_patch_requires_session(client):
    path = f"/api/v1/announcements/{ABSENT_ANNOUNCEMENT_IDS[1]}"
    response = client.patch(path, json={"title": "未认证修改"}, headers={"If-Match": '"1"'})
    assert response.status_code == 401, ("PATCH", path, response.text)
    _assert_auth_error_body(response, "PATCH", path)


def test_stop_requires_session(client):
    path = f"/api/v1/announcements/{ABSENT_ANNOUNCEMENT_IDS[0]}"
    response = client.delete(path, headers={"If-Match": '"1"'})
    assert response.status_code == 401, ("DELETE", path, response.text)
    _assert_auth_error_body(response, "DELETE", path)
