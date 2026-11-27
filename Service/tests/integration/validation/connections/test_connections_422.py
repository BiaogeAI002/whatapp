"""422 = 请求形状被校验（NEGATIVE-COVERAGE-STATUS-CRITERIA §2.6）。

判据：合法会话 + 合法权限 + 非法形状 -> 422 且 error.code == VALIDATION_FAILED。
覆盖 lock 里 connections 的 11 格 422（列表、创建、详情、PATCH 与 7 个子资源均取非法形状）。
夹具来自 tests/integration/connections/conftest.py 的 `seed_operator`。

注意：本模块的权限检查在 handler 里（不是路由依赖），所以 actor 仍需持有对应权限；
只给 `connections.*` 四码，避免触发管理员 MFA 分支。
"""

import uuid

ORIGIN = {"Origin": "http://testserver"}
PERMS = (
    "connections.read",
    "connections.create",
    "connections.update",
    "connections.revoke",
)


def _headers(csrf: str, *, key: str | None = None) -> dict:
    headers = {**ORIGIN, "X-CSRF-Token": csrf}
    if key:
        headers["Idempotency-Key"] = key
    return headers


def _assert_validation_failed(response, *fields: str) -> None:
    assert response.status_code == 422, response.text
    payload = response.json()
    assert payload["error"]["code"] == "VALIDATION_FAILED", payload
    details = str(payload["error"].get("details"))
    for field in fields:
        assert field in details, (field, payload)


def test_list_connections_rejects_out_of_range_limit(client, seed_operator):
    _tenant, csrf = seed_operator(codes=PERMS)
    for limit in (0, 101):
        response = client.get(
            f"/api/v1/connections?limit={limit}",
            headers=_headers(csrf),
        )
        _assert_validation_failed(response, "limit")


def test_create_connection_rejects_bad_body(client, seed_operator):
    _tenant, csrf = seed_operator(codes=PERMS)
    provider_config_id = str(uuid.uuid4())
    bodies = [
        ({"provider_config_id": provider_config_id}, "name"),
        ({"name": "非法形状连接"}, "provider_config_id"),
        (
            {
                "name": "非法形状连接",
                "provider_config_id": provider_config_id,
                "__unexpected_field__": "x",
            },
            "__unexpected_field__",
        ),
    ]
    for body, field in bodies:
        response = client.post(
            "/api/v1/connections",
            json=body,
            headers=_headers(csrf, key=f"validation-422-connections-{field}"),
        )
        _assert_validation_failed(response, field)


def test_get_and_patch_id_must_be_uuid(client, seed_operator):
    _tenant, csrf = seed_operator(codes=PERMS)
    response = client.get("/api/v1/connections/not-a-uuid", headers=_headers(csrf))
    _assert_validation_failed(response, "id")
    response = client.patch(
        "/api/v1/connections/not-a-uuid",
        json={"note": "x"},
        headers=_headers(csrf, key="validation-422-conn-patch"),
    )
    _assert_validation_failed(response, "id")


def test_archive_id_must_be_uuid(client, seed_operator):
    _tenant, csrf = seed_operator(codes=PERMS)
    response = client.post(
        "/api/v1/connections/not-a-uuid/archive",
        json={},
        headers=_headers(csrf),
    )
    _assert_validation_failed(response, "id")


def test_capabilities_id_must_be_uuid(client, seed_operator):
    _tenant, csrf = seed_operator(codes=PERMS)
    response = client.get(
        "/api/v1/connections/not-a-uuid/capabilities",
        headers=_headers(csrf),
    )
    _assert_validation_failed(response, "id")


def test_check_id_must_be_uuid(client, seed_operator):
    _tenant, csrf = seed_operator(codes=PERMS)
    response = client.post(
        "/api/v1/connections/not-a-uuid/check",
        json={},
        headers=_headers(csrf),
    )
    _assert_validation_failed(response, "id")


def test_onboarding_id_must_be_uuid(client, seed_operator):
    _tenant, csrf = seed_operator(codes=PERMS)
    response = client.post(
        "/api/v1/connections/not-a-uuid/onboarding",
        json={},
        headers=_headers(csrf),
    )
    _assert_validation_failed(response, "id")


def test_revoke_id_must_be_uuid(client, seed_operator):
    _tenant, csrf = seed_operator(codes=PERMS)
    response = client.post(
        "/api/v1/connections/not-a-uuid/revoke",
        json={},
        headers=_headers(csrf),
    )
    _assert_validation_failed(response, "id")


def test_events_limit_must_be_in_range(client, seed_operator):
    """events 的 limit 约束独立于路径：合法 UUID + 越界 limit 仍是 422。"""
    _tenant, csrf = seed_operator(codes=PERMS)
    connection_id = uuid.uuid4()
    for limit in (0, 101):
        response = client.get(
            f"/api/v1/connections/{connection_id}/events?limit={limit}",
            headers=_headers(csrf),
        )
        _assert_validation_failed(response, "limit")


def test_assignment_body_requires_fields(client, seed_operator):
    """assignments 的必填体：organization_id 与 actions 缺一即 422。"""
    _tenant, csrf = seed_operator(codes=PERMS)
    connection_id = uuid.uuid4()
    bodies = [
        ({"actions": ["read"]}, "organization_id"),
        ({"organization_id": str(uuid.uuid4())}, "actions"),
    ]
    for body, field in bodies:
        response = client.post(
            f"/api/v1/connections/{connection_id}/assignments",
            json=body,
            headers=_headers(csrf, key=f"validation-422-assign-{field}"),
        )
        _assert_validation_failed(response, field)
