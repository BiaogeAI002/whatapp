"""Seed F21.01-E/F browser acceptance identities and safe log samples."""

import argparse
import json
import uuid
from datetime import timedelta
from pathlib import Path

import pyotp
from app import db
from app.core.config import Settings
from app.modules.identity import security as sec
from app.modules.identity.mfa_secrets import SecretKeyring
from app.modules.identity.models import (
    AuthSession,
    MemberRole,
    Membership,
    PlatformMemberRole,
    PlatformMembership,
    PlatformRole,
    PlatformRolePermission,
    Role,
    RolePermission,
    Tenant,
    User,
)
from app.modules.identity.services.common import now as utc_now
from sqlalchemy.engine import make_url


def _mfa_user(
    keyring: SecretKeyring,
    *,
    email: str,
    password: str,
) -> tuple[User, str]:
    user_id = str(uuid.uuid4())
    secret = pyotp.random_base32()
    user = User(
        id=user_id,
        email_normalized=email,
        password_hash=sec.hash_password(password),
        mfa_secret_ref=keyring.encrypt(secret, context=f"user-mfa:{user_id}"),
        disabled=False,
    )
    return user, secret


def _plain_user(*, email: str, password: str) -> User:
    return User(
        id=str(uuid.uuid4()),
        email_normalized=email,
        password_hash=sec.hash_password(password),
        mfa_secret_ref=None,
        disabled=False,
    )


