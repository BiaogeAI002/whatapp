"""Shared identity-service errors, result types, clocks, and MFA key access."""

from datetime import UTC, datetime
from typing import Any

from app.core.config import Settings
from app.core.errors import AppError
from app.modules.identity import security as sec
from app.modules.identity.mfa_secrets import SecretKeyError, SecretKeyring

# 等量空查询的哨兵主键：永不存在的 UUID，只用于抹平失败路径的语句数差异
# （login 的租户缺失链与 switch_tenant 的租户缺失链共用同一值，防枚举时序等量）
_ZERO_ID = "00000000-0000-4000-8000-000000000000"


class ServiceError(AppError):
    """Domain errors translated by the shared error envelope handler."""


class LoginResult:
    def __init__(
        self,
        kind: str,
        *,
        session: dict[str, Any] | None = None,
        challenge_id: str | None = None,
        expires_at: datetime | None = None,
    ) -> None:
        self.kind = kind
        self.session = session
        self.challenge_id = challenge_id
        self.expires_at = expires_at


def rowcount(result: Any) -> int:
    return int(result.rowcount)


def now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def iso(value: datetime) -> str:
    return value.strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def keyring(settings: Settings | None = None) -> SecretKeyring:
    try:
        return SecretKeyring.from_settings(settings or Settings())
    except (SecretKeyError, TypeError, ValueError) as exc:
        raise ServiceError(
            sec.SERVICE_UNAVAILABLE,
            "MFA 凭据服务不可用",
            status_code=503,
        ) from exc
