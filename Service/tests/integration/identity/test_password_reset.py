"""密码重置（F01 API01）：O 面防枚举 202 固定体、L3 一次性消费分型、改密吊销全会话。

钉住契约要点：POST /auth/password-resets 命中/未命中对调用方完全同形——恒 202
{"received": true}（契约"不返回实际用户/通知结果"），规范化响应字节级相等（剥离
per-request trace_id 后逐字节比对），响应体不含明文 token；命中才落
password_reset_tokens 行（token 只存 sha256）+ job_runs 通知意图行，未命中零
令牌/作业写入（防枚举钉死，连令牌明文都不生成；节流计数行两分支同写、不构成
存在性信号）；O 面最小节流（P5 记账 2 按 P2 先例裁决落地）：同 tenant|email
恒计数 5 次后 429 RATE_LIMITED + Retry-After，命中/未命中对 429 行为同形；
TTL 候选 30 分钟按 expires_at 列值生效；
confirm L3 原子消费分型——重放 409 STATE_CONFLICT / 过期 410 TOKEN_EXPIRED /
未知 404——消费成功后 argon2 重设密码，同一事务吊销该 user 名下全部 active
auth_sessions/platform_sessions（跨租户 M 会话一并，裁决 2），旧 Cookie /auth/me 401；
S 会话由 P4 读侧惰性失效连带。O 面无权限门但 same_origin 守卫必须过；DTO
extra=forbid、email 字面 format 校验、new_password ≤128。
明文令牌取用方式：截取 sec.new_session_token 产出（契约不回显 token，裁决 5）。
全部虚构合成数据。
"""

import json
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import text

from app.modules.identity import security as sec

_ORIGIN = {"Origin": "http://testserver"}
_RESET_URL = "/api/v1/auth/password-resets"
_CONFIRM_URL = "/api/v1/auth/password-resets/confirm"
_OLD_PASSWORD = "original-pass-123"
_NEW_PASSWORD = "rotated-pass-456"
_RESETTER_EMAIL = "reset.owner@example.com"
_RESETTER_LOGIN = "resetter"
_GHOST_EMAIL = "ghost.user@example.com"
_TYPO_EMAIL = "typo.owner@example.com"
_UNKNOWN_TENANT = "ghost-tenant-code"
_UNKNOWN_TOKEN = "never-issued-reset-token-0123456789"
_FIXED_CONSUMED_MSG = "重置令牌已被使用"
_FIXED_EXPIRED_MSG = "重置令牌已过期"
_FIXED_INVALID_MSG = "重置令牌不存在或已失效"


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _hex_id(column: str) -> str:
    # BINARY(16) 主键回读成 36 位连字符 uuid：跨表断言统一走 HEX 拼接
    return (
        f"LOWER(CONCAT_WS('-',SUBSTR(HEX({column}),1,8),SUBSTR(HEX({column}),9,4),"
        f"SUBSTR(HEX({column}),13,4),SUBSTR(HEX({column}),17,4),SUBSTR(HEX({column}),21)))"
    )


def _capture_tokens(monkeypatch) -> list[str]:
    """明文令牌不回显（裁决 5）：截取 new_session_token 产出供测试取用。"""
    captured: list[str] = []
    original = sec.new_session_token

    def _capture() -> str:
        token = original()
        captured.append(token)
        return token

    monkeypatch.setattr(sec, "new_session_token", _capture)
    return captured


def _canonical_body(response) -> bytes:
    # trace_id 是每请求相关 id（契约信封字段，不含业务信息）：剥离后其余字节
    # 必须逐字节相等——命中与未命中对调用方不可区分
    payload = response.json()
    payload.pop("trace_id", None)
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(
        "utf-8"
    )


def _add_membership(
    db_engine,
    tenant_id: str,
    user_id: str,
    *,
    login_name: str,
    status: str = "active",
    now: datetime | None = None,
) -> str:
    member_id = str(uuid.uuid4())
    stamp = now or _now()
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO memberships "
                "(tenant_id,id,created_at,updated_at,version,user_id,login_name,display_name,"
                " status,authz_version) "
                " VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:member,'-','')),:now,"
                ":now,1,UNHEX(REPLACE(:user,'-','')),:login_name,:login_name,:status,1)"
            ),
            {
                "tenant": tenant_id,
                "member": member_id,
                "user": user_id,
                "login_name": login_name,
                "status": status,
                "now": stamp,
            },
        )
    return member_id


