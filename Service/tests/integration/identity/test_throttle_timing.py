"""时序侧信道等量化：租户不存在与密码错误的 SQL 次数必须一致。"""

import base64
import json
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import event
from starlette.testclient import TestClient

from app import db

# 两把 key 的公共测试材料：test-v1（旧，可解密但非活跃）+ test-v2（活跃）。
# 单活跃 key 下加密的信封本就匹配活跃前缀、不会被轮换查询选中，测不到 rotate 分支
_OLD_KEY = base64.urlsafe_b64encode(bytes([17]) * 32).decode().rstrip("=")
_ACTIVE_KEY = base64.urlsafe_b64encode(bytes([23]) * 32).decode().rstrip("=")


def _two_key_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(
        "MFA_ENCRYPTION_KEYS",
        json.dumps({"test-v1": _OLD_KEY, "test-v2": _ACTIVE_KEY}),
    )
    monkeypatch.setenv("MFA_ACTIVE_KEY_ID", "test-v2")


@pytest.fixture()
def query_counter(db_engine, migrated, clean_tables):
    # login_tenant 经 db.session() 的模块级引擎执行 SQL（与 db_engine 夹具不同实例），
    # 计数器必须挂在服务真正发查询的那个引擎上，否则数到的永远是 0
    counter = {"n": 0, "statements": []}

    def _incr(_conn, _cursor, statement, *_a, **_k):
        counter["n"] += 1
        # 顺带留底语句文本：断言失败时消息里直接给出两路径各自的 SQL 序列
        counter["statements"].append(statement)

    probe = db.session()
    try:
        service_engine = probe.get_bind()
    finally:
        probe.close()
    event.listen(service_engine, "before_cursor_execute", _incr)
    yield counter
    event.remove(service_engine, "before_cursor_execute", _incr)


def _login(client: TestClient, tenant_code: str, username: str, password: str):
    return client.post(
        "/api/v1/auth/login",
        json={"tenant_code": tenant_code, "username": username, "password": password},
        headers={"origin": "http://testserver"},
    )


def test_missing_tenant_executes_same_query_count_as_wrong_password(
    client, query_counter, make_tenant, make_user
):
    tenant = make_tenant()
    make_user(email_normalized="known@synth.cn")

    # 路径 A：租户不存在
    query_counter["n"] = 0
    query_counter["statements"].clear()
    missing = _login(client, "ghost-tenant", "known@synth.cn", "wrong-password")
    assert missing.status_code == 401
    count_missing = query_counter["n"]
    missing_statements = list(query_counter["statements"])

    # 路径 B：租户存在、成员不存在（同用户名走 email 兜底查询链）
    query_counter["n"] = 0
    query_counter["statements"].clear()
    wrong = _login(client, tenant["code"], "known@synth.cn", "wrong-password")
    assert wrong.status_code == 401
    count_wrong = query_counter["n"]
    wrong_statements = list(query_counter["statements"])

    # 两条失败路径 SQL 次数必须相等（响应体已统一；这里抹平查询数差异）；
    # 断言消息携带两路径语句序列，多的那条 SQL 一眼可定位
    assert count_missing == count_wrong, (
        count_missing,
        count_wrong,
        missing_statements,
        wrong_statements,
    )


def test_rotation_skips_envelopes_with_unknown_key(
    monkeypatch, make_user, clean_tables, db_engine
):
    from sqlalchemy import text

    from app.modules.identity import security as sec
    from app.modules.identity.mfa_secrets import SecretKeyring
    from app.modules.identity.services.rotation import rotate_mfa_secrets

    _two_key_env(monkeypatch)

    good = make_user(mfa_secret_ref=None)
    ghost = make_user(mfa_secret_ref=None)
    old_ring = SecretKeyring({"test-v1": _OLD_KEY}, active_key_id="test-v1")
    enc = old_ring.encrypt(sec.new_totp_secret(), context=f"user-mfa:{good['id']}")
    with db_engine.begin() as conn:
        conn.execute(
            text("UPDATE users SET mfa_secret_ref=:r WHERE id=UNHEX(REPLACE(:i,'-',''))"),
            {"r": enc, "i": good["id"]},
        )
        # 幽灵 key id：密文形态合法但 keyring 不含该 key
        conn.execute(
            text("UPDATE users SET mfa_secret_ref=:r WHERE id=UNHEX(REPLACE(:i,'-',''))"),
            {"r": "enc:v1:ghostkey:AAAA:BBBB", "i": ghost["id"]},
        )

    result = rotate_mfa_secrets(batch_size=10)
    assert result["users_rotated"] == 1          # 只有可解密行被轮换
    assert result["users_remaining"] == 1        # 坏信封留在 remaining，不抛异常、不卡批


