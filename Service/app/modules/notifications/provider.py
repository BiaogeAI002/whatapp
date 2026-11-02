"""Email provider protocol with explicit accepted/failed/unknown outcomes."""

import smtplib
import uuid
from dataclasses import dataclass
from email.message import EmailMessage
from pathlib import Path
from typing import Literal, Protocol

from app.core.config import Settings
from app.modules.notifications.templates import EmailMessageData

ProviderOutcome = Literal["accepted", "failed", "unknown"]


@dataclass(frozen=True)
class ProviderResult:
    outcome: ProviderOutcome
    provider_id: str | None
    error_code: str | None
    retryable: bool


class EmailProvider(Protocol):
    def send(self, message: EmailMessageData) -> ProviderResult: ...


class DisabledEmailProvider:
    def send(self, message: EmailMessageData) -> ProviderResult:
        del message
        return ProviderResult(
            outcome="failed",
            provider_id=None,
            error_code="PROVIDER_NOT_CONFIGURED",
            retryable=True,
        )


class CaptureEmailProvider:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)

    def send(self, message: EmailMessageData) -> ProviderResult:
        provider_id = f"capture-{uuid.uuid4()}"
        email = EmailMessage()
        email["To"] = message.recipient
        email["Subject"] = message.subject
        email["X-WA-Notification-Kind"] = message.kind
        email.set_content(message.text)
        path = self.root / f"{provider_id}.eml"
        path.write_bytes(email.as_bytes())
        path.chmod(0o600)
        return ProviderResult(
            outcome="accepted",
            provider_id=provider_id,
            error_code=None,
            retryable=False,
        )


class SmtpEmailProvider:
    def __init__(
        self,
        settings: Settings,
        *,
        smtp_factory=smtplib.SMTP,
        smtp_ssl_factory=smtplib.SMTP_SSL,
    ) -> None:
        if not settings.smtp_host or not settings.smtp_from_email:
            raise ValueError("SMTP host and sender are required")
        self.settings = settings
        self.smtp_factory = smtp_factory
        self.smtp_ssl_factory = smtp_ssl_factory

    def send(self, message: EmailMessageData) -> ProviderResult:
        email = EmailMessage()
        email["From"] = self.settings.smtp_from_email
        email["To"] = message.recipient
        email["Subject"] = message.subject
        email["X-WA-Notification-Kind"] = message.kind
        email.set_content(message.text)
        client = None
        submission_started = False
        try:
            client = (
                self.smtp_ssl_factory(
                    self.settings.smtp_host,
                    self.settings.smtp_port,
                    timeout=self.settings.smtp_timeout_seconds,
                )
                if self.settings.smtp_security == "ssl"
                else self.smtp_factory(
                    self.settings.smtp_host,
                    self.settings.smtp_port,
                    timeout=self.settings.smtp_timeout_seconds,
                )
            )
            if self.settings.smtp_security == "starttls":
                client.starttls()
            if self.settings.smtp_username:
                client.login(
                    self.settings.smtp_username,
                    self.settings.smtp_password or "",
                )
            submission_started = True
            client.send_message(email)
            return ProviderResult(
                outcome="accepted",
                provider_id=f"smtp-{uuid.uuid4()}",
                error_code=None,
                retryable=False,
            )
        except (smtplib.SMTPRecipientsRefused, smtplib.SMTPSenderRefused):
            return ProviderResult("failed", None, "SMTP_RECIPIENT_REJECTED", False)
        except (smtplib.SMTPServerDisconnected, TimeoutError):
            return ProviderResult("unknown", None, "SMTP_RESULT_UNKNOWN", False)
        except (smtplib.SMTPAuthenticationError, smtplib.SMTPConnectError):
            return ProviderResult("failed", None, "SMTP_UNAVAILABLE", True)
        except OSError:
            # 提交邮件后的断线无法证明服务器没有接收，保留未知结果以阻止重复投递。
            if submission_started:
                return ProviderResult("unknown", None, "SMTP_RESULT_UNKNOWN", False)
            return ProviderResult("failed", None, "SMTP_UNAVAILABLE", True)
        finally:
            if client is not None:
                try:
                    client.quit()
                except (smtplib.SMTPException, OSError):
                    pass


def get_email_provider(settings: Settings) -> EmailProvider:
    if settings.notification_provider == "disabled":
        return DisabledEmailProvider()
    if settings.notification_provider == "capture":
        if settings.app_env == "production":
            raise ValueError("capture notification provider is forbidden in production")
        root = settings.notification_capture_dir or (
            str(Path(settings.files_private_dir) / "notification-capture")
        )
        return CaptureEmailProvider(Path(root))
    return SmtpEmailProvider(settings)
