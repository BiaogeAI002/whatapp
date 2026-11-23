"""安全原语：密码哈希不可逆校验、TOTP 六码、令牌哈希、CSRF 会话绑定。"""

from app.modules.identity import security as sec


def test_password_hash_verify_roundtrip():
    h = sec.hash_password("correct-horse-9")
    assert h != "correct-horse-9"
    assert sec.verify_password(h, "correct-horse-9") is True
    assert sec.verify_password(h, "wrong") is False


def test_verify_password_dirty_hash_fails_closed():
    # 库中脏/占位哈希（如夹具 seed-hash）必须按认证失败处理，不得上抛 500
    assert sec.verify_password("seed-hash", "whatever") is False
    assert sec.verify_password("", "whatever") is False


def test_totp_verify_same_secret(monkeypatch):
    from datetime import datetime
    from types import SimpleNamespace

    import pyotp

    class FixedDateTime(datetime):
        @classmethod
        def now(cls):
            return cls.fromtimestamp(59)

    monkeypatch.setattr(pyotp.totp, "datetime", SimpleNamespace(datetime=FixedDateTime))
    # RFC 6238 SHA-1 vector at 59s, truncated to the configured six digits.
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
    assert sec.totp_verify(secret, "287082") is True
    assert sec.totp_verify(secret, "invalid") is False


def test_totp_uri_contains_issuer_account_secret():
    uri = sec.totp_uri("WS Platform", "u@synth.cn", "ABC")
    assert "issuer=WS%20Platform" in uri and "u%40synth.cn" in uri and "secret=ABC" in uri


def test_session_token_hash_shape():
    tok = sec.new_session_token()
    digest = sec.token_hash(tok)
    assert len(digest) == 64
    assert digest == sec.token_hash(tok)


def test_csrf_binds_session_and_secret():
    a = sec.csrf_token("sess-1", "k1")
    assert a == sec.csrf_token("sess-1", "k1")
    assert a != sec.csrf_token("sess-1", "k2")
    assert a != sec.csrf_token("sess-2", "k1")


def test_tenant_suspension_restricts_existing_admin_session_without_restoring_privileges():
    from app.modules.identity.service import effective_session_mode

    assert (
        effective_session_mode(
            "suspended", {"members.update", "tenant.read"}, "normal"
        )
        == "restricted"
    )
    assert effective_session_mode("suspended", {"tenant.read"}, "normal") is None
    assert effective_session_mode("active", {"members.update"}, "restricted") == "restricted"
    assert effective_session_mode("archived", {"members.update"}, "normal") is None
    assert effective_session_mode("archived", {"members.update"}, "restricted") is None


def test_audit_read_requires_administrator_mfa():
    assert "audit.read" in sec.ADMIN_PERMISSIONS
    assert "audit.read" not in sec.RESTRICTED_ALLOWED_PERMISSIONS


def test_jobs_read_requires_administrator_mfa():
    assert "jobs.read" in sec.ADMIN_PERMISSIONS
    assert "jobs.read" not in sec.RESTRICTED_ALLOWED_PERMISSIONS


def test_jobs_cancel_requires_administrator_mfa():
    assert "jobs.cancel" in sec.ADMIN_PERMISSIONS
    assert "jobs.cancel" not in sec.RESTRICTED_ALLOWED_PERMISSIONS


def test_jobs_retry_requires_administrator_mfa():
    assert "jobs.retry" in sec.ADMIN_PERMISSIONS
    assert "jobs.retry" not in sec.RESTRICTED_ALLOWED_PERMISSIONS


def test_settings_write_requires_administrator_mfa():
    assert "settings.write" in sec.ADMIN_PERMISSIONS
    assert "settings.write" not in sec.RESTRICTED_ALLOWED_PERMISSIONS
