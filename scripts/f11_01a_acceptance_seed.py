"""Seed isolated F11.01-A template/campaign validation acceptance data.

The seed only creates prerequisites that already exist in the repository plus
rows in the F11.01-A tables defined by the frozen contract. It never invokes
the provider or fabricates an approved template.

Capture the printed path, not the contents, in the orchestrating shell:
    seed=$(python scripts/f11_01a_acceptance_seed.py) || exit 1
    trap 'test ! -f "$seed" || python scripts/f11_01a_acceptance_seed.py --cleanup-seed "$seed"' EXIT
Pass --seed "$seed" to each driver within 30 minutes. A reader rejects and
cleans an expired handoff. After an untrappable termination (e.g. SIGKILL),
use --cleanup-seed explicitly; deleting the file does not revoke DB accounts.
"""

from __future__ import annotations

import argparse
import json
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pyotp
from app import db
from app.core.config import Settings
from app.main import create_app as _create_app  # noqa: F401
from app.modules.connections.models import BusinessConnection, ProviderConfig
from app.modules.contact_imports.models import ContactImport, ContactImportRow
from app.modules.contacts.models import ConsentEvent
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
from f11_01a_acceptance_common import (
    remove_seed,
    require_isolated_test_database,
    save_seed,
)
from sqlalchemy import text

F11_PERMISSIONS = (
    "connections.read",
    "message_templates.read",
    "message_templates.sync",
    "campaigns.read",
    "campaigns.edit",
    "contacts.read",
    "messages.read",
)


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _insert_template(
    session: Any,
    *,
    tenant_id: str,
    connection_id: str,
    template_id: str,
    name: str,
    approval: str,
    variables: list[str],
    now: datetime,
) -> None:
    """Insert one template row using the frozen column contract."""

    session.execute(
        text(
            "INSERT INTO message_templates "
            "(tenant_id,id,created_at,updated_at,version,connection_id,"
            "external_id,name,locale,template_version,approval,body_schema) "
            "VALUES (UNHEX(REPLACE(:tenant,'-','')),"
            "UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
            "UNHEX(REPLACE(:connection,'-','')),:external_id,:name,:locale,1,"
            ":approval,CAST(:body_schema AS JSON))"
        ),
        {
            "tenant": tenant_id,
            "id": template_id,
            "now": now,
            "connection": connection_id,
            "external_id": f"external-template-{template_id[:8]}",
            "name": name,
            "locale": "zh-CN",
            "approval": approval,
            "body_schema": json.dumps(
                {
                    "variables": {key: {"type": "string"} for key in variables}
                },
                ensure_ascii=False,
            ),
        },
    )


def _add_tenant_graph(
    session: Any,
    *,
    label: str,
    user: User,
    now: datetime,
    login_name: str | None,
    permissions: tuple[str, ...],
) -> dict[str, Any]:
    suffix = uuid.uuid4().hex[:10]
    tenant = Tenant(
        code=f"f1101a-{label}-{suffix}",
        name=f"F11.01-A acceptance {label}",
        description="Synthetic campaign validation acceptance",
        status="active",
        timezone="Pacific/Honolulu",
    )
    session.add(tenant)
    session.flush()

    member = Membership(
        tenant_id=tenant.id,
        user_id=user.id,
        login_name=login_name or f"{label}-operator-{suffix}",
        display_name=f"{label} campaign operator",
        status="active",
        authz_version=1,
    )
    session.add(member)
    session.flush()

    if permissions:
        role = Role(
            tenant_id=tenant.id,
            name=f"f1101a-role-{suffix}",
            enabled=True,
        )
        session.add(role)
        session.flush()
        session.add_all(
            [
                RolePermission(
                    tenant_id=tenant.id,
                    role_id=role.id,
                    permission_code=code,
                )
                for code in permissions
            ]
        )
        session.add(
            MemberRole(
                tenant_id=tenant.id,
                membership_id=member.id,
                role_id=role.id,
            )
        )

    provider = ProviderConfig(
        tenant_id=tenant.id,
        provider="evolution",
        name=f"F11.01-A provider {label}",
        secret_ref=None,
        capabilities={
            "whatsapp_business_messaging": "supported",
            "analytics": "unverified",
            "templates": "unsupported",
        },
        enabled=True,
    )
    session.add(provider)
    session.flush()

    connection = BusinessConnection(
        tenant_id=tenant.id,
        provider_config_id=provider.id,
        provider="evolution",
        external_business_id=f"f1101a-{label}-{suffix}",
        external_number_id=f"8613{suffix[:8]}@s.whatsapp.net",
        name=f"F11.01-A connection {label}",
        note="Synthetic acceptance connection",
        phone_e164=f"+8613{suffix[:8]}",
        status="active",
        authorized_at=now,
        last_checked_at=now,
    )
    session.add(connection)
    session.flush()

    return {
        "tenant_id": tenant.id,
        "tenant_code": tenant.code,
        "member_id": member.id,
        "connection_id": connection.id,
    }


