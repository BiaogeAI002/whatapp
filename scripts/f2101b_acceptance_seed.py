"""Seed F21.01-B permission-audit browser acceptance data."""

import argparse
import json
import uuid
from pathlib import Path

import pyotp
from sqlalchemy.engine import make_url

from app import db
from app.core.config import Settings
from app.modules.identity import security as sec
from app.modules.identity.mfa_secrets import SecretKeyring
from app.modules.identity.models import (
    MemberRole,
    Membership,
    Role,
    RolePermission,
    Tenant,
    User,
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="/tmp/f2101b-seed.json")
    args = parser.parse_args()

    settings = Settings()
    if settings.database_url is None:
        raise SystemExit("DATABASE_URL is required")
    schema = make_url(settings.database_url).database or ""
    if not schema.endswith("_test"):
        raise SystemExit("DATABASE_URL must target an isolated _test schema")

    keyring = SecretKeyring.from_settings(settings)
    tenant_id = str(uuid.uuid4())
    tenant_code = f"acme-f2101b-{uuid.uuid4().hex[:6]}"
    admin_user_id = str(uuid.uuid4())
    admin_member_id = str(uuid.uuid4())
    admin_role_id = str(uuid.uuid4())
    target_user_id = str(uuid.uuid4())
    target_member_id = str(uuid.uuid4())
    target_role_id = str(uuid.uuid4())
    username = "f2101b-auditor"
    password = "f2101b-acceptance-123"
    secret = pyotp.random_base32()
    admin_permissions = (
        "roles.create",
        "roles.update",
        "roles.read",
        "audit.read",
        "members.read",
        "files.write",
    )

    with db.session() as session:
        session.add(
            Tenant(
                id=tenant_id,
                code=tenant_code,
                name="F21.01-B permission audit acceptance",
                description="Synthetic permission audit evidence",
                status="active",
                timezone="Pacific/Honolulu",
            )
        )
        session.flush()
        session.add_all(
            [
                User(
                    id=admin_user_id,
                    email_normalized=(
                        f"f2101b-admin-{uuid.uuid4().hex[:8]}@acceptance.invalid"
                    ),
                    password_hash=sec.hash_password(password),
                    mfa_secret_ref=keyring.encrypt(
                        secret,
                        context=f"user-mfa:{admin_user_id}",
                    ),
                    disabled=False,
                ),
                User(
                    id=target_user_id,
                    email_normalized=(
                        f"f2101b-target-{uuid.uuid4().hex[:8]}@acceptance.invalid"
                    ),
                    password_hash=sec.hash_password(password),
                    mfa_secret_ref=None,
                    disabled=False,
                ),
            ]
        )
        session.flush()
        session.add_all(
            [
                Membership(
                    id=admin_member_id,
                    tenant_id=tenant_id,
                    user_id=admin_user_id,
                    login_name=username,
                    display_name=username,
                    status="active",
                    authz_version=1,
                ),
                Membership(
                    id=target_member_id,
                    tenant_id=tenant_id,
                    user_id=target_user_id,
                    login_name="f2101b-target",
                    display_name="权限被撤销成员",
                    status="active",
                    authz_version=1,
                ),
                Role(
                    id=admin_role_id,
                    tenant_id=tenant_id,
                    name="F21.01-B auditor",
                    enabled=True,
                ),
                Role(
                    id=target_role_id,
                    tenant_id=tenant_id,
                    name="F21.01-B revoke target",
                    enabled=True,
                ),
            ]
        )
        session.flush()
        session.add_all(
            [
                RolePermission(
                    tenant_id=tenant_id,
                    role_id=admin_role_id,
                    permission_code=code,
                )
                for code in admin_permissions
            ]
        )
        session.add(
            RolePermission(
                tenant_id=tenant_id,
                role_id=target_role_id,
                permission_code="files.write",
            )
        )
        session.add_all(
            [
                MemberRole(
                    tenant_id=tenant_id,
                    membership_id=admin_member_id,
                    role_id=admin_role_id,
                ),
                MemberRole(
                    tenant_id=tenant_id,
                    membership_id=target_member_id,
                    role_id=target_role_id,
                ),
            ]
        )
        session.commit()

    evidence = {
        "tenant_id": tenant_id,
        "tenant_code": tenant_code,
        "username": username,
        "password": password,
        "totp_secret": secret,
        "admin_member_id": admin_member_id,
        "target_member_id": target_member_id,
        "target_role_id": target_role_id,
        "target_role_version": 1,
    }
    Path(args.output).write_text(
        json.dumps(evidence, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "tenant_code": tenant_code,
                "target_role_id": target_role_id,
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
