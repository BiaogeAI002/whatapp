"""Identity service transaction invariants that do not require a database server."""

from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

from sqlalchemy.sql import Select

from app import db
from app.modules.identity import security as sec
from app.modules.identity import service
from app.modules.identity.models import AuthChallenge, Membership, Tenant, User
from app.modules.identity.services import authentication, enrollment, sessions


def test_login_name_resolution_is_scoped_to_tenant_before_global_email(monkeypatch):
    tenant = Tenant(
        id="00000000-0000-4000-8000-000000000003",
        code="acme",
        status="active",
    )
    member_user = User(
        id="00000000-0000-4000-8000-000000000002",
        email_normalized="member@example.test",
        password_hash="member-hash",
        disabled=False,
    )
    unrelated_global_user = User(
        id="00000000-0000-4000-8000-000000000099",
        email_normalized="shared@example.test",
        password_hash="wrong-user-hash",
        disabled=False,
    )
    member = Membership(
        id="00000000-0000-4000-8000-000000000004",
        tenant_id=tenant.id,
        user_id=member_user.id,
        login_name="shared@example.test",
        status="active",
        authz_version=1,
    )

    class Result:
        def __init__(self, value):
            self.value = value

        def scalar_one_or_none(self):
            return self.value

    class FakeSession:
        def execute(self, statement, _params=None):
            where = str(statement.whereclause)
            entity = statement.column_descriptions[0]["entity"]
            if entity is Tenant:
                return Result(tenant)
            if entity is Membership:
                if "memberships.login_name" in where:
                    return Result(member)
                return Result(None)
            if entity is User:
                if "users.email_normalized" in where:
                    return Result(unrelated_global_user)
                return Result(member_user)
            raise AssertionError(f"unexpected entity: {entity}")

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    @contextmanager
    def session_scope():
        yield FakeSession()

    monkeypatch.setattr(db, "session", session_scope)
    monkeypatch.setattr(
        sec,
        "verify_password",
        lambda password_hash, password: password_hash == "member-hash" and password == "secret",
    )
    monkeypatch.setattr(authentication, "permissions", lambda *_args: set())
    monkeypatch.setattr(
        authentication,
        "issue_session",
        lambda _session, user, _tenant, resolved_member, **_kwargs: {
            "token": "token",
            "view": {"user_id": user.id, "member_id": resolved_member.id},
        },
    )

    class NoopThrottle:
        # 本用例聚焦登录名解析，节流用桩替代：真实节流行为由 test_throttle_timing 集成覆盖
        def check(self, _session, _scope, _raw):
            return None

        def record_failure(self, _session, _scope, _raw):
            return None

        def reset(self, _session, _scope, _raw):
            return None

    monkeypatch.setattr(authentication, "throttle", NoopThrottle())

    result = service.login_tenant("shared@example.test", "secret", "acme")

    assert result.kind == "session"
    assert result.session["view"] == {"user_id": member_user.id, "member_id": member.id}


def test_mfa_challenge_consumption_and_session_creation_commit_together(monkeypatch):
    now = datetime.now(UTC).replace(tzinfo=None)
    challenge_token = "00000000-0000-4000-8000-000000000009"
    challenge = AuthChallenge(
        id="00000000-0000-4000-8000-000000000001",
        user_id="00000000-0000-4000-8000-000000000002",
        tenant_id="00000000-0000-4000-8000-000000000003",
        subject_id="00000000-0000-4000-8000-000000000004",
        audience="tenant",
        challenge_hash=sec.token_hash(challenge_token),
        purpose="login",
        status="pending",
        expires_at=now + timedelta(minutes=1),
        attempts=0,
    )
    user = User(
        id=challenge.user_id,
        password_hash="unused",
        mfa_secret_ref="encrypted",
        disabled=False,
    )
    member = Membership(
        id=challenge.subject_id,
        tenant_id=challenge.tenant_id,
        user_id=user.id,
        status="active",
        authz_version=1,
    )
    tenant = Tenant(id=challenge.tenant_id, status="active", code="acme")

    class Result:
        rowcount = 1

        def scalar_one_or_none(self):
            return self.value

        def scalar_one(self):
            return self.value

    class FakeSession:
        def __init__(self):
            self.commit_count = 0
            self.flush_count = 0
            self.added = []
            self.executed = []

        def execute(self, statement, params=None):
            self.executed.append((statement, params))
            if isinstance(statement, Select):
                entity = statement.column_descriptions[0]["entity"]
                value = {
                    AuthChallenge: challenge,
                    User: user,
                    Membership: member,
                    Tenant: tenant,
                }[entity]
                return ResultValue(value)
            return ResultValue(None)

        def add(self, value):
            self.added.append(value)

        def flush(self):
            self.flush_count += 1

        def commit(self):
            self.commit_count += 1

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    class ResultValue(Result):
        def __init__(self, value):
            self.value = value

    fake_session = FakeSession()

    @contextmanager
    def session_scope():
        yield fake_session

    class Keyring:
        def decrypt(self, envelope, *, context):
            assert envelope == "encrypted"
            assert context == f"user-mfa:{user.id}"
            return "JBSWY3DPEHPK3PXP"

    monkeypatch.setattr(db, "session", session_scope)
    monkeypatch.setattr(authentication, "keyring", lambda _settings: Keyring())
    monkeypatch.setattr(sec, "totp_verify", lambda _secret, _code: True)
    monkeypatch.setattr(
        sessions,
        "build_session_view",
        lambda *_args: {"_session_id": "session-id"},
    )

    result = service.mfa_verify(challenge_token, "123456")

    assert result["view"]["_session_id"] == "session-id"
    assert fake_session.commit_count == 1
    assert fake_session.flush_count == 1
    assert len(fake_session.added) == 1
    challenge_lookup = fake_session.executed[0][0]
    assert "auth_challenges.challenge_hash" in str(challenge_lookup)


