"""Fixed templates and email provider boundary."""

import smtplib
from pathlib import Path

import pytest

from app.core.config import Settings
from app.modules.notifications.provider import (
    CaptureEmailProvider,
    DisabledEmailProvider,
    SmtpEmailProvider,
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


class _FakeSmtp:
    def __init__(self, *, error: Exception | None = None) -> None:
        self.error = error
        self.started_tls = False
        self.login_args: tuple[str, str] | None = None
        self.sent = False
        self.quit_called = False

    def starttls(self) -> None:
        self.started_tls = True

    def login(self, username: str, password: str) -> None:
        self.login_args = (username, password)

    def send_message(self, _message) -> None:
        if self.error is not None:
            raise self.error
        self.sent = True

    def quit(self) -> None:
        self.quit_called = True


def _smtp_settings(**overrides) -> Settings:
    values = {
        "app_env": "test",
        "secret_key": "smtp-test-secret",
        "smtp_host": "smtp.example.test",
        "smtp_port": 587,
        "smtp_from_email": "sender@example.test",
        "smtp_username": "smtp-user",
        "smtp_password": "smtp-password",
        "smtp_security": "starttls",
    }
    values.update(overrides)
    return Settings(**values)


def _message():
    return render_notification(
        "member_invitation",
        {
            "recipient": "member@example.com",
            "token": "invite-token",
            "login_name": "new-member",
        },
        "https://admin.example.com",
    )


def test_smtp_provider_uses_tls_login_and_maps_acceptance():
    client = _FakeSmtp()
    provider = SmtpEmailProvider(
        _smtp_settings(),
        smtp_factory=lambda *_args, **_kwargs: client,
    )

    result = provider.send(_message())

    assert result.outcome == "accepted"
    assert client.started_tls is True
    assert client.login_args == ("smtp-user", "smtp-password")
    assert client.sent is True
    assert client.quit_called is True


def test_smtp_provider_maps_explicit_rejection_and_unavailable_errors():
    rejected_client = _FakeSmtp(
        error=smtplib.SMTPRecipientsRefused({"member@example.com": (550, b"no")})
    )
    rejected = SmtpEmailProvider(
        _smtp_settings(smtp_security="none", smtp_username=None),
        smtp_factory=lambda *_args, **_kwargs: rejected_client,
    ).send(_message())
    unavailable_client = _FakeSmtp(error=smtplib.SMTPConnectError(421, "busy"))
    unavailable = SmtpEmailProvider(
        _smtp_settings(smtp_security="none", smtp_username=None),
        smtp_factory=lambda *_args, **_kwargs: unavailable_client,
    ).send(_message())

    assert rejected.outcome == "failed"
    assert rejected.error_code == "SMTP_RECIPIENT_REJECTED"
    assert rejected.retryable is False
    assert unavailable.outcome == "failed"
    assert unavailable.error_code == "SMTP_UNAVAILABLE"
    assert unavailable.retryable is True


def test_smtp_provider_maps_disconnect_after_submit_to_unknown():
    client = _FakeSmtp(error=smtplib.SMTPServerDisconnected("connection lost"))
    provider = SmtpEmailProvider(
        _smtp_settings(smtp_security="none", smtp_username=None),
        smtp_factory=lambda *_args, **_kwargs: client,
    )

    result = provider.send(_message())

    assert result.outcome == "unknown"
    assert result.error_code == "SMTP_RESULT_UNKNOWN"
    assert result.retryable is False


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("notification_provider", "unknown-provider"),
        ("smtp_security", "unknown-security"),
    ],
)
def test_notification_configuration_rejects_unknown_provider_values(
    field: str,
    value: str,
):
    with pytest.raises(ValueError):
        Settings(app_env="test", **{field: value})


def test_smtp_oserror_after_submission_is_unknown_without_retry():
    client = _FakeSmtp(error=OSError("socket write lost"))
    result = SmtpEmailProvider(
        _smtp_settings(),
        smtp_factory=lambda *_args, **_kwargs: client,
    ).send(_message())
    assert result.outcome == "unknown"
    assert result.retryable is False
