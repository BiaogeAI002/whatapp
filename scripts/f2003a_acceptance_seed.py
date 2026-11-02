"""Seed disposable F20.03-A announcement acceptance records."""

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
    Organization,
    Role,
    RolePermission,
    Tenant,
    User,
)
from sqlalchemy.engine import make_url


def _actor(
    *,
    tenant_id: str,
    login_name: str,
    password: str,
) -> tuple[User, Membership, Role]:
    user_id = str(uuid.uuid4())
    user = User(
        id=user_id,
        email_normalized=f"{login_name}-{uuid.uuid4().hex[:8]}@acceptance.invalid",
        password_hash=sec.hash_password(password),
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
    return user, member, role


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="/tmp/f2003a-seed.json")
    args = parser.parse_args()

    database_url = Settings().database_url
    if database_url is None:
        raise SystemExit("DATABASE_URL is required")
    schema = make_url(database_url).database or ""
    if not schema.endswith("_test"):
        raise SystemExit("DATABASE_URL must target an isolated _test schema")

    suffix = uuid.uuid4().hex[:8]
    password = "f2003a-acceptance-123"
    tenant_id = str(uuid.uuid4())
    other_tenant_id = str(uuid.uuid4())
    tenant_code = f"f2003a-{suffix}"
    other_tenant_code = f"f2003a-other-{suffix}"

    with db.session() as session:
        tenant = Tenant(
            id=tenant_id,
            code=tenant_code,
            name="F20.03-A announcement acceptance",
            description="Synthetic local announcement tenant",
            status="active",
            timezone="Pacific/Honolulu",
        )
        other_tenant = Tenant(
            id=other_tenant_id,
            code=other_tenant_code,
            name="F20.03-A other tenant",
            description="Synthetic isolation tenant",
            status="active",
            timezone="Pacific/Honolulu",
        )
        session.add_all([tenant, other_tenant])
        session.flush()

        root = Organization(
            tenant_id=tenant_id,
            name="公告验收根组织",
            kind="department",
            enabled=True,
        )
        session.add(root)
        session.flush()
        first = Organization(
            tenant_id=tenant_id,
            parent_id=root.id,
            name="客服一部",
            kind="department",
            enabled=True,
        )
        second = Organization(
            tenant_id=tenant_id,
            parent_id=root.id,
            name="运营二部",
            kind="department",
            enabled=True,
        )
        disabled = Organization(
            tenant_id=tenant_id,
            parent_id=root.id,
            name="停用组织",
            kind="department",
            enabled=False,
        )
        other_org = Organization(
            tenant_id=other_tenant_id,
            name="其他租户组织",
            kind="department",
            enabled=True,
        )
        session.add_all([first, second, disabled, other_org])
        session.flush()

        writer_user, writer, writer_role = _actor(
            tenant_id=tenant_id,
            login_name="f2003a-writer",
            password=password,
        )
        reader_user, reader, reader_role = _actor(
            tenant_id=tenant_id,
            login_name="f2003a-reader",
            password=password,
        )
        other_user, other_member, other_role = _actor(
            tenant_id=other_tenant_id,
            login_name="f2003a-other",
            password=password,
        )
        session.add_all([writer_user, reader_user, other_user])
        # User credentials must exist before memberships even though these standalone
        # seed entities do not have ORM relationships to drive dependency ordering.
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
        for role, codes in (
            (writer_role, ("announcements.read", "announcements.write")),
            (reader_role, ("announcements.read",)),
            (other_role, ("announcements.read", "announcements.write")),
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
                    membership_id=(
                        writer.id
                        if role is writer_role
                        else reader.id
                        if role is reader_role
                        else other_member.id
                    ),
                    role_id=role.id,
                )
            )
        session.commit()

        seed = {
            "tenant_code": tenant_code,
            "other_tenant_code": other_tenant_code,
            "password": password,
            "tenant_id": tenant_id,
            "writer_username": writer.login_name,
            "reader_username": reader.login_name,
            "other_username": other_member.login_name,
            "writer_member_id": writer.id,
            "organizations": {
                "root": {"id": root.id, "name": root.name},
                "first": {"id": first.id, "name": first.name},
                "second": {"id": second.id, "name": second.name},
                "disabled": {"id": disabled.id, "name": disabled.name},
                "other": {"id": other_org.id, "name": other_org.name},
            },
        }
    Path(args.output).write_text(
        json.dumps(seed, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "tenant_code": tenant_code,
                "writer_username": seed["writer_username"],
                "reader_username": seed["reader_username"],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
