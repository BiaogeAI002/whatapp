"""F03 成员邀请 —— 404 一格：未知 id 的邀请详情。

出口层级（L2 资源取行）：
  * `invitation_svc.get_invitation` 按 `(tenant_id, invitation_id)` 取行，`None` → 404「邀请不存在」
    （`app/modules/identity/services/invitations.py:359`）；越租户与不存在统一 404 防枚举。

门清单（§7.4，逐门说明是被绕开还是被前置返回挡住）：
  1. `dependencies=[Depends(M_SESSION)]` → 401；本用例带完整会话。
     `members.invite` 属 `ADMIN_PERMISSIONS`（`identity/security.py:81`），管理员强制 MFA，
     所以登录走 `202 challenge → verify(TOTP) → GET /auth/csrf`；零权限成员才会直发 200。
  2. `_require_permission(actor_view, "members.invite")` → 403；actor 持该码，走不到。
  3. GET 只读：不校验 CSRF、无 If-Match。
  4. 422 参数门：`invitation_id` 用合法 UUID。
  权限判定先于查找（handler 注释写明），所以无权者连存在性差异都拿不到；
  本用例测的是「有权限 + 不存在」这一条出口。

正向对照：先用同一 actor 发放一条真实邀请（`POST /members/invitations`），
再把同一路径的 id 换成它 → 200，证明 404 来自取行而不是别的门。
"""

import uuid

import pyotp
from sqlalchemy import text
from totp_helpers import _totp_now

from app.modules.identity import security as sec

_ORIGIN = {"Origin": "http://testserver"}
_PASSWORD = "correct-password-123"
_NOT_FOUND = "邀请不存在"


def _seed_inviter(client, db_engine, make_tenant, make_user, mfa_keyring):
    """租户 + active 成员 + 持 members.invite 的角色，MFA 直登；返回 (tenant, csrf, member_id)。"""
    tenant = make_tenant()
    user_id = str(uuid.uuid4())
    mfa_secret = pyotp.random_base32()
    user = make_user(
        id=user_id,
        password_hash=sec.hash_password(_PASSWORD),
        mfa_secret_ref=mfa_keyring.encrypt(mfa_secret, context=f"user-mfa:{user_id}"),
    )
    member_id = str(uuid.uuid4())
    login_name = f"inv404-{uuid.uuid4().hex[:8]}"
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
            {"t": tenant["id"], "id": str(uuid.uuid4()), "r": role_id, "code": "members.invite"},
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
    return tenant, csrf, member_id


def _create_invitation(client, csrf: str, *, login_name: str) -> str:
    """发放一条真实邀请，返回其 id（202 受理；id 在 data.resource.id 里）。"""
    response = client.post(
        "/api/v1/members/invitations",
        json={
            "email": f"{login_name}@example.com",
            "login_name": login_name,
            "role_ids": [],
        },
        headers={
            **_ORIGIN,
            "X-CSRF-Token": csrf,
            "Idempotency-Key": f"inv-404-{uuid.uuid4().hex[:12]}",
        },
    )
    assert response.status_code == 202, response.text
    resource = response.json()["data"]["resource"]
    assert resource["type"] == "invitation", response.text
    return str(resource["id"])


def test_get_unknown_invitation_returns_not_found(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    _, csrf, _ = _seed_inviter(
        client, db_engine, make_tenant, make_user, mfa_keyring
    )
    real_invitation = _create_invitation(client, csrf, login_name="invited404")

    response = client.get(f"/api/v1/members/invitations/{uuid.uuid4()}")
    assert response.status_code == 404, response.text
    payload = response.json()
    assert payload["error"]["code"] == "RESOURCE_NOT_FOUND", payload
    assert payload["error"]["message"] == _NOT_FOUND, payload
    assert payload["error"]["details"] is None, payload

    # 正向对照：同一 actor、同一路径，目标换成刚发放的真实邀请 → 200。
    allowed = client.get(f"/api/v1/members/invitations/{real_invitation}")
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["data"]["id"] == real_invitation