def _seed_identity(db_engine, make_tenant, make_user):
    """active 成员 + 已知密码 user（无管理码→免 MFA 直登），返回 (tenant, user, member_id)。"""
    tenant = make_tenant()
    user = make_user(
        email_normalized=_RESETTER_EMAIL,
        password_hash=sec.hash_password(_OLD_PASSWORD),
    )
    member_id = _add_membership(
        db_engine,
        tenant["id"],
        user["id"],
        login_name=_RESETTER_LOGIN,
        now=user["created_at"],
    )
    return tenant, user, member_id


def _login(client, tenant) -> None:
    response = client.post(
        "/api/v1/auth/login",
        json={
            "tenant_code": tenant["code"],
            "username": _RESETTER_LOGIN,
            "password": _OLD_PASSWORD,
        },
        headers=_ORIGIN,
    )
    assert response.status_code == 200, response.text


def _request_reset(client, tenant_code: str, email: str, headers: dict | None = None):
    return client.post(
        _RESET_URL,
        json={"tenant_code": tenant_code, "email": email},
        headers=_ORIGIN if headers is None else headers,
    )


def _confirm(client, token: str, new_password: str = _NEW_PASSWORD, headers: dict | None = None):
    return client.post(
        _CONFIRM_URL,
        json={"token": token, "new_password": new_password},
        headers=_ORIGIN if headers is None else headers,
    )


def _reset_rows(db_engine, user_id: str | None = None) -> list[dict]:
    query = (
        "SELECT id, token_hash, expires_at, consumed_at, created_at"
        " FROM password_reset_tokens"
    )
    params: dict = {}
    if user_id is not None:
        query += " WHERE user_id=UNHEX(REPLACE(:user,'-',''))"
        params["user"] = user_id
    with db_engine.connect() as connection:
        return [dict(row) for row in connection.execute(text(query), params).mappings()]


def _notice_jobs(db_engine, tenant_id: str) -> list[tuple]:
    with db_engine.connect() as connection:
        return connection.execute(
            text(
                "SELECT kind,status,processed,succeeded,failed,attempt,initiator_type,"
                " resource_type,"
                f" {_hex_id('resource_id')},"
                f" {_hex_id('initiator_id')}"
                " FROM job_runs WHERE tenant_id=UNHEX(REPLACE(:t,'-',''))"
                " AND kind='password_reset_notice'"
            ),
            {"t": tenant_id},
        ).fetchall()


def _seed_auth_session(
    db_engine, *, tenant_id: str, membership_id: str, user_id: str, token: str
) -> str:
    session_id = str(uuid.uuid4())
    stamp = _now()
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO auth_sessions "
                "(tenant_id,id,created_at,updated_at,version,user_id,membership_id,token_hash,"
                " status,expires_at,last_seen_at,authz_version,access_mode,mfa_verified) "
                " VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:sid,'-','')),:now,:now,1,"
                "UNHEX(REPLACE(:user,'-','')),UNHEX(REPLACE(:member,'-','')),:hash,'active',"
                ":exp,:now,1,'normal',0)"
            ),
            {
                "tenant": tenant_id,
                "sid": session_id,
                "user": user_id,
                "member": membership_id,
                "hash": sec.token_hash(token),
                "exp": stamp + timedelta(days=1),
                "now": stamp,
            },
        )
    return session_id


def _seed_platform_session(db_engine, *, platform_membership_id: str, token: str) -> str:
    session_id = str(uuid.uuid4())
    stamp = _now()
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO platform_sessions "
                "(id,created_at,updated_at,version,platform_membership_id,token_hash,status,"
                " expires_at,last_seen_at,authz_version) "
                " VALUES (UNHEX(REPLACE(:sid,'-','')),:now,:now,1,"
                "UNHEX(REPLACE(:pm,'-','')),:hash,'active',:exp,:now,1)"
            ),
            {
                "sid": session_id,
                "pm": platform_membership_id,
                "hash": sec.token_hash(token),
                "exp": stamp + timedelta(days=1),
                "now": stamp,
            },
        )
    return session_id


