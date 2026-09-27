"""DEC11 ② 全链路验收矩阵（T02-P5b Task 2 收官，AC01.01 行 + 计划裁决 1-5）。

断言清单以 docs/quality/ACCEPTANCE.md 的 T02-P5b 运行记录与本计划为准，全部经
HTTP 路由取证、数据虚构：
- 主链：非管理员直登（mfa_verified=0）→ 未 step-up 切管理员目标 403 唯一固定
  文案（含 step-up 指路，active/suspended 两目标剥 trace_id 后逐字节同形）→
  step-up 204 → 再切管理员目标 200（/auth/me 已是目标上下文、新会话继承标记、
  旧会话落库 revoked）；
- 旁路：非管理员目标不看该标记（0 标记照常 200 换上下文）；管理员直登会话
  （P1 必 MFA，签发即 1）免 step-up 直切；
- 拒绝面：step-up 错码 5 次后 429 RATE_LIMITED+Retry-After；无 MFA 绑定时
  step-up 403 固定文案指路绑定且不消耗节流预算，切管理员目标仍被闸在同一条
  固定文案上（绑定不是绕闸通道）；
- 评审 L5 补强：step-up 节流预算按 user_id 计数——同账号换会话不重置猜测预算。
TOTP 取码走安全区助手 `_totp_now`（test_platform_acceptance 先例：totp_verify 为
valid_window=0，取码与校验跨窗会直接判失败，避窗边界消除理论 flake）。
"""

from sqlalchemy import text
from support_fixtures import m_login as _m_login
from test_mfa_step_up import (
    _add_membership,
    _canonical_body,
    _csrf,
    _grant_codes,
    _login_source,
    _session_ids,
    _session_row_by_token,
    _step_up,
    _switch,
)
from test_platform_acceptance import _totp_now

_ORIGIN = {"Origin": "http://testserver"}
_PASSWORD = "step-up-pass-123"
_ADMIN_CODE = "members.update"  # ∈ security.ADMIN_PERMISSIONS：管理员语义单源
# 闸唯一固定文案（裁决 5）：验收按业务原文钉住，不从实现常量反读
_GATE_MSG = "切换到管理员上下文需先完成 MFA 二次验证（POST /auth/mfa/step-up）"
_BINDING_MSG_HINT = "绑定"
_WRONG_CODE = "000000"


def _admin_target(db_engine, make_tenant, user: dict, *, status: str, login_name: str) -> dict:
    """种一个目标租户并给该用户授管理员码——切换闸的正向靶。"""
    target = make_tenant(status=status)
    member_id = _add_membership(
        db_engine, target["id"], user["id"], login_name=login_name, now=user["created_at"]
    )
    _grant_codes(db_engine, target["id"], member_id, (_ADMIN_CODE,), user["created_at"])
    return target


