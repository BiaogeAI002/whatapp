"""平台认证服务：P 恒返挑战（必 MFA）、audience 不可互换。"""

from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.sql import Select

from app import db
from app.modules.identity import security as sec
from app.modules.identity.models import AuthChallenge, PlatformMembership, PlatformSession, User
from app.modules.identity.services import authentication, enrollment, platform_auth
from app.modules.identity.services.common import ServiceError


class _Result:
    rowcount = 1

    def __init__(self, value):
        self.value = value

    def scalar_one_or_none(self):
        return self.value

    def scalar_one(self):
        return self.value


class _Update:
    """文本写语句（UPDATE）的桩返回：rowcount 按调用场景覆盖。"""

    def __init__(self, rowcount=1):
        self.rowcount = rowcount


class _NoopThrottle:
    # 本文件聚焦挑战语义与服务面行为；真实节流由 Task 5 集成用例覆盖
    def check(self, _session, _scope, _raw):
        return None

    def record_failure(self, _session, _scope, _raw):
        return None

    def reset(self, _session, _scope, _raw):
        return None


def _patch_session(monkeypatch, fake_session):
    @contextmanager
    def session_scope():
        yield fake_session

    monkeypatch.setattr(db, "session", session_scope)


def test_platform_login_never_returns_session_directly(monkeypatch):
    # SM01：P 始终需要 MFA——已绑定→login 挑战；未绑定→enrollment 挑战；绝不直发会话
    user = User(
        id="00000000-0000-4000-8000-000000000002",
        email_normalized="ops@synth.cn",
        password_hash="known-hash",
        mfa_secret_ref="bound-secret-ref",
        disabled=False,
    )
    membership = PlatformMembership(
        id="00000000-0000-4000-8000-000000000005",
        user_id=user.id,
        display_name="运维",
        status="active",
        authz_version=1,
    )

    class FakeSession:
        def __init__(self):
            self.added = []

        def execute(self, statement, _params=None):
            entity = statement.column_descriptions[0]["entity"]
            if entity is User:
                return _Result(user)
            if entity is PlatformMembership:
                return _Result(membership)
            raise AssertionError(f"unexpected entity: {entity}")

        def add(self, value):
            self.added.append(value)

        def commit(self):
            return None

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    fake_session = FakeSession()
    _patch_session(monkeypatch, fake_session)
    monkeypatch.setattr(platform_auth, "throttle", _NoopThrottle())
    monkeypatch.setattr(sec, "verify_password", lambda _hash, _password: True)

    bound = platform_auth.platform_login("OPS@synth.cn", "secret")
    assert bound.kind == "mfa"
    assert bound.challenge_id
    assert bound.session is None
    # 已绑定分支：挑战显式落 platform 受众，不回落 create_challenge 的 tenant 默认值
    assert len(fake_session.added) == 1
    assert fake_session.added[0].audience == "platform"
    assert fake_session.added[0].tenant_id is None

    # 未绑定 MFA 只能进入 enrollment，同样不直接发会话
    user.mfa_secret_ref = None
    unbound = platform_auth.platform_login("ops@synth.cn", "secret")
    assert unbound.kind == "enrollment"
    assert unbound.challenge_id
    assert unbound.session is None
    assert len(fake_session.added) == 2
    assert fake_session.added[1].audience == "platform"
    assert fake_session.added[1].tenant_id is None


