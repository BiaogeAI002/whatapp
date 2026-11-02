"""Seed disposable F21.02-A Job-read acceptance records."""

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


def _actor(
    keyring: SecretKeyring,
    *,
    tenant_id: str,
    login_name: str,
    password: str,
    codes: tuple[str, ...],
) -> dict:
    user_id = str(uuid.uuid4())
    secret = pyotp.random_base32() if "jobs.read" in codes else None
    user = User(
        id=user_id,
        email_normalized=f"{login_name}-{uuid.uuid4().hex[:8]}@acceptance.invalid",
        password_hash=sec.hash_password(password),
        mfa_secret_ref=(
            keyring.encrypt(secret, context=f"user-mfa:{user_id}")
            if secret is not None
            else None
        ),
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
    return {
        "user": user,
        "member": member,
        "role": role,
        "codes": codes,
        "secret": secret,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="/tmp/f2102a-seed.json")
    args = parser.parse_args()

    settings = Settings()
    database_url = settings.database_url
    if database_url is None:
        raise SystemExit("DATABASE_URL is required")
    schema = make_url(database_url).database or ""
    if not schema.endswith("_test"):
        raise SystemExit("DATABASE_URL must target an isolated _test schema")
    keyring = SecretKeyring.from_settings(settings)

    password = "f2102a-acceptance-123"
    tenant_id = str(uuid.uuid4())
    other_tenant_id = str(uuid.uuid4())
    tenant_code = "acme-f2102a"
    other_tenant_code = "acme-f2102a-other"

    with db.session() as session:
        session.add_all(
            [
                Tenant(
                    id=tenant_id,
                    code=tenant_code,
                    name="F21.02-A Job acceptance",
                    description="Synthetic tenant Job read acceptance",
                    status="active",
                    timezone="Pacific/Honolulu",
                ),
                Tenant(
                    id=other_tenant_id,
                    code=other_tenant_code,
                    name="F21.02-A Job isolation tenant",
                    description="Synthetic cross-tenant Job isolation",
                    status="active",
                    timezone="Pacific/Honolulu",
                ),
            ]
        )
        session.flush()

        operator = _actor(
            keyring,
            tenant_id=tenant_id,
            login_name="f2102a-operator",
            password=password,
            codes=("jobs.read", "members.invite"),
        )
        detail_only = _actor(
            keyring,
            tenant_id=tenant_id,
            login_name="f2102a-detail-only",
            password=password,
            codes=(),
        )
        denied = _actor(
            keyring,
            tenant_id=tenant_id,
            login_name="f2102a-denied",
            password=password,
            codes=(),
        )
        other_operator = _actor(
            keyring,
            tenant_id=other_tenant_id,
            login_name="f2102a-other",
            password=password,
            codes=("jobs.read",),
        )
        actors = (operator, detail_only, denied, other_operator)
        session.add_all([actor["user"] for actor in actors])
        session.flush()
        session.add_all(
            [
                *(actor["member"] for actor in actors),
                *(actor["role"] for actor in actors if actor["codes"]),
            ]
        )
        session.flush()

        for actor in actors:
            if not actor["codes"]:
                continue
            role = actor["role"]
            member = actor["member"]
            session.add_all(
                [
                    RolePermission(
                        tenant_id=role.tenant_id,
                        role_id=role.id,
                        permission_code=code,
                    )
                    for code in actor["codes"]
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

        evidence = {
            "tenant_code": tenant_code,
            "other_tenant_code": other_tenant_code,
            "password": password,
            "operator_username": operator["member"].login_name,
            "operator_totp_secret": operator["secret"],
            "detail_only_username": detail_only["member"].login_name,
            "denied_username": denied["member"].login_name,
            "other_username": other_operator["member"].login_name,
            "other_totp_secret": other_operator["secret"],
        }
    Path(args.output).write_text(
        json.dumps(evidence, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "tenant_code": tenant_code,
                "operator_username": evidence["operator_username"],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
