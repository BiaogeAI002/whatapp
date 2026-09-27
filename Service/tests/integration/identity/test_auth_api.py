"""M 面认证 API：以隔离的真实 MySQL 验证登录、MFA 和会话撤销。"""

import base64
import uuid
from urllib.parse import parse_qs, urlparse

import pyotp
from sqlalchemy import text

from app.modules.identity import security
from app.modules.identity.mfa_secrets import SecretKeyring
from app.modules.identity.security import token_hash


def _key(value: int = 17) -> str:
    return base64.urlsafe_b64encode(bytes([value]) * 32).decode().rstrip("=")


def _seed_member(
    db_engine,
    make_tenant,
    make_user,
    *,
    tenant_status="active",
    role=True,
    login_name="mira",
):
    from app.modules.identity.security import hash_password

    tenant = make_tenant(status=tenant_status)
    user = make_user(password_hash=hash_password("correct-password-123"))
    member_id = str(uuid.uuid4())
    now = user["created_at"]
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO memberships "
                "(tenant_id,id,created_at,updated_at,version,user_id,login_name,display_name,status,"
                "authz_version) "
                "VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:member,'-','')),:now,:now,1,"
                "UNHEX(REPLACE(:user,'-','')),:login_name,'Mira','active',1)"
            ),
            {
                "tenant": tenant["id"],
                "member": member_id,
                "user": user["id"],
                "login_name": login_name,
                "now": now,
            },
        )
        if role:
            role_id = str(uuid.uuid4())
            connection.execute(
                text(
                    "INSERT INTO roles "
                    "(tenant_id,id,created_at,updated_at,version,name,enabled) "
                    "VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:role,'-','')),:now,:now,"
                    "1,'Admin',1)"
                ),
                {"tenant": tenant["id"], "role": role_id, "now": now},
            )
            connection.execute(
                text(
                    "INSERT INTO role_permissions "
                    "(tenant_id,id,created_at,updated_at,version,role_id,permission_code) "
                    "VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
                    "UNHEX(REPLACE(:role,'-','')),:permission)"
                ),
                [
                    {
                        "tenant": tenant["id"],
                        "id": str(uuid.uuid4()),
                        "role": role_id,
                        "now": now,
                        "permission": permission,
                    }
                    for permission in ("members.update", "tenant.read", "domains.read")
                ],
            )
            connection.execute(
                text(
                    "INSERT INTO member_roles "
                    "(tenant_id,id,created_at,updated_at,version,membership_id,role_id) "
                    "VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
                    "UNHEX(REPLACE(:member,'-','')),UNHEX(REPLACE(:role,'-','')))"
                ),
                {
                    "tenant": tenant["id"],
                    "id": str(uuid.uuid4()),
                    "member": member_id,
                    "role": role_id,
                    "now": now,
                },
            )
    return tenant, user


def _configure_mfa_keys(monkeypatch):
    import json

    monkeypatch.setenv("MFA_ENCRYPTION_KEYS", json.dumps({"test-v1": _key()}))
    monkeypatch.setenv("MFA_ACTIVE_KEY_ID", "test-v1")


