"""422 负向覆盖：三个「停用/撤销」端点的 UUID 形状（VALIDATION_FAILED）。

    POST   /organizations/{organization_id}/disable   identity/api.py:618（路径 UUID）
    DELETE /resource-grants/{grant_id}               identity/api.py:1176（路径 UUID）
    DELETE /support-access-grants/{id}               identity/api.py:1268（路径 UUID）

三格的 422 都发生在进入 handler 之前（FastAPI 路径校验）：

  · `dependencies=[Depends(M_SESSION)]` 是 `APIKeyCookie(auto_error=False)`，本身不抛 401；
    401 来自 handler 里的 `_actor`，排在请求校验之后。
  · 三个 handler 的顺序都是 `_actor` → `_require_permission` → `check_csrf`：
    `organizations.update`（:625）、`resource_grants.delete`（:1180）、
    `support.approve`（:1272）。三码都在 ADMIN_PERMISSIONS，所以 actor 登录走
    challenge 202 → MFA verify，否则拿不到管理会话。
  · CSRF 门在权限门之后，请求校验又在 handler 之前——非法路径先落 422。

正向对照（同 actor、带 Origin + 会话 CSRF、合法 UUID 但不存在）：
停用组织 → 404「组织不存在」、撤销资源授权 → 404、撤销支持授权 → 404，
证明合法形状确实穿过了权限门与 CSRF、停在取行/rowcount 那道门。
"""

import uuid

import pyotp
from totp_helpers import _totp_now

from app.modules.identity import security as sec
from tests.integration.identity.test_404_roles import _seed_role

_ORIGIN = {"Origin": "http://testserver"}
_PASSWORD = "del422-password-123"
_BAD_UUID = "not-a-uuid"
_CODES = ("organizations.update", "resource_grants.delete", "support.approve")


def _login_admin_actor(
    client, db_engine, make_tenant, make_user, make_membership, mfa_keyring
) -> dict:
    tenant = make_tenant()
    user_id = str(uuid.uuid4())
    mfa_secret = pyotp.random_base32()
    user = make_user(
        id=user_id,
        password_hash=sec.hash_password(_PASSWORD),
        mfa_secret_ref=mfa_keyring.encrypt(mfa_secret, context=f"user-mfa:{user_id}"),
    )
    login_name = f"del422-{uuid.uuid4().hex[:8]}"
    member = make_membership(
        tenant_id=tenant["id"],
        user_id=user["id"],
        login_name=login_name,
        display_name=login_name,
        status="active",
    )
    _seed_role(
        db_engine,
        tenant["id"],
        name=f"role-{login_name}",
        codes=_CODES,
        member_id=member["id"],
    )
    client.cookies.clear()
    challenge = client.post(
        "/api/v1/auth/login",
        json={
            "tenant_code": tenant["code"],
            "username": login_name,
            "password": _PASSWORD,
        },
        headers=_ORIGIN,
    )
    assert challenge.status_code == 202, challenge.text
    verified = client.post(
        "/api/v1/auth/mfa/verify",
        json={
            "challenge_id": challenge.json()["data"]["challenge_id"],
            "code": _totp_now(mfa_secret),
        },
        headers=_ORIGIN,
    )
    assert verified.status_code == 200, verified.text
    csrf = client.get("/api/v1/auth/csrf").json()["data"]["token"]
    return {**member, "tenant": tenant, "login_name": login_name, "csrf": csrf}


def _headers(csrf: str) -> dict:
    return {**_ORIGIN, "X-CSRF-Token": csrf}


def _assert_validation(response, field: str) -> None:
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_FAILED", error
    fields = [detail["field"] for detail in error["details"]]
    assert any(name == field or name.endswith(f".{field}") for name in fields), fields


def test_disable_organization_rejects_non_uuid_id(
    client, db_engine, make_tenant, make_user, make_membership, mfa_keyring
):
    actor = _login_admin_actor(
        client, db_engine, make_tenant, make_user, make_membership, mfa_keyring
    )

    denied = client.post(
        f"/api/v1/organizations/{_BAD_UUID}/disable", headers=_headers(actor["csrf"])
    )
    _assert_validation(denied, "organization_id")

    allowed = client.post(
        f"/api/v1/organizations/{uuid.uuid4()}/disable", headers=_headers(actor["csrf"])
    )
    assert allowed.status_code == 404, allowed.text
    assert allowed.json()["error"]["code"] == "RESOURCE_NOT_FOUND", allowed.text


def test_delete_resource_grant_rejects_non_uuid_id(
    client, db_engine, make_tenant, make_user, make_membership, mfa_keyring
):
    actor = _login_admin_actor(
        client, db_engine, make_tenant, make_user, make_membership, mfa_keyring
    )

    denied = client.delete(
        f"/api/v1/resource-grants/{_BAD_UUID}", headers=_headers(actor["csrf"])
    )
    _assert_validation(denied, "grant_id")

    allowed = client.delete(
        f"/api/v1/resource-grants/{uuid.uuid4()}", headers=_headers(actor["csrf"])
    )
    assert allowed.status_code == 404, allowed.text
    assert allowed.json()["error"]["code"] == "RESOURCE_NOT_FOUND", allowed.text


def test_revoke_support_access_grant_rejects_non_uuid_id(
    client, db_engine, make_tenant, make_user, make_membership, mfa_keyring
):
    actor = _login_admin_actor(
        client, db_engine, make_tenant, make_user, make_membership, mfa_keyring
    )

    denied = client.delete(
        f"/api/v1/support-access-grants/{_BAD_UUID}", headers=_headers(actor["csrf"])
    )
    _assert_validation(denied, "id")

    allowed = client.delete(
        f"/api/v1/support-access-grants/{uuid.uuid4()}", headers=_headers(actor["csrf"])
    )
    assert allowed.status_code == 404, allowed.text
    assert allowed.json()["error"]["code"] == "RESOURCE_NOT_FOUND", allowed.text
