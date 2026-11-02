"""Seed disposable F21.01-A audit-query acceptance records."""

import argparse
import json
import uuid
from datetime import UTC, datetime, timedelta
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
    PlatformMembership,
    Role,
    RolePermission,
    SupportAccessRequest,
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
    mfa: bool,
) -> dict:
    user_id = str(uuid.uuid4())
    secret = pyotp.random_base32() if mfa else None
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
    parser.add_argument("--output", default="/tmp/f2101a-seed.json")
    args = parser.parse_args()

    settings = Settings()
    database_url = settings.database_url
    if database_url is None:
        raise SystemExit("DATABASE_URL is required")
    schema = make_url(database_url).database or ""
    if not schema.endswith("_test"):
        raise SystemExit("DATABASE_URL must target an isolated _test schema")
    keyring = SecretKeyring.from_settings(settings)

    password = "f2101a-acceptance-123"
    tenant_id = str(uuid.uuid4())
    other_tenant_id = str(uuid.uuid4())
    tenant_code = "acme-f2101a"
    other_tenant_code = "acme-f2101a-other"

    with db.session() as session:
        session.add_all(
            [
                Tenant(
                    id=tenant_id,
                    code=tenant_code,
                    name="F21.01-A audit acceptance",
                    description="Synthetic tenant audit query acceptance",
                    status="active",
                    timezone="Pacific/Honolulu",
                ),
                Tenant(
                    id=other_tenant_id,
                    code=other_tenant_code,
                    name="F21.01-A isolation tenant",
                    description="Synthetic cross-tenant audit isolation",
                    status="active",
                    timezone="Pacific/Honolulu",
                ),
            ]
        )
        session.flush()

        approver = _actor(
            keyring,
            tenant_id=tenant_id,
            login_name="f2101a-approver",
            password=password,
            codes=("support.approve", "support.requests.read", "audit.read"),
            mfa=True,
        )
        reader = _actor(
            keyring,
            tenant_id=tenant_id,
            login_name="f2101a-reader",
            password=password,
            codes=("audit.read",),
            mfa=True,
        )
        denied = _actor(
            keyring,
            tenant_id=tenant_id,
            login_name="f2101a-denied",
            password=password,
            codes=(),
            mfa=False,
        )
        other_reader = _actor(
            keyring,
            tenant_id=other_tenant_id,
            login_name="f2101a-other-reader",
            password=password,
            codes=("audit.read",),
            mfa=True,
        )
        actors = (approver, reader, denied, other_reader)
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

        support_user_id = str(uuid.uuid4())
        support_user = User(
            id=support_user_id,
            email_normalized=f"f2101a-support-{uuid.uuid4().hex[:8]}@acceptance.invalid",
            password_hash="seed-hash",
            disabled=False,
        )
        support_member = PlatformMembership(
            id=str(uuid.uuid4()),
            user_id=support_user_id,
            display_name="F21.01-A Platform Support",
            status="active",
            authz_version=1,
        )
        session.add(support_user)
        session.flush()
        session.add(support_member)
        session.flush()

        request_id = str(uuid.uuid4())
        session.add(
            SupportAccessRequest(
                tenant_id=tenant_id,
                id=request_id,
                support_user_id=support_member.id,
                requested_actions=["members.read"],
                requested_resource_scope={},
                reason="F21.01-A browser audit source",
                expires_at=datetime.now(UTC).replace(tzinfo=None)
                + timedelta(hours=4),
                decision="pending",
                decided_by=None,
                grant_id=None,
            )
        )
        session.commit()

        evidence = {
            "tenant_code": tenant_code,
            "other_tenant_code": other_tenant_code,
            "password": password,
            "approver_username": approver["member"].login_name,
            "approver_member_id": approver["member"].id,
            "approver_totp_secret": approver["secret"],
            "reader_username": reader["member"].login_name,
            "reader_totp_secret": reader["secret"],
            "denied_username": denied["member"].login_name,
            "other_username": other_reader["member"].login_name,
            "other_totp_secret": other_reader["secret"],
            "support_request_id": request_id,
        }
    Path(args.output).write_text(
        json.dumps(evidence, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "tenant_code": tenant_code,
                "approver_username": evidence["approver_username"],
                "support_request_id": request_id,
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
