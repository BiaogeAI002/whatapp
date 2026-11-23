"""Current-session MFA checks for administrator-only commands."""

from sqlalchemy import select

from app import db
from app.core.errors import AUTH_REQUIRED, FORBIDDEN
from app.modules.identity.models import AuthSession
from app.modules.identity.services.common import ServiceError


def require_mfa_verified(tenant_id: str, session_id: str) -> None:
    """Reject administrator writes performed by sessions without a TOTP step-up."""
    with db.session() as session:
        verified = session.scalar(
            select(AuthSession.mfa_verified).where(
                AuthSession.tenant_id == tenant_id,
                AuthSession.id == session_id,
            )
        )
    if verified is None:
        raise ServiceError(AUTH_REQUIRED, "会话无效或已过期", status_code=401)
    if not verified:
        raise ServiceError(
            FORBIDDEN,
            "敏感配置写入需先完成 MFA 二次验证（POST /auth/mfa/step-up）",
            status_code=403,
        )
