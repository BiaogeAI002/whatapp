"""Seed a disposable F20.01-A M member in an isolated MySQL test schema."""

import argparse
import json
import uuid
from pathlib import Path

from app import db
from app.core.config import Settings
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


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="/tmp/f2001a-seed.json")
    args = parser.parse_args()

    database_url = Settings().database_url
    if database_url is None:
        raise SystemExit("DATABASE_URL is required")
    schema = make_url(database_url).database or ""
    if not schema.endswith("_test"):
        raise SystemExit("DATABASE_URL must target an isolated _test schema")

    suffix = uuid.uuid4().hex[:8]
    tenant_code = f"f20-{suffix}"
    login_name = "f20-admin"
    password = "f20-acceptance-123"
    tenant_id = str(uuid.uuid4())
    user_id = str(uuid.uuid4())
    member_id = str(uuid.uuid4())
    role_id = str(uuid.uuid4())
    with db.session() as session:
        tenant = Tenant(
            id=tenant_id,
            code=tenant_code,
            name="F20 private-file acceptance",
            description="Synthetic local acceptance tenant",
            status="active",
            timezone="Pacific/Honolulu",
        )
        user = User(
            id=user_id,
            email_normalized=f"{login_name}-{suffix}@acceptance.invalid",
            password_hash=sec.hash_password(password),
            disabled=False,
        )
        member = Membership(
            id=member_id,
            tenant_id=tenant_id,
            user_id=user_id,
            login_name=login_name,
            display_name="F20 acceptance operator",
            status="active",
            authz_version=1,
        )
        role = Role(
            id=role_id,
            tenant_id=tenant_id,
            name=f"private-files-{suffix}",
            enabled=True,
        )
        session.add_all([tenant, user])
        session.flush()
        session.add_all([member, role])
        session.flush()
        for code in ("files.read", "files.write"):
            session.add(
                RolePermission(
                    tenant_id=tenant_id,
                    role_id=role_id,
                    permission_code=code,
                )
            )
        session.add(
            MemberRole(
                tenant_id=tenant_id,
                membership_id=member_id,
                role_id=role_id,
            )
        )
        session.commit()
        result = {
            "tenant_code": tenant_code,
            "tenant_id": tenant.id,
            "username": login_name,
            "member_id": member.id,
            "password": password,
        }

    Path(args.output).write_text(
        json.dumps(result, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(json.dumps({k: result[k] for k in ("tenant_code", "username")}))


if __name__ == "__main__":
    main()