def test_tenant_challenge_rejected_on_platform_verify(monkeypatch):
    # audience 不可互换：tenant 登录挑战用于 platform 验证必须 409 CHALLENGE_EXPIRED
    capability = "00000000-0000-4000-8000-000000000009"
    challenge = AuthChallenge(
        id="00000000-0000-4000-8000-000000000001",
        user_id="00000000-0000-4000-8000-000000000002",
        tenant_id="00000000-0000-4000-8000-000000000003",
        subject_id="00000000-0000-4000-8000-000000000004",
        audience="tenant",
        challenge_hash=sec.token_hash(capability),
        purpose="login",
        status="pending",
        expires_at=datetime.now(UTC).replace(tzinfo=None) + timedelta(minutes=1),
        attempts=0,
    )

    class FakeSession:
        def __init__(self):
            self.added = []
            self.committed = False

        def execute(self, statement, _params=None):
            entity = statement.column_descriptions[0]["entity"]
            if entity is AuthChallenge:
                return _Result(challenge)
            # audience 守卫之后不应再触达用户/成员查询
            raise AssertionError(f"unexpected entity after audience guard: {entity}")

        def add(self, value):
            self.added.append(value)

        def flush(self):
            return None

        def commit(self):
            self.committed = True

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    fake_session = FakeSession()
    _patch_session(monkeypatch, fake_session)

    with pytest.raises(ServiceError) as err:
        platform_auth.verify_platform_mfa(capability, "123456")
    assert err.value.code == "CHALLENGE_EXPIRED"
    assert err.value.status_code == 409
    assert fake_session.committed is True
    assert len(fake_session.added) == 1
    assert fake_session.added[0].action == "auth.mfa_failed"
    assert fake_session.added[0].redacted_metadata == {
        "realm": "platform",
        "stage": "mfa",
        "reason": "CHALLENGE_EXPIRED",
    }


def test_enrollment_start_keeps_binding_challenge_wording(monkeypatch):
    # enrollment 换用共享守卫后，对外文案仍须逐字保持“绑定挑战…”（不随登录文案漂移）
    capability = "00000000-0000-4000-8000-00000000000a"
    challenge = AuthChallenge(
        id="00000000-0000-4000-8000-000000000001",
        user_id="00000000-0000-4000-8000-000000000002",
        tenant_id=None,
        subject_id="00000000-0000-4000-8000-000000000005",
        audience="platform",
        challenge_hash=sec.token_hash(capability),
        purpose="mfa_enrollment",
        status="pending",
        expires_at=datetime.now(UTC).replace(tzinfo=None) + timedelta(minutes=1),
        attempts=0,
    )

    class FakeSession:
        def execute(self, statement, _params=None):
            entity = statement.column_descriptions[0]["entity"]
            if entity is AuthChallenge:
                return _Result(challenge)
            raise AssertionError(f"unexpected entity after audience guard: {entity}")

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    _patch_session(monkeypatch, FakeSession())

    # platform 受众的绑定挑战拿 tenant 入口（默认 audience）验证必须被拒
    with pytest.raises(ServiceError) as err:
        enrollment.start_enrollment(capability)
    assert err.value.code == "CHALLENGE_EXPIRED"
    assert err.value.status_code == 409
    assert err.value.message == "绑定挑战不存在或已过期"


def test_create_challenge_platform_audience_keeps_tenant_id_null():
    # platform 受众挑战不归属任何租户：tenant_id 必须 NULL，主体记在 subject_id
    class FakeSession:
        def __init__(self):
            self.added = []
            self.commit_count = 0

        def add(self, value):
            self.added.append(value)

        def commit(self):
            self.commit_count += 1

    fake_session = FakeSession()
    authentication.create_challenge(
        fake_session,
        user_id="00000000-0000-4000-8000-000000000002",
        subject_id="00000000-0000-4000-8000-000000000005",
        purpose="login",
        audience="platform",
        tenant_id=None,
    )
    stored = fake_session.added[0]

    assert stored.audience == "platform"
    assert stored.tenant_id is None
    assert stored.subject_id == "00000000-0000-4000-8000-000000000005"
    assert fake_session.commit_count == 1