def _log_line(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="/tmp/f21_01ef-seed.json")
    parser.add_argument("--log-dir", default="/tmp/f21_01ef-logs")
    args = parser.parse_args()

    settings = Settings()
    database_url = settings.database_url
    if database_url is None:
        raise SystemExit("DATABASE_URL is required")
    schema = make_url(database_url).database or ""
    if not schema.endswith("_test"):
        raise SystemExit("DATABASE_URL must target an isolated _test schema")

    keyring = SecretKeyring.from_settings(settings)
    password = "f21-observability-123"
    tenant_code = "acme-f21observability"
    tenant_id = str(uuid.uuid4())
    now = utc_now()

    admin_user = _plain_user(
        email=f"f21ef-admin-{uuid.uuid4().hex[:8]}@acceptance.invalid",
        password=password,
    )
    admin_member = Membership(
        id=str(uuid.uuid4()),
        tenant_id=tenant_id,
        user_id=admin_user.id,
        login_name="f21ef-admin",
        display_name="F21EF Online Admin",
        status="active",
        authz_version=1,
    )
    admin_role = Role(
        id=str(uuid.uuid4()),
        tenant_id=tenant_id,
        name="F21EF online reader",
        enabled=True,
    )

    peer_user = _plain_user(
        email=f"f21ef-peer-{uuid.uuid4().hex[:8]}@acceptance.invalid",
        password=password,
    )
    peer_member = Membership(
        id=str(uuid.uuid4()),
        tenant_id=tenant_id,
        user_id=peer_user.id,
        login_name="f21ef-peer",
        display_name="F21EF Online Peer",
        status="active",
        authz_version=1,
    )
    peer_session = AuthSession(
        id=str(uuid.uuid4()),
        tenant_id=tenant_id,
        user_id=peer_user.id,
        membership_id=peer_member.id,
        token_hash=sec.token_hash(str(uuid.uuid4())),
        status="active",
        expires_at=now + timedelta(hours=1),
        last_seen_at=now,
        authz_version=1,
        access_mode="normal",
        mfa_verified=False,
    )

    disabled_user = _plain_user(
        email=f"f21ef-disabled-{uuid.uuid4().hex[:8]}@acceptance.invalid",
        password=password,
    )
    disabled_member = Membership(
        id=str(uuid.uuid4()),
        tenant_id=tenant_id,
        user_id=disabled_user.id,
        login_name="f21ef-disabled",
        display_name="F21EF Disabled Member",
        status="disabled",
        authz_version=1,
    )

    platform_user, platform_totp_secret = _mfa_user(
        keyring,
        email=f"f21ef-platform-{uuid.uuid4().hex[:8]}@acceptance.invalid",
        password=password,
    )
    platform_member = PlatformMembership(
        id=str(uuid.uuid4()),
        user_id=platform_user.id,
        display_name="F21EF Platform Log Reader",
        status="active",
        authz_version=1,
    )
    platform_role = PlatformRole(
        id=str(uuid.uuid4()),
        code=f"f21ef-log-reader-{uuid.uuid4().hex[:8]}",
        name="F21.01-E runtime log reader",
        enabled=True,
    )

    with db.session() as session:
        tenant = Tenant(
            id=tenant_id,
            code=tenant_code,
            name="F21.01-E/F observability acceptance",
            description="Synthetic tenant for runtime logs and online members",
            status="active",
            timezone="Pacific/Honolulu",
        )
        session.add(tenant)
        session.add_all([admin_user, peer_user, disabled_user, platform_user])
        session.flush()
        session.add_all(
            [
                admin_member,
                admin_role,
                peer_member,
                disabled_member,
                platform_member,
                platform_role,
            ]
        )
        session.flush()
        session.add(peer_session)
        session.flush()
        session.add_all(
            [
                RolePermission(
                    tenant_id=tenant_id,
                    role_id=admin_role.id,
                    permission_code="members.read",
                ),
                MemberRole(
                    tenant_id=tenant_id,
                    membership_id=admin_member.id,
                    role_id=admin_role.id,
                ),
                PlatformRolePermission(
                    role_id=platform_role.id,
                    permission_code="platform.runtime_logs.read",
                ),
                PlatformMemberRole(
                    platform_membership_id=platform_member.id,
                    role_id=platform_role.id,
                ),
            ]
        )
        session.commit()

    log_dir = Path(args.log_dir)
    log_dir.mkdir(parents=True, exist_ok=True)
    (log_dir / "app.jsonl").write_text(
        "\n".join(
            [
                _log_line(
                    {
                        "ts": "2026-11-03T06:00:02+0000",
                        "level": "INFO",
                        "logger": "app.core.request_logging",
                        "event": "http_access",
                        "request_id": "req-ef-runtime-info",
                        "method": "GET",
                        "path": "/api/v1/secret-should-not-leak",
                        "status": 200,
                        "duration_ms": 12,
                        "code": None,
                        "completed": True,
                        "msg": "HTTP request finished",
                    }
                ),
                _log_line(
                    {
                        "ts": "2026-11-03T06:00:01+0000",
                        "level": "WARNING",
                        "logger": "app.core.errors",
                        "event": "business_error",
                        "request_id": "req-ef-runtime-rejected",
                        "status": 409,
                        "code": "STATE_CONFLICT",
                        "completed": True,
                    }
                ),
                _log_line(
                    {
                        "ts": "2026-11-03T06:00:00+0000",
                        "level": "INFO",
                        "logger": "external",
                        "event": "unknown",
                        "request_id": "req-ef-unknown",
                        "msg": "raw-secret-value-must-not-leak",
                    }
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    (log_dir / "error.jsonl").write_text(
        _log_line(
            {
                "ts": "2026-11-03T06:00:03+0000",
                "level": "ERROR",
                "logger": "app.core.errors",
                "event": "unhandled_error",
                "request_id": "req-ef-runtime-error",
                "status": 500,
                "code": "INTERNAL",
                "exc": {"type": "RuntimeError"},
            }
        )
        + "\n",
        encoding="utf-8",
    )

    evidence = {
        "tenant_code": tenant_code,
        "tenant_id": tenant_id,
        "admin_username": admin_member.login_name,
        "admin_password": password,
        "admin_member_id": admin_member.id,
        "peer_member_id": peer_member.id,
        "peer_display_name": peer_member.display_name,
        "disabled_member_id": disabled_member.id,
        "disabled_display_name": disabled_member.display_name,
        "platform_email": platform_user.email_normalized,
        "platform_password": password,
        "platform_totp_secret": platform_totp_secret,
        "log_dir": str(log_dir),
        "runtime_request_ids": [
            "req-ef-runtime-info",
            "req-ef-runtime-rejected",
            "req-ef-runtime-error",
        ],
    }
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"tenant_code": tenant_code, "platform_email": evidence["platform_email"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
