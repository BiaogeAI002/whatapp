"""Shared F21 privacy fixtures."""

import uuid
from datetime import UTC, datetime

import pyotp
import pytest
from sqlalchemy import text

from app.modules.identity import security as sec

PASSWORD = "privacy-acceptance-123"


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _seed_role(
    db_engine,
    tenant_id: str,
    member_id: str,
    codes: tuple[str, ...],
) -> None:
    role_id = str(uuid.uuid4())
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO roles "
                "(tenant_id,id,created_at,updated_at,version,name,enabled) "
                "VALUES (UNHEX(REPLACE(:tenant,'-','')),"
                "UNHEX(REPLACE(:role,'-','')),:now,:now,1,:name,1)"
            ),
            {
                "tenant": tenant_id,
                "role": role_id,
                "now": _now(),
                "name": f"privacy-{uuid.uuid4().hex[:8]}",
            },
        )
        for code in codes:
            connection.execute(
                text(
                    "INSERT INTO role_permissions "
                    "(tenant_id,id,created_at,updated_at,version,role_id,"
                    "permission_code) VALUES "
                    "(UNHEX(REPLACE(:tenant,'-','')),"
                    "UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
                    "UNHEX(REPLACE(:role,'-','')),:code)"
                ),
                {
                    "tenant": tenant_id,
                    "id": str(uuid.uuid4()),
                    "now": _now(),
                    "role": role_id,
                    "code": code,
                },
            )
        connection.execute(
            text(
                "INSERT INTO member_roles "
                "(tenant_id,id,created_at,updated_at,version,membership_id,role_id) "
                "VALUES (UNHEX(REPLACE(:tenant,'-','')),"
                "UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
                "UNHEX(REPLACE(:member,'-','')),"
                "UNHEX(REPLACE(:role,'-','')))"
            ),
            {
                "tenant": tenant_id,
                "id": str(uuid.uuid4()),
                "now": _now(),
                "member": member_id,
                "role": role_id,
            },
        )


@pytest.fixture()
def privacy_setup(
    db_engine,
    make_tenant,
    make_user,
    make_membership,
    mfa_keyring,
):
    tenant = make_tenant()
    other_tenant = make_tenant()

    def actor(actor_tenant, name: str, codes: tuple[str, ...]):
        user_id = str(uuid.uuid4())
        secret = pyotp.random_base32()
        user = make_user(
            id=user_id,
            password_hash=sec.hash_password(PASSWORD),
            mfa_secret_ref=mfa_keyring.encrypt(
                secret,
                context=f"user-mfa:{user_id}",
            ),
        )
        member = make_membership(
            tenant_id=actor_tenant["id"],
            user_id=user["id"],
            login_name=name,
            display_name=name,
            status="active",
        )
        _seed_role(db_engine, actor_tenant["id"], member["id"], codes)
        return {
            "tenant": actor_tenant,
            "member_id": member["id"],
            "login_name": name,
            "secret": secret,
        }

    requester = actor(tenant, "privacy-requester", ("privacy.review",))
    approver = actor(
        tenant,
        "privacy-approver",
        ("privacy.review", "privacy.approve"),
    )
    reviewer = actor(
        tenant,
        "privacy-reviewer",
        ("privacy.review", "files.read"),
    )
    reader = actor(tenant, "privacy-reader", ())
    other = actor(
        other_tenant,
        "privacy-other",
        ("privacy.review", "privacy.approve"),
    )
    contact_id = str(uuid.uuid4())
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO contacts "
                "(tenant_id,id,created_at,updated_at,version,phone_e164,"
                "display_name,tags,source,suppressed,erased_at) "
                "VALUES (UNHEX(REPLACE(:tenant,'-','')),"
                "UNHEX(REPLACE(:id,'-','')),:now,:now,1,'+8613800138000',"
                "'Privacy Subject','[]','manual',0,NULL)"
            ),
            {"tenant": tenant["id"], "id": contact_id, "now": _now()},
        )
    return {
        "tenant": tenant,
        "other_tenant": other_tenant,
        "requester": requester,
        "approver": approver,
        "reviewer": reviewer,
        "reader": reader,
        "other": other,
        "contact_id": contact_id,
        "db_engine": db_engine,
    }