def test_platform_session_view_rejects_disabled_user(monkeypatch):
    # 用户停用即 P 会话失效：与 login/verify/tenant read_session 同口径，
    # 不能只信 membership 快照，否则停用后 P 会话最长再活一个 TTL
    current = datetime.now(UTC).replace(tzinfo=None)
    ps = PlatformSession(
        id="00000000-0000-4000-8000-000000000010",
        platform_membership_id="00000000-0000-4000-8000-000000000005",
        token_hash=sec.token_hash("session-token"),
        status="active",
        expires_at=current + timedelta(hours=1),
        last_seen_at=current,
        authz_version=1,
        created_at=current,
        updated_at=current,
        version=1,
    )
    membership = PlatformMembership(
        id="00000000-0000-4000-8000-000000000005",
        user_id="00000000-0000-4000-8000-000000000002",
        display_name="运维",
        status="active",
        authz_version=1,
    )
    user = User(
        id="00000000-0000-4000-8000-000000000002",
        email_normalized="ops@synth.cn",
        password_hash="unused",
        disabled=True,
    )

    class FakeSession:
        def execute(self, statement, _params=None):
            if isinstance(statement, Select):
                entity = statement.column_descriptions[0]["entity"]
                return _Result(
                    {PlatformSession: ps, PlatformMembership: membership, User: user}[entity]
                )
            # 补齐修复前路径（last_seen 续期/权限查询），让红灯落在断言而非桩缺失
            sql = str(statement)
            if "last_seen_at" in sql:
                return _Update(1)
            return []

        def commit(self):
            return None

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    _patch_session(monkeypatch, FakeSession())

    assert platform_auth.platform_session_view("session-token") is None


def test_platform_mfa_verify_commits_challenge_and_session_together(monkeypatch):
    # 挑战消费 CAS 与 PlatformSession 签发必须同一事务：commit 恰一次（对齐 tenant 同名不变量）
    current = datetime.now(UTC).replace(tzinfo=None)
    capability = "00000000-0000-4000-8000-000000000009"
    challenge = AuthChallenge(
        id="00000000-0000-4000-8000-000000000001",
        user_id="00000000-0000-4000-8000-000000000002",
        tenant_id=None,
        subject_id="00000000-0000-4000-8000-000000000005",
        audience="platform",
        challenge_hash=sec.token_hash(capability),
        purpose="login",
        status="pending",
        expires_at=current + timedelta(minutes=1),
        attempts=0,
    )
    user = User(
        id=challenge.user_id,
        email_normalized="ops@synth.cn",
        password_hash="unused",
        mfa_secret_ref="encrypted",
        disabled=False,
    )
    membership = PlatformMembership(
        id=challenge.subject_id,
        user_id=user.id,
        display_name="运维",
        status="active",
        authz_version=1,
    )

    class FakeSession:
        def __init__(self):
            self.commit_count = 0
            self.flush_count = 0
            self.added = []
            self.executed = []

        def execute(self, statement, params=None):
            self.executed.append(statement)
            if isinstance(statement, Select):
                entity = statement.column_descriptions[0]["entity"]
                return _Result(
                    {AuthChallenge: challenge, User: user, PlatformMembership: membership}[
                        entity
                    ]
                )
            sql = str(statement)
            if sql.startswith("UPDATE auth_challenges"):
                return _Update(1)
            if "permission_code" in sql:
                return []
            raise AssertionError(f"unexpected text: {sql}")

        def add(self, value):
            self.added.append(value)

        def flush(self):
            self.flush_count += 1

        def commit(self):
            self.commit_count += 1

        def rollback(self):
            raise AssertionError("成功路径不得回滚")

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    fake_session = FakeSession()
    _patch_session(monkeypatch, fake_session)

    class Keyring:
        def decrypt(self, envelope, *, context):
            assert envelope == "encrypted"
            assert context == f"user-mfa:{user.id}"
            return "JBSWY3DPEHPK3PXP"

    monkeypatch.setattr(platform_auth, "keyring", lambda _settings: Keyring())
    monkeypatch.setattr(sec, "totp_verify", lambda _secret, _code: True)

    result = platform_auth.verify_platform_mfa(capability, "123456")

    assert result["token"]
    assert result["view"]["platform_member_id"] == membership.id
    assert result["view"]["authz_version"] == 1
    assert fake_session.commit_count == 1
    assert fake_session.flush_count == 1
    assert len(fake_session.added) == 1
    assert isinstance(fake_session.added[0], PlatformSession)
    assert fake_session.added[0].platform_membership_id == membership.id
    assert "auth_challenges.challenge_hash" in str(fake_session.executed[0])