def test_first_admin_login_enrolls_mfa_then_authenticates_and_logs_out(
    client, db_engine, make_tenant, make_user, monkeypatch
):
    _configure_mfa_keys(monkeypatch)
    tenant, user = _seed_member(db_engine, make_tenant, make_user)

    login = client.post(
        "/api/v1/auth/login",
        json={
            "tenant_code": tenant["code"],
            "username": "mira",
            "password": "correct-password-123",
        },
        headers={"Origin": "http://testserver"},
    )
    assert login.status_code == 202
    assert login.headers["cache-control"] == "no-store"
    assert login.json()["data"]["challenge_kind"] == "enrollment"
    enrollment_id = login.json()["data"]["enrollment_challenge_id"]
    # A pre-auth challenge is not an M session and cannot read business identity data.
    assert client.get("/api/v1/auth/me").status_code == 401
    with db_engine.connect() as connection:
        row_id, challenge_digest = connection.execute(
            text(
                "SELECT LOWER(CONCAT_WS('-',SUBSTR(HEX(id),1,8),SUBSTR(HEX(id),9,4),"
                "SUBSTR(HEX(id),13,4),SUBSTR(HEX(id),17,4),SUBSTR(HEX(id),21))),challenge_hash "
                "FROM auth_challenges WHERE challenge_hash=:hash"
            ),
            {"hash": token_hash(enrollment_id)},
        ).one()
    assert row_id != enrollment_id
    assert challenge_digest == token_hash(enrollment_id)

    started = client.post(
        "/api/v1/auth/mfa/enrollments",
        json={"enrollment_challenge_id": enrollment_id},
        headers={"Origin": "http://testserver"},
    )
    assert started.status_code == 201
    uri = started.json()["data"]["otpauth_uri"]
    secret = parse_qs(urlparse(uri).query)["secret"][0]
    with db_engine.connect() as connection:
        pending = connection.execute(
            text(
                "SELECT pending_secret_ref FROM auth_challenges WHERE challenge_hash=:hash"
            ),
            {"hash": token_hash(enrollment_id)},
        ).scalar_one()
    assert pending.startswith("enc:v1:test-v1:")
    assert secret not in pending

    duplicate_start = client.post(
        "/api/v1/auth/mfa/enrollments",
        json={"enrollment_challenge_id": enrollment_id},
        headers={"Origin": "http://testserver"},
    )
    assert duplicate_start.status_code == 409
    assert duplicate_start.json()["error"]["code"] == "STATE_CONFLICT"

    confirmed = client.post(
        f"/api/v1/auth/mfa/enrollments/{enrollment_id}/confirm",
        json={"code": pyotp.TOTP(secret).now()},
        headers={"Origin": "http://testserver"},
    )
    assert confirmed.status_code == 204

    with db_engine.connect() as connection:
        stored = connection.execute(
            text("SELECT mfa_secret_ref FROM users WHERE id=UNHEX(REPLACE(:id,'-',''))"),
            {"id": user["id"]},
        ).scalar_one()
    assert stored.startswith("enc:v1:test-v1:")
    keyring = SecretKeyring({"test-v1": _key()}, active_key_id="test-v1")
    assert keyring.decrypt(stored, context=f"user-mfa:{user['id']}") == secret

    mfa_login = client.post(
        "/api/v1/auth/login",
        json={
            "tenant_code": tenant["code"],
            "username": user["email_normalized"],
            "password": "correct-password-123",
        },
        headers={"Origin": "http://testserver"},
    )
    assert mfa_login.status_code == 202
    challenge_id = mfa_login.json()["data"]["challenge_id"]
    verified = client.post(
        "/api/v1/auth/mfa/verify",
        json={"challenge_id": challenge_id, "code": pyotp.TOTP(secret).now()},
        headers={"Origin": "http://testserver"},
    )
    assert verified.status_code == 200
    assert "_session_id" not in verified.json()["data"]
    assert client.get("/api/v1/auth/me").status_code == 200

    csrf = client.get("/api/v1/auth/csrf").json()["data"]["token"]
    logout = client.post(
        "/api/v1/auth/logout",
        headers={"Origin": "http://testserver", "X-CSRF-Token": csrf},
    )
    assert logout.status_code == 204
    assert client.get("/api/v1/auth/me").status_code == 401
    replay = client.post(
        "/api/v1/auth/mfa/verify",
        json={"challenge_id": challenge_id, "code": pyotp.TOTP(secret).now()},
        headers={"Origin": "http://testserver"},
    )
    assert replay.status_code == 409
    assert replay.json()["error"]["code"] == "CHALLENGE_CONSUMED"