def _seed_reset_row(db_engine, *, user_id: str, token: str, expires_delta: timedelta) -> None:
    stamp = _now()
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO password_reset_tokens "
                "(id,created_at,updated_at,version,user_id,token_hash,expires_at,consumed_at) "
                " VALUES (UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
                "UNHEX(REPLACE(:user,'-','')),:hash,:exp,NULL)"
            ),
            {
                "id": str(uuid.uuid4()),
                "now": stamp,
                "user": user_id,
                "hash": sec.token_hash(token),
                "exp": stamp + expires_delta,
            },
        )


def _auth_session_rows(db_engine, user_id: str) -> list[tuple[str, str]]:
    with db_engine.connect() as connection:
        return [
            (tenant_id, status)
            for tenant_id, status in connection.execute(
                text(
                    f"SELECT {_hex_id('tenant_id')}, status FROM auth_sessions"
                    " WHERE user_id=UNHEX(REPLACE(:u,'-',''))"
                ),
                {"u": user_id},
            )
        ]


def _platform_session_statuses(db_engine, user_id: str) -> list[str]:
    with db_engine.connect() as connection:
        return [
            status
            for (status,) in connection.execute(
                text(
                    "SELECT ps.status FROM platform_sessions ps"
                    " JOIN platform_memberships pm ON pm.id = ps.platform_membership_id"
                    " WHERE pm.user_id=UNHEX(REPLACE(:u,'-',''))"
                ),
                {"u": user_id},
            )
        ]


# ---- 发起：命中/未命中同形 202 + 命中才写入（防枚举钉死） ----


def test_request_reset_hit_and_miss_share_identical_202_body(
    client, db_engine, make_tenant, make_user, monkeypatch
):
    tenant, user, _ = _seed_identity(db_engine, make_tenant, make_user)
    # 邮箱在该租户存在但成员未激活（invited）：命中谓词要求 m.status='active'
    invited = make_user(
        email_normalized="invited.owner@example.com",
        password_hash=sec.hash_password(_OLD_PASSWORD),
    )
    _add_membership(
        db_engine,
        tenant["id"],
        invited["id"],
        login_name="invited-owner",
        status="invited",
        now=invited["created_at"],
    )
    captured = _capture_tokens(monkeypatch)

    hit = _request_reset(client, tenant["code"], user["email_normalized"])
    assert hit.status_code == 202, hit.text
    assert hit.headers["cache-control"] == "no-store"
    hit_body = hit.json()
    # 固定体精确形状：data 只有 received=true，不回显用户/通知结果
    assert set(hit_body) == {"data", "trace_id"}
    assert hit_body["data"] == {"received": True}
    assert hit_body["data"]["received"] is True
    # 响应体不含明文 token
    assert len(captured) == 1
    token = captured[0]
    assert token not in hit.text

    # 命中落库：1 行令牌 + 1 行通知意图作业
    rows = _reset_rows(db_engine, user["id"])
    assert len(rows) == 1
    assert rows[0]["token_hash"] == sec.token_hash(token)
    assert rows[0]["consumed_at"] is None
    jobs = _notice_jobs(db_engine, tenant["id"])
    assert len(jobs) == 1
    job = jobs[0]
    assert job[0] == "password_reset_notice"
    assert job[1:5] == ("succeeded", 1, 1, 0)
    # 匿名 O 面通知作业归属系统身份（member=memberships.id 语义不适用 O 面）
    assert job[5] == 1 and job[6] == "system" and job[7] == "password_reset"
    with db_engine.connect() as connection:
        token_row_id = connection.execute(
            text(f"SELECT {_hex_id('id')} FROM password_reset_tokens WHERE token_hash=:h"),
            {"h": sec.token_hash(token)},
        ).scalar_one()
    # 作业意图行挂回令牌行与目标 user（复用 complete_job，外发缺口归 DEC07）
    assert job[8] == token_row_id
    assert job[9] == user["id"]

    # 未命中三分支（用户不存在 / 租户不存在 / 邮箱错）+ 成员未激活分支：
    # 全部同码同文同形 202，且相对命中零令牌/作业增量写入
    baseline_rows = len(_reset_rows(db_engine))
    baseline_jobs = len(_notice_jobs(db_engine, tenant["id"]))
    misses = [
        (tenant["code"], _GHOST_EMAIL, "用户不存在"),
        (_UNKNOWN_TENANT, user["email_normalized"], "租户不存在"),
        (tenant["code"], _TYPO_EMAIL, "邮箱错"),
        (tenant["code"], invited["email_normalized"], "成员未激活不命中"),
    ]
    for miss_code, miss_email, reason in misses:
        miss = _request_reset(client, miss_code, miss_email)
        assert miss.status_code == 202, (reason, miss.text)
        assert miss.headers["cache-control"] == "no-store"
        # 字节级同形：剥离 trace_id 后与命中响应逐字节相等
        assert _canonical_body(miss) == _canonical_body(hit), reason
        assert token not in miss.text

    # 未命中零令牌/作业写入：不建令牌行不发作业，连令牌明文都不生成（防枚举
    # oracle 封死）；节流计数行两分支同写——仅断言令牌/作业表，不构成存在性信号
    assert len(captured) == 1
    assert len(_reset_rows(db_engine)) == baseline_rows
    assert len(_notice_jobs(db_engine, tenant["id"])) == baseline_jobs
    assert baseline_rows == 1 and baseline_jobs == 1


