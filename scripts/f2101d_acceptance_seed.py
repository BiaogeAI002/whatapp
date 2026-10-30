"""Seed F21.01-D notification acceptance data with the capture provider."""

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
    Role,
    RolePermission,
    Tenant,
    User,
)
from app.modules.notifications.models import NotificationDelivery
from app.modules.notifications.provider import CaptureEmailProvider
from app.modules.notifications.service import enqueue_notification
from app.modules.notifications.worker_service import run_once


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="/tmp/f2101d-seed.json")
    parser.add_argument("--capture-dir", default="/tmp/f2101d-capture")
    args = parser.parse_args()
    settings = Settings()
    url = settings.database_url
    if not url or not (make_url(url).database or "").endswith("_test"):
        raise SystemExit("isolated _test DATABASE_URL is required")
    keyring = SecretKeyring.from_settings(settings)
    tenant_id = str(uuid.uuid4())
    user_id = str(uuid.uuid4())
    secret = pyotp.random_base32()
    password = "f2101d-acceptance-123"
    with db.session() as session:
        tenant = Tenant(
            id=tenant_id,
            code="acme-f2101d",
            name="F21.01-D notification acceptance",
            status="active",
            timezone="Pacific/Honolulu",
        )
        user = User(
            id=user_id,
            email_normalized="f2101d-operator@acceptance.invalid",
            password_hash=sec.hash_password(password),
            mfa_secret_ref=keyring.encrypt(secret, context=f"user-mfa:{user_id}"),
            disabled=False,
        )
        member = Membership(
            tenant_id=tenant_id,
            user_id=user_id,
            login_name="f2101d-operator",
            display_name="F21.01-D Notification Operator",
            status="active",
            authz_version=1,
        )
        role = Role(
            tenant_id=tenant_id,
            name="F21.01-D notification acceptance",
            enabled=True,
        )
        session.add_all([tenant, user])
        session.flush()
        session.add_all([member, role])
        session.flush()
        for code in ("notifications.read", "notifications.retry"):
            session.add(
                RolePermission(
                    tenant_id=tenant_id,
                    role_id=role.id,
                    permission_code=code,
                )
            )
        session.add(
            MemberRole(
                tenant_id=tenant_id,
                membership_id=member.id,
                role_id=role.id,
            )
        )
        session.flush()

        accepted = enqueue_notification(
            session,
            tenant_id=tenant_id,
            kind="member_invitation",
            recipient="accepted@example.invalid",
            payload={
                "recipient": "accepted@example.invalid",
                "token": "accepted-token",
                "login_name": "accepted-user",
            },
            expires_at=datetime.now(UTC).replace(tzinfo=None) + timedelta(hours=1),
            settings=settings,
        )
        failed = enqueue_notification(
            session,
            tenant_id=tenant_id,
            kind="password_reset",
            recipient="failed@example.invalid",
            payload={
                "recipient": "failed@example.invalid",
                "token": "failed-token",
                "tenant_code": tenant.code,
            },
            expires_at=datetime.now(UTC).replace(tzinfo=None) + timedelta(hours=1),
            settings=settings,
        )
        unknown = enqueue_notification(
            session,
            tenant_id=tenant_id,
            kind="password_reset",
            recipient="unknown@example.invalid",
            payload={
                "recipient": "unknown@example.invalid",
                "token": "unknown-token",
                "tenant_code": tenant.code,
            },
            expires_at=datetime.now(UTC).replace(tzinfo=None) + timedelta(hours=1),
            settings=settings,
        )
        failed_row = session.get(NotificationDelivery, (tenant_id, failed["id"]))
        unknown_row = session.get(NotificationDelivery, (tenant_id, unknown["id"]))
        assert failed_row is not None and unknown_row is not None
        failed_row.status = "failed"
        failed_row.attempt_count = 2
        failed_row.retryable = True
        failed_row.last_error_code = "SMTP_UNAVAILABLE"
        failed_row.next_attempt_at = None
        failed_row.version = 2
        unknown_row.status = "unknown"
        unknown_row.attempt_count = 1
        unknown_row.retryable = False
        unknown_row.last_error_code = "SMTP_RESULT_UNKNOWN"
        unknown_row.payload_ciphertext = None
        unknown_row.next_attempt_at = None
        unknown_row.version = 2
        session.commit()

    run_once(
        settings=settings,
        provider=CaptureEmailProvider(Path(args.capture_dir)),
    )
    evidence = {
        "tenant_code": tenant.code,
        "username": member.login_name,
        "password": password,
        "totp_secret": secret,
        "accepted_id": accepted["id"],
        "failed_id": failed["id"],
        "unknown_id": unknown["id"],
        "capture_dir": args.capture_dir,
    }
    Path(args.output).write_text(
        json.dumps(evidence, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(json.dumps({"tenant_code": tenant.code, "username": member.login_name}))


if __name__ == "__main__":
    main()