def test_active_non_admin_logs_in_without_mfa_and_invalid_csrf_does_not_revoke_session(
    client, db_engine, make_tenant, make_user
):
    tenant, _user = _seed_member(db_engine, make_tenant, make_user, role=False)
    login = client.post(
        "/api/v1/auth/login",
        json={
            "tenant_code": tenant["code"],
            "username": "mira",
            "password": "correct-password-123",
        },
        headers={"Origin": "http://testserver"},
    )

    assert login.status_code == 200
    assert login.json()["data"]["access_mode"] == "normal"
    assert client.get("/api/v1/auth/me").status_code == 200

    rejected = client.post(
        "/api/v1/auth/logout",
        headers={"Origin": "http://testserver", "X-CSRF-Token": "wrong-token"},
    )
    assert rejected.status_code == 403
    assert rejected.json()["error"]["code"] == "FORBIDDEN"
    assert client.get("/api/v1/auth/me").status_code == 200


def test_tenant_login_name_wins_over_unrelated_global_email(
    client, db_engine, make_tenant, make_user
):
    from app.modules.identity.security import hash_password

    tenant, _member_user = _seed_member(
        db_engine,
        make_tenant,
        make_user,
        role=False,
        login_name="shared@example.test",
    )
    make_user(
        email_normalized="shared@example.test",
        password_hash=hash_password("unrelated-password"),
    )

    login = client.post(
        "/api/v1/auth/login",
        json={
            "tenant_code": tenant["code"],
            "username": "shared@example.test",
            "password": "correct-password-123",
        },
        headers={"Origin": "http://testserver"},
    )

    assert login.status_code == 200
    assert login.json()["data"]["member"]["display_name"] == "Mira"


def test_enrollment_and_login_challenges_cannot_exchange_purposes(
    client, db_engine, make_tenant, make_user, monkeypatch
):
    _configure_mfa_keys(monkeypatch)
    tenant, _user = _seed_member(db_engine, make_tenant, make_user)
    login = client.post(
        "/api/v1/auth/login",
        json={
            "tenant_code": tenant["code"],
            "username": "mira",
            "password": "correct-password-123",
        },
        headers={"Origin": "http://testserver"},
    )
    enrollment_id = login.json()["data"]["enrollment_challenge_id"]

    wrong_verifier = client.post(
        "/api/v1/auth/mfa/verify",
        json={"challenge_id": enrollment_id, "code": "000000"},
        headers={"Origin": "http://testserver"},
    )

    assert wrong_verifier.status_code == 409
    assert wrong_verifier.json()["error"]["code"] == "CHALLENGE_EXPIRED"
    start = client.post(
        "/api/v1/auth/mfa/enrollments",
        json={"enrollment_challenge_id": enrollment_id},
        headers={"Origin": "http://testserver"},
    )
    assert start.status_code == 201
    secret = parse_qs(urlparse(start.json()["data"]["otpauth_uri"]).query)["secret"][0]
    confirmed = client.post(
        f"/api/v1/auth/mfa/enrollments/{enrollment_id}/confirm",
        json={"code": pyotp.TOTP(secret).now()},
        headers={"Origin": "http://testserver"},
    )
    assert confirmed.status_code == 204

    mfa_login = client.post(
        "/api/v1/auth/login",
        json={
            "tenant_code": tenant["code"],
            "username": "mira",
            "password": "correct-password-123",
        },
        headers={"Origin": "http://testserver"},
    )
    login_challenge_id = mfa_login.json()["data"]["challenge_id"]
    wrong_enrollment = client.post(
        "/api/v1/auth/mfa/enrollments",
        json={"enrollment_challenge_id": login_challenge_id},
        headers={"Origin": "http://testserver"},
    )
    assert wrong_enrollment.status_code == 409
    assert wrong_enrollment.json()["error"]["code"] == "CHALLENGE_EXPIRED"


