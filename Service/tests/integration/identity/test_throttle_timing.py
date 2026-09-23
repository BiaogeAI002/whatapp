"""时序侧信道等量化：租户不存在与密码错误的 SQL 次数必须一致。"""

import base64
import json

import pytest
from sqlalchemy import event
from starlette.testclient import TestClient

from app import db


@pytest.fixture()
def query_counter(db_engine, migrated, clean_tables):
    # login_tenant 经 db.session() 的模块级引擎执行 SQL（与 db_engine 夹具不同实例），
    # 计数器必须挂在服务真正发查询的那个引擎上，否则数到的永远是 0
    counter = {"n": 0}

    def _incr(*_a, **_k):
        counter["n"] += 1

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
    missing = _login(client, "ghost-tenant", "known@synth.cn", "wrong-password")
    assert missing.status_code == 401
    count_missing = query_counter["n"]

    # 路径 B：租户存在、成员不存在（同用户名走 email 兜底查询链）
    query_counter["n"] = 0
    wrong = _login(client, tenant["code"], "known@synth.cn", "wrong-password")
    assert wrong.status_code == 401
    count_wrong = query_counter["n"]

    # 两条失败路径 SQL 次数必须相等（响应体已统一；这里抹平查询数差异）
    assert count_missing == count_wrong, (count_missing, count_wrong)


def test_rotation_skips_envelopes_with_unknown_key(
    monkeypatch, make_user, clean_tables, db_engine
):
    from sqlalchemy import text

    from app.modules.identity import security as sec
    from app.modules.identity.mfa_secrets import SecretKeyring
    from app.modules.identity.services.rotation import rotate_mfa_secrets

    # 两把 key：test-v1（旧，可解密但非活跃）→ 应被轮换到 test-v2；
    # 单活跃 key 下加密的信封本就匹配活跃前缀，轮换查询不会选中，测不到 rotate 分支
    old_key = base64.urlsafe_b64encode(bytes([17]) * 32).decode().rstrip("=")
    active_key = base64.urlsafe_b64encode(bytes([23]) * 32).decode().rstrip("=")
    monkeypatch.setenv(
        "MFA_ENCRYPTION_KEYS",
        json.dumps({"test-v1": old_key, "test-v2": active_key}),
    )
    monkeypatch.setenv("MFA_ACTIVE_KEY_ID", "test-v2")

    good = make_user(mfa_secret_ref=None)
    ghost = make_user(mfa_secret_ref=None)
    old_ring = SecretKeyring({"test-v1": old_key}, active_key_id="test-v1")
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
