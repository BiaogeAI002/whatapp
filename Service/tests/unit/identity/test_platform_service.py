"""平台认证服务：P 恒返挑战（必 MFA）、audience 不可互换。"""

from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

import pytest

from app import db
from app.modules.identity import security as sec
from app.modules.identity.models import AuthChallenge, PlatformMembership, User
from app.modules.identity.services import authentication, enrollment, platform_auth
from app.modules.identity.services.common import ServiceError


class _Result:
    def __init__(self, value):
        self.value = value

    def scalar_one_or_none(self):
        return self.value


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
        def execute(self, statement, _params=None):
            entity = statement.column_descriptions[0]["entity"]
            if entity is User:
                return _Result(user)
            if entity is PlatformMembership:
                return _Result(membership)
            raise AssertionError(f"unexpected entity: {entity}")

        def add(self, _value):
            return None

        def commit(self):
            return None

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    _patch_session(monkeypatch, FakeSession())
    monkeypatch.setattr(platform_auth, "throttle", _NoopThrottle())
    monkeypatch.setattr(sec, "verify_password", lambda _hash, _password: True)

    bound = platform_auth.platform_login("OPS@synth.cn", "secret")
    assert bound.kind == "mfa"
    assert bound.challenge_id
    assert bound.session is None

    # 未绑定 MFA 只能进入 enrollment，同样不直接发会话
    user.mfa_secret_ref = None
    unbound = platform_auth.platform_login("ops@synth.cn", "secret")
    assert unbound.kind == "enrollment"
    assert unbound.challenge_id
    assert unbound.session is None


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
        def execute(self, statement, _params=None):
            entity = statement.column_descriptions[0]["entity"]
            if entity is AuthChallenge:
                return _Result(challenge)
            # audience 守卫之后不应再触达用户/成员查询
            raise AssertionError(f"unexpected entity after audience guard: {entity}")

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    _patch_session(monkeypatch, FakeSession())

    with pytest.raises(ServiceError) as err:
        platform_auth.verify_platform_mfa(capability, "123456")
    assert err.value.code == "CHALLENGE_EXPIRED"
    assert err.value.status_code == 409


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