def test_bad_mfa_codes_lock_challenge_and_clear_pending_secret(
    client, db_engine, make_tenant, make_user, monkeypatch
):

    _configure_mfa_keys(monkeypatch)
    monkeypatch.setattr(security, "totp_verify", lambda _secret, _code: False)
    tenant, _ = _seed_member(db_engine, make_tenant, make_user)
    login = client.post(
        "/api/v1/auth/login",
        json={
            "tenant_code": tenant["code"],
            "username": "mira",
            "password": "correct-password-123",
        },
        headers={"Origin": "http://testserver"},
    )
    enrollment_id = login.json()["data"]["enrollment_challenge_id"]
    client.post(
        "/api/v1/auth/mfa/enrollments",
        json={"enrollment_challenge_id": enrollment_id},
        headers={"Origin": "http://testserver"},
    )
    for _attempt in range(5):
        response = client.post(
            f"/api/v1/auth/mfa/enrollments/{enrollment_id}/confirm",
            json={"code": "000000"},
            headers={"Origin": "http://testserver"},
        )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "CHALLENGE_LOCKED"
    with db_engine.connect() as connection:
        status, pending = connection.execute(
            text(
                "SELECT status,pending_secret_ref FROM auth_challenges "
                "WHERE challenge_hash=:hash"
            ),
            {"hash": token_hash(enrollment_id)},
        ).one()
    assert status == "locked"
    assert pending is None


def test_restricted_tenant_admin_requires_mfa_then_gets_restricted_session(
    client, db_engine, make_tenant, make_user, monkeypatch
):
    _configure_mfa_keys(monkeypatch)
    tenant, _ = _seed_member(db_engine, make_tenant, make_user, tenant_status="suspended")
    login = client.post(
        "/api/v1/auth/login",
        json={
            "tenant_code": tenant["code"],
            "username": "mira",
            "password": "correct-password-123",
        },
        headers={"Origin": "http://testserver"},
    )
    assert login.status_code == 202
    enrollment_id = login.json()["data"]["enrollment_challenge_id"]
    start = client.post(
        "/api/v1/auth/mfa/enrollments",
        json={"enrollment_challenge_id": enrollment_id},
        headers={"Origin": "http://testserver"},
    )
    secret = parse_qs(urlparse(start.json()["data"]["otpauth_uri"]).query)["secret"][0]
    client.post(
        f"/api/v1/auth/mfa/enrollments/{enrollment_id}/confirm",
        json={"code": pyotp.TOTP(secret).now()},
        headers={"Origin": "http://testserver"},
    )
    login = client.post(
        "/api/v1/auth/login",
        json={
            "tenant_code": tenant["code"],
            "username": "mira",
            "password": "correct-password-123",
        },
        headers={"Origin": "http://testserver"},
    )
    result = client.post(
        "/api/v1/auth/mfa/verify",
        json={
            "challenge_id": login.json()["data"]["challenge_id"],
            "code": pyotp.TOTP(secret).now(),
        },
        headers={"Origin": "http://testserver"},
    )
    assert result.status_code == 200
    assert result.json()["data"]["access_mode"] == "restricted"
    assert set(result.json()["data"]["permissions"]) <= {"tenant.read", "domains.read"}


def test_archived_tenant_admin_cannot_start_authentication(
    client, db_engine, make_tenant, make_user, monkeypatch
):
    _configure_mfa_keys(monkeypatch)
    tenant, _ = _seed_member(
        db_engine, make_tenant, make_user, tenant_status="archived"
    )

    login = client.post(
        "/api/v1/auth/login",
        json={
            "tenant_code": tenant["code"],
            "username": "mira",
            "password": "correct-password-123",
        },
        headers={"Origin": "http://testserver"},
    )

    assert login.status_code == 403
    assert login.json()["error"]["code"] == "TENANT_DISABLED"
    with db_engine.connect() as connection:
        challenge_count = connection.execute(
            text(
                "SELECT COUNT(*) FROM auth_challenges "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-',''))"
            ),
            {"tenant": tenant["id"]},
        ).scalar_one()
    assert challenge_count == 0


