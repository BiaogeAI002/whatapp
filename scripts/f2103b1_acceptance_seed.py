"""Seed disposable F21.03-B1 Contact privacy export acceptance data."""

import argparse
import json
import secrets
import uuid
from datetime import UTC, datetime

import pyotp
from sqlalchemy.engine import make_url

from app import db
from app.core.config import Settings
from app.modules.connections.models import BusinessConnection, ProviderConfig
from app.modules.contacts.models import ConsentEvent
from app.modules.conversations.models import (
    Contact,
    ContactIdentity,
    Conversation,
    Message,
)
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
from app.modules.keywords.models import (
    KeywordHit,
    KeywordRule,
    KeywordRuleVersion,
)


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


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
    parser.add_argument("--output", default="/tmp/f2103b1-seed.json")
    args = parser.parse_args()

    settings = Settings()
    database_url = settings.database_url
    if database_url is None:
        raise SystemExit("DATABASE_URL is required")
    if not (make_url(database_url).database or "").endswith("_test"):
        raise SystemExit("DATABASE_URL must target an isolated _test schema")
    keyring = SecretKeyring.from_settings(settings)

    password = secrets.token_urlsafe(24)
    tenant_id = str(uuid.uuid4())
    other_tenant_id = str(uuid.uuid4())
    tenant_code = "acme-f2103b1"
    other_tenant_code = "acme-f2103b1-other"
    current = _now()

    with db.session() as session:
        session.add_all(
            [
                Tenant(
                    id=tenant_id,
                    code=tenant_code,
                    name="F21.03-B1 privacy export acceptance",
                    description="Synthetic Contact privacy export acceptance",
                    status="active",
                    timezone="Pacific/Honolulu",
                ),
                Tenant(
                    id=other_tenant_id,
                    code=other_tenant_code,
                    name="F21.03-B1 isolation tenant",
                    description="Synthetic cross-tenant isolation",
                    status="active",
                    timezone="Pacific/Honolulu",
                ),
            ]
        )
        session.flush()

        requester = _actor(
            keyring,
            tenant_id=tenant_id,
            login_name="f2103b1-requester",
            password=password,
            codes=("privacy.review",),
        )
        approver = _actor(
            keyring,
            tenant_id=tenant_id,
            login_name="f2103b1-approver",
            password=password,
            codes=("privacy.review", "privacy.approve"),
        )
        reviewer = _actor(
            keyring,
            tenant_id=tenant_id,
            login_name="f2103b1-reviewer",
            password=password,
            codes=("privacy.review", "files.read"),
        )
        other = _actor(
            keyring,
            tenant_id=other_tenant_id,
            login_name="f2103b1-other",
            password=password,
            codes=("privacy.review", "privacy.approve"),
        )
        actors = (requester, approver, reviewer, other)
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

        contact = Contact(
            tenant_id=tenant_id,
            id=str(uuid.uuid4()),
            phone_e164="+8613800138000",
            display_name="F21.03-B1 Privacy Subject",
            tags=["privacy-export", "acceptance"],
            source="manual",
            suppressed=False,
        )
        other_contact = Contact(
            tenant_id=other_tenant_id,
            id=str(uuid.uuid4()),
            phone_e164="+8613900000000",
            display_name="F21.03-B1 Other Tenant Secret",
            tags=[],
            source="manual",
            suppressed=False,
        )
        provider = ProviderConfig(
            tenant_id=tenant_id,
            provider="evolution",
            name="F21.03-B1 provider",
            secret_ref=None,
            capabilities={"messaging": "unverified"},
            enabled=True,
        )
        other_provider = ProviderConfig(
            tenant_id=other_tenant_id,
            provider="evolution",
            name="F21.03-B1 other provider",
            secret_ref=None,
            capabilities={"messaging": "unverified"},
            enabled=True,
        )
        session.add_all((contact, other_contact, provider, other_provider))
        session.flush()
        connection = BusinessConnection(
            tenant_id=tenant_id,
            provider_config_id=provider.id,
            provider="evolution",
            external_business_id=f"privacy-{uuid.uuid4().hex[:10]}",
            name="F21.03-B1 connection",
            status="active",
            authorized_at=current,
            last_checked_at=current,
        )
        other_connection = BusinessConnection(
            tenant_id=other_tenant_id,
            provider_config_id=other_provider.id,
            provider="evolution",
            external_business_id=f"other-{uuid.uuid4().hex[:10]}",
            name="F21.03-B1 other connection",
            status="active",
            authorized_at=current,
            last_checked_at=current,
        )
        session.add_all((connection, other_connection))
        session.flush()

        identity = ContactIdentity(
            tenant_id=tenant_id,
            contact_id=contact.id,
            identity_type="msisdn",
            external_id="8613800138000",
            first_seen_at=current,
            last_seen_at=current,
        )
        consent = ConsentEvent(
            tenant_id=tenant_id,
            contact_id=contact.id,
            channel="whatsapp",
            purpose="service",
            action="grant",
            source="synthetic",
            evidence_ref="F21.03-B1 synthetic consent",
            policy_version="privacy-export-v1",
            occurred_at=current,
        )
        conversation = Conversation(
            tenant_id=tenant_id,
            connection_id=connection.id,
            contact_id=contact.id,
            external_chat_id="8613800138000@s.whatsapp.net",
            last_message_at=current,
            last_inbound_at=current,
            last_message_seq=2,
            archived=False,
            starred=True,
        )
        session.add_all((identity, consent, conversation))
        session.flush()
        first_message = Message(
            tenant_id=tenant_id,
            conversation_id=conversation.id,
            connection_id=connection.id,
            seq=1,
            direction="inbound",
            kind="text",
            body="F21.03-B1 privacy export message",
            external_message_id="wamid.f2103b1-1",
            occurred_at=current,
        )
        second_message = Message(
            tenant_id=tenant_id,
            conversation_id=conversation.id,
            connection_id=connection.id,
            seq=2,
            direction="inbound",
            kind="text",
            body="Second subject message",
            external_message_id="wamid.f2103b1-2",
            occurred_at=current,
        )
        other_conversation = Conversation(
            tenant_id=other_tenant_id,
            connection_id=other_connection.id,
            contact_id=other_contact.id,
            external_chat_id="8613900000000@s.whatsapp.net",
            last_message_seq=1,
            archived=False,
            starred=False,
        )
        session.add_all((first_message, second_message, other_conversation))
        session.flush()
        session.add(
            Message(
                tenant_id=other_tenant_id,
                conversation_id=other_conversation.id,
                connection_id=other_connection.id,
                seq=1,
                direction="inbound",
                kind="text",
                body="OTHER TENANT SECRET MUST NOT EXPORT",
                external_message_id="wamid.f2103b1-other",
                occurred_at=current,
            )
        )
        rule = KeywordRule(
            tenant_id=tenant_id,
            phrase="privacy",
            mode="contains",
            enabled=True,
            rule_version=1,
            created_by=requester["member"].id,
        )
        session.add(rule)
        session.flush()
        session.add(
            KeywordRuleVersion(
                tenant_id=tenant_id,
                rule_id=rule.id,
                rule_version=1,
                phrase="privacy",
                mode="contains",
                created_by=requester["member"].id,
            )
        )
        session.flush()
        session.add(
            KeywordHit(
                tenant_id=tenant_id,
                rule_id=rule.id,
                rule_version=1,
                message_id=first_message.id,
                conversation_id=conversation.id,
                hit_seq=1,
                matched_at=current,
            )
        )
        session.commit()

        evidence = {
            "tenant_id": tenant_id,
            "tenant_code": tenant_code,
            "other_tenant_id": other_tenant_id,
            "other_tenant_code": other_tenant_code,
            "password": password,
            "contact_id": contact.id,
            "conversation_id": conversation.id,
            "message_ids": [first_message.id, second_message.id],
            "requester_username": requester["member"].login_name,
            "requester_totp_secret": requester["totp_secret"],
            "approver_username": approver["member"].login_name,
            "approver_totp_secret": approver["totp_secret"],
            "reviewer_username": reviewer["member"].login_name,
            "reviewer_totp_secret": reviewer["totp_secret"],
            "other_username": other["member"].login_name,
            "other_totp_secret": other["totp_secret"],
        }
    with open(args.output, "w", encoding="utf-8") as output:
        json.dump(evidence, output, ensure_ascii=False, indent=2)
    print(
        json.dumps(
            {
                "tenant_code": tenant_code,
                "contact_id": contact.id,
                "conversation_id": conversation.id,
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