# ---- 发起：same_origin 守卫 + DTO 校验，全部拒绝且零写入 ----


def test_request_reset_guards_origin_and_validates_dto_without_writes(
    client, db_engine, make_tenant, make_user
):
    tenant, _user, _ = _seed_identity(db_engine, make_tenant, make_user)

    missing_origin = client.post(
        _RESET_URL,
        json={"tenant_code": tenant["code"], "email": _RESETTER_EMAIL},
    )
    assert missing_origin.status_code == 403, missing_origin.text
    assert missing_origin.json()["error"]["code"] == "FORBIDDEN"

    cross_origin = _request_reset(
        client,
        tenant["code"],
        _RESETTER_EMAIL,
        headers={"Origin": "https://evil.example"},
    )
    assert cross_origin.status_code == 403, cross_origin.text
    assert cross_origin.json()["error"]["code"] == "FORBIDDEN"

    # email 机读 format:email 的运行时字面校验（与邀请发放同规则）
    bad_email = _request_reset(client, tenant["code"], "not-an-email")
    assert bad_email.status_code == 422, bad_email.text
    assert bad_email.json()["error"]["code"] == "VALIDATION_FAILED"

    extra_field = client.post(
        _RESET_URL,
        json={"tenant_code": tenant["code"], "email": _RESETTER_EMAIL, "channel": "sms"},
        headers=_ORIGIN,
    )
    assert extra_field.status_code == 422, extra_field.text
    assert extra_field.json()["error"]["code"] == "VALIDATION_FAILED"

    # 守卫与校验全部先于服务层：零令牌行、零通知作业
    assert _reset_rows(db_engine) == []
    assert _notice_jobs(db_engine, tenant["id"]) == []


# ---- 发起：TTL 30 分钟 + INSERT 冒烟（sha256 回读、ascii_bin 大小写不折叠） ----