def test_session_read_restricts_admin_after_tenant_suspension(
    db_engine, make_tenant, make_user
):
    from sqlalchemy import select, text

    from app import db
    from app.modules.identity import service
    from app.modules.identity.models import Membership, Tenant, User
    from app.modules.identity.services import sessions

    tenant_data, user_data = _seed_member(db_engine, make_tenant, make_user)
    with db.session() as session:
        tenant = session.execute(
            select(Tenant).where(Tenant.id == tenant_data["id"])
        ).scalar_one()
        user = session.execute(
            select(User).where(User.id == user_data["id"])
        ).scalar_one()
        member = session.execute(
            select(Membership).where(
                Membership.tenant_id == tenant.id,
                Membership.user_id == user.id,
            )
        ).scalar_one()
        # 管理员会话按 P1 必 MFA 口径签发即已验证（本用例聚焦 suspended 读侧行为）
        issued = sessions.issue_session(session, user, tenant, member, mfa_verified=True)
    with db_engine.begin() as connection:
        connection.execute(
            text("UPDATE tenants SET status='suspended' WHERE id=UNHEX(REPLACE(:id,'-',''))"),
            {"id": tenant_data["id"]},
        )

    view = service.session_view(issued["token"])

    assert view is not None
    assert view["access_mode"] == "restricted"
    assert set(view["permissions"]) <= {"tenant.read", "domains.read"}


def test_expired_enrollment_challenge_clears_pending_ciphertext(
    client, db_engine, make_tenant, make_user, monkeypatch
):
    _configure_mfa_keys(monkeypatch)
    tenant, _ = _seed_member(db_engine, make_tenant, make_user)
    login = client.post(
        "/api/v1/auth/login",
        json={
            "tenant_code": tenant["code"],
            "username": "mira",
            "password": "correct-password-123",
        },
        headers={"Origin": "http://testserver"},
    )
    enrollment_id = login.json()["data"]["enrollment_challenge_id"]
    client.post(
        "/api/v1/auth/mfa/enrollments",
        json={"enrollment_challenge_id": enrollment_id},
        headers={"Origin": "http://testserver"},
    )
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE auth_challenges SET expires_at='2026-01-01 00:00:00.000000' "
                "WHERE challenge_hash=:hash"
            ),
            {"hash": token_hash(enrollment_id)},
        )

    expired = client.post(
        f"/api/v1/auth/mfa/enrollments/{enrollment_id}/confirm",
        json={"code": "000000"},
        headers={"Origin": "http://testserver"},
    )
    assert expired.status_code == 409
    with db_engine.connect() as connection:
        status, pending = connection.execute(
            text(
                "SELECT status,pending_secret_ref FROM auth_challenges "
                "WHERE challenge_hash=:hash"
            ),
            {"hash": token_hash(enrollment_id)},
        ).one()
    assert status == "expired"
    assert pending is None


