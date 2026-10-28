"""Seed disposable F20.03-B dictionary acceptance records."""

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
    parser.add_argument("--output", default="/tmp/f2003b-seed.json")
    args = parser.parse_args()

    database_url = Settings().database_url
    if database_url is None:
        raise SystemExit("DATABASE_URL is required")
    schema = make_url(database_url).database or ""
    if not schema.endswith("_test"):
        raise SystemExit("DATABASE_URL must target an isolated _test schema")

    suffix = uuid.uuid4().hex[:8]
    password = "f2003b-acceptance-123"
    tenant_id = str(uuid.uuid4())
    other_tenant_id = str(uuid.uuid4())
    tenant_code = f"f2003b-{suffix}"
    other_tenant_code = f"f2003b-other-{suffix}"

    with db.session() as session:
        session.add_all(
            [
                Tenant(
                    id=tenant_id,
                    code=tenant_code,
                    name="F20.03-B dictionary acceptance",
                    description="Synthetic local dictionary tenant",
                    status="active",
                    timezone="Pacific/Honolulu",
                ),
                Tenant(
                    id=other_tenant_id,
                    code=other_tenant_code,
                    name="F20.03-B other tenant",
                    description="Synthetic isolation tenant",
                    status="active",
                    timezone="Pacific/Honolulu",
                ),
            ]
        )
        session.flush()

        writer_user, writer, writer_role = _actor(
            tenant_id=tenant_id,
            login_name="f2003b-writer",
            password=password,
        )
        reader_user, reader, reader_role = _actor(
            tenant_id=tenant_id,
            login_name="f2003b-reader",
            password=password,
        )
        other_user, other_member, other_role = _actor(
            tenant_id=other_tenant_id,
            login_name="f2003b-other",
            password=password,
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
            (writer_role, writer, ("dictionaries.read", "dictionaries.write")),
            (reader_role, reader, ("dictionaries.read",)),
            (
                other_role,
                other_member,
                ("dictionaries.read", "dictionaries.write"),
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
            "reader_username": reader.login_name,
            "other_username": other_member.login_name,
            "writer_member_id": writer.id,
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
