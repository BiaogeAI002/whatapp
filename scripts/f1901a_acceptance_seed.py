"""Seed disposable F19.01-A branding acceptance records."""

import argparse
import base64
import json
import secrets
import uuid
from pathlib import Path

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
from app.modules.settings.service import initialize_namespace_defaults


def _actor(
    *,
    tenant_id: str,
    login_name: str,
    password: str,
    keyring: SecretKeyring,
) -> tuple[User, Membership, Role, str | None]:
    user_id = str(uuid.uuid4())
    secret = base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")
    user = User(
        id=user_id,
        email_normalized=f"{login_name}-{uuid.uuid4().hex[:8]}@acceptance.invalid",
        password_hash=sec.hash_password(password),
        mfa_secret_ref=keyring.encrypt(secret, context=f"user-mfa:{user_id}"),
        disabled=False,
    )
    member = Membership(
        id=str(uuid.uuid4()),
        tenant_id=tenant_id,
        user_id=user_id,
        login_name=login_name,
        display_name=login_name,
        status="active",
        authz_version=1,
    )
    role = Role(
        id=str(uuid.uuid4()),
        tenant_id=tenant_id,
        name=f"{login_name}-{uuid.uuid4().hex[:8]}",
        enabled=True,
    )
    return user, member, role, secret


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="/tmp/f1901a-seed.json")
    args = parser.parse_args()

    settings = Settings()
    database_url = settings.database_url
    if database_url is None:
        raise SystemExit("DATABASE_URL is required")
    schema = make_url(database_url).database or ""
    if not schema.endswith("_test"):
        raise SystemExit("DATABASE_URL must target an isolated _test schema")

    suffix = uuid.uuid4().hex[:8]
    password = "f1901a-acceptance-123"
    tenant_id = str(uuid.uuid4())
    other_tenant_id = str(uuid.uuid4())
    tenant_code = f"f1901a-{suffix}"
    other_tenant_code = f"f1901a-other-{suffix}"
    keyring = SecretKeyring.from_settings(settings)

    with db.session() as session:
        tenant = Tenant(
            id=tenant_id,
            code=tenant_code,
            name="F19 Branding Acceptance",
            description="Synthetic branding tenant",
            status="active",
            timezone="Pacific/Honolulu",
        )
        other_tenant = Tenant(
            id=other_tenant_id,
            code=other_tenant_code,
            name="F19 Other Tenant",
            description="Synthetic isolation tenant",
            status="active",
            timezone="Pacific/Honolulu",
        )
        session.add_all([tenant, other_tenant])
        session.flush()
        initialize_namespace_defaults(
            session,
            tenant_id,
            tenant.name,
            tenant.description,
        )
        initialize_namespace_defaults(
            session,
            other_tenant_id,
            other_tenant.name,
            other_tenant.description,
        )

        writer_user, writer, writer_role, writer_secret = _actor(
            tenant_id=tenant_id,
            login_name="f1901a-writer",
            password=password,
            keyring=keyring,
        )
        reader_user, reader, reader_role, reader_secret = _actor(
            tenant_id=tenant_id,
            login_name="f1901a-reader",
            password=password,
            keyring=keyring,
        )
        other_user, other_member, other_role, other_secret = _actor(
            tenant_id=other_tenant_id,
            login_name="f1901a-other",
            password=password,
            keyring=keyring,
        )
        session.add_all([writer_user, reader_user, other_user])
        session.flush()
        session.add_all(
            [
                writer,
                reader,
                other_member,
                writer_role,
                reader_role,
                other_role,
            ]
        )
        session.flush()

        for role, member, codes in (
            (writer_role, writer, ("settings.read", "settings.write")),
            (reader_role, reader, ("settings.read",)),
            (
                other_role,
                other_member,
                ("settings.read", "settings.write"),
            ),
        ):
            session.add_all(
                [
                    RolePermission(
                        tenant_id=role.tenant_id,
                        role_id=role.id,
                        permission_code=code,
                    )
                    for code in codes
                ]
            )
            session.add(
                MemberRole(
                    tenant_id=role.tenant_id,
                    membership_id=member.id,
                    role_id=role.id,
                )
            )
        session.commit()
        seed = {
            "tenant_code": tenant_code,
            "other_tenant_code": other_tenant_code,
            "password": password,
            "writer_username": writer.login_name,
            "writer_mfa_secret": writer_secret,
            "reader_username": reader.login_name,
            "reader_mfa_secret": reader_secret,
            "other_username": other_member.login_name,
            "other_mfa_secret": other_secret,
        }
    Path(args.output).write_text(
        json.dumps(seed, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(json.dumps({"tenant_code": tenant_code}, ensure_ascii=False))


if __name__ == "__main__":
    main()