def test_mfa_database_envelopes_rotate_to_active_key(
    client, db_engine, make_tenant, make_user, monkeypatch
):
    from app.core.config import Settings
    from app.modules.identity import service

    old_key = _key(17)
    new_key = _key(23)
    old_keyring = SecretKeyring({"old": old_key}, active_key_id="old")
    new_settings = Settings(
        app_env="test",
        mfa_encryption_keys={"old": old_key, "new": new_key},
        mfa_active_key_id="new",
    )
    tenant, user = _seed_member(db_engine, make_tenant, make_user)
    clear_secret = "JBSWY3DPEHPK3PXP"
    old_envelope = old_keyring.encrypt(
        clear_secret, context=f"user-mfa:{user['id']}"
    )
    challenge_id = str(uuid.uuid4())
    challenge_row_id = str(uuid.uuid4())
    pending_envelope = old_keyring.encrypt(
        clear_secret, context=f"challenge-mfa:{challenge_row_id}"
    )
    with db_engine.begin() as connection:
        connection.execute(
            text("UPDATE users SET mfa_secret_ref=:secret WHERE id=UNHEX(REPLACE(:id,'-',''))"),
            {"secret": old_envelope, "id": user["id"]},
        )
        connection.execute(
            text(
                "INSERT INTO auth_challenges "
                "(id,created_at,updated_at,version,user_id,audience,tenant_id,subject_id,"
                "challenge_hash,purpose,pending_secret_ref,status,attempts,expires_at) VALUES ("
                "UNHEX(REPLACE(:row_id,'-','')),UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1,"
                "UNHEX(REPLACE(:user,'-','')),'tenant',UNHEX(REPLACE(:tenant,'-','')),"
                "UNHEX(REPLACE(:subject,'-','')),:hash,'mfa_enrollment',:pending,'pending',0,"
                "DATE_ADD(UTC_TIMESTAMP(6),INTERVAL 5 MINUTE))"
            ),
            {
                "row_id": challenge_row_id,
                "user": user["id"],
                "tenant": tenant["id"],
                "subject": str(uuid.uuid4()),
                "hash": token_hash(challenge_id),
                "pending": pending_envelope,
            },
        )

    result = service.rotate_mfa_secrets(settings=new_settings)
    assert result["users_rotated"] == 1
    assert result["challenges_rotated"] == 1
    assert result["expired_challenges_cleared"] == 0
    assert result["users_remaining"] == 0
    assert result["challenges_remaining"] == 0
    with db_engine.connect() as connection:
        rotated = connection.execute(
            text("SELECT mfa_secret_ref FROM users WHERE id=UNHEX(REPLACE(:id,'-',''))"),
            {"id": user["id"]},
        ).scalar_one()
    assert rotated.startswith("enc:v1:new:")
    assert (
        SecretKeyring({"old": old_key, "new": new_key}, active_key_id="new").decrypt(
            rotated, context=f"user-mfa:{user['id']}"
        )
        == clear_secret
    )
    with db_engine.connect() as connection:
        pending_rotated = connection.execute(
            text(
                "SELECT pending_secret_ref FROM auth_challenges "
                "WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": challenge_row_id},
        ).scalar_one()
    assert pending_rotated.startswith("enc:v1:new:")
    assert SecretKeyring(
        {"old": old_key, "new": new_key}, active_key_id="new"
    ).decrypt(pending_rotated, context=f"challenge-mfa:{challenge_row_id}") == clear_secret


def test_rotation_clears_expired_pending_challenge_envelopes(
    db_engine, make_tenant, make_user
):
    from app.core.config import Settings
    from app.modules.identity import service

    old_key = _key(43)
    new_key = _key(47)
    old_keyring = SecretKeyring({"old": old_key}, active_key_id="old")
    new_settings = Settings(
        app_env="test",
        mfa_encryption_keys={"old": old_key, "new": new_key},
        mfa_active_key_id="new",
    )
    tenant, user = _seed_member(db_engine, make_tenant, make_user)
    challenge_row_id = str(uuid.uuid4())
    pending_envelope = old_keyring.encrypt(
        "JBSWY3DPEHPK3PXP", context=f"challenge-mfa:{challenge_row_id}"
    )
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO auth_challenges "
                "(id,created_at,updated_at,version,user_id,audience,tenant_id,subject_id,"
                "challenge_hash,purpose,pending_secret_ref,status,attempts,expires_at) VALUES ("
                "UNHEX(REPLACE(:row_id,'-','')),UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1,"
                "UNHEX(REPLACE(:user,'-','')),'tenant',UNHEX(REPLACE(:tenant,'-','')),"
                "UNHEX(REPLACE(:subject,'-','')),:hash,'mfa_enrollment',:pending,'pending',0,"
                "DATE_SUB(UTC_TIMESTAMP(6),INTERVAL 1 MINUTE))"
            ),
            {
                "row_id": challenge_row_id,
                "user": user["id"],
                "tenant": tenant["id"],
                "subject": str(uuid.uuid4()),
                "hash": token_hash(str(uuid.uuid4())),
                "pending": pending_envelope,
            },
        )

    result = service.rotate_mfa_secrets(settings=new_settings)

    assert result["expired_challenges_cleared"] == 1
    assert result["challenges_remaining"] == 0
    with db_engine.connect() as connection:
        status, pending = connection.execute(
            text(
                "SELECT status,pending_secret_ref FROM auth_challenges "
                "WHERE id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": challenge_row_id},
        ).one()
    assert status == "expired"
    assert pending is None