def test_request_reset_issues_thirty_minute_ttl_hash_row_and_hash_roundtrip(
    client, db_engine, make_tenant, make_user, monkeypatch
):
    tenant, user, _ = _seed_identity(db_engine, make_tenant, make_user)
    captured = _capture_tokens(monkeypatch)

    response = _request_reset(client, tenant["code"], user["email_normalized"])
    assert response.status_code == 202, response.text
    token = captured[0]

    rows = _reset_rows(db_engine, user["id"])
    assert len(rows) == 1
    row = rows[0]
    # INSERT 冒烟：token_hash 只存 sha256 hex、64 位精确回读，明文不落任何列
    assert len(row["token_hash"]) == 64
    assert row["token_hash"] == sec.token_hash(token)
    assert token not in " ".join(str(value) for value in row.values())
    assert row["consumed_at"] is None

    # TTL 候选 30 分钟（RESET_TOKEN_TTL 常量口径，非契约事实）：列值差精确断言
    ttl = row["expires_at"] - row["created_at"]
    assert timedelta(minutes=29, seconds=59) <= ttl <= timedelta(minutes=30)

    # ascii_bin 列原样回读 64 位混合大小写（D04 不折叠大小写，P4 教训复检）
    sentinel = uuid.uuid4().hex[:32].upper() + uuid.uuid4().hex[:32]
    assert len(sentinel) == 64
    assert sentinel != sentinel.lower()
    sentinel_id = str(uuid.uuid4())
    stamp = _now()
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO password_reset_tokens "
                "(id,created_at,updated_at,version,user_id,token_hash,expires_at,consumed_at) "
                " VALUES (UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
                "UNHEX(REPLACE(:user,'-','')),:hash,:exp,NULL)"
            ),
            {
                "id": sentinel_id,
                "now": stamp,
                "user": user["id"],
                "hash": sentinel,
                "exp": stamp + timedelta(minutes=30),
            },
        )
        readback = connection.execute(
            text(
                "SELECT token_hash FROM password_reset_tokens"
                " WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": sentinel_id},
        ).scalar_one()
    assert readback == sentinel
    assert readback != readback.lower()


# ---- 确认：argon2 轮换 + 同一事务吊销跨租户 M/P 全会话 + 旧 Cookie 401 ----


def test_confirm_rotates_password_and_revokes_all_sessions_including_cross_tenant(
    client, db_engine, make_tenant, make_user, make_platform_membership, monkeypatch
):
    tenant, user, _ = _seed_identity(db_engine, make_tenant, make_user)
    # 登录取得本租户 M 会话（无管理码→免 MFA 直登），确认前 /auth/me 必须有效
    _login(client, tenant)
    assert client.get("/api/v1/auth/me").status_code == 200

    # 跨租户：同 user 在第二租户的 active 成员 + 独立 active M 会话行
    other_tenant = make_tenant()
    other_member = _add_membership(
        db_engine,
        other_tenant["id"],
        user["id"],
        login_name="resetter-b",
        now=user["created_at"],
    )
    _seed_auth_session(
        db_engine,
        tenant_id=other_tenant["id"],
        membership_id=other_member,
        user_id=user["id"],
        token="cross-tenant-session-token-AbCdEf0123456789",
    )

    # P 会话一行（platform_memberships + platform_sessions active）
    platform_member = make_platform_membership(user_id=user["id"])
    _seed_platform_session(
        db_engine,
        platform_membership_id=platform_member["id"],
        token="platform-session-token-ZzYyXx9876543210",
    )

    captured = _capture_tokens(monkeypatch)
    requested = _request_reset(client, tenant["code"], user["email_normalized"])
    assert requested.status_code == 202, requested.text
    token = captured[0]

    confirmed = _confirm(client, token)
    assert confirmed.status_code == 204, confirmed.text
    assert confirmed.text == ""

    # 密码已轮换：argon2 真验新密码、旧密码失效
    with db_engine.connect() as connection:
        stored_hash = connection.execute(
            text("SELECT password_hash FROM users WHERE id=UNHEX(REPLACE(:id,'-',''))"),
            {"id": user["id"]},
        ).scalar_one()
    assert sec.verify_password(stored_hash, _NEW_PASSWORD)
    assert not sec.verify_password(stored_hash, _OLD_PASSWORD)

    # 裁决 2 落库精确断言：该 user 名下 auth_sessions 0 active、两租户行全 revoked
    session_rows = _auth_session_rows(db_engine, user["id"])
    assert len(session_rows) == 2
    assert {tenant_id for tenant_id, _ in session_rows} == {tenant["id"], other_tenant["id"]}
    assert all(status == "revoked" for _, status in session_rows)
    # P 会话同事务吊销（S 会话由 P4 读侧连带，本任务不直写）
    assert _platform_session_statuses(db_engine, user["id"]) == ["revoked"]

    # 令牌已消费（L3 翻转 consumed_at）
    rows = _reset_rows(db_engine, user["id"])
    assert len(rows) == 1
    assert rows[0]["consumed_at"] is not None

    # 旧 Cookie 请求 /auth/me：会话已吊销 401
    me = client.get("/api/v1/auth/me")
    assert me.status_code == 401, me.text
    assert me.json()["error"]["code"] == "AUTH_REQUIRED"


