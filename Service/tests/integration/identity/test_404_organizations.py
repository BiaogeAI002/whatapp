"""F03 组织 —— 404 两格：未知 id 的 PATCH 与 disable。

出口层级（L2 资源取行）：
  * `orgs.update_organization` 按 `(tenant_id, id)` 取行，`None` → 404「组织不存在」
    （`app/modules/identity/services/organizations.py:244`）；
  * `orgs.disable_organization` 同样先取行，`None` → 404「组织不存在」（同文件 `:324`）。
  两处都是「私有资源越租户统一 404 防枚举」，且都发生在版本/引用门之前。

门清单（§7.4，逐门说明是被绕开还是被前置返回挡住）：
  1. `dependencies=[Depends(M_SESSION)]` → 401；本用例带完整会话。
     `organizations.update` 属 `ADMIN_PERMISSIONS`，管理员强制 MFA，所以登录走
     `202 challenge → verify(TOTP) → GET /auth/csrf`；零权限成员才会直发 200 会话。
  2. `_require_permission(actor_view, "organizations.update")` → 403；actor 持该码，走不到。
  3. `check_csrf(request, session_id)` → 403；带 Origin + 该会话 X-CSRF-Token。
  4. `_if_match_version(request)`（仅 PATCH）→ 缺头 428、非法 400；带合法 `If-Match: "1"`。
  5. 422 参数门：`organization_id` 用合法 UUID；PATCH body 只带白名单字段 `{"name": ...}`。
  取行之后的版本门 409、引用门 409（子组织/成员挂靠）都只对已存在的行生效，
  所以不存在 id 必然先落 404。

两个用例都带正向对照（同 actor、同请求头，目标换成种子里真实存在的组织），
确保 404 来自取行而不是别的门。
"""

import uuid

import pyotp
from sqlalchemy import text
from totp_helpers import _totp_now

from app.modules.identity import security as sec

_ORIGIN = {"Origin": "http://testserver"}
_PASSWORD = "correct-password-123"
_NOT_FOUND = "组织不存在"


def _seed_org_admin(client, db_engine, make_tenant, make_user, mfa_keyring):
    """租户 + active 成员 + 持 organizations.update 的角色，MFA 直登。

    返回 `(tenant, csrf)`；组织行由用例各自 `_seed_org` 落库。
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
    login_name = f"org404-{uuid.uuid4().hex[:8]}"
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
        role_id = str(uuid.uuid4())
        connection.execute(
            text(
                "INSERT INTO roles (tenant_id,id,created_at,updated_at,version,name,enabled)"
                " VALUES (UNHEX(REPLACE(:t,'-','')),UNHEX(REPLACE(:r,'-','')),NOW(),NOW(),1,"
                ":name,1)"
            ),
            {"t": tenant["id"], "r": role_id, "name": f"role-{login_name}"},
        )
        connection.execute(
            text(
                "INSERT INTO role_permissions"
                " (tenant_id,id,created_at,updated_at,version,role_id,permission_code)"
                " VALUES (UNHEX(REPLACE(:t,'-','')),UNHEX(REPLACE(:id,'-','')),NOW(),NOW(),1,"
                " UNHEX(REPLACE(:r,'-','')),:code)"
            ),
            {
                "t": tenant["id"],
                "id": str(uuid.uuid4()),
                "r": role_id,
                "code": "organizations.update",
            },
        )
        connection.execute(
            text(
                "INSERT INTO member_roles"
                " (tenant_id,id,created_at,updated_at,version,membership_id,role_id)"
                " VALUES (UNHEX(REPLACE(:t,'-','')),UNHEX(REPLACE(:id,'-','')),NOW(),NOW(),1,"
                " UNHEX(REPLACE(:m,'-','')),UNHEX(REPLACE(:r,'-','')))"
            ),
            {"t": tenant["id"], "id": str(uuid.uuid4()), "m": member_id, "r": role_id},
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
    return tenant, csrf


def _seed_org(db_engine, tenant_id: str, *, name: str) -> str:
    """根组织落库（parent_id 为 NULL，parent_key/root_key 是生成列，不手写）。"""
    org_id = str(uuid.uuid4())
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO organizations (tenant_id,id,created_at,updated_at,version,"
                "parent_id,name,kind,enabled)"
                " VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:org,'-','')),"
                "NOW(),NOW(),1,NULL,:name,'department',1)"
            ),
            {"tenant": tenant_id, "org": org_id, "name": name},
        )
    return org_id


def _headers(csrf: str, *, version: int | None = None) -> dict[str, str]:
    value = {**_ORIGIN, "X-CSRF-Token": csrf}
    if version is not None:
        value["If-Match"] = f'"{version}"'
    return value


def test_patch_unknown_organization_returns_not_found(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    tenant, csrf = _seed_org_admin(
        client, db_engine, make_tenant, make_user, mfa_keyring
    )
    real_org = _seed_org(db_engine, tenant["id"], name="404 对照组织")

    response = client.patch(
        f"/api/v1/organizations/{uuid.uuid4()}",
        json={"name": "不存在的组织"},
        headers=_headers(csrf, version=1),
    )
    assert response.status_code == 404, response.text
    payload = response.json()
    assert payload["error"]["code"] == "RESOURCE_NOT_FOUND", payload
    assert payload["error"]["message"] == _NOT_FOUND, payload
    assert payload["error"]["details"] is None, payload

    # 正向对照：同一 actor、同一套请求头，目标换成真实组织（version=1）→ 200。
    allowed = client.patch(
        f"/api/v1/organizations/{real_org}",
        json={"name": "404 对照改名"},
        headers=_headers(csrf, version=1),
    )
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["data"]["version"] == 2


def test_disable_unknown_organization_returns_not_found(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    tenant, csrf = _seed_org_admin(
        client, db_engine, make_tenant, make_user, mfa_keyring
    )
    real_org = _seed_org(db_engine, tenant["id"], name="404 停用对照组织")

    response = client.post(
        f"/api/v1/organizations/{uuid.uuid4()}/disable",
        headers=_headers(csrf),
    )
    assert response.status_code == 404, response.text
    payload = response.json()
    assert payload["error"]["code"] == "RESOURCE_NOT_FOUND", payload
    assert payload["error"]["message"] == _NOT_FOUND, payload
    assert payload["error"]["details"] is None, payload

    # 正向对照：真实组织无子组织、无成员挂靠 → 停用 200，enabled 转 False、版本递增。
    allowed = client.post(
        f"/api/v1/organizations/{real_org}/disable",
        headers=_headers(csrf),
    )
    assert allowed.status_code == 200, allowed.text
    body = allowed.json()["data"]
    assert body["enabled"] is False
    assert body["version"] == 2