def test_mfa_session_creation_failure_does_not_consume_challenge(
    db_engine, make_tenant, make_user, monkeypatch
):
    from datetime import UTC, datetime, timedelta

    import pytest
    from sqlalchemy import select

    from app import db
    from app.modules.identity import service
    from app.modules.identity.models import AuthChallenge, Membership
    from app.modules.identity.services import authentication

    old_key = _key()
    keyring = SecretKeyring({"test-v1": old_key}, active_key_id="test-v1")
    _configure_mfa_keys(monkeypatch)
    tenant, user = _seed_member(db_engine, make_tenant, make_user)
    now = datetime.now(UTC).replace(tzinfo=None)
    challenge_token = str(uuid.uuid4())
    challenge_row_id = str(uuid.uuid4())
    with db.session() as session:
        member = session.execute(
            select(Membership).where(
                Membership.tenant_id == tenant["id"],
                Membership.user_id == user["id"],
            )
        ).scalar_one()
        session.add(
            AuthChallenge(
                id=challenge_row_id,
                user_id=user["id"],
                audience="tenant",
                tenant_id=tenant["id"],
                subject_id=member.id,
                challenge_hash=token_hash(challenge_token),
                purpose="login",
                status="pending",
                attempts=0,
                expires_at=now + timedelta(minutes=1),
                created_at=now,
                updated_at=now,
                version=1,
            )
        )
        session.execute(
            text("UPDATE users SET mfa_secret_ref=:secret WHERE id=UNHEX(REPLACE(:id,'-',''))"),
            {
                "secret": keyring.encrypt("JBSWY3DPEHPK3PXP", context=f"user-mfa:{user['id']}"),
                "id": user["id"],
            },
        )
        session.commit()

    monkeypatch.setattr(security, "totp_verify", lambda _secret, _code: True)

    def fail_session_creation(*_args, **_kwargs):
        raise RuntimeError("session insert failed")

    monkeypatch.setattr(authentication, "issue_session", fail_session_creation)
    with pytest.raises(RuntimeError, match="session insert failed"):
        service.mfa_verify(challenge_token, "123456")

    with db.session() as session:
        saved = session.execute(
            select(AuthChallenge).where(AuthChallenge.id == challenge_row_id)
        ).scalar_one()
    assert saved.status == "pending"
    assert saved.consumed_at is None


def test_rotation_reaches_older_rows_after_active_key_rows(
    client, db_engine, make_tenant, make_user
):
    from app.core.config import Settings
    from app.modules.identity import service

    old_key = _key(31)
    new_key = _key(37)
    old_keyring = SecretKeyring({"old": old_key}, active_key_id="old")
    new_settings = Settings(
        app_env="test",
        mfa_encryption_keys={"old": old_key, "new": new_key},
        mfa_active_key_id="new",
    )
    first_tenant, first_user = _seed_member(db_engine, make_tenant, make_user)
    first_envelope = old_keyring.encrypt(
        "JBSWY3DPEHPK3PXP", context=f"user-mfa:{first_user['id']}"
    )
    with db_engine.begin() as connection:
        connection.execute(
            text("UPDATE users SET mfa_secret_ref=:secret WHERE id=UNHEX(REPLACE(:id,'-',''))"),
            {"secret": first_envelope, "id": first_user["id"]},
        )

    # Insert an already-current row first in UUID order pressure: rotation must
    # not repeatedly spend its batch limit on rows it can no longer change.
    second_tenant, second_user = _seed_member(db_engine, make_tenant, make_user)
    second_envelope = SecretKeyring(
        {"old": old_key, "new": new_key}, active_key_id="new"
    ).encrypt("JBSWY3DPEHPK3PXP", context=f"user-mfa:{second_user['id']}")
    with db_engine.begin() as connection:
        connection.execute(
            text("UPDATE users SET mfa_secret_ref=:secret WHERE id=UNHEX(REPLACE(:id,'-',''))"),
            {"secret": second_envelope, "id": second_user["id"]},
        )

    rotated = 0
    while True:
        batch = service.rotate_mfa_secrets(settings=new_settings, batch_size=1)
        rotated += batch["users_rotated"]
        if batch["users_rotated"] == 0 and batch["challenges_rotated"] == 0:
            break
    assert rotated == 1
    with db_engine.connect() as connection:
        first_saved = connection.execute(
            text("SELECT mfa_secret_ref FROM users WHERE id=UNHEX(REPLACE(:id,'-',''))"),
            {"id": first_user["id"]},
        ).scalar_one()
    assert first_saved.startswith("enc:v1:new:")