def test_platform_session_view_rejects_authz_version_mismatch(monkeypatch):
    # 授权版本变化（停用/改角色会递增 authz_version）即失效：不复活旧授权
    current = datetime.now(UTC).replace(tzinfo=None)
    ps = PlatformSession(
        id="00000000-0000-4000-8000-000000000010",
        platform_membership_id="00000000-0000-4000-8000-000000000005",
        token_hash=sec.token_hash("session-token"),
        status="active",
        expires_at=current + timedelta(hours=1),
        last_seen_at=current,
        authz_version=1,
        created_at=current,
        updated_at=current,
        version=1,
    )
    membership = PlatformMembership(
        id="00000000-0000-4000-8000-000000000005",
        user_id="00000000-0000-4000-8000-000000000002",
        display_name="运维",
        status="active",
        authz_version=2,
    )
    user = User(
        id="00000000-0000-4000-8000-000000000002",
        email_normalized="ops@synth.cn",
        password_hash="unused",
        disabled=False,
    )

    class FakeSession:
        def execute(self, statement, _params=None):
            if isinstance(statement, Select):
                entity = statement.column_descriptions[0]["entity"]
                return _Result(
                    {PlatformSession: ps, PlatformMembership: membership, User: user}[entity]
                )
            raise AssertionError(f"失配路径不得写库: {statement}")

        def commit(self):
            raise AssertionError("失配路径不得提交")

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    _patch_session(monkeypatch, FakeSession())

    assert platform_auth.platform_session_view("session-token") is None


def test_platform_session_view_expires_stale_session_lazily(monkeypatch):
    # 过期会话惰性置 expired 后返回 None：不留 active 死会话，也不再续期
    current = datetime.now(UTC).replace(tzinfo=None)
    ps = PlatformSession(
        id="00000000-0000-4000-8000-000000000010",
        platform_membership_id="00000000-0000-4000-8000-000000000005",
        token_hash=sec.token_hash("session-token"),
        status="active",
        expires_at=current - timedelta(seconds=1),
        last_seen_at=current - timedelta(hours=1),
        authz_version=1,
        created_at=current - timedelta(hours=2),
        updated_at=current - timedelta(hours=1),
        version=1,
    )
    statements = []

    class FakeSession:
        def execute(self, statement, params=None):
            statements.append((str(statement), params))
            if isinstance(statement, Select):
                entity = statement.column_descriptions[0]["entity"]
                assert entity is PlatformSession
                return _Result(ps)
            return _Update(1)

        def commit(self):
            return None

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    _patch_session(monkeypatch, FakeSession())

    assert platform_auth.platform_session_view("session-token") is None
    expired = [(s, p) for s, p in statements if "SET status='expired'" in s]
    assert len(expired) == 1
    assert ps.id in str(expired[0][1]["id"])


def test_platform_logout_revokes_view_and_duplicate_logout_401(monkeypatch):
    # 退出即撤销：旧 token 读会话返 None；重复退出按会话已失效 401，不静默成功
    current = datetime.now(UTC).replace(tzinfo=None)
    ps = PlatformSession(
        id="00000000-0000-4000-8000-000000000010",
        platform_membership_id="00000000-0000-4000-8000-000000000005",
        token_hash=sec.token_hash("session-token"),
        status="active",
        expires_at=current + timedelta(hours=1),
        last_seen_at=current,
        authz_version=1,
        created_at=current,
        updated_at=current,
        version=1,
    )

    class FakeSession:
        def __init__(self):
            self.logout_attempts = 0

        def execute(self, statement, _params=None):
            if isinstance(statement, Select):
                entity = statement.column_descriptions[0]["entity"]
                assert entity is PlatformSession
                return _Result(ps)
            if "SET status='revoked'" in str(statement):
                self.logout_attempts += 1
                # 首次撤销命中 active 行；重复退出无 active 行可更新
                return _Update(1 if self.logout_attempts == 1 else 0)
            raise AssertionError(f"unexpected text: {statement}")

        def commit(self):
            return None

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    fake_session = FakeSession()
    _patch_session(monkeypatch, fake_session)

    platform_auth.platform_logout("session-token")
    ps.status = "revoked"  # 模拟撤销落库后的行状态

    assert platform_auth.platform_session_view("session-token") is None

    with pytest.raises(ServiceError) as err:
        platform_auth.platform_logout("session-token")
    assert err.value.code == "SESSION_REVOKED"
    assert err.value.status_code == 401
