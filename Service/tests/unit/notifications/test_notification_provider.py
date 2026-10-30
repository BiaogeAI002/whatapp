"""Fixed templates and email provider boundary."""

from pathlib import Path

from app.core.config import Settings
from app.modules.notifications.provider import (
    CaptureEmailProvider,
    DisabledEmailProvider,
    get_email_provider,
)
from app.modules.notifications.templates import render_notification


def test_invitation_template_renders_existing_registration_link():
    message = render_notification(
        "member_invitation",
        {
            "recipient": "member@example.com",
            "token": "invite-token",
            "login_name": "new-member",
        },
        "https://admin.example.com",
    )

    assert message.recipient == "member@example.com"
    assert "https://admin.example.com/register?token=invite-token" in message.text
    assert "new-member" in message.text


def test_password_reset_template_uses_reset_page_without_echoing_tenant_secret():
    message = render_notification(
        "password_reset",
        {
            "recipient": "member@example.com",
            "token": "reset-token",
            "tenant_code": "acme",
        },
        "https://admin.example.com",
    )

    assert "https://admin.example.com/reset-password?token=reset-token" in message.text
    assert "acme" in message.text
    assert "password" not in message.text.lower() or "密码" in message.text


def test_capture_provider_writes_private_eml_and_returns_accepted(tmp_path: Path):
    provider = CaptureEmailProvider(tmp_path)
    message = render_notification(
        "member_invitation",
        {
            "recipient": "member@example.com",
            "token": "invite-token",
            "login_name": "new-member",
        },
        "https://admin.example.com",
    )

    result = provider.send(message)

    assert result.outcome == "accepted"
    assert result.provider_id.startswith("capture-")
    assert len(list(tmp_path.glob("*.eml"))) == 1


def test_disabled_provider_is_explicitly_retryable_configuration_failure():
    message = render_notification(
        "member_invitation",
        {
            "recipient": "member@example.com",
            "token": "invite-token",
            "login_name": "new-member",
        },
        "https://admin.example.com",
    )

    result = DisabledEmailProvider().send(message)

    assert result.outcome == "failed"
    assert result.error_code == "PROVIDER_NOT_CONFIGURED"
    assert result.retryable is True


def test_provider_factory_rejects_capture_in_production():
    settings = Settings(
        app_env="production",
        secret_key="production-secret",
        database_url="mysql+pymysql://root:root@127.0.0.1:3306/wa_test",
        files_private_dir="/tmp/files",
        mfa_encryption_keys={"prod": "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"},
        mfa_active_key_id="prod",
        notification_provider="capture",
    )
    try:
        get_email_provider(settings)
    except ValueError as exc:
        assert "capture" in str(exc)
    else:
        raise AssertionError("capture provider must not be accepted in production")
