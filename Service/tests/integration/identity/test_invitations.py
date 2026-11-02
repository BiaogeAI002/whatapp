"""成员邀请（F02 API02）：202 Job 发放、一次性令牌、L3 原子 accept 与契约补口详情读取。

钉住契约要点：Idempotency-Key 存在 + 16-128 ASCII（同键重放返回原资源的完整语义
留 T05 幂等基建，本轮不自造存储）；发放与详情同收 members.invite 权限门
（零权限/restricted 会话403）；202 Job 形状且 resource.url/status_url 指向
真实可读路由；job_runs 同事务落 succeeded 行；令牌明文只在 202 响应出现一次、
库存 sha256（O4）；accept 新身份建号并沿 SM02 invited→active 唯一合法边转正
（version/authz_version 各 +1）；已存在 user 必须携 current_password 归属证明
（缺失/错误401 INVALID_CREDENTIALS，携 new_password 仍422 且绝不写入）；
重放 409 与过期 410 TOKEN_EXPIRED 分开报；跨租户角色 422；email 字面格式
对齐机读 format:email；邀请详情只回 email_masked 脱敏视图；作业读取按租户隔离。
"""

import uuid
from datetime import UTC, datetime, timedelta

import pyotp
import pytest
from fastapi import Request
from sqlalchemy import text
from totp_helpers import _totp_now

from app.modules.identity import api as identity_api
from app.modules.identity import security as sec
from app.modules.identity.services import invitations as inv_svc
from app.modules.identity.services import members as member_svc
from app.modules.identity.services.common import ServiceError

_IDEM_KEY = "invite-idem-key-0123456789"  # 16-128 ASCII 合规样例
_ORIGIN = {"Origin": "http://testserver"}

_JOB_COLUMNS = {
    "id",
    "kind",
    "status",
    "processed",
    "succeeded",
    "failed",
    "resource",
    "result_resource",
    "error_code",
    "created_at",
    "status_url",
    "version",
    "retry_of_job_id",
    "cancel_requested_at",
}


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _write_headers(csrf: str, **extra: str) -> dict[str, str]:
    return {"Origin": "http://testserver", "X-CSRF-Token": csrf, **extra}


def _seed_member_row(
    db_engine, tenant_id: str, user_id: str, *, login_name: str, now: datetime
) -> str:
    member_id = str(uuid.uuid4())
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO memberships (tenant_id,id,created_at,updated_at,version,user_id,"
                " login_name,display_name,status,authz_version)"
                " VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:member,'-','')),:now,"
                ":now,1,UNHEX(REPLACE(:user,'-','')),:login_name,:display,'active',1)"
            ),
            {
                "tenant": tenant_id,
                "member": member_id,
                "user": user_id,
                "login_name": login_name,
                "display": login_name,
                "now": now,
            },
        )
    return member_id


def _grant_codes(
    db_engine, tenant_id: str, member_id: str, *, role_name: str, codes: tuple[str, ...]
) -> str:
    """角色 + 权限码 + 成员绑定一次落库；permissions 字典表被逐用例清库，
    role_permissions 存码字符串不依赖字典表存在。"""
    now = _now()
    role_id = str(uuid.uuid4())
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO roles (tenant_id,id,created_at,updated_at,version,name,enabled)"
                " VALUES (UNHEX(REPLACE(:t,'-','')),UNHEX(REPLACE(:r,'-','')),:now,:now,1,:name,1)"
            ),
            {"t": tenant_id, "r": role_id, "now": now, "name": role_name},
        )
        if codes:
            connection.execute(
                text(
                    "INSERT INTO role_permissions"
                    " (tenant_id,id,created_at,updated_at,version,role_id,permission_code)"
                    " VALUES (UNHEX(REPLACE(:t,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
                    " UNHEX(REPLACE(:r,'-','')),:code)"
                ),
                [
                    {
                        "t": tenant_id,
                        "id": str(uuid.uuid4()),
                        "now": now,
                        "r": role_id,
                        "code": code,
                    }
                    for code in codes
                ],
            )
        connection.execute(
            text(
                "INSERT INTO member_roles"
                " (tenant_id,id,created_at,updated_at,version,membership_id,role_id)"
                " VALUES (UNHEX(REPLACE(:t,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
                " UNHEX(REPLACE(:m,'-','')),UNHEX(REPLACE(:r,'-','')))"
            ),
            {"t": tenant_id, "id": str(uuid.uuid4()), "now": now, "m": member_id, "r": role_id},
        )
    return role_id


def _seed_plain_role(db_engine, tenant_id: str, *, role_name: str = "受邀角色") -> str:
    """无权限码的角色：新成员登录不触发管理员 MFA 门槛，仅用于角色绑定断言。"""
    now = _now()
    role_id = str(uuid.uuid4())
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO roles (tenant_id,id,created_at,updated_at,version,name,enabled)"
                " VALUES (UNHEX(REPLACE(:t,'-','')),UNHEX(REPLACE(:r,'-','')),:now,:now,1,:name,1)"
            ),
            {"t": tenant_id, "r": role_id, "now": now, "name": role_name},
        )
    return role_id