# ---- 确认：重放 409 / 未知 404 / 过期 410 分型（L3 rowcount 判定） ----


def test_confirm_types_replay_conflict_unknown_404_and_expired_410(
    client, db_engine, make_tenant, make_user, monkeypatch
):
    tenant, user, _ = _seed_identity(db_engine, make_tenant, make_user)
    captured = _capture_tokens(monkeypatch)
    assert (
        _request_reset(client, tenant["code"], user["email_normalized"]).status_code == 202
    )
    token = captured[0]

    first = _confirm(client, token)
    assert first.status_code == 204, first.text

    # 重放 → 409 分型，且不再改写密码（首次轮换保持）
    replay = _confirm(client, token, new_password="second-rotate-pass-9")
    assert replay.status_code == 409, replay.text
    assert replay.json()["error"]["code"] == "STATE_CONFLICT"
    assert replay.json()["error"]["message"] == _FIXED_CONSUMED_MSG
    with db_engine.connect() as connection:
        stored_hash = connection.execute(
            text("SELECT password_hash FROM users WHERE id=UNHEX(REPLACE(:id,'-',''))"),
            {"id": user["id"]},
        ).scalar_one()
    assert sec.verify_password(stored_hash, _NEW_PASSWORD)
    assert not sec.verify_password(stored_hash, "second-rotate-pass-9")

    # 未知 token → 404
    unknown = _confirm(client, _UNKNOWN_TOKEN)
    assert unknown.status_code == 404, unknown.text
    assert unknown.json()["error"]["code"] == "RESOURCE_NOT_FOUND"
    assert unknown.json()["error"]["message"] == _FIXED_INVALID_MSG

    # 过期行（真实 sha256 路径构造）→ 410 TOKEN_EXPIRED，且过期行不被消费
    expired_token = "expired-reset-token-0123456789abcdef"
    _seed_reset_row(
        db_engine,
        user_id=user["id"],
        token=expired_token,
        expires_delta=timedelta(minutes=-1),
    )
    expired = _confirm(client, expired_token)
    assert expired.status_code == 410, expired.text
    assert expired.json()["error"]["code"] == "TOKEN_EXPIRED"
    assert expired.json()["error"]["message"] == _FIXED_EXPIRED_MSG
    with db_engine.connect() as connection:
        consumed = connection.execute(
            text(
                "SELECT consumed_at FROM password_reset_tokens WHERE token_hash=:h"
            ),
            {"h": sec.token_hash(expired_token)},
        ).scalar_one()
    assert consumed is None


# ---- 确认：same_origin 守卫 + DTO 约束拒绝时零消费，合法请求随后仍可用 ----