def test_rotation_skips_challenge_envelopes_with_unknown_key(
    monkeypatch, make_tenant, make_user, clean_tables, db_engine
):
    # challenges 循环是与 users 循环独立的代码路径：坏信封同样必须跳过并留在
    # remaining，不钉住的话将来该分支退化（重新整批抛错）不会有测试报警
    from sqlalchemy import text

    from app.modules.identity.mfa_secrets import SecretKeyring
    from app.modules.identity.services.rotation import rotate_mfa_secrets

    _two_key_env(monkeypatch)

    tenant = make_tenant()
    user = make_user(mfa_secret_ref=None)
    old_ring = SecretKeyring({"test-v1": _OLD_KEY}, active_key_id="test-v1")
    rotatable_id = str(uuid.uuid4())
    ghost_id = str(uuid.uuid4())
    rotatable = old_ring.encrypt(
        "JBSWY3DPEHPK3PXP", context=f"challenge-mfa:{rotatable_id}"
    )
    with db_engine.begin() as conn:
        for challenge_id, pending_ref in (
            (rotatable_id, rotatable),  # 旧 key 加密：可解密，应轮换到活跃 key
            (ghost_id, "enc:v1:ghostkey:AAAA:BBBB"),  # 幽灵 key id：形态合法但无该 key
        ):
            conn.execute(
                text(
                    "INSERT INTO auth_challenges (id, created_at, updated_at, version,"
                    " user_id, audience, tenant_id, subject_id, challenge_hash, purpose,"
                    " pending_secret_ref, status, attempts, expires_at)"
                    " VALUES (UNHEX(REPLACE(:id,'-','')), :t, :t, 1,"
                    " UNHEX(REPLACE(:u,'-','')), 'tenant', UNHEX(REPLACE(:tn,'-','')),"
                    " UNHEX(REPLACE(:sj,'-','')), :h, 'mfa_enrollment', :ref,"
                    " 'pending', 0, :exp)"
                ),
                {
                    "id": challenge_id,
                    "t": datetime.now(UTC).replace(tzinfo=None),
                    "u": user["id"],
                    "tn": tenant["id"],
                    "sj": str(uuid.uuid4()),
                    "h": f"{challenge_id.replace('-', '')}{'0' * 8}"[:64],
                    "ref": pending_ref,
                    "exp": datetime.now(UTC).replace(tzinfo=None) + timedelta(minutes=5),
                },
            )

    result = rotate_mfa_secrets(batch_size=10)
    assert result["users_rotated"] == 0            # 本用例只造挑战行，用户侧无信封
    assert result["challenges_rotated"] == 1       # 只有可解密的 pending 挑战被轮换
    assert result["challenges_remaining"] == 1     # 坏信封挑战留在 remaining，不抛异常


def test_auth_failure_counters_table_exists_with_expected_shape(db_engine, migrated):
    from sqlalchemy import inspect

    cols = {c["name"] for c in inspect(db_engine).get_columns("auth_failure_counters")}
    assert cols == {"scope", "identity_hash", "failures", "locked_until", "updated_at"}
    pk = inspect(db_engine).get_pk_constraint("auth_failure_counters")
    assert set(pk["constrained_columns"]) == {"scope", "identity_hash"}


def test_login_locks_after_five_failures_with_retry_after(client, make_tenant):
    tenant = make_tenant()
    body = {"tenant_code": tenant["code"], "username": "nobody@synth.cn", "password": "x" * 8}
    for _ in range(5):
        r = _login(client, body["tenant_code"], body["username"], body["password"])
        assert r.status_code == 401
    sixth = _login(client, body["tenant_code"], body["username"], body["password"])
    assert sixth.status_code == 429
    assert sixth.json()["error"]["code"] == "RATE_LIMITED"
    assert int(sixth.headers["retry-after"]) > 0


def test_lock_applies_to_nonexistent_identity_too(client, make_tenant):
    # 不存在的租户/账号也必须同样锁定：否则锁定行为本身成为账号存在性预言
    make_tenant()
    for _ in range(5):
        _login(client, "ghost-tenant", "nobody@synth.cn", "x" * 8)
    assert _login(client, "ghost-tenant", "nobody@synth.cn", "x" * 8).status_code == 429


def test_reset_clears_counter(db_engine, clean_tables):
    from sqlalchemy import text

    from app import db as appdb
    from app.modules.identity.services.throttle import record_failure, reset

    with appdb.session() as s:
        record_failure(s, "tenant", "acme|mira@synth.cn")
        reset(s, "tenant", "acme|mira@synth.cn")
        assert s.execute(text("SELECT failures FROM auth_failure_counters")).scalar_one() == 0


def test_expired_lock_reopens_login_and_clears_counter(client, db_engine, make_tenant):
    # 锁定窗到期后 check 顺带清零重开：登录回到普通 401，计数从 0 重新累计
    from datetime import UTC, timedelta
    from datetime import datetime as dt

    from sqlalchemy import text

    from app.modules.identity import security as sec

    tenant = make_tenant()
    ident_hash = sec.token_hash(f"tenant|{tenant['code']}|nobody@synth.cn")
    for _ in range(5):
        _login(client, tenant["code"], "nobody@synth.cn", "x" * 8)
    assert _login(client, tenant["code"], "nobody@synth.cn", "x" * 8).status_code == 429

    with db_engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE auth_failure_counters SET locked_until=:past "
                "WHERE scope='tenant' AND identity_hash=:h"
            ),
            {"past": dt.now(UTC).replace(tzinfo=None) - timedelta(seconds=1), "h": ident_hash},
        )

    assert _login(client, tenant["code"], "nobody@synth.cn", "x" * 8).status_code == 401
    with db_engine.connect() as conn:
        failures, locked = conn.execute(
            text(
                "SELECT failures, locked_until FROM auth_failure_counters "
                "WHERE scope='tenant' AND identity_hash=:h"
            ),
            {"h": ident_hash},
        ).one()
    assert failures == 1  # 重开后新失败从 0 重新计
    assert locked is None