def test_logout_requires_csrf_and_origin(client):
    response = client.post("/api/v1/auth/logout")
    assert response.status_code == 401


async def test_m_face_routes_reject_cross_site_origin_before_database_access():
    import httpx

    from app.core.config import Settings
    from app.main import create_app

    transport = httpx.ASGITransport(app=create_app(Settings(app_env="test")))
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        response = await client.post(
            "/api/v1/auth/login",
            json={"tenant_code": "acme", "username": "mira", "password": "anything"},
            headers={"Origin": "https://attacker.invalid"},
        )
        enrollment = await client.post(
            "/api/v1/auth/mfa/enrollments",
            json={"challenge_id": str(uuid.uuid4())},
            headers={"Origin": "https://attacker.invalid"},
        )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"
    assert enrollment.status_code == 403
    assert enrollment.json()["error"]["code"] == "FORBIDDEN"


async def test_m_face_requires_authentication_before_session_routes():
    import httpx

    from app.core.config import Settings
    from app.main import create_app

    transport = httpx.ASGITransport(app=create_app(Settings(app_env="test")))
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        assert (await client.get("/api/v1/auth/me")).status_code == 401
        assert (await client.get("/api/v1/auth/csrf")).status_code == 401
        assert (await client.post("/api/v1/auth/logout")).status_code == 401
        # Task 5 挂载 platform 路由后：无 P Cookie 是 401 而非 404（路由存在、身份缺失）
        assert (await client.get("/api/v1/platform-auth/me")).status_code == 401


def test_login_schema_documents_data_envelope_and_challenge_shapes():
    from app.core.config import Settings
    from app.main import create_app

    schema = create_app(Settings(app_env="test")).openapi()
    login = schema["paths"]["/api/v1/auth/login"]["post"]["responses"]

    assert login["200"]["content"]["application/json"]["schema"]
    assert login["202"]["content"]["application/json"]["schema"]
    assert login["422"]["content"]["application/json"]["schema"]["$ref"].endswith("/ErrorBody")
    assert login["401"]["content"]["application/json"]["schema"]["$ref"].endswith("/ErrorBody")
    assert login["403"]["content"]["application/json"]["schema"]["$ref"].endswith("/ErrorBody")
    assert schema["paths"]["/api/v1/auth/me"]["get"]["security"] == [{"M": []}]
    assert schema["paths"]["/api/v1/auth/csrf"]["get"]["security"] == [{"M": []}]
    csrf_schema = schema["paths"]["/api/v1/auth/csrf"]["get"]["responses"]["200"][
        "content"
    ]["application/json"]["schema"]
    assert csrf_schema["$ref"].endswith("/SingleEnvelope_CsrfView_")
    assert schema["paths"]["/api/v1/auth/mfa/enrollments"]["post"].get("security", []) == []
    enrollment_schema = schema["paths"]["/api/v1/auth/mfa/enrollments"]["post"][
        "responses"
    ]["201"]["content"]["application/json"]["schema"]
    assert enrollment_schema["$ref"].endswith("/SingleEnvelope_EnrollmentView_")
    enrollment = schema["components"]["schemas"]["EnrollmentStartRequest"]
    assert enrollment["oneOf"]
