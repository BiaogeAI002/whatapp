"""Seed disposable F21.01-C authentication-failure audit acceptance data."""

import argparse
import json
import uuid
from pathlib import Path

import pyotp
from app import db
from app.core.config import Settings
from app.modules.identity import security as sec
from app.modules.identity.mfa_secrets import SecretKeyring
from app.modules.identity.models import (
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
from sqlalchemy.engine import make_url


def _mfa_user(
    keyring: SecretKeyring,
    *,
    email: str,
    password: str,
) -> tuple[User, str]:
    user_id = str(uuid.uuid4())
    secret = pyotp.random_base32()
    return (
        User(
            id=user_id,
            email_normalized=email,
            password_hash=sec.hash_password(password),
            mfa_secret_ref=keyring.encrypt(
                secret,
                context=f"user-mfa:{user_id}",
            ),
            disabled=False,
        ),
        secret,
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="/tmp/f2101c-seed.json")
    args = parser.parse_args()

    settings = Settings()
    database_url = settings.database_url
    if database_url is None:
        raise SystemExit("DATABASE_URL is required")
    schema = make_url(database_url).database or ""
    if not schema.endswith("_test"):
        raise SystemExit("DATABASE_URL must target an isolated _test schema")
    keyring = SecretKeyring.from_settings(settings)

    tenant_id = str(uuid.uuid4())
    tenant_code = "acme-f2101c"
    password = "f2101c-acceptance-123"
    tenant_login = "f2101c-tenant-mfa"
    platform_email = "f2101c-auditor@acceptance.invalid"
    missing_platform_email = (
        f"f2101c-missing-{uuid.uuid4().hex[:10]}@acceptance.invalid"
    )

    tenant_user, tenant_totp_secret = _mfa_user(
        keyring,
        email=f"{tenant_login}@acceptance.invalid",
        password=password,
    )
    platform_user, platform_totp_secret = _mfa_user(
        keyring,
        email=platform_email,
        password=password,
    )
    platform_membership = PlatformMembership(
        user_id=platform_user.id,
        display_name="F21.01-C Platform Auditor",
        status="active",
        authz_version=1,
    )
    platform_role = PlatformRole(
        code=f"f2101c-auditor-{uuid.uuid4().hex[:8]}",
        name="F21.01-C authentication audit reader",
        enabled=True,
    )

    with db.session() as session:
        tenant = Tenant(
            id=tenant_id,
            code=tenant_code,
            name="F21.01-C authentication audit acceptance",
            description="Synthetic tenant for sanitized authentication failures",
            status="active",
            timezone="Pacific/Honolulu",
        )
        tenant_membership = Membership(
            tenant_id=tenant_id,
            user_id=tenant_user.id,
            login_name=tenant_login,
            display_name="F21.01-C Tenant MFA User",
            status="active",
            authz_version=1,
        )
        tenant_role = Role(
            tenant_id=tenant_id,
            name="F21.01-C tenant MFA acceptance",
            enabled=True,
        )
        session.add_all([tenant, tenant_user, platform_user])
        session.flush()
        session.add_all(
            [
                tenant_membership,
                tenant_role,
                platform_membership,
                platform_role,
            ]
        )
        session.flush()
        session.add_all(
            [
                RolePermission(
                    tenant_id=tenant_id,
                    role_id=tenant_role.id,
                    permission_code="audit.read",
                ),
                MemberRole(
                    tenant_id=tenant_id,
                    membership_id=tenant_membership.id,
                    role_id=tenant_role.id,
                ),
                PlatformRolePermission(
                    role_id=platform_role.id,
                    permission_code="platform.audit.read",
                ),
                PlatformMemberRole(
                    platform_membership_id=platform_membership.id,
                    role_id=platform_role.id,
                ),
            ]
        )
        session.commit()

    evidence = {
        "tenant_id": tenant_id,
        "tenant_code": tenant_code,
        "tenant_username": tenant_login,
        "tenant_password": password,
        "tenant_totp_secret": tenant_totp_secret,
        "tenant_member_id": tenant_membership.id,
        "platform_email": platform_email,
        "platform_password": password,
        "platform_totp_secret": platform_totp_secret,
        "platform_member_id": platform_membership.id,
        "missing_platform_email": missing_platform_email,
    }
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(evidence, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "tenant_code": tenant_code,
                "tenant_username": tenant_login,
                "platform_email": platform_email,
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
