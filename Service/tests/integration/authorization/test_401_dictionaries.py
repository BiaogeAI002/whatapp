"""401 未认证必拒：dictionaries（v6 口径，方法逐条对 lock）。

v6 401.missing 里 /api/v1/dictionaries 的 3 条：
POST /dictionaries、GET /dictionaries/{param}、PATCH /dictionaries/{param}。
判据同 401 样板：401 + AUTH_REQUIRED + 不泄漏；请求体保持合法形状，避免 422 先返回。
"""

ABSENT_DICTIONARY_IDS = [
    "00000000-0000-4000-8000-000000000000",
    "3f1c0f3e-9a4b-4c2d-8e7f-5a6b7c8d9e0f",
]
IDEMPOTENCY_KEY = "qa2-401-dictionaries-0001"


def _assert_auth_error_body(response, method: str, path: str) -> None:
    payload = response.json()
    assert payload["error"]["code"] == "AUTH_REQUIRED", (method, path, payload)
    assert "data" not in payload, (method, path, payload)
    assert payload["error"]["details"] is None, (method, path, payload)


def test_create_requires_session(client):
    path = "/api/v1/dictionaries"
    response = client.post(
        path,
        json={"category": "contact_source", "code": "qa401", "label": "未认证"},
        headers={"Idempotency-Key": IDEMPOTENCY_KEY},
    )
    assert response.status_code == 401, ("POST", path, response.text)
    _assert_auth_error_body(response, "POST", path)


def test_detail_requires_session(client):
    path = f"/api/v1/dictionaries/{ABSENT_DICTIONARY_IDS[0]}"
    response = client.get(path)
    assert response.status_code == 401, ("GET", path, response.text)
    _assert_auth_error_body(response, "GET", path)


def test_patch_requires_session(client):
    path = f"/api/v1/dictionaries/{ABSENT_DICTIONARY_IDS[1]}"
    response = client.patch(path, json={"label": "未认证修改"}, headers={"If-Match": '"1"'})
    assert response.status_code == 401, ("PATCH", path, response.text)
    _assert_auth_error_body(response, "PATCH", path)
