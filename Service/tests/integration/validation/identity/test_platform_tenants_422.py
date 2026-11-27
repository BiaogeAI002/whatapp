"""422 负向覆盖：P 面租户/域名/支持面七格 —— 请求参数校验失败（VALIDATION_FAILED）。

    GET  /tenants                                        ?limit=101        query limit
    GET  /tenants/{tenant_id}                            tenant_id 非 UUID
    GET  /tenants/{tenant_id}/domains                    tenant_id 非 UUID
    POST /tenants/{tenant_id}/domains/{id}/verify        id 非 UUID
    GET  /tenants/{tenant_id}/support-access-requests    tenant_id 非 UUID
    POST /tenants/{tenant_id}/support-access-requests    body reason 空串（min_length=1）
    POST /tenants/{tenant_id}/support-sessions           body grant_id 非 UUID

七格的 422 都发生在进入 handler 之前。这七条路由都带 `dependencies=[Depends(P_SESSION)]`
（platform_tenants_api.py:70/93/114/178/216/239/300 一带），它只负责「没 Cookie → 401」，
而 `p_actor`/`_require_permission`/`check_csrf` 都在 handler 体内，排在请求校验之后。
所以每格都必须带合法 P Cookie：先拿到登录态，再用非法形状打，才能落在 422 而不是 401。

每格配正向对照：同 path / 同请求形状，把非法值换成合法值 → 2xx。支持申请那一格
对照 201；换 S 会话那一格用不存在的 grant UUID → 404（说明已过校验、进到服务层）。
"""

import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

# 测试目录无 __init__.py：identity 目录不在 sys.path 时，被复用模块里的
# `from totp_helpers import ...` 无法解析（pytest 只插入当前测试文件自己的根目录）。
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "identity"))

from tests.integration.identity.test_platform_tenants import (
    _create_payload,
    _p_login,
    _write_headers,
    seeded_platform_admin_role,
)

PASSWORD = "Passw0rd!123"
_BAD_UUID = "not-a-uuid"


def _assert_validation(response, field: str) -> None:
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_FAILED"
    fields = [detail["field"] for detail in error["details"]]
    assert any(name == field or name.endswith(f".{field}") for name in fields), fields


def _create_tenant(client, csrf: str) -> dict:
    created = client.post(
        "/api/v1/tenants", json=_create_payload(), headers=_write_headers(csrf)
    )
    assert created.status_code == 201, created.text
    return created.json()["data"]


def _support_request_payload(**overrides) -> dict:
    payload = {
        "reason": "422 覆盖用合成申请",
        "requested_actions": ["read_messages"],
        "requested_resource_scope": {"conversations": ["synthetic"]},
        "expires_at": (datetime.now(UTC) + timedelta(hours=2)).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        ),
    }
    payload.update(overrides)
    return payload


def test_tenants_list_rejects_out_of_range_limit(
    client, db_engine, seeded_platform_admin_role
):
    _p_login(client, "admin@synth.cn", PASSWORD)

    denied = client.get("/api/v1/tenants", params={"limit": 101})
    _assert_validation(denied, "limit")

    allowed = client.get("/api/v1/tenants", params={"limit": 1})
    assert allowed.status_code == 200, allowed.text


def test_tenant_detail_rejects_non_uuid_tenant_id(
    client, db_engine, seeded_platform_admin_role
):
    csrf = _p_login(client, "admin@synth.cn", PASSWORD)
    tenant = _create_tenant(client, csrf)

    denied = client.get(f"/api/v1/tenants/{_BAD_UUID}")
    _assert_validation(denied, "tenant_id")

    allowed = client.get(f"/api/v1/tenants/{tenant['id']}")
    assert allowed.status_code == 200, allowed.text


def test_tenant_domains_list_rejects_non_uuid_tenant_id(
    client, db_engine, seeded_platform_admin_role
):
    csrf = _p_login(client, "admin@synth.cn", PASSWORD)
    tenant = _create_tenant(client, csrf)

    denied = client.get(f"/api/v1/tenants/{_BAD_UUID}/domains")
    _assert_validation(denied, "tenant_id")

    allowed = client.get(f"/api/v1/tenants/{tenant['id']}/domains")
    assert allowed.status_code == 200, allowed.text


def test_domain_verify_rejects_non_uuid_domain_id(
    client, db_engine, seeded_platform_admin_role
):
    csrf = _p_login(client, "admin@synth.cn", PASSWORD)
    tenant = _create_tenant(client, csrf)

    denied = client.post(
        f"/api/v1/tenants/{tenant['id']}/domains/{_BAD_UUID}/verify",
        headers=_write_headers(csrf),
    )
    _assert_validation(denied, "id")

    domain = client.post(
        f"/api/v1/tenants/{tenant['id']}/domains",
        json={"host": f"ok-{uuid.uuid4().hex[:8]}.synth.example"},
        headers=_write_headers(csrf),
    )
    assert domain.status_code == 201, domain.text
    allowed = client.post(
        f"/api/v1/tenants/{tenant['id']}/domains/{domain.json()['data']['id']}/verify",
        headers=_write_headers(csrf),
    )
    assert allowed.status_code == 202, allowed.text


def test_support_access_request_list_rejects_non_uuid_tenant_id(
    client, db_engine, seeded_platform_admin_role
):
    csrf = _p_login(client, "admin@synth.cn", PASSWORD)
    tenant = _create_tenant(client, csrf)

    denied = client.get(f"/api/v1/tenants/{_BAD_UUID}/support-access-requests")
    _assert_validation(denied, "tenant_id")

    allowed = client.get(f"/api/v1/tenants/{tenant['id']}/support-access-requests")
    assert allowed.status_code == 200, allowed.text


def test_support_access_request_create_rejects_blank_reason(
    client, db_engine, seeded_platform_admin_role
):
    csrf = _p_login(client, "admin@synth.cn", PASSWORD)
    tenant = _create_tenant(client, csrf)

    denied = client.post(
        f"/api/v1/tenants/{tenant['id']}/support-access-requests",
        json=_support_request_payload(reason=""),
        headers=_write_headers(csrf),
    )
    _assert_validation(denied, "reason")

    allowed = client.post(
        f"/api/v1/tenants/{tenant['id']}/support-access-requests",
        json=_support_request_payload(),
        headers=_write_headers(csrf),
    )
    assert allowed.status_code == 201, allowed.text
    assert allowed.json()["data"]["decision"] == "pending"


def test_support_session_create_rejects_non_uuid_grant_id(
    client, db_engine, seeded_platform_admin_role
):
    csrf = _p_login(client, "admin@synth.cn", PASSWORD)
    tenant = _create_tenant(client, csrf)

    denied = client.post(
        f"/api/v1/tenants/{tenant['id']}/support-sessions",
        json={"grant_id": _BAD_UUID},
        headers=_write_headers(csrf),
    )
    _assert_validation(denied, "grant_id")

    passed = client.post(
        f"/api/v1/tenants/{tenant['id']}/support-sessions",
        json={"grant_id": str(uuid.uuid4())},
        headers=_write_headers(csrf),
    )
    assert passed.status_code == 404, passed.text
    assert passed.json()["error"]["code"] == "RESOURCE_NOT_FOUND", passed.text
