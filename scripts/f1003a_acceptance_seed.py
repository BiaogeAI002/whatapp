"""Seed disposable F10.03-A members and contacts for local acceptance."""

import argparse
import json
import uuid
from datetime import UTC, datetime
from pathlib import Path

from app import db
from app.core.config import Settings
from app.modules.conversations.models import Contact
from app.modules.identity import security as sec
from app.modules.identity.models import (
    MemberRole,
    Membership,
    Role,
    RolePermission,
    Tenant,
    User,
)
from sqlalchemy.engine import make_url


def _member(
    *,
    tenant_id: str,
    suffix: str,
    login_name: str,
    permissions: tuple[str, ...],
    password: str,
) -> tuple[Membership, Role]:
    user = User(
        id=str(uuid.uuid4()),
        email_normalized=f"{login_name}-{suffix}@acceptance.invalid",
        password_hash=sec.hash_password(password),
        disabled=False,
    )
    member = Membership(
        id=str(uuid.uuid4()),
        tenant_id=tenant_id,
        user_id=user.id,
        login_name=login_name,
        display_name=f"F10.03-A {login_name}",
        status="active",
        authz_version=1,
    )
    role = Role(
        id=str(uuid.uuid4()),
        tenant_id=tenant_id,
        name=f"contact-export-{login_name}-{suffix}",
        enabled=True,
    )
    with db.session() as session:
        session.add(user)
        session.flush()
        session.add_all([member, role])
        session.flush()
        session.add_all(
            [
                RolePermission(
                    tenant_id=tenant_id,
                    role_id=role.id,
                    permission_code=code,
                )
                for code in permissions
            ]
        )
        session.add(
            MemberRole(
                tenant_id=tenant_id,
                membership_id=member.id,
                role_id=role.id,
            )
        )
        session.commit()
    return member, role


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="/tmp/f1003a-seed.json")
    args = parser.parse_args()

    database_url = Settings().database_url
    if database_url is None:
        raise SystemExit("DATABASE_URL is required")
    schema = make_url(database_url).database or ""
    if not schema.endswith("_test"):
        raise SystemExit("DATABASE_URL must target an isolated _test schema")

    suffix = uuid.uuid4().hex[:8]
    tenant_code = f"f1003-{suffix}"
    password = "f1003-acceptance-123"
    timestamp = datetime.now(UTC).replace(tzinfo=None)
    tenant = Tenant(
        id=str(uuid.uuid4()),
        code=tenant_code,
        name="F10.03-A contact export acceptance",
        description="Synthetic local contact export tenant",
        status="active",
        timezone="Pacific/Honolulu",
    )
    with db.session() as session:
        session.add(tenant)
        session.commit()

    admin, _ = _member(
        tenant_id=tenant.id,
        suffix=suffix,
        login_name="f1003-admin",
        permissions=(
            "contacts.read",
            "contacts.write",
            "contacts.pii.read",
            "contacts.consent",
        ),
        password=password,
    )
    masked, _ = _member(
        tenant_id=tenant.id,
        suffix=suffix,
        login_name="f1003-masked",
        permissions=("contacts.read",),
        password=password,
    )

    contacts = [
        Contact(
            tenant_id=tenant.id,
            phone_e164="+8613900030301",
            display_name="Acceptance Alice",
            tags=["vip", "acceptance"],
            source="manual",
            suppressed=False,
            created_at=timestamp,
            updated_at=timestamp,
            version=1,
        ),
        Contact(
            tenant_id=tenant.id,
            phone_e164="+8613900030302",
            display_name="=SUM(1,1)",
            tags=["vip"],
            source="manual",
            suppressed=False,
            created_at=timestamp,
            updated_at=timestamp,
            version=1,
        ),
        Contact(
            tenant_id=tenant.id,
            phone_e164="+8613900030303",
            display_name="Lead Only",
            tags=["lead"],
            source="csv",
            suppressed=False,
            created_at=timestamp,
            updated_at=timestamp,
            version=1,
        ),
        Contact(
            tenant_id=tenant.id,
            phone_e164="+8613900030304",
            display_name="Erased Contact",
            tags=["vip"],
            source="manual",
            suppressed=False,
            erased_at=timestamp,
            created_at=timestamp,
            updated_at=timestamp,
            version=2,
        ),
    ]
    with db.session() as session:
        session.add_all(contacts)
        session.commit()

    result = {
        "tenant_code": tenant_code,
        "admin_username": admin.login_name,
        "masked_username": masked.login_name,
        "password": password,
        "vip_phones": ["+8613900030301", "+8613900030302"],
        "lead_phone": "+8613900030303",
        "erased_name": "Erased Contact",
    }
    Path(args.output).write_text(
        json.dumps(result, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