def test_full_chain_admin_gate_then_step_up_then_switch(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    """主链：未 step-up 切管理员被同一固定文案拒 → step-up 204 → 切换 200 继承标记。"""
    _source, user, secret, token = _login_source(
        client, db_engine, make_tenant, make_user, mfa_keyring
    )
    assert int(_session_row_by_token(db_engine, token)["mfa_verified"]) == 0

    active_target = _admin_target(
        db_engine, make_tenant, user, status="active", login_name="acc-active"
    )
    suspended_target = _admin_target(
        db_engine, make_tenant, user, status="suspended", login_name="acc-suspended"
    )

    # 未 step-up：两个管理员目标（normal 与 restricted 降级）都拒在同一条固定文案
    blocked = _switch(client, active_target["code"], _csrf(client))
    assert blocked.status_code == 403, blocked.text
    error = blocked.json()["error"]
    assert error["code"] == "FORBIDDEN"
    assert error["message"] == _GATE_MSG, error["message"]
    blocked_restricted = _switch(client, suspended_target["code"], _csrf(client))
    assert blocked_restricted.status_code == 403, blocked_restricted.text
    assert _canonical_body(blocked_restricted) == _canonical_body(blocked)

    # 拒绝零写入：会话仍 active、标记仍 0，且只此一行
    rows = _session_ids(db_engine, user["id"])
    assert len(rows) == 1 and rows[0]["status"] == "active", rows
    assert int(rows[0]["mfa_verified"]) == 0, rows

    # step-up → 204 空体，落库精确断言：当前会话行置 1
    stepped = _step_up(client, _totp_now(secret), _csrf(client))
    assert stepped.status_code == 204, stepped.text
    assert stepped.content == b""
    row = _session_row_by_token(db_engine, token)
    assert row["status"] == "active"
    assert int(row["mfa_verified"]) == 1, row

    # 同会话再切管理员目标 → 200 换上下文：/auth/me 已是目标租户，新会话继承标记，
    # 旧会话落库 revoked（继承只作用于换出的这一行，不回写其他会话）
    switched = _switch(client, active_target["code"], _csrf(client))
    assert switched.status_code == 200, switched.text
    new_token = client.cookies.get("wa_session")
    assert new_token and new_token != token
    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200, me.text
    assert me.json()["data"]["tenant_code"] == active_target["code"]
    new_row = _session_row_by_token(db_engine, new_token)
    assert new_row["status"] == "active"
    assert new_row["id"] != row["id"]
    assert int(new_row["mfa_verified"]) == 1, new_row
    old_row = _session_row_by_token(db_engine, token)
    assert old_row["status"] == "revoked", old_row


def test_non_admin_target_switch_ignores_mfa_flag(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    """旁路：目标无管理员权限码 → 不看 mfa_verified，0 标记照常换上下文。"""
    _source, user, _secret, token = _login_source(
        client, db_engine, make_tenant, make_user, mfa_keyring
    )
    assert int(_session_row_by_token(db_engine, token)["mfa_verified"]) == 0
    target = make_tenant()
    _add_membership(
        db_engine,
        target["id"],
        user["id"],
        login_name="acc-plain-target",
        now=user["created_at"],
    )  # 无任何权限码 → 非管理员目标

    switched = _switch(client, target["code"], _csrf(client))
    assert switched.status_code == 200, switched.text
    new_row = _session_row_by_token(db_engine, client.cookies.get("wa_session"))
    assert new_row["status"] == "active"
    assert int(new_row["mfa_verified"]) == 0, new_row


def test_admin_direct_login_switches_to_admin_target_without_step_up(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    """旁路：管理员直登（P1 必 MFA）签发即 mfa_verified=1，免 step-up 直切。"""
    _tenant, _csrf_token, _member_id, user = _m_login(
        client,
        db_engine,
        make_tenant,
        make_user,
        mfa_keyring,
        codes=(_ADMIN_CODE,),
        password=_PASSWORD,
    )
    token = client.cookies.get("wa_session")
    assert int(_session_row_by_token(db_engine, token)["mfa_verified"]) == 1

    target = _admin_target(
        db_engine, make_tenant, user, status="active", login_name="acc-admin-source"
    )
    switched = _switch(client, target["code"], _csrf(client))
    assert switched.status_code == 200, switched.text
    new_row = _session_row_by_token(db_engine, client.cookies.get("wa_session"))
    assert new_row["status"] == "active"
    assert int(new_row["mfa_verified"]) == 1, new_row


def test_step_up_throttled_after_five_failures_with_retry_after(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    """拒绝面：错码 5 次后 429 RATE_LIMITED + Retry-After，锁定不动会话状态。"""
    _tenant, _user, _secret, token = _login_source(
        client, db_engine, make_tenant, make_user, mfa_keyring
    )
    for attempt in range(5):
        rejected = _step_up(client, _WRONG_CODE, _csrf(client))
        assert rejected.status_code == 401, (attempt, rejected.text)
        assert rejected.json()["error"]["code"] == "MFA_CODE_INVALID"

    locked = _step_up(client, _WRONG_CODE, _csrf(client))
    assert locked.status_code == 429, locked.text
    assert locked.json()["error"]["code"] == "RATE_LIMITED"
    assert 1 <= int(locked.headers["Retry-After"]) <= 900, locked.headers
    row = _session_row_by_token(db_engine, token)
    assert int(row["mfa_verified"]) == 0 and row["status"] == "active", row


def test_step_up_without_mfa_binding_is_403_and_gate_still_holds(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    """拒绝面：无 MFA 绑定 → step-up 403 指路绑定（不消耗节流预算），且切管理员
    目标仍被闸在同一条固定文案上——先绑定再谈 step-up，没有绕闸通道。"""
    _tenant, _csrf_token, _member_id, user = _m_login(
        client,
        db_engine,
        make_tenant,
        make_user,
        mfa_keyring,
        codes=(),
        password=_PASSWORD,
    )
    assert user["mfa_secret_ref"] is None, user

    target = _admin_target(
        db_engine, make_tenant, user, status="active", login_name="acc-unbound"
    )
    blocked = _switch(client, target["code"], _csrf(client))
    assert blocked.status_code == 403, blocked.text
    assert blocked.json()["error"]["message"] == _GATE_MSG

    rejected = _step_up(client, _totp_now("JBSWY3DPEHPK3PXP"), _csrf(client))
    assert rejected.status_code == 403, rejected.text
    assert _BINDING_MSG_HINT in rejected.json()["error"]["message"]
    current = _session_row_by_token(db_engine, client.cookies.get("wa_session"))
    assert int(current["mfa_verified"]) == 0, current
    # 无绑定路径既不绕 enrollment 也不消耗 step-up 节流预算（清库后零计数行）
    with db_engine.connect() as connection:
        counted = connection.execute(
            text("SELECT COUNT(*) FROM auth_failure_counters WHERE scope=:scope"),
            {"scope": "mfa_stepup"},
        ).scalar_one()
    assert int(counted) == 0, counted


def test_step_up_throttle_budget_shared_across_sessions_of_same_account(
    client, db_engine, make_tenant, make_user, mfa_keyring
):
    """评审 L5 补强：节流按 user_id 计数——同账号换会话不重置猜测预算，
    5 次用尽后第二会话首个尝试即 429，且锁定不动任一会话状态。"""
    source, user, _secret, token_a = _login_source(
        client, db_engine, make_tenant, make_user, mfa_keyring
    )
    for attempt in range(5):
        rejected = _step_up(client, _WRONG_CODE, _csrf(client))
        assert rejected.status_code == 401, (attempt, rejected.text)

    # 同账号第二个会话（Cookie 覆写为第二会话）
    again = client.post(
        "/api/v1/auth/login",
        json={
            "tenant_code": source["code"],
            "username": user["email_normalized"],
            "password": _PASSWORD,
        },
        headers=_ORIGIN,
    )
    assert again.status_code == 200, again.text
    token_b = client.cookies.get("wa_session")
    assert token_b and token_b != token_a
    row_b = _session_row_by_token(db_engine, token_b)
    assert int(row_b["mfa_verified"]) == 0 and row_b["status"] == "active", row_b

    # 预算已用尽：新会话首个错码尝试直接 429，不给换会话重置猜测的机会
    locked = _step_up(client, _WRONG_CODE, _csrf(client))
    assert locked.status_code == 429, locked.text
    assert locked.json()["error"]["code"] == "RATE_LIMITED"
    assert 1 <= int(locked.headers["Retry-After"]) <= 900, locked.headers

    flags = {row["id"]: int(row["mfa_verified"]) for row in _session_ids(db_engine, user["id"])}
    assert len(flags) == 2 and set(flags.values()) == {0}, flags
    statuses = {row["status"] for row in _session_ids(db_engine, user["id"])}
    assert statuses == {"active"}, statuses
    assert int(_session_row_by_token(db_engine, token_a)["mfa_verified"]) == 0