def _login_password(client, tenant, login_name: str) -> str:
    login = client.post(
        "/api/v1/auth/login",
        json={
            "tenant_code": tenant["code"],
            "username": login_name,
            "password": "correct-password-123",
        },
        headers=_ORIGIN,
    )
    assert login.status_code == 200, login.text
    csrf = client.get("/api/v1/auth/csrf").json()["data"]["token"]
    return csrf


def _seed_operator(
    client,
    db_engine,
    make_tenant,
    make_user,
    mfa_keyring,
    *,
    login_name: str = "inviter",
    codes: tuple[str, ...] = ("members.invite",),
    mfa_secret: str | None = None,
    tenant_status: str = "active",
):
    """租户 + active 成员 + 登录：默认持 members.invite（发放与详情同门），
    带管理码自动配 MFA 直登（P1 管理员强制 MFA）；codes=() 得零权限直登成员；
    tenant_status=suspended 得 restricted 会话（权限交集被裁剪）。返回 (tenant, csrf)。"""
    if codes and mfa_secret is None:
        mfa_secret = pyotp.random_base32()
    tenant = make_tenant(status=tenant_status)
    user_id = str(uuid.uuid4())
    mfa_ref = (
        mfa_keyring.encrypt(mfa_secret, context=f"user-mfa:{user_id}")
        if mfa_secret
        else None
    )
    user = make_user(
        id=user_id,
        password_hash=sec.hash_password("correct-password-123"),
        mfa_secret_ref=mfa_ref,
    )
    member_id = _seed_member_row(
        db_engine, tenant["id"], user_id, login_name=login_name, now=user["created_at"]
    )
    if codes:
        _grant_codes(
            db_engine,
            tenant["id"],
            member_id,
            role_name=f"role-{login_name}",
            codes=codes,
        )
    if mfa_secret:
        challenge = client.post(
            "/api/v1/auth/login",
            json={
                "tenant_code": tenant["code"],
                "username": login_name,
                "password": "correct-password-123",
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
    else:
        csrf = _login_password(client, tenant, login_name)
    return tenant, csrf


def _invite(
    client,
    csrf: str,
    *,
    email: str = "juniper.wang@example.com",
    login_name: str = "invitee1",
    role_ids: tuple[str, ...] = (),
    organization_id: str | None = None,
    idempotency_key: str | None = _IDEM_KEY,
    headers_extra: dict | None = None,
):
    payload: dict = {
        "email": email,
        "login_name": login_name,
        "role_ids": list(role_ids),
    }
    if organization_id is not None:
        payload["organization_id"] = organization_id
    headers = _write_headers(csrf)
    if idempotency_key is not None:
        headers["Idempotency-Key"] = idempotency_key
    if headers_extra:
        headers.update(headers_extra)
    return client.post("/api/v1/members/invitations", json=payload, headers=headers)


def _seed_invitation_row(
    db_engine,
    tenant_id: str,
    *,
    token: str,
    email: str = "expired.guest@example.com",
    login_name: str = "expiredguest",
    expires_delta: timedelta = timedelta(hours=-1),
    consumed_at: datetime | None = None,
) -> None:
    now = _now()
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO member_invitations"
                " (tenant_id,id,created_at,updated_at,version,email,login_name,organization_id,"
                " role_ids,token_hash,expires_at,consumed_at)"
                " VALUES (UNHEX(REPLACE(:t,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
                " :email,:login_name,NULL,'[]',:hash,:exp,:consumed)"
            ),
            {
                "t": tenant_id,
                "id": str(uuid.uuid4()),
                "now": now,
                "email": email,
                "login_name": login_name,
                "hash": sec.token_hash(token),
                "exp": now + expires_delta,
                "consumed": consumed_at,
            },
        )


def _invitation_row(db_engine, invitation_id: str) -> dict:
    with db_engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT email,login_name,token_hash,consumed_at FROM member_invitations"
                " WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": invitation_id},
        ).mappings().one()
    return dict(row)


# ---- 发放：202 Job 形状、可读 URL、同事务 job_runs、令牌一次性 ----