def test_confirm_rejects_cross_origin_and_invalid_dto_without_consuming_token(
    client, db_engine, make_tenant, make_user, monkeypatch
):
    tenant, user, _ = _seed_identity(db_engine, make_tenant, make_user)
    # 拒绝路径的零写入断言基准：直接回读当前密码哈希（不做任何额外写入）
    with db_engine.connect() as connection:
        original_hash = connection.execute(
            text("SELECT password_hash FROM users WHERE id=UNHEX(REPLACE(:id,'-',''))"),
            {"id": user["id"]},
        ).scalar_one()
    assert sec.verify_password(original_hash, _OLD_PASSWORD)
    captured = _capture_tokens(monkeypatch)
    assert (
        _request_reset(client, tenant["code"], user["email_normalized"]).status_code == 202
    )
    token = captured[0]

    missing_origin = client.post(
        _CONFIRM_URL, json={"token": token, "new_password": _NEW_PASSWORD}
    )
    assert missing_origin.status_code == 403, missing_origin.text
    assert missing_origin.json()["error"]["code"] == "FORBIDDEN"

    cross_origin = _confirm(
        client, token, headers={"Origin": "https://evil.example"}
    )
    assert cross_origin.status_code == 403, cross_origin.text
    assert cross_origin.json()["error"]["code"] == "FORBIDDEN"

    # new_password 超 V(128) → 422；空密码 → 422；多余字段 → 422（extra=forbid）
    too_long = _confirm(client, token, new_password="x" * 129)
    assert too_long.status_code == 422, too_long.text
    assert too_long.json()["error"]["code"] == "VALIDATION_FAILED"
    empty_password = _confirm(client, token, new_password="")
    assert empty_password.status_code == 422, empty_password.text
    extra_field = client.post(
        _CONFIRM_URL,
        json={"token": token, "new_password": _NEW_PASSWORD, "remember": True},
        headers=_ORIGIN,
    )
    assert extra_field.status_code == 422, extra_field.text
    long_token = client.post(
        _CONFIRM_URL,
        json={"token": "t" * 257, "new_password": _NEW_PASSWORD},
        headers=_ORIGIN,
    )
    assert long_token.status_code == 422, long_token.text

    # 以上拒绝全部先于服务层：令牌未消费、密码未改
    rows = _reset_rows(db_engine, user["id"])
    assert len(rows) == 1 and rows[0]["consumed_at"] is None
    with db_engine.connect() as connection:
        stored_hash = connection.execute(
            text("SELECT password_hash FROM users WHERE id=UNHEX(REPLACE(:id,'-',''))"),
            {"id": user["id"]},
        ).scalar_one()
    assert stored_hash == original_hash

    # 之前所有拒绝都没有消耗令牌：合法 confirm 仍然成功
    ok = _confirm(client, token)
    assert ok.status_code == 204, ok.text
    rows = _reset_rows(db_engine, user["id"])
    assert rows[0]["consumed_at"] is not None


# ---- 发起：O 面最小节流（P5 记账 2）——5 次后 429，命中/未命中同形 ----


def test_request_reset_rate_limits_after_five_attempts_hit_and_miss_alike(
    client, db_engine, make_tenant, make_user
):
    """同 tenant|email 恒计数（含命中）：5 次后锁 15 分钟，命中身份与不存在身份
    的 429 码/文案逐字节同形——锁定行为不得泄露账号存在性（与登录节流同判据）。"""
    tenant, user, _ = _seed_identity(db_engine, make_tenant, make_user)
    hit_identity = (tenant["code"], user["email_normalized"])
    # 第 5 次请求本身仍 202（先 check 后 record，锁在第 5 次计数时置位）
    for i in range(5):
        response = _request_reset(client, *hit_identity)
        assert response.status_code == 202, (i, response.text)
    locked_hit = _request_reset(client, *hit_identity)
    assert locked_hit.status_code == 429, locked_hit.text
    assert locked_hit.json()["error"]["code"] == "RATE_LIMITED"
    assert int(locked_hit.headers["retry-after"]) > 0

    # 不存在身份（未知租户）同参计数同样锁定，429 错误体剥 trace_id 后与命中身份
    # 逐字节相等——锁定本身不可成为存在性 oracle
    ghost_identity = (_UNKNOWN_TENANT, _GHOST_EMAIL)
    for i in range(5):
        response = _request_reset(client, *ghost_identity)
        assert response.status_code == 202, (i, response.text)
    locked_ghost = _request_reset(client, *ghost_identity)
    assert locked_ghost.status_code == 429, locked_ghost.text
    assert _canonical_body(locked_ghost) == _canonical_body(locked_hit)

    # 计数按 tenant|email 分桶：同租户另一邮箱不受牵连，仍正常受理
    neighbor = _request_reset(client, tenant["code"], _TYPO_EMAIL)
    assert neighbor.status_code == 202, neighbor.text