def test_direct_session_is_not_committed_before_response_view_is_ready(monkeypatch):
    user = User(
        id="00000000-0000-4000-8000-000000000002",
        password_hash="unused",
        disabled=False,
    )
    member = Membership(
        id="00000000-0000-4000-8000-000000000004",
        tenant_id="00000000-0000-4000-8000-000000000003",
        user_id=user.id,
        status="active",
        authz_version=1,
    )
    tenant = Tenant(id=member.tenant_id, status="active", code="acme")

    class FakeSession:
        def __init__(self):
            self.commit_count = 0
            self.flush_count = 0

        def add(self, _value):
            pass

        def flush(self):
            self.flush_count += 1

        def commit(self):
            self.commit_count += 1

    fake_session = FakeSession()

    def fail_view(*_args):
        raise RuntimeError("permission lookup failed")

    monkeypatch.setattr(sessions, "build_session_view", fail_view)

    try:
        sessions.issue_session(fake_session, user, tenant, member, mfa_verified=False)
    except RuntimeError as exc:
        assert str(exc) == "permission lookup failed"
    else:
        raise AssertionError("response-view failure must abort session issuance")

    assert fake_session.flush_count == 1
    assert fake_session.commit_count == 0


def test_archived_tenant_cannot_issue_even_a_restricted_session():
    user = User(
        id="00000000-0000-4000-8000-000000000002",
        password_hash="unused",
        disabled=False,
    )
    member = Membership(
        id="00000000-0000-4000-8000-000000000004",
        tenant_id="00000000-0000-4000-8000-000000000003",
        user_id=user.id,
        status="active",
        authz_version=1,
    )
    tenant = Tenant(id=member.tenant_id, status="archived", code="acme")

    class FakeSession:
        def add(self, _value):
            raise AssertionError("archived tenant must fail before session INSERT")

    try:
        sessions.issue_session(FakeSession(), user, tenant, member, mfa_verified=False)
    except service.ServiceError as exc:
        assert exc.code == sec.TENANT_DISABLED
    else:
        raise AssertionError("archived tenant must not receive a session")


def test_challenge_creation_keeps_capability_out_of_row_id(monkeypatch):
    from app.modules.identity import security

    class FakeSession:
        def __init__(self):
            self.added = []
            self.commit_count = 0

        def add(self, value):
            self.added.append(value)

        def commit(self):
            self.commit_count += 1

    fake_session = FakeSession()
    challenge_token, _expires_at = authentication.create_challenge(
        fake_session,
        user_id="00000000-0000-4000-8000-000000000002",
        tenant_id="00000000-0000-4000-8000-000000000003",
        subject_id="00000000-0000-4000-8000-000000000004",
        purpose="login",
    )
    stored = fake_session.added[0]

    assert stored.id != challenge_token
    assert stored.challenge_hash == security.token_hash(challenge_token)
    assert fake_session.commit_count == 1


def test_enrollment_start_cas_loser_does_not_receive_displayed_uri(monkeypatch):
    challenge_token = "00000000-0000-4000-8000-000000000009"
    now = datetime.now(UTC).replace(tzinfo=None)
    challenge = AuthChallenge(
        id="00000000-0000-4000-8000-000000000001",
        user_id="00000000-0000-4000-8000-000000000002",
        tenant_id="00000000-0000-4000-8000-000000000003",
        subject_id="00000000-0000-4000-8000-000000000004",
        audience="tenant",
        challenge_hash=sec.token_hash(challenge_token),
        purpose="mfa_enrollment",
        status="pending",
        expires_at=now + timedelta(minutes=1),
        attempts=0,
    )
    user = User(
        id=challenge.user_id,
        email_normalized="admin@example.test",
        password_hash="unused",
        disabled=False,
    )
    member = Membership(
        id=challenge.subject_id,
        tenant_id=challenge.tenant_id,
        user_id=user.id,
        status="active",
        authz_version=1,
    )
    tenant = Tenant(id=challenge.tenant_id, status="active", code="acme")

    class Result:
        rowcount = 0

        def scalar_one_or_none(self):
            return self.value

    class FakeSession:
        def __init__(self):
            self.executed = []
            self.commits = 0
            self.rollbacks = 0

        def execute(self, statement, params=None):
            self.executed.append(statement)
            if isinstance(statement, Select):
                entity = statement.column_descriptions[0]["entity"]
                value = {
                    AuthChallenge: challenge,
                    User: user,
                    Membership: member,
                    Tenant: tenant,
                }[entity]
                return ResultValue(value)
            return ResultValue(None)

        def rollback(self):
            self.rollbacks += 1

        def commit(self):
            self.commits += 1

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    class ResultValue(Result):
        def __init__(self, value):
            self.value = value

    first_session = FakeSession()

    @contextmanager
    def session_scope():
        yield first_session

    class Keyring:
        def encrypt(self, plaintext, *, context):
            assert plaintext
            assert context == f"challenge-mfa:{challenge.id}"
            return "encrypted-envelope"

        def decrypt(self, envelope, *, context):
            assert envelope == "encrypted-envelope"
            assert context == f"challenge-mfa:{challenge.id}"
            return "JBSWY3DPEHPK3PXP"

    monkeypatch.setattr(db, "session", session_scope)
    monkeypatch.setattr(enrollment, "keyring", lambda _settings: Keyring())

    try:
        service.start_mfa_enrollment(challenge_token)
    except service.ServiceError as exc:
        assert exc.code == sec.STATE_CONFLICT
    else:
        raise AssertionError("the enrollment CAS loser must not receive the setup URI")

    assert first_session.rollbacks == 1
    assert len(first_session.executed) == 4
