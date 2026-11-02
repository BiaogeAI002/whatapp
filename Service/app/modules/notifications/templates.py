"""Fixed server-side email templates for supported notification kinds."""

from dataclasses import dataclass
from urllib.parse import quote


@dataclass(frozen=True)
class EmailMessageData:
    kind: str
    recipient: str
    subject: str
    text: str


def render_notification(
    kind: str,
    payload: dict[str, str],
    base_url: str,
) -> EmailMessageData:
    recipient = _required(payload, "recipient")
    token = _required(payload, "token")
    root = base_url.rstrip("/")
    if kind == "member_invitation":
        login_name = str(payload.get("login_name") or "")
        link = f"{root}/register?token={quote(token, safe='')}"
        greeting = f"登录名：{login_name}\n" if login_name else ""
        return EmailMessageData(
            kind=kind,
            recipient=recipient,
            subject="WA Platform 工作区邀请",
            text=(
                "您收到 WA Platform 工作区邀请。\n"
                f"{greeting}"
                f"请在有效期内打开：{link}\n"
                "如果这不是您的操作，请忽略此邮件。"
            ),
        )
    if kind == "password_reset":
        tenant_code = _required(payload, "tenant_code")
        link = f"{root}/reset-password?token={quote(token, safe='')}"
        return EmailMessageData(
            kind=kind,
            recipient=recipient,
            subject="WA Platform 密码重置",
            text=(
                f"租户：{tenant_code}\n"
                f"请在有效期内打开并设置新密码：{link}\n"
                "如果这不是您的操作，请忽略此邮件。"
            ),
        )
    raise ValueError("unsupported notification kind")


def _required(payload: dict[str, str], key: str) -> str:
    value = payload.get(key)
    if not value:
        raise ValueError(f"notification payload missing {key}")
    return value