def _add_contact(
    session: Any,
    *,
    tenant_id: str,
    label: str,
    suppressed: bool = False,
    tags: list[str] | None = None,
    marketing_consent: bool = True,
) -> dict[str, Any]:
    suffix = uuid.uuid4().hex[:10]
    contact = Contact(
        tenant_id=tenant_id,
        phone_e164=f"+86136{suffix[:8]}",
        display_name=f"{label}-{suffix[:6]}",
        tags=tags or [],
        source="manual",
        suppressed=suppressed,
    )
    session.add(contact)
    session.flush()
    return {
        "id": contact.id,
        "phone_masked": contact.phone_e164[:3] + "****" + contact.phone_e164[-4:],
        "tags": list(contact.tags),
        "suppressed": contact.suppressed,
        "marketing_consent": marketing_consent,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, help="parent for random private seed directory")
    parser.add_argument("--cleanup-seed", type=Path, help="remove this run’s handoff after its last browser consumer")
    args = parser.parse_args()

    if args.cleanup_seed:
        remove_seed(args.cleanup_seed)
        return
    settings = Settings()
    require_isolated_test_database(settings.database_url)

    keyring = SecretKeyring.from_settings(settings)
    now = _now()
    username = f"f1101a-{uuid.uuid4().hex[:8]}"
    password = secrets.token_urlsafe(32)
    secret = pyotp.random_base32()
    user_id = str(uuid.uuid4())
    user = User(
        id=user_id,
        email_normalized=f"{username}@acceptance.invalid",
        password_hash=sec.hash_password(password),
        mfa_secret_ref=keyring.encrypt(
            secret,
            context=f"user-mfa:{user_id}",
        ),
        disabled=False,
    )

    with db.session() as session:
        session.add(user)
        session.flush()
        primary = _add_tenant_graph(
            session,
            label="a",
            user=user,
            now=now,
            login_name=username,
            permissions=F11_PERMISSIONS,
        )
        isolated = _add_tenant_graph(
            session,
            label="b",
            user=user,
            now=now,
            login_name=None,
            permissions=(),
        )

        approved_id = str(uuid.uuid4())
        rejected_id = str(uuid.uuid4())
        _insert_template(
            session,
            tenant_id=primary["tenant_id"],
            connection_id=primary["connection_id"],
            template_id=approved_id,
            name="approved-first-name",
            approval="approved",
            variables=["first_name"],
            now=now,
        )
        _insert_template(
            session,
            tenant_id=primary["tenant_id"],
            connection_id=primary["connection_id"],
            template_id=rejected_id,
            name="rejected-first-name",
            approval="rejected",
            variables=["first_name"],
            now=now,
        )

        vip_alice = _add_contact(
            session,
            tenant_id=primary["tenant_id"],
            label="Alice",
            tags=["vip"],
        )
        vip_bob = _add_contact(
            session,
            tenant_id=primary["tenant_id"],
            label="Bob",
            tags=["vip"],
        )
        vip_suppressed = _add_contact(
            session,
            tenant_id=primary["tenant_id"],
            label="Suppressed",
            tags=["vip"],
            suppressed=True,
        )
        vip_missing = _add_contact(
            session,
            tenant_id=primary["tenant_id"],
            label="Missing variable",
            tags=["vip"],
        )
        vip_no_consent = _add_contact(
            session,
            tenant_id=primary["tenant_id"],
            label="No consent",
            tags=["vip"],
            marketing_consent=False,
        )
        isolated_contact = _add_contact(
            session,
            tenant_id=isolated["tenant_id"],
            label="Isolated",
            tags=["vip"],
        )

        session.add_all(
            [
                ConsentEvent(
                    tenant_id=primary["tenant_id"],
                    contact_id=vip_alice["id"],
                    channel="whatsapp",
                    purpose="marketing",
                    action="grant",
                    source="acceptance_fixture",
                    evidence_ref="confirmation-alice",
                    policy_version="fixture-v1",
                    occurred_at=now - timedelta(minutes=5),
                ),
                ConsentEvent(
                    tenant_id=primary["tenant_id"],
                    contact_id=vip_bob["id"],
                    channel="whatsapp",
                    purpose="marketing",
                    action="grant",
                    source="acceptance_fixture",
                    evidence_ref="confirmation-bob",
                    policy_version="fixture-v1",
                    occurred_at=now - timedelta(minutes=4),
                ),
                ConsentEvent(
                    tenant_id=primary["tenant_id"],
                    contact_id=vip_missing["id"],
                    channel="whatsapp",
                    purpose="marketing",
                    action="grant",
                    source="acceptance_fixture",
                    evidence_ref="confirmation-missing",
                    policy_version="fixture-v1",
                    occurred_at=now - timedelta(minutes=3),
                ),
                ConsentEvent(
                    tenant_id=primary["tenant_id"],
                    contact_id=vip_suppressed["id"],
                    channel="whatsapp",
                    purpose="marketing",
                    action="grant",
                    source="acceptance_fixture",
                    evidence_ref="confirmation-suppressed",
                    policy_version="fixture-v1",
                    occurred_at=now - timedelta(minutes=2),
                ),
                ConsentEvent(
                    tenant_id=primary["tenant_id"],
                    contact_id=vip_suppressed["id"],
                    channel="whatsapp",
                    purpose="marketing",
                    action="withdraw",
                    source="acceptance_fixture",
                    evidence_ref="withdrawal-suppressed",
                    policy_version="fixture-v1",
                    occurred_at=now - timedelta(minutes=1),
                ),
            ]
        )

        contact_import = ContactImport(
            tenant_id=primary["tenant_id"],
            source_kind="manual",
            source_hash="f1101a-import-source",
            config_hash="f1101a-import-config",
            status="completed",
            counts={"rows": 5, "valid": 5},
            initiator_member_id=primary["member_id"],
        )
        session.add(contact_import)
        session.flush()
        session.add_all(
            [
                ContactImportRow(
                    tenant_id=primary["tenant_id"],
                    import_id=contact_import.id,
                    row_number=1,
                    phone_ciphertext=f"encrypted-{vip_alice['id'][:8]}",
                    display_name="Alice",
                    variables={"first_name": "Alice"},
                    disposition="valid",
                    selected=True,
                    error_codes=[],
                    contact_id=vip_alice["id"],
                ),
                ContactImportRow(
                    tenant_id=primary["tenant_id"],
                    import_id=contact_import.id,
                    row_number=2,
                    phone_ciphertext=f"encrypted-{vip_bob['id'][:8]}",
                    display_name="Bob",
                    variables={"first_name": "Bob"},
                    disposition="valid",
                    selected=False,
                    error_codes=[],
                    contact_id=vip_bob["id"],
                ),
                ContactImportRow(
                    tenant_id=primary["tenant_id"],
                    import_id=contact_import.id,
                    row_number=3,
                    phone_ciphertext=f"encrypted-{vip_missing['id'][:8]}",
                    display_name="Missing variable",
                    variables={},
                    disposition="valid",
                    selected=True,
                    error_codes=[],
                    contact_id=vip_missing["id"],
                ),
                ContactImportRow(
                    tenant_id=primary["tenant_id"],
                    import_id=contact_import.id,
                    row_number=4,
                    phone_ciphertext=f"encrypted-{vip_suppressed['id'][:8]}",
                    display_name="Suppressed",
                    variables={"first_name": "Suppressed"},
                    disposition="valid",
                    selected=True,
                    error_codes=[],
                    contact_id=vip_suppressed["id"],
                ),
                ContactImportRow(
                    tenant_id=primary["tenant_id"],
                    import_id=contact_import.id,
                    row_number=5,
                    phone_ciphertext=f"encrypted-{vip_no_consent['id'][:8]}",
                    display_name="No consent",
                    variables={"first_name": "No consent"},
                    disposition="valid",
                    selected=True,
                    error_codes=[],
                    contact_id=vip_no_consent["id"],
                ),
            ]
        )

        payload = {
            "username": username,
            "password": password,
            "totp_secret": secret,
            "primary": {
                "tenant_id": primary["tenant_id"],
                "tenant_code": primary["tenant_code"],
                "connection_id": primary["connection_id"],
                "approved_template_id": approved_id,
                "rejected_template_id": rejected_id,
                "contacts": {
                    "alice": vip_alice,
                    "bob": vip_bob,
                    "suppressed": vip_suppressed,
                    "missing": vip_missing,
                    "no_consent": vip_no_consent,
                },
                "import_id": contact_import.id,
            },
            "isolated": {
                "tenant_id": isolated["tenant_id"],
                "tenant_code": isolated["tenant_code"],
                "connection_id": isolated["connection_id"],
                "contact_id": isolated_contact["id"],
            },
        }
        session.commit()

    print(save_seed(payload, args.output_dir))  # path only; consumers share it for 30 minutes


if __name__ == "__main__":
    main()
