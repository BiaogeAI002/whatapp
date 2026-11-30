"""应用配置。生产 profile 缺 secret 或数据库地址即拒绝启动：骨架不携带可运行假生产。"""

import base64
import binascii
import os
import re
import uuid

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_ENVS = {"development", "test", "production"}
_MFA_KEY_ID = re.compile(r"^[a-z0-9-]{1,32}$")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    log_level: str = "INFO"
    log_output: str = "stdout"
    log_dir: str = "runtime/logs"
    log_max_bytes: int = 10 * 1024 * 1024
    log_backup_count: int = 5
    database_url: str | None = None
    secret_key: str | None = None
    evolution_base_url: str | None = None
    evolution_api_key: str | None = None
    evolution_webhook_token: str | None = None
    public_service_base_url: str = "http://127.0.0.1:8100"
    message_recovery_delay_seconds: int = 120
    # F06.02C 本地/mock 服务窗（非 provider 认证规则），默认 24 小时。
    template_service_window_hours: int = 24
    # F11.02 配额预留（DEC09-A）：额度值只走配置，不在代码里写死；None 表示未配置周期桶上限。
    message_quota_limit: int | None = None
    quota_reservation_ttl_minutes: int = 60
    message_provider_reconciliation_batch_size: int = 20
    message_provider_reconciliation_retry_seconds: int = 300
    domain_verification_dns_nameservers: str | None = None
    domain_verification_dns_port: int = 53
    domain_verification_dns_timeout_seconds: float = 5.0
    public_app_base_url: str = "http://127.0.0.1:5173"
    # F07.01-B 公开访客最小闭环（DEC08-B）：默认关闭；开启需用户明示并绑定单租户+站点。
    web_support_public_enabled: bool = False
    web_support_public_tenant_id: str | None = None
    web_support_public_site_slug: str | None = None
    web_support_public_token_ttl_seconds: int = 86400
    web_support_public_issue_per_minute_per_ip: int = 10
    web_support_public_issue_per_minute_per_site: int = 120
    web_support_public_resume_per_minute: int = 10
    web_support_public_message_per_minute: int = 30
    web_support_public_read_per_minute: int = 60
    # F07.03：DEC07 只放行 mock 供应商；真实供应商待合同，默认不启用。
    translation_provider: str = "disabled"
    translation_timeout_seconds: float = 5.0
    translation_mock_mode: str = "ok"
    translation_mock_delay_seconds: float = 0.0
    # 仅预留给未来真实供应商；日志与响应均不得输出该值。
    translation_api_key: str | None = None
    notification_provider: str = "disabled"
    notification_capture_dir: str | None = None
    notification_lease_seconds: int = 120
    notification_retry_delay_seconds: int = 60
    notification_max_attempts: int = 3
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_from_email: str | None = None
    smtp_security: str = "starttls"
    smtp_timeout_seconds: float = 20.0
    files_private_dir: str = "runtime/private-files"
    # F21.02-J 运维恢复证据：每次 ops_restore 写 <job_id>.json，只读 API 从这里解析。
    ops_restore_evidence_dir: str = "runtime/ops-restore-evidence"
    file_upload_max_bytes: int = 10 * 1024 * 1024
    clamav_host: str = "127.0.0.1"
    clamav_port: int = 3310
    clamav_timeout_seconds: float = 20.0
    mfa_encryption_keys: dict[str, str] = Field(default_factory=dict)
    mfa_active_key_id: str | None = None

    @field_validator("app_env")
    @classmethod
    def _env_must_be_known(cls, v: str) -> str:
        if v not in _ENVS:
            raise ValueError(f"app_env must be one of {sorted(_ENVS)}")
        return v

    @field_validator("log_level")
    @classmethod
    def _log_level_must_be_known(cls, value: str) -> str:
        normalized = value.upper()
        if normalized not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError("log_level must be DEBUG/INFO/WARNING/ERROR/CRITICAL")
        return normalized

    @field_validator("log_output")
    @classmethod
    def _log_output_must_be_known(cls, value: str) -> str:
        normalized = value.lower().replace(" ", "")
        if normalized not in {"stdout", "file", "stdout,file", "file,stdout"}:
            raise ValueError("log_output must be stdout, file, or stdout,file")
        return "stdout,file" if normalized == "file,stdout" else normalized

    @field_validator("log_max_bytes")
    @classmethod
    def _log_max_bytes_must_be_bounded(cls, value: int) -> int:
        if not 4096 <= value <= 1_073_741_824:
            raise ValueError("log_max_bytes must be between 4096 and 1073741824")
        return value

    @field_validator("log_backup_count")
    @classmethod
    def _log_backup_count_must_be_bounded(cls, value: int) -> int:
        if not 1 <= value <= 100:
            raise ValueError("log_backup_count must be between 1 and 100")
        return value

    @field_validator("file_upload_max_bytes")
    @classmethod
    def _upload_limit_must_be_bounded(cls, value: int) -> int:
        if not 1 <= value <= 10 * 1024 * 1024:
            raise ValueError("file_upload_max_bytes must be between 1 and 10485760")
        return value

    @field_validator("translation_provider")
    @classmethod
    def _translation_provider_must_be_known(cls, value: str) -> str:
        if value not in {"disabled", "mock"}:
            raise ValueError("translation_provider must be disabled or mock")
        return value

    @field_validator("translation_mock_mode")
    @classmethod
    def _translation_mock_mode_must_be_known(cls, value: str) -> str:
        if value not in {"ok", "timeout", "error"}:
            raise ValueError("translation_mock_mode must be ok/timeout/error")
        return value

    @field_validator("translation_timeout_seconds")
    @classmethod
    def _translation_timeout_must_be_bounded(cls, value: float) -> float:
        if not 0.1 <= value <= 300:
            raise ValueError("translation_timeout_seconds must be 0.1..300")
        return value

    @model_validator(mode="after")
    def _public_web_support_config(self) -> "Settings":
        if self.web_support_public_enabled:
            tenant = self.web_support_public_tenant_id
            if not tenant:
                raise ValueError("WEB_SUPPORT_PUBLIC_TENANT_ID 必填")
            try:
                uuid.UUID(tenant)
            except ValueError as exc:
                raise ValueError("WEB_SUPPORT_PUBLIC_TENANT_ID 必须是 UUID") from exc
            slug = self.web_support_public_site_slug or ""
            if not 1 <= len(slug) <= 80:
                raise ValueError("WEB_SUPPORT_PUBLIC_SITE_SLUG 长度必须 1..80")
        return self

    @field_validator("web_support_public_token_ttl_seconds")
    @classmethod
    def _public_token_ttl_bounded(cls, value: int) -> int:
        if not 300 <= value <= 2592000:
            raise ValueError("web_support_public_token_ttl_seconds must be 300..2592000")
        return value

    @field_validator("clamav_port")
    @classmethod
    def _clamav_port_must_be_valid(cls, value: int) -> int:
        if not 1 <= value <= 65535:
            raise ValueError("clamav_port must be between 1 and 65535")
        return value

    @field_validator("clamav_timeout_seconds")
    @classmethod
    def _clamav_timeout_must_be_bounded(cls, value: float) -> float:
        if not 0.1 <= value <= 300:
            raise ValueError("clamav_timeout_seconds must be between 0.1 and 300")
        return value

    @field_validator("message_recovery_delay_seconds")
    @classmethod
    def _message_recovery_delay_must_be_bounded(cls, value: int) -> int:
        if not 30 <= value <= 3600:
            raise ValueError("message_recovery_delay_seconds must be between 30 and 3600")
        return value

    @field_validator("message_provider_reconciliation_batch_size")
    @classmethod
    def _message_provider_batch_must_be_bounded(cls, value: int) -> int:
        if not 1 <= value <= 100:
            raise ValueError(
                "message_provider_reconciliation_batch_size must be between 1 and 100"
            )
        return value

    @field_validator("message_provider_reconciliation_retry_seconds")
    @classmethod
    def _message_provider_retry_must_be_bounded(cls, value: int) -> int:
        if not 30 <= value <= 86_400:
            raise ValueError(
                "message_provider_reconciliation_retry_seconds must be between "
                "30 and 86400"
            )
        return value

    @field_validator("domain_verification_dns_port")
    @classmethod
    def _domain_dns_port_must_be_valid(cls, value: int) -> int:
        if not 1 <= value <= 65_535:
            raise ValueError("domain_verification_dns_port must be between 1 and 65535")
        return value

    @field_validator("domain_verification_dns_timeout_seconds")
    @classmethod
    def _domain_dns_timeout_must_be_bounded(cls, value: float) -> float:
        if not 0.1 <= value <= 30:
            raise ValueError(
                "domain_verification_dns_timeout_seconds must be between 0.1 and 30"
            )
        return value

    @field_validator("notification_provider")
    @classmethod
    def _notification_provider_must_be_known(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in {"disabled", "capture", "smtp"}:
            raise ValueError("notification_provider must be disabled/capture/smtp")
        return normalized

    @field_validator("smtp_security")
    @classmethod
    def _smtp_security_must_be_known(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in {"none", "starttls", "ssl"}:
            raise ValueError("smtp_security must be none/starttls/ssl")
        return normalized

    @field_validator(
        "notification_lease_seconds",
        "notification_retry_delay_seconds",
    )
    @classmethod
    def _notification_timing_must_be_bounded(cls, value: int) -> int:
        if not 1 <= value <= 3600:
            raise ValueError("notification timing must be between 1 and 3600 seconds")
        return value

    @field_validator("notification_max_attempts")
    @classmethod
    def _notification_attempts_must_be_bounded(cls, value: int) -> int:
        if not 1 <= value <= 10:
            raise ValueError("notification_max_attempts must be between 1 and 10")
        return value

    @model_validator(mode="after")
    def _production_requires_runtime_config(self) -> "Settings":
        # 生产缺 secret / 数据库地址直接拒绝启动
        if self.app_env == "production":
            if "file" in self.log_output and not os.path.isabs(self.log_dir):
                raise ValueError("production log_dir must be absolute")
            if not os.path.isabs(self.files_private_dir):
                raise ValueError("production files_private_dir must be absolute")
            missing = [
                name
                for name, val in (
                    ("secret_key", self.secret_key),
                    ("database_url", self.database_url),
                    ("mfa_encryption_keys", self.mfa_encryption_keys),
                    ("mfa_active_key_id", self.mfa_active_key_id),
                )
                if not val
            ]
            if missing:
                raise ValueError(f"production requires: {', '.join(missing)}")
            if self.mfa_active_key_id not in self.mfa_encryption_keys:
                raise ValueError("production mfa_active_key_id must name a configured MFA key")
            for key_id, encoded_key in self.mfa_encryption_keys.items():
                try:
                    decoded = base64.b64decode(
                        encoded_key + "=" * (-len(encoded_key) % 4),
                        altchars=b"-_",
                        validate=True,
                    )
                except (ValueError, binascii.Error) as exc:
                    raise ValueError("MFA encryption keys must be URL-safe base64") from exc
                if not _MFA_KEY_ID.fullmatch(key_id) or len(decoded) != 32:
                    raise ValueError("MFA key IDs must be valid and keys must be 256 bits")
        return self

    @property
    def signing_secret(self) -> str:
        if self.secret_key:
            return self.secret_key
        if self.app_env == "production":
            raise ValueError("production requires secret_key")
        raise ValueError("secret_key is required")