def test_create_invitation_issues_202_job_with_readable_urls(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    # 详情读取有 members.invite 权限门（管理码→MFA 登录），发放/作业读取无权限门
    tenant, csrf = _seed_operator(
        client,
        db_engine,
        make_tenant,
        make_user,
        mfa_keyring,
        codes=("members.invite",),
        mfa_secret=pyotp.random_base32(),
    )
    role_id = _seed_plain_role(db_engine, tenant["id"])

    created = _invite(client, csrf, role_ids=(role_id,))
    assert created.status_code == 202, created.text
    # 一次性明文只在信封层出现一次：Job DTO 白名单内不得混入令牌
    assert set(created.json()) == {"data", "invitation_token", "trace_id"}
    token = created.json()["invitation_token"]
    assert 16 <= len(token) <= 256
    assert created.headers["cache-control"] == "no-store"
    assert created.headers["etag"] == '"1"'

    job = created.json()["data"]
    assert set(job) == _JOB_COLUMNS
    assert job["kind"] == "member_invitation"
    assert job["status"] == "succeeded"
    assert (job["processed"], job["succeeded"], job["failed"]) == (1, 1, 0)
    assert job["error_code"] is None and job["result_resource"] is None
    invitation_id = job["resource"]["id"]
    assert job["resource"]["type"] == "invitation"
    assert job["resource"]["url"] == f"/api/v1/members/invitations/{invitation_id}"
    assert job["status_url"] == f"/api/v1/jobs/{job['id']}"

    # resource.url / status_url 必须落到真实可读路由（契约补口：邀请详情 GET）
    detail = client.get(job["resource"]["url"])
    assert detail.status_code == 200, detail.text
    assert detail.json()["data"]["id"] == invitation_id
    job_read = client.get(job["status_url"])
    assert job_read.status_code == 200, job_read.text
    assert job_read.json()["data"] == job

    # 库内只存 sha256：token_hash 命中且任何列都不落明文（O4 全局唯一由 uq 兜底）
    row = _invitation_row(db_engine, invitation_id)
    assert row["token_hash"] == sec.token_hash(token)
    assert token not in " ".join(str(value) for value in row.values())

    # job_runs 同事务落 succeeded 行：同步发放不做假 worker
    with db_engine.connect() as connection:
        run = connection.execute(
            text(
                "SELECT kind,status,processed,succeeded,failed,attempt,error_code,"
                " initiator_type,expected_resource_version,"
                " LOWER(CONCAT_WS('-',SUBSTR(HEX(resource_id),1,8),SUBSTR(HEX(resource_id),9,4),"
                " SUBSTR(HEX(resource_id),13,4),SUBSTR(HEX(resource_id),17,4),"
                " SUBSTR(HEX(resource_id),21)))"
                " FROM job_runs WHERE tenant_id=UNHEX(REPLACE(:t,'-',''))"
                " AND id=UNHEX(REPLACE(:j,'-',''))"
            ),
            {"t": tenant["id"], "j": job["id"]},
        ).one()
    assert run[0] == "member_invitation"
    assert run[1:5] == ("succeeded", 1, 1, 0)
    assert run[5] == 1 and run[6] is None
    assert run[7] == "member" and run[8] == 1
    assert run[9] == invitation_id


# ---- 发放：幂等键 / 会话 / CSRF 门槛 ----


def test_create_invitation_requires_valid_idempotency_key(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    _, csrf = _seed_operator(
        client, db_engine, make_tenant, make_user, mfa_keyring
    )

    missing = _invite(client, csrf, idempotency_key=None)
    assert missing.status_code == 400, missing.text
    assert missing.json()["error"]["code"] == "INVALID_REQUEST"
    assert "Idempotency-Key" in missing.json()["error"]["message"]

    too_short = _invite(client, csrf, idempotency_key="k" * 15)
    assert too_short.status_code == 400, too_short.text
    too_long = _invite(client, csrf, idempotency_key="k" * 129)
    assert too_long.status_code == 400, too_long.text
    for failure in (too_short, too_long):
        message = failure.json()["error"]["message"]
        assert "16-128" in message and "ASCII" in message

    # 边界内 16 位 ASCII 放行：202（完整重放语义留 T05，本轮不校验同键同内容）
    ok = _invite(client, csrf, idempotency_key="k" * 16)
    assert ok.status_code == 202, ok.text


def test_idempotency_key_guard_rejects_non_ascii_header_value():
    # httpx 客户端编不出非 ASCII 头；真实 ASGI 链路按 latin-1 解码送达
    # （如 é = 0xE9）——直调守卫钉住 isascii 分支，路由其余门槛见上一用例
    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/api/v1/members/invitations",
        "raw_path": b"/api/v1/members/invitations",
        "query_string": b"",
        "root_path": "",
        "headers": [(b"idempotency-key", "café-key-12345678".encode("latin-1"))],
        "client": ("testclient", 50000),
        "server": ("testserver", 80),
    }
    with pytest.raises(ServiceError) as excinfo:
        identity_api._require_idempotency_key(Request(scope))
    err = excinfo.value
    assert (err.code, err.status_code) == ("INVALID_REQUEST", 400)
    assert "16-128" in err.message and "ASCII" in err.message


def test_create_invitation_requires_session_and_csrf(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    # 默认操作者持 members.invite：能穿过权限门，钉住其后的 Origin/CSRF 语义
    _, csrf = _seed_operator(
        client, db_engine, make_tenant, make_user, mfa_keyring
    )
    no_origin = client.post(
        "/api/v1/members/invitations",
        json={"email": "a@example.com", "login_name": "x1", "role_ids": []},
        headers={"Idempotency-Key": _IDEM_KEY},
    )
    assert no_origin.status_code == 403, no_origin.text
    assert "Origin" in no_origin.json()["error"]["message"]
    bad_csrf = client.post(
        "/api/v1/members/invitations",
        json={"email": "a@example.com", "login_name": "x2", "role_ids": []},
        headers=_write_headers("not-the-csrf", **{"Idempotency-Key": _IDEM_KEY}),
    )
    assert bad_csrf.status_code == 403, bad_csrf.text
    assert "CSRF" in bad_csrf.json()["error"]["message"]

    # O 面 accept 无会话可绑 CSRF，但与既有 O 写端点同源拒绝跨站 Origin
    no_origin_accept = client.post(
        "/api/v1/invitations/accept",
        json={"invitation_token": "unused-token-0123456789abcdef"},
    )
    assert no_origin_accept.status_code == 403, no_origin_accept.text

    # 缺会话 401：清掉 Cookie 后先死在认证（权限门/CSRF 之前）
    client.cookies.clear()
    anonymous = _invite(client, csrf)
    assert anonymous.status_code == 401, anonymous.text
    assert anonymous.json()["error"]["code"] == "AUTH_REQUIRED"


def test_create_invitation_gated_by_members_invite_permission(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    # 零权限成员（直登非管理员）→ 发放 403：权限门在 Origin/CSRF/幂等键之前
    _, plain_csrf = _seed_operator(
        client,
        db_engine,
        make_tenant,
        make_user,
        mfa_keyring,
        login_name="bystander",
        codes=(),
    )
    denied = _invite(client, plain_csrf)
    assert denied.status_code == 403, denied.text
    assert denied.json()["error"]["code"] == "FORBIDDEN"
    assert denied.json()["error"]["message"] == "权限不足"

    # restricted 会话：持 members.invite 但租户 suspended——读侧交集裁剪后该码
    # 不在 RESTRICTED_ALLOWED_PERMISSIONS，同门 403（挂起租户不得继续发放）
    _, restricted_csrf = _seed_operator(
        client,
        db_engine,
        make_tenant,
        make_user,
        mfa_keyring,
        login_name="limboadmin",
        tenant_status="suspended",
    )
    restricted = _invite(client, restricted_csrf, login_name="blocked-by-restrict")
    assert restricted.status_code == 403, restricted.text
    assert restricted.json()["error"]["code"] == "FORBIDDEN"
    assert restricted.json()["error"]["message"] == "权限不足"

    # 持 members.invite 的正常管理员 →202（与 GET 详情同门对称）
    client.cookies.clear()
    _, admin_csrf = _seed_operator(
        client, db_engine, make_tenant, make_user, mfa_keyring, login_name="inviter-pro"
    )
    allowed = _invite(client, admin_csrf, login_name="issued-by-perm")
    assert allowed.status_code == 202, allowed.text


def test_create_invitation_rejects_malformed_email(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    # 机读 format:email 的运行时对齐（依赖无 email-validator，不引新依赖）：
    # 保守字面校验——必须单 @、无空白、域名带点，违者请求参数 422
    _, csrf = _seed_operator(
        client, db_engine, make_tenant, make_user, mfa_keyring
    )
    for bad_email in ("not-an-email", "missing-at-sign", "a@b", "a b@example.com"):
        rejected = _invite(client, csrf, email=bad_email, login_name="mailcheck")
        assert rejected.status_code == 422, (bad_email, rejected.text)
        assert rejected.json()["error"]["code"] == "VALIDATION_FAILED"
    # 合法格式放行（边界内对照组）
    ok = _invite(client, csrf, email="ok-mail@example.com", login_name="mailcheck")
    assert ok.status_code == 202, ok.text


def test_create_invitation_rejects_cross_tenant_role_and_org(
    client, db_engine, make_tenant, make_user, mfa_keyring, make_organization
):
    _, csrf = _seed_operator(
        client, db_engine, make_tenant, make_user, mfa_keyring
    )
    foreign_role = _seed_plain_role(db_engine, make_tenant()["id"], role_name="他租户角色")

    cross_role = _invite(client, csrf, role_ids=(foreign_role,))
    assert cross_role.status_code == 422, cross_role.text
    assert cross_role.json()["error"]["code"] == "VALIDATION_FAILED"
    assert cross_role.json()["error"]["message"] == "role_ids 含非本租户角色"

    foreign_org = make_organization(tenant_id=make_tenant()["id"])
    cross_org = _invite(client, csrf, organization_id=foreign_org["id"])
    assert cross_org.status_code == 404, cross_org.text
    assert cross_org.json()["error"]["code"] == "RESOURCE_NOT_FOUND"

    blank = client.post(
        "/api/v1/members/invitations",
        json={"email": "b@example.com", "login_name": "  ", "role_ids": []},
        headers=_write_headers(csrf, **{"Idempotency-Key": _IDEM_KEY}),
    )
    assert blank.status_code == 400, blank.text
    assert blank.json()["error"]["code"] == "INVALID_REQUEST"


# ---- 接受：新身份建号 → SM02 invited→active → 绑角色 ----


def test_accept_new_identity_activates_membership_and_binds_roles(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    tenant, csrf = _seed_operator(
        client,
        db_engine,
        make_tenant,
        make_user,
        mfa_keyring,
        codes=("members.invite", "audit.read"),
    )
    role_id = _seed_plain_role(db_engine, tenant["id"])
    created = _invite(client, csrf, login_name="newbie", role_ids=(role_id,))
    assert created.status_code == 202, created.text
    token = created.json()["invitation_token"]
    invitation_id = created.json()["data"]["resource"]["id"]

    accepted = client.post(
        "/api/v1/invitations/accept",
        json={
            "invitation_token": token,
            "login_name": "newbie",
            "new_password": "set-by-invitee-1",
        },
        headers=_ORIGIN,
    )
    assert accepted.status_code == 201, accepted.text
    member = accepted.json()["data"]
    assert set(member) == {
        "id",
        "display_name",
        "organization_id",
        "status",
        "role_ids",
        "version",
    }
    # SM02 激活唯一合法边：接受事务内建 invited 行再迁 active，version/authz_version 各 +1
    assert member["status"] == "active"
    assert member["role_ids"] == [role_id]
    assert member["display_name"] == "newbie"
    assert member["version"] == 2
    assert accepted.headers["etag"] == '"2"'

    with db_engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT m.status,m.version,m.authz_version,"
                " LOWER(CONCAT_WS('-',SUBSTR(HEX(m.user_id),1,8),SUBSTR(HEX(m.user_id),9,4),"
                " SUBSTR(HEX(m.user_id),13,4),SUBSTR(HEX(m.user_id),17,4),"
                " SUBSTR(HEX(m.user_id),21))),"
                " (SELECT password_hash FROM users u WHERE u.id=m.user_id)"
                " FROM memberships m"
                " WHERE m.tenant_id=UNHEX(REPLACE(:t,'-','')) AND m.id=UNHEX(REPLACE(:m,'-',''))"
            ),
            {"t": tenant["id"], "m": member["id"]},
        ).one()
    assert (row[0], row[1], row[2]) == ("active", 2, 2)
    assert sec.verify_password(row[4], "set-by-invitee-1")
    assert row[4] != "set-by-invitee-1" and row[4].startswith("$argon2")

    # 角色绑定与邀请消费落在同一 accept 事务
    with db_engine.connect() as connection:
        bound = connection.execute(
            text(
                "SELECT COUNT(*) FROM member_roles"
                " WHERE tenant_id=UNHEX(REPLACE(:t,'-',''))"
                " AND membership_id=UNHEX(REPLACE(:m,'-',''))"
                " AND role_id=UNHEX(REPLACE(:r,'-',''))"
            ),
            {"t": tenant["id"], "m": member["id"], "r": role_id},
        ).scalar_one()
    assert bound == 1
    assert _invitation_row(db_engine, invitation_id)["consumed_at"] is not None
    audit_rows = client.get(
        "/api/v1/audit-logs",
        params={"action": "member.roles_changed"},
    ).json()["data"]
    matched = [
        row for row in audit_rows if row["resource_id"] == member["id"]
    ]
    assert len(matched) == 1
    assert matched[0]["actor_id"] == member["id"]
    assert matched[0]["redacted_diff"] == {
        "before_role_ids": [],
        "after_role_ids": [role_id],
    }

    # 新身份凭本人设置的密码直接登录（角色无管理码，不触发 MFA 门槛）
    client.cookies.clear()
    login = client.post(
        "/api/v1/auth/login",
        json={
            "tenant_code": tenant["code"],
            "username": "newbie",
            "password": "set-by-invitee-1",
        },
        headers=_ORIGIN,
    )
    assert login.status_code == 200, login.text


def test_accept_invitation_audit_failure_rolls_back_token_member_and_roles(
    client,
    db_engine,
    make_tenant,
    make_user,
    mfa_keyring,
    monkeypatch,
):
    from app.modules.identity import audit

    tenant, csrf = _seed_operator(
        client, db_engine, make_tenant, make_user, mfa_keyring
    )
    role_id = _seed_plain_role(db_engine, tenant["id"])
    created = _invite(
        client,
        csrf,
        login_name="auditrollback",
        role_ids=(role_id,),
    )
    token = created.json()["invitation_token"]
    invitation_id = created.json()["data"]["resource"]["id"]

    def fail(*args, **kwargs):
        del args, kwargs
        raise ServiceError("INTERNAL", "audit failed", status_code=500)

    monkeypatch.setattr(audit, "record_tenant_audit", fail)
    accepted = client.post(
        "/api/v1/invitations/accept",
        json={
            "invitation_token": token,
            "login_name": "auditrollback",
            "new_password": "set-by-invitee-2",
        },
        headers=_ORIGIN,
    )
    assert accepted.status_code == 500
    assert _invitation_row(db_engine, invitation_id)["consumed_at"] is None
    with db_engine.connect() as connection:
        member_count = connection.execute(
            text(
                "SELECT COUNT(*) FROM memberships "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND login_name='auditrollback'"
            ),
            {"tenant": tenant["id"]},
        ).scalar_one()
    assert member_count == 0


# ---- 接受：重放 409 / 未知 404 / 过期 410 分开报 ----


def test_accept_replay_conflicts_and_unknown_token_404(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    _, csrf = _seed_operator(
        client, db_engine, make_tenant, make_user, mfa_keyring
    )
    created = _invite(client, csrf, login_name="onetime")
    token = created.json()["invitation_token"]

    first = client.post(
        "/api/v1/invitations/accept",
        json={
            "invitation_token": token,
            "login_name": "onetime",
            "new_password": "first-accept-pass-1",
        },
        headers=_ORIGIN,
    )
    assert first.status_code == 201, first.text

    # L3 rowcount=0 → 已消费定性 409（不是 410，也不重发成员）
    replay = client.post(
        "/api/v1/invitations/accept",
        json={
            "invitation_token": token,
            "login_name": "onetime",
            "new_password": "second-accept-pass-2",
        },
        headers=_ORIGIN,
    )
    assert replay.status_code == 409, replay.text
    assert replay.json()["error"]["code"] == "STATE_CONFLICT"
    assert replay.json()["error"]["message"] == "邀请已被使用"

    unknown = client.post(
        "/api/v1/invitations/accept",
        json={"invitation_token": "never-issued-token-0123456789"},
        headers=_ORIGIN,
    )
    assert unknown.status_code == 404, unknown.text
    assert unknown.json()["error"]["code"] == "RESOURCE_NOT_FOUND"


def test_accept_expired_invitation_returns_token_expired(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    tenant, _ = _seed_operator(client, db_engine, make_tenant, make_user, mfa_keyring)
    expired_token = "expired-invite-token-0123456789"
    _seed_invitation_row(db_engine, tenant["id"], token=expired_token)

    expired = client.post(
        "/api/v1/invitations/accept",
        json={
            "invitation_token": expired_token,
            "login_name": "expiredguest",
            "new_password": "too-late-to-join-1",
        },
        headers=_ORIGIN,
    )
    assert expired.status_code == 410, expired.text
    assert expired.json()["error"]["code"] == "TOKEN_EXPIRED"
    assert expired.json()["error"]["message"] == "邀请已过期"

    # 过期行不被消费：L3 UPDATE 的 expires_at 谓词未命中，consumed_at 保持空
    with db_engine.connect() as connection:
        consumed = connection.execute(
            text(
                "SELECT consumed_at FROM member_invitations"
                " WHERE tenant_id=UNHEX(REPLACE(:t,'-','')) AND token_hash=:h"
            ),
            {"t": tenant["id"], "h": sec.token_hash(expired_token)},
        ).scalar_one()
    assert consumed is None


# ---- 接受：已存在 user 归属证明（current_password）+ 拒改密（契约明文） ----


def test_accept_existing_user_requires_current_password_proof(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    tenant, csrf = _seed_operator(
        client, db_engine, make_tenant, make_user, mfa_keyring
    )
    existing = make_user(
        email_normalized="carol@synth.cn",
        password_hash=sec.hash_password("carol-original-pass-1"),
    )
    created = _invite(client, csrf, email="carol@synth.cn", login_name="carolw")
    token = created.json()["invitation_token"]
    invitation_id = created.json()["data"]["resource"]["id"]

    def _unconsumed() -> bool:
        return _invitation_row(db_engine, invitation_id)["consumed_at"] is None

    # 1) 携 new_password →422：即便 current_password 正确也绝不写入新密码
    overwrite = client.post(
        "/api/v1/invitations/accept",
        json={
            "invitation_token": token,
            "login_name": "carolw",
            "new_password": "hijacked-by-invite-1",
            "current_password": "carol-original-pass-1",
        },
        headers=_ORIGIN,
    )
    assert overwrite.status_code == 422, overwrite.text
    assert overwrite.json()["error"]["code"] == "VALIDATION_FAILED"
    assert overwrite.json()["error"]["message"] == "已存在用户不能通过邀请修改密码"
    assert _unconsumed()

    # 2) 缺失 current_password →401：无归属证明不绑定，令牌不误消费
    missing = client.post(
        "/api/v1/invitations/accept",
        json={"invitation_token": token, "login_name": "carolw"},
        headers=_ORIGIN,
    )
    assert missing.status_code == 401, missing.text
    assert missing.json()["error"]["code"] == "INVALID_CREDENTIALS"
    assert _unconsumed()

    # 3) 错误 current_password →401：同样不绑定、不消费
    wrong = client.post(
        "/api/v1/invitations/accept",
        json={
            "invitation_token": token,
            "login_name": "carolw",
            "current_password": "wrong-password-99",
        },
        headers=_ORIGIN,
    )
    assert wrong.status_code == 401, wrong.text
    assert wrong.json()["error"]["code"] == "INVALID_CREDENTIALS"
    assert _unconsumed()

    # 所有失败路径哈希逐字节未变（绝不触碰全局密码）
    with db_engine.connect() as connection:
        stored_hash = connection.execute(
            text("SELECT password_hash FROM users WHERE id=UNHEX(REPLACE(:id,'-',''))"),
            {"id": existing["id"]},
        ).scalar_one()
    assert stored_hash == existing["password_hash"]
    assert sec.verify_password(stored_hash, "carol-original-pass-1")

    # 4) 正确 current_password →201 绑定；哈希逐字节不变；login_name 回落邀请行
    bound = client.post(
        "/api/v1/invitations/accept",
        json={
            "invitation_token": token,
            "login_name": "carolw",
            "current_password": "carol-original-pass-1",
        },
        headers=_ORIGIN,
    )
    assert bound.status_code == 201, bound.text
    member = bound.json()["data"]
    assert member["status"] == "active"
    assert member["display_name"] == "carolw"
    assert not _unconsumed()
    with db_engine.connect() as connection:
        user_id, login_name, password_hash = connection.execute(
            text(
                "SELECT"
                " LOWER(CONCAT_WS('-',SUBSTR(HEX(m.user_id),1,8),SUBSTR(HEX(m.user_id),9,4),"
                " SUBSTR(HEX(m.user_id),13,4),SUBSTR(HEX(m.user_id),17,4),"
                " SUBSTR(HEX(m.user_id),21))),m.login_name,u.password_hash"
                " FROM memberships m JOIN users u ON u.id=m.user_id"
                " WHERE m.tenant_id=UNHEX(REPLACE(:t,'-','')) AND m.id=UNHEX(REPLACE(:m,'-',''))"
            ),
            {"t": tenant["id"], "m": member["id"]},
        ).one()
    assert user_id == existing["id"]
    assert login_name == "carolw"
    assert password_hash == existing["password_hash"]


def test_accept_rejects_new_identity_without_password_and_stale_role(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    tenant, csrf = _seed_operator(
        client, db_engine, make_tenant, make_user, mfa_keyring
    )
    no_password = _invite(client, csrf, login_name="nopass")
    # 新身份不设密码无凭据可登录：拒绝且邀请不消费（本人设密，B20）
    rejected = client.post(
        "/api/v1/invitations/accept",
        json={"invitation_token": no_password.json()["invitation_token"]},
        headers=_ORIGIN,
    )
    assert rejected.status_code == 422, rejected.text
    assert rejected.json()["error"]["code"] == "VALIDATION_FAILED"
    assert (
        rejected.json()["error"]["message"] == "新身份接受邀请须设置登录密码"
    )
    invitation_id = no_password.json()["data"]["resource"]["id"]
    assert _invitation_row(db_engine, invitation_id)["consumed_at"] is None

    # 角色在发放后被停用：接受事务内不再授予失效角色 → 422，邀请同样不消费
    role_id = _seed_plain_role(db_engine, tenant["id"], role_name="将停用角色")
    stale = _invite(client, csrf, login_name="stalerole", role_ids=(role_id,))
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE roles SET enabled=0"
                " WHERE tenant_id=UNHEX(REPLACE(:t,'-','')) AND id=UNHEX(REPLACE(:r,'-',''))"
            ),
            {"t": tenant["id"], "r": role_id},
        )
    stale_rejected = client.post(
        "/api/v1/invitations/accept",
        json={
            "invitation_token": stale.json()["invitation_token"],
            "login_name": "stalerole",
            "new_password": "stale-role-pass-1",
        },
        headers=_ORIGIN,
    )
    assert stale_rejected.status_code == 422, stale_rejected.text
    assert stale_rejected.json()["error"]["message"] == "邀请中的角色已失效"
    stale_id = stale.json()["data"]["resource"]["id"]
    assert _invitation_row(db_engine, stale_id)["consumed_at"] is None


def test_accept_existing_member_conflicts(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    tenant, csrf = _seed_operator(
        client, db_engine, make_tenant, make_user, mfa_keyring
    )
    # 已有成员的 user 再接受邀请：先过归属证明（current_password），预检 409，
    # 不产生第二条 membership
    occupied_user = make_user(
        email_normalized="daisy@synth.cn",
        password_hash=sec.hash_password("daisy-pass-1234"),
    )
    _seed_member_row(
        db_engine,
        tenant["id"],
        occupied_user["id"],
        login_name="daisy0",
        now=occupied_user["created_at"],
    )
    created = _invite(client, csrf, email="daisy@synth.cn", login_name="daisy1")
    conflicted = client.post(
        "/api/v1/invitations/accept",
        json={
            "invitation_token": created.json()["invitation_token"],
            "login_name": "daisy1",
            "current_password": "daisy-pass-1234",
        },
        headers=_ORIGIN,
    )
    assert conflicted.status_code == 409, conflicted.text
    assert conflicted.json()["error"]["message"] == "该用户已是本租户成员"

    # 同租户 login_name 已被另一成员占用（user 不同）→ 预检 409
    other_user = make_user(email_normalized="echo@synth.cn")
    _seed_member_row(
        db_engine,
        tenant["id"],
        other_user["id"],
        login_name="taken-name",
        now=other_user["created_at"],
    )
    taken = _invite(client, csrf, email="fiona@synth.cn", login_name="taken-name")
    taken_rejected = client.post(
        "/api/v1/invitations/accept",
        json={
            "invitation_token": taken.json()["invitation_token"],
            "login_name": "taken-name",
            "new_password": "taken-name-pass-1",
        },
        headers=_ORIGIN,
    )
    assert taken_rejected.status_code == 409, taken_rejected.text
    assert taken_rejected.json()["error"]["message"] == "登录名已被占用"


# ---- 服务层兜底：IntegrityError 固定文案（str(exc) 绝不进 message） ----


def test_create_invitation_integrity_fallback_keeps_fixed_message(
    make_tenant, monkeypatch
):
    tenant = make_tenant()
    # 预检被并发窗口绕过：INSERT 撞 fk_member_invitations_org → 固定 404 文案
    monkeypatch.setattr(member_svc, "_assert_org_exists", lambda *_args, **_kwargs: None)
    with pytest.raises(ServiceError) as excinfo:
        inv_svc.create_invitation(
            tenant["id"],
            actor_id=str(uuid.uuid4()),
            email="ghost@example.com",
            login_name="ghost",
            organization_id=str(uuid.uuid4()),
            role_ids=[],
        )
    err = excinfo.value
    assert (err.code, err.status_code) == ("RESOURCE_NOT_FOUND", 404)
    assert err.message == "组织不存在"
    assert "IntegrityError" not in err.message


def test_accept_integrity_fallback_login_taken_fixed_message(
    client, db_engine, make_tenant, make_user, mfa_keyring, monkeypatch
):
    tenant, _ = _seed_operator(client, db_engine, make_tenant, make_user, mfa_keyring)
    clash = make_user(email_normalized="grace@synth.cn")
    _seed_member_row(
        db_engine,
        tenant["id"],
        clash["id"],
        login_name="race-name",
        now=clash["created_at"],
    )
    token = "race-invite-token-0123456789abcdef"
    _seed_invitation_row(
        db_engine,
        tenant["id"],
        token=token,
        email="helen@synth.cn",
        login_name="race-name",
        expires_delta=timedelta(hours=1),
    )
    # 预检到插入之间被抢先占位：唯一键兜底回固定 409 文案，不拼 str(exc)
    monkeypatch.setattr(inv_svc, "_assert_login_available", lambda *_args, **_kwargs: None)
    with pytest.raises(ServiceError) as excinfo:
        inv_svc.accept_invitation(token, login_name=None, password="race-pass-1234")
    err = excinfo.value
    assert (err.code, err.status_code) == ("STATE_CONFLICT", 409)
    assert err.message == "登录名已被占用"
    assert "IntegrityError" not in err.message


# ---- 契约补口：邀请详情脱敏 + members.invite 权限门 ----


def test_invitation_detail_masks_email_and_gates_permission(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    _, admin_csrf = _seed_operator(
        client,
        db_engine,
        make_tenant,
        make_user,
        mfa_keyring,
        login_name="adminx",
        codes=("members.invite",),
        mfa_secret=pyotp.random_base32(),
    )
    created = _invite(client, admin_csrf, email="juniper.wang@example.com")
    invitation_id = created.json()["data"]["resource"]["id"]

    detail = client.get(f"/api/v1/members/invitations/{invitation_id}")
    assert detail.status_code == 200, detail.text
    data = detail.json()["data"]
    # 脱敏视图字段白名单：不回完整邮箱、不回令牌，也不序列化 tenant_id/token_hash
    assert set(data) == {
        "id",
        "email_masked",
        "login_name",
        "organization_id",
        "role_ids",
        "expires_at",
        "consumed_at",
        "version",
    }
    assert data["id"] == invitation_id
    assert data["email_masked"] == "j***@example.com"
    assert "juniper.wang@example.com" not in detail.text
    assert created.json()["invitation_token"] not in detail.text
    assert "token" not in detail.text and "token_hash" not in detail.text
    assert data["login_name"] == "invitee1"
    assert data["role_ids"] == []
    assert data["consumed_at"] is None
    assert data["version"] == 1

    # 越租户读取统一 404：他租户邀请对本租户不可见（防枚举）；
    # 无 members.invite 的 403 走独立用例（本用例操作者持权限）
    foreign_tenant = make_tenant()
    with pytest.raises(ServiceError) as excinfo:
        inv_svc.get_invitation(foreign_tenant["id"], invitation_id)
    assert (excinfo.value.code, excinfo.value.status_code) == ("RESOURCE_NOT_FOUND", 404)


def test_invitation_detail_forbidden_without_invite_permission(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    # 发放与读取同门（members.invite）：管理员先发放拿到 id
    _, admin_csrf = _seed_operator(
        client, db_engine, make_tenant, make_user, mfa_keyring, login_name="creator1"
    )
    created = _invite(client, admin_csrf, email="kate@example.com")
    assert created.status_code == 202, created.text
    invitation_id = created.json()["data"]["resource"]["id"]

    # 零权限成员读详情 →403（权限判定先于查找，租户归属轮不到判定）
    client.cookies.clear()
    _seed_operator(
        client,
        db_engine,
        make_tenant,
        make_user,
        mfa_keyring,
        login_name="reader1",
        codes=(),
    )
    denied = client.get(f"/api/v1/members/invitations/{invitation_id}")
    assert denied.status_code == 403, denied.text
    assert denied.json()["error"]["code"] == "FORBIDDEN"


# ---- 作业读取：租户隔离 ----


def test_get_job_is_tenant_scoped(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    _, csrf_a = _seed_operator(
        client, db_engine, make_tenant, make_user, mfa_keyring, login_name="op-a"
    )
    created = _invite(client, csrf_a)
    job_id = created.json()["data"]["id"]
    mine = client.get(f"/api/v1/jobs/{job_id}")
    assert mine.status_code == 200, mine.text
    assert mine.json()["data"]["id"] == job_id
    assert mine.headers["etag"] == '"1"'

    # 换租户会话读同一 job → 404（按 tenant_id 收口，防跨租户枚举）
    client.cookies.clear()
    _seed_operator(
        client, db_engine, make_tenant, make_user, mfa_keyring, login_name="op-b"
    )
    foreign = client.get(f"/api/v1/jobs/{job_id}")
    assert foreign.status_code == 404, foreign.text
    assert foreign.json()["error"]["code"] == "RESOURCE_NOT_FOUND"
