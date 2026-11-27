"""422 负向覆盖：api-keys 4 格 —— 请求参数校验失败（VALIDATION_FAILED）。

    GET    /api-keys               ?limit=101   query limit ge=1,le=100   api.py:127
    POST   /api-keys               body 缺 name  CreateApiKeyRequest       api.py:165
    POST   /api-keys/{id}/rotate   id 非 UUID    path id: UUID            api.py:214
    DELETE /api-keys/{id}          id 非 UUID    path id: UUID            api.py:236

四格的 422 在进入 handler 之前。正向对照：列表 200、创建 201、轮换 200、吊销 204。
"""

from datetime import UTC, datetime, timedelta

ORIGIN = {"Origin": "http://testserver"}


def _headers(csrf: str, **extra: str) -> dict:
    return {**ORIGIN, "X-CSRF-Token": csrf, **extra}


def _assert_validation(response, field: str) -> None:
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_FAILED"
    fields = [detail["field"] for detail in error["details"]]
    assert any(name == field or name.endswith(f".{field}") for name in fields), fields


def _body(connections: list[dict], *, name: str) -> dict:
    return {
        "name": name,
        "scopes": ["connections.read"],
        "resource_scope": {"connection_ids": [row["id"] for row in connections]},
        "expires_at": (datetime.now(UTC) + timedelta(days=30)).isoformat().replace("+00:00", "Z"),
    }


def _setup(developer_operator, make_tenant, make_developer_connections):
    tenant = make_tenant()
    actor = developer_operator(tenant=tenant)
    return actor, make_developer_connections(tenant["id"])


def test_api_key_list_rejects_out_of_range_limit(
    client,
    developer_operator,
    make_tenant,
    make_developer_connections,
):
    _setup(developer_operator, make_tenant, make_developer_connections)

    denied = client.get("/api/v1/api-keys", params={"limit": 101}, headers=ORIGIN)
    _assert_validation(denied, "limit")

    allowed = client.get("/api/v1/api-keys", params={"limit": 1}, headers=ORIGIN)
    assert allowed.status_code == 200, allowed.text


def test_api_key_create_rejects_missing_name(
    client,
    developer_operator,
    make_tenant,
    make_developer_connections,
):
    actor, connections = _setup(developer_operator, make_tenant, make_developer_connections)
    body = _body(connections, name="占位")
    body.pop("name")

    denied = client.post(
        "/api/v1/api-keys",
        json=body,
        headers=_headers(actor["csrf"], **{"Idempotency-Key": "ak422-create-denied-0001"}),
    )
    _assert_validation(denied, "name")

    allowed = client.post(
        "/api/v1/api-keys",
        json=_body(connections, name="合法 key"),
        headers=_headers(actor["csrf"], **{"Idempotency-Key": "ak422-create-0001"}),
    )
    assert allowed.status_code == 201, allowed.text


def test_api_key_rotate_rejects_malformed_id(
    client,
    developer_operator,
    make_tenant,
    make_developer_connections,
):
    actor, connections = _setup(developer_operator, make_tenant, make_developer_connections)
    created = client.post(
        "/api/v1/api-keys",
        json=_body(connections, name="轮换 key"),
        headers=_headers(actor["csrf"], **{"Idempotency-Key": "ak422-rotate-create-0001"}),
    )
    assert created.status_code == 201, created.text
    issue = created.json()["data"]["key"]

    denied = client.post("/api/v1/api-keys/not-a-uuid/rotate", headers=ORIGIN)
    _assert_validation(denied, "id")

    allowed = client.post(
        f"/api/v1/api-keys/{issue['id']}/rotate",
        headers=_headers(
            actor["csrf"],
            **{
                "If-Match": f'"{issue["version"]}"',
                "Idempotency-Key": "ak422-rotate-0001",
            },
        ),
    )
    assert allowed.status_code == 200, allowed.text


def test_api_key_revoke_rejects_malformed_id(
    client,
    developer_operator,
    make_tenant,
    make_developer_connections,
):
    actor, connections = _setup(developer_operator, make_tenant, make_developer_connections)
    created = client.post(
        "/api/v1/api-keys",
        json=_body(connections, name="吊销 key"),
        headers=_headers(actor["csrf"], **{"Idempotency-Key": "ak422-revoke-create-0001"}),
    )
    assert created.status_code == 201, created.text
    issue = created.json()["data"]["key"]

    denied = client.delete("/api/v1/api-keys/not-a-uuid", headers=ORIGIN)
    _assert_validation(denied, "id")

    allowed = client.delete(
        f"/api/v1/api-keys/{issue['id']}",
        headers=_headers(actor["csrf"], **{"If-Match": f'"{issue["version"]}"'}),
    )
    assert allowed.status_code == 204, allowed.text
