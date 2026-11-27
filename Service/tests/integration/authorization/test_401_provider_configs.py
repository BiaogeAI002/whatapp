"""401 未认证必拒：provider-configs（v6 口径，方法逐条对 lock）。

v6 401.missing 里 /api/v1/provider-configs 的 3 条：
GET /provider-configs、POST /provider-configs、DELETE /provider-configs/{param}。
POST 的 `provider` 是 Literal["evolution"]，必须给合法值，否则 422 会先于鉴权返回。
"""

ABSENT_PROVIDER_CONFIG_IDS = [
    "00000000-0000-4000-8000-000000000000",
    "3f1c0f3e-9a4b-4c2d-8e7f-5a6b7c8d9e0f",
]
IDEMPOTENCY_KEY = "qa2-401-provider-configs-01"


def _assert_auth_error_body(response, method: str, path: str) -> None:
    payload = response.json()
    assert payload["error"]["code"] == "AUTH_REQUIRED", (method, path, payload)
    assert "data" not in payload, (method, path, payload)
    assert payload["error"]["details"] is None, (method, path, payload)


def test_list_requires_session(client):
    path = "/api/v1/provider-configs"
    response = client.get(path)
    assert response.status_code == 401, ("GET", path, response.text)
    _assert_auth_error_body(response, "GET", path)


def test_create_requires_session(client):
    path = "/api/v1/provider-configs"
    response = client.post(
        path,
        json={"name": "未认证配置", "provider": "evolution"},
        headers={"Idempotency-Key": IDEMPOTENCY_KEY},
    )
    assert response.status_code == 401, ("POST", path, response.text)
    _assert_auth_error_body(response, "POST", path)


def test_delete_requires_session(client):
    path = f"/api/v1/provider-configs/{ABSENT_PROVIDER_CONFIG_IDS[0]}"
    response = client.delete(path, headers={"If-Match": '"1"'})
    assert response.status_code == 401, ("DELETE", path, response.text)
    _assert_auth_error_body(response, "DELETE", path)
