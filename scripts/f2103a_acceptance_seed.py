"""Seed disposable F21.03-A privacy request review acceptance data."""

import argparse
import json
import uuid

import pyotp
from sqlalchemy.engine import make_url

from app import db
from app.core.config import Settings
from app.modules.conversations.models import Contact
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
    secret = pyotp.random_base32() if set(codes) & sec.ADMIN_PERMISSIONS else None
    user = User(
        id=user_id,
        email_normalized=(
            f"{login_name}-{uuid.uuid4().hex[:8]}@acceptance.invalid"
        ),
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
        "totp_secret": secret,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="/tmp/f2103a-seed.json")
    args = parser.parse_args()

    settings = Settings()
    database_url = settings.database_url
    if database_url is None:
        raise SystemExit("DATABASE_URL is required")
    schema = make_url(database_url).database or ""
    if not schema.endswith("_test"):
        raise SystemExit("DATABASE_URL must target an isolated _test schema")
    keyring = SecretKeyring.from_settings(settings)

    password = "f2103a-acceptance-123"
    tenant_id = str(uuid.uuid4())
    other_tenant_id = str(uuid.uuid4())
    tenant_code = "acme-f2103a"
    other_tenant_code = "acme-f2103a-other"

    with db.session() as session:
        session.add_all(
            [
                Tenant(
                    id=tenant_id,
                    code=tenant_code,
                    name="F21.03-A privacy acceptance",
                    description="Synthetic privacy request review acceptance",
                    status="active",
                    timezone="Pacific/Honolulu",
                ),
                Tenant(
                    id=other_tenant_id,
                    code=other_tenant_code,
                    name="F21.03-A isolation tenant",
                    description="Synthetic cross-tenant privacy isolation",
                    status="active",
                    timezone="Pacific/Honolulu",
                ),
            ]
        )
        session.flush()

        requester = _actor(
            keyring,
            tenant_id=tenant_id,
            login_name="f2103a-requester",
            password=password,
            codes=("privacy.review",),
        )
        approver = _actor(
            keyring,
            tenant_id=tenant_id,
            login_name="f2103a-approver",
            password=password,
            codes=("privacy.review", "privacy.approve"),
        )
        reader = _actor(
            keyring,
            tenant_id=tenant_id,
            login_name="f2103a-reader",
            password=password,
            codes=(),
        )
        other = _actor(
            keyring,
            tenant_id=other_tenant_id,
            login_name="f2103a-other",
            password=password,
            codes=("privacy.review", "privacy.approve"),
        )
        actors = (requester, approver, reader, other)
        session.add_all([actor["user"] for actor in actors])
        session.flush()
        session.add_all(
            [actor["member"] for actor in actors]
            + [actor["role"] for actor in actors]
        )
        session.flush()

        for actor in actors:
            session.add_all(
                [
                    RolePermission(
                        tenant_id=actor["role"].tenant_id,
                        role_id=actor["role"].id,
                        permission_code=code,
                    )
                    for code in actor["codes"]
                ]
            )
            session.add(
                MemberRole(
                    tenant_id=actor["role"].tenant_id,
                    membership_id=actor["member"].id,
                    role_id=actor["role"].id,
                )
            )

        contact_id = str(uuid.uuid4())
        session.add(
            Contact(
                tenant_id=tenant_id,
                id=contact_id,
                phone_e164="+8613800138000",
                display_name="F21.03-A Privacy Subject",
                tags=["privacy-acceptance"],
                source="manual",
                suppressed=False,
            )
        )
        session.commit()

        evidence = {
            "tenant_id": tenant_id,
            "tenant_code": tenant_code,
            "other_tenant_id": other_tenant_id,
            "other_tenant_code": other_tenant_code,
            "password": password,
            "contact_id": contact_id,
            "requester_username": requester["member"].login_name,
            "requester_totp_secret": requester["totp_secret"],
            "approver_username": approver["member"].login_name,
            "approver_totp_secret": approver["totp_secret"],
            "reader_username": reader["member"].login_name,
            "reader_totp_secret": reader["totp_secret"],
            "other_username": other["member"].login_name,
            "other_totp_secret": other["totp_secret"],
        }
    with open(args.output, "w", encoding="utf-8") as output:
        json.dump(evidence, output, ensure_ascii=False, indent=2)
    print(
        json.dumps(
            {
                "tenant_code": tenant_code,
                "contact_id": contact_id,
                "requester": evidence["requester_username"],
                "approver": evidence["approver_username"],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
