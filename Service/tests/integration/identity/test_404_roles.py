"""F03 角色 —— 404 两格：未知 id 的详情读取与 PATCH。

出口层级（L2 资源取行）：
  * `role_svc.get_role` 按 `(tenant_id, role_id)` 取行，`None` → 404「角色不存在」
    （`app/modules/identity/services/roles.py:172`）；
  * `role_svc.update_role` 同样先取行再判版本，`None` → 404「角色不存在」（同文件 `:254`）。
  两处都是「越租户/不存在统一 404 防枚举」——权限门先于查找，所以拿不到门后语义。

门清单（§7.4，逐门说明是被绕开还是被前置返回挡住）：
  1. `dependencies=[Depends(M_SESSION)]` → 401；本用例带完整会话。
     注意 `roles.update` 属 `ADMIN_PERMISSIONS`，管理员强制 MFA，所以登录走
     `challenge → verify(TOTP) → GET /auth/csrf`，否则拿不到会话（202 而非 200）。
  2. `_require_permission(actor_view, "roles.read" / "roles.update")` → 403；
     actor 同时持 `roles.read` 与 `roles.update`，这道门走不到。
  3. `check_csrf(request, session_id)`（仅 PATCH）→ 403；带 Origin + 该会话 X-CSRF-Token。
  4. `_if_match_version(request)`（仅 PATCH）→ 缺头 428、非法 400；带合法 `If-Match: "1"`。
  5. 422 参数门：`role_id` 用合法 UUID、PATCH body 只带白名单字段 `{"name": ...}`。
  取行之后的版本门（409）只对「已存在」的行生效，所以不存在 id 必然先落 404。

两个用例都带正向对照（同 actor、同请求头，目标换成种子里真实存在的角色），
确保 404 来自取行而不是别的门。
"""

import uuid

import pyotp
from sqlalchemy import text
from totp_helpers import _totp_now

from app.modules.identity import security as sec

_ORIGIN = {"Origin": "http://testserver"}
_PASSWORD = "correct-password-123"
_NOT_FOUND = "角色不存在"


def _seed_role(db_engine, tenant_id: str, *, name: str, codes: tuple[str, ...], member_id: str):
    """角色 + 权限码 + 成员绑定一次落库（与 identity/test_roles.py 同形态）。"""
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


def _seed_role_admin(client, db_engine, make_tenant, make_user, mfa_keyring):
    """租户 + active 成员 + 持 roles.read/roles.update 的角色，MFA 直登。

    返回 `(tenant, role_id, csrf)`。
    """
    tenant = make_tenant()
    user_id = str(uuid.uuid4())
    mfa_secret = pyotp.random_base32()
    user = make_user(
        id=user_id,
        password_hash=sec.hash_password(_PASSWORD),
        mfa_secret_ref=mfa_keyring.encrypt(mfa_secret, context=f"user-mfa:{user_id}"),
    )
    member_id = str(uuid.uuid4())
    login_name = f"role404-{uuid.uuid4().hex[:8]}"
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO memberships (tenant_id,id,created_at,updated_at,version,user_id,"
                " login_name,display_name,status,authz_version)"
                " VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:member,'-','')),"
                ":now,:now,1,UNHEX(REPLACE(:user,'-','')),:login_name,:display,'active',1)"
            ),
            {
                "tenant": tenant["id"],
                "member": member_id,
                "now": user["created_at"],
                "user": user_id,
                "login_name": login_name,
                "display": login_name,
            },
        )
    role_id = _seed_role(
        db_engine,
        tenant["id"],
        name=f"role-{login_name}",
        codes=("roles.read", "roles.update"),
        member_id=member_id,
    )

    challenge = client.post(
        "/api/v1/auth/login",
        json={"tenant_code": tenant["code"], "username": login_name, "password": _PASSWORD},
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
    return tenant, role_id, csrf


def _write_headers(csrf: str, *, version: int | None = None) -> dict[str, str]:
    value = {**_ORIGIN, "X-CSRF-Token": csrf}
    if version is not None:
        value["If-Match"] = f'"{version}"'
    return value


def test_get_unknown_role_returns_not_found(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    _, real_role_id, _ = _seed_role_admin(
        client, db_engine, make_tenant, make_user, mfa_keyring
    )

    response = client.get(f"/api/v1/roles/{uuid.uuid4()}")
    assert response.status_code == 404, response.text
    payload = response.json()
    assert payload["error"]["code"] == "RESOURCE_NOT_FOUND", payload
    assert payload["error"]["message"] == _NOT_FOUND, payload
    assert payload["error"]["details"] is None, payload

    # 正向对照：同一 actor、同一请求，目标换成种子里真实存在的角色 → 200。
    allowed = client.get(f"/api/v1/roles/{real_role_id}")
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["data"]["id"] == real_role_id


def test_patch_unknown_role_returns_not_found(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    _, real_role_id, csrf = _seed_role_admin(
        client, db_engine, make_tenant, make_user, mfa_keyring
    )

    response = client.patch(
        f"/api/v1/roles/{uuid.uuid4()}",
        json={"name": "不存在的角色"},
        headers=_write_headers(csrf, version=1),
    )
    assert response.status_code == 404, response.text
    payload = response.json()
    assert payload["error"]["code"] == "RESOURCE_NOT_FOUND", payload
    assert payload["error"]["message"] == _NOT_FOUND, payload
    assert payload["error"]["details"] is None, payload

    # 正向对照：同一套请求头，目标换成真实角色（version=1）→ 200 且版本递增。
    allowed = client.patch(
        f"/api/v1/roles/{real_role_id}",
        json={"name": "404 对照改名"},
        headers=_write_headers(csrf, version=1),
    )
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["data"]["version"] == 2
