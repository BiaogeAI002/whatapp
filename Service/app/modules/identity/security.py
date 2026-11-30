"""身份安全原语：密码哈希、TOTP、会话令牌与 CSRF。库内绝不落明文令牌/秘密。"""

import hashlib
import hmac
import secrets

import pyotp
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

_ph = PasswordHasher()


def hash_password(password: str) -> str:
    """Argon2id 哈希（argon2-cffi 默认参数）；原密码任何环节不落库。"""
    return _ph.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    """校验失败与用户不存在必须走同一响应路径，不泄露存在性；
    脏/历史格式哈希同样按认证失败处理——数据修复走运维监控，不给用户 500。"""
    try:
        return _ph.verify(password_hash, password)
    except VerificationError:
        return False
    except InvalidHashError:
        return False


def new_totp_secret() -> str:
    return pyotp.random_base32()


def totp_uri(issuer: str, account: str, secret: str) -> str:
    return pyotp.TOTP(secret).provisioning_uri(name=account, issuer_name=issuer)


def totp_verify(secret: str, code: str) -> bool:
    # valid_window=0：零漂移容忍、最小重放窗；放宽到 ±1 须显式评审
    return pyotp.TOTP(secret).verify(code, valid_window=0)


def new_session_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    """库内 token 列只存 sha256 hex（DATA-MODEL-SPEC 各 token_hash 列）。"""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def csrf_token(session_id: str, signing_secret: str) -> str:
    """CSRF 值由会话标识 + 服务端密钥 HMAC 派生：无状态、绑定会话。
    生成与校验两侧必须传同一规范字符串形式（带连字符的 uuid 原串），形式不一致等于换密钥。"""
    # 截断 32 hex=128bit：按会话等值比较无碰撞放大面
    return hmac.new(signing_secret.encode(), session_id.encode(), hashlib.sha256).hexdigest()[:32]


# ---- 身份域业务错误码（路由级）。通用码（AUTH_REQUIRED/FORBIDDEN/INVALID_REQUEST 等）
# 以 app.core.errors 为单一来源（API-CONTRACT §1 表）；本清单只登记身份业务码，
# 新增业务码须同步契约文档 ----
INVALID_CREDENTIALS = "INVALID_CREDENTIALS"
MFA_REQUIRED = "MFA_REQUIRED"
MFA_ENROLLMENT_REQUIRED = "MFA_ENROLLMENT_REQUIRED"
MFA_CODE_INVALID = "MFA_CODE_INVALID"
SERVICE_UNAVAILABLE = "SERVICE_UNAVAILABLE"
CHALLENGE_EXPIRED = "CHALLENGE_EXPIRED"
CHALLENGE_LOCKED = "CHALLENGE_LOCKED"
CHALLENGE_CONSUMED = "CHALLENGE_CONSUMED"
SESSION_REVOKED = "SESSION_REVOKED"
TENANT_DISABLED = "TENANT_DISABLED"
STATE_CONFLICT = "STATE_CONFLICT"

# 租户 suspended/expired 时 restricted 会话允许清单（SM01：仅财务/解除接入/合规通道；
# T02 域对应租户元数据读取与域名查看，发送/发布类权限一律不在此列）
RESTRICTED_ALLOWED_PERMISSIONS = frozenset({"tenant.read", "domains.read"})

# 管理员语义（P1 冻结）：持有任一管理类权限的成员=管理员，登录必须 MFA；
# MFA 未绑定则只允许 enrollment 流程，不得进入业务（WF01/AC01.02）。
# 授权管理 create/delete 两侧都在列：只算 create 会让持撤销权成员绕过管理员 MFA
ADMIN_PERMISSIONS = frozenset(
    {
        "members.update",
        "members.invite",
        "roles.create",
        "roles.update",
        "organizations.create",
        "organizations.update",
        "resource_grants.create",
        "resource_grants.delete",
        "support.approve",
        "tenant.update",
        "api_keys.read",
        "api_keys.create",
        "api_keys.rotate",
        "api_keys.revoke",
        "api_requests.read",
        "api_usage.read",
        "audit.read",
        "jobs.read",
        "usage.read",
        "jobs.cancel",
        "jobs.retry",
        "privacy.review",
        "privacy.approve",
        "notifications.read",
        "notifications.retry",
        "messages.reconcile",
        "settings.write",
    }
)
