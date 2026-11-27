"""422 负向覆盖：developer 两格（VALIDATION_FAILED）。

    GET  /api-requests   ?limit=101        developer/api.py:243-256（Query le=100）
    POST /api-tests      scenario="write"  developer/schemas.py:63-65（Literal）

两格的 422 都发生在进入 handler 之前（FastAPI 请求校验）：

  · `dependencies=[Depends(M_SESSION)]` 是 `APIKeyCookie(auto_error=False)`，本身不抛 401；
    401 来自 `_guard` 里的 `_actor`，排在请求校验之后。
  · 权限门在 `_guard`：GET 用 `api_requests.read`（:257），POST 用 `api_keys.read`（:107），
    且 POST 还要求 `connections.read`（:108）与 `require_mfa_verified`（:109）。
    `api_keys.read` / `api_requests.read` 都在 ADMIN_PERMISSIONS → actor 登录走
    challenge 202 → MFA verify，否则连会话都拿不到。
  · POST 是 mutation：`check_csrf` 在 `_guard` 里、权限门之后；请求校验又排在 handler 之前，
    所以非法 body 先落 422，不会撞 403/CSRF。

正向对照（同 actor、Origin + 会话 CSRF）：
GET limit=1 → 200；POST 合法 body（未知 connection UUID）→ 404「连接不存在」，
证明合法形状穿过了权限门/MFA/CSRF，停在取行那道门。
"""

import time
import uuid

import pyotp
from sqlalchemy import text

from app.modules.identity import security as sec

_ORIGIN = {"Origin": "http://testserver"}
_PASSWORD = "dev422-password-123"
_CODES = ("api_keys.read", "api_requests.read", "connections.read")
_TOTP_PERIOD = 30


def _totp_now(secret: str) -> str:
    """与 identity/totp_helpers 同款：totp_verify 是零漂移窗口，先避窗边界再取码。"""
    while not 3 <= time.time() % _TOTP_PERIOD <= 26:
        time.sleep(0.2)
    return pyotp.TOTP(secret).now()


def _seed_role(
    db_engine, tenant_id: str, *, name: str, codes: tuple[str, ...], member_id: str
) -> str:
    """角色 + 权限码 + 成员绑定一次落库（与 identity/test_404_roles.py 同形态）。"""
    role_id = str(uuid.uuid4())
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO roles (tenant_id,id,created_at,updated_at,version,name,enabled)"
                " VALUES (UNHEX(REPLACE(:t,'-','')),UNHEX(REPLACE(:r,'-','')),NOW(),NOW(),1,"
                ":name,1)"
            ),
            {"t": tenant_id, "r": role_id, "name": name},
        )
        connection.execute(
            text(
                "INSERT INTO role_permissions"
                " (tenant_id,id,created_at,updated_at,version,role_id,permission_code)"
                " VALUES (UNHEX(REPLACE(:t,'-','')),UNHEX(REPLACE(:id,'-','')),NOW(),NOW(),1,"
                " UNHEX(REPLACE(:r,'-','')),:code)"
            ),
            [
                {"t": tenant_id, "id": str(uuid.uuid4()), "r": role_id, "code": code}
                for code in codes
            ],
        )
        connection.execute(
            text(
                "INSERT INTO member_roles"
                " (tenant_id,id,created_at,updated_at,version,membership_id,role_id)"
                " VALUES (UNHEX(REPLACE(:t,'-','')),UNHEX(REPLACE(:id,'-','')),NOW(),NOW(),1,"
                " UNHEX(REPLACE(:m,'-','')),UNHEX(REPLACE(:r,'-','')))"
            ),
            {"t": tenant_id, "id": str(uuid.uuid4()), "m": member_id, "r": role_id},
        )
    return role_id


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
    login_name = f"dev422-{uuid.uuid4().hex[:8]}"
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


def test_api_requests_rejects_out_of_range_limit(
    client, db_engine, make_tenant, make_user, make_membership, mfa_keyring
):
    _login_admin_actor(
        client, db_engine, make_tenant, make_user, make_membership, mfa_keyring
    )

    denied = client.get(
        "/api/v1/api-requests", params={"limit": 101}, headers=_ORIGIN
    )
    _assert_validation(denied, "limit")

    allowed = client.get("/api/v1/api-requests", params={"limit": 1}, headers=_ORIGIN)
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["page"]["limit"] == 1


def test_api_test_create_rejects_unknown_scenario(
    client, db_engine, make_tenant, make_user, make_membership, mfa_keyring
):
    actor = _login_admin_actor(
        client, db_engine, make_tenant, make_user, make_membership, mfa_keyring
    )

    denied = client.post(
        "/api/v1/api-tests",
        json={"connection_id": str(uuid.uuid4()), "scenario": "write"},
        headers=_headers(actor["csrf"]),
    )
    _assert_validation(denied, "scenario")

    allowed = client.post(
        "/api/v1/api-tests",
        json={"connection_id": str(uuid.uuid4()), "scenario": "read_connection"},
        headers=_headers(actor["csrf"]),
    )
    assert allowed.status_code == 404, allowed.text
    assert allowed.json()["error"]["code"] == "RESOURCE_NOT_FOUND", allowed.text
