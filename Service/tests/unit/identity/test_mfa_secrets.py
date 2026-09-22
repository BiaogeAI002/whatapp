"""MFA secret envelopes: database values stay encrypted and can rotate key IDs."""

import base64

import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.modules.identity.mfa_secrets import (
    SecretKeyError,
    SecretKeyring,
    _b64encode,
)


def _key(byte: int) -> str:
    return base64.urlsafe_b64encode(bytes([byte]) * 32).decode().rstrip("=")


def test_encrypt_decrypt_round_trip_is_context_bound():
    keyring = SecretKeyring({"key-1": _key(1)}, active_key_id="key-1")
    envelope = keyring.encrypt("JBSWY3DPEHPK3PXP", context="user-mfa:user-1")

    assert envelope != "JBSWY3DPEHPK3PXP"
    assert keyring.decrypt(envelope, context="user-mfa:user-1") == "JBSWY3DPEHPK3PXP"
    with pytest.raises(SecretKeyError):
        keyring.decrypt(envelope, context="user-mfa:user-2")


def test_key_rotation_reencrypts_with_active_key_and_reads_old_key():
    old = SecretKeyring({"old": _key(1)}, active_key_id="old")
    envelope = old.encrypt("JBSWY3DPEHPK3PXP", context="user-mfa:user-1")
    rotated = SecretKeyring({"old": _key(1), "new": _key(2)}, active_key_id="new")

    next_envelope = rotated.rotate(envelope, context="user-mfa:user-1")

    assert next_envelope != envelope
    assert next_envelope.startswith("enc:v1:new:")
    assert rotated.decrypt(next_envelope, context="user-mfa:user-1") == "JBSWY3DPEHPK3PXP"


def test_invalid_or_unavailable_keys_fail_closed():
    keyring = SecretKeyring({"key-1": _key(1)}, active_key_id="key-1")
    envelope = keyring.encrypt("JBSWY3DPEHPK3PXP", context="user-mfa:user-1")
    without_old_key = SecretKeyring({"key-2": _key(2)}, active_key_id="key-2")

    with pytest.raises(SecretKeyError):
        without_old_key.decrypt(envelope, context="user-mfa:user-1")
    with pytest.raises(SecretKeyError):
        keyring.decrypt("enc:v1:key-1:broken:broken", context="user-mfa:user-1")


def test_keyring_rejects_non_base64_key_material():
    with pytest.raises(SecretKeyError):
        SecretKeyring({"bad": "not-a-key!"}, active_key_id="bad")


def test_keyring_rejects_missing_active_key_invalid_ids_and_wrong_key_lengths():
    with pytest.raises(SecretKeyError, match="active MFA encryption key"):
        SecretKeyring({}, active_key_id="missing")
    with pytest.raises(SecretKeyError, match="active MFA encryption key"):
        SecretKeyring({"old": _key(1)}, active_key_id="missing")
    with pytest.raises(SecretKeyError, match="key ID is invalid"):
        SecretKeyring({"BAD_KEY": _key(1)}, active_key_id="BAD_KEY")
    with pytest.raises(SecretKeyError, match="decode to 32 bytes"):
        SecretKeyring({"short": base64.urlsafe_b64encode(b"short").decode()}, active_key_id="short")


def test_keyring_requires_context_and_limits_database_envelope_size():
    keyring = SecretKeyring({"key-1": _key(1)}, active_key_id="key-1")
    with pytest.raises(SecretKeyError, match="context is required"):
        keyring.encrypt("secret", context="")
    with pytest.raises(SecretKeyError, match="exceeds database column"):
        keyring.encrypt("x" * 300, context="user-mfa:user-1")


def test_keyring_rejects_malformed_envelope_parts_and_invalid_utf8():
    keyring = SecretKeyring({"key-1": _key(1)}, active_key_id="key-1")
    with pytest.raises(SecretKeyError, match="unsupported format"):
        keyring.decrypt("plain-text", context="user-mfa:user-1")
    with pytest.raises(SecretKeyError, match="key is unavailable"):
        keyring.decrypt("enc:v1:missing:AAAAAAAAAAAAAAAA:AAAAAAAAAAAAAAAAAAAAAA", context="x")
    with pytest.raises(SecretKeyError, match="malformed"):
        keyring.decrypt("enc:v1:key-1:not_base64!:also_bad!", context="x")
    with pytest.raises(SecretKeyError, match="malformed"):
        keyring.decrypt("enc:v1:key-1:AA:AAAAAAAAAAAAAAAAAAAAAA", context="x")

    nonce = bytes(range(12))
    context = "user-mfa:user-1"
    ciphertext = AESGCM(bytes([1]) * 32).encrypt(
        nonce,
        b"\xff",
        f"wa-mfa:v1:{context}".encode(),
    )
    invalid_utf8 = f"enc:v1:key-1:{_b64encode(nonce)}:{_b64encode(ciphertext)}"
    with pytest.raises(SecretKeyError, match="failed authentication"):
        keyring.decrypt(invalid_utf8, context=context)


def test_keyring_active_rotation_is_noop_and_key_id_rejects_bad_format():
    keyring = SecretKeyring({"key-1": _key(1)}, active_key_id="key-1")
    envelope = keyring.encrypt("secret", context="user-mfa:user-1")
    assert keyring.rotate(envelope, context="user-mfa:user-1") == envelope
    with pytest.raises(SecretKeyError, match="unsupported format"):
        SecretKeyring.key_id("bad-envelope")


def test_keyring_from_settings_requires_active_key_id():
    settings = type(
        "KeySettings",
        (),
        {"mfa_encryption_keys": {"key-1": _key(1)}, "mfa_active_key_id": None},
    )()
    with pytest.raises(SecretKeyError, match="active MFA encryption key"):
        SecretKeyring.from_settings(settings)


def test_operational_rotation_batches_skip_active_key_values(monkeypatch):
    """Batch selector must advance even when the first row already uses the active key."""
    from app import db
    from app.modules.identity.services import rotation

    statements = []

    class FakeResult:
        rowcount = 0

        def scalars(self):
            return self

        def all(self):
            return []

        def scalar_one(self):
            return 0

    class FakeSession:
        def execute(self, statement, params=None):
            statements.append(str(statement))
            return FakeResult()

        def commit(self):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr(db, "session", lambda: FakeSession())
    result = rotation.rotate_mfa_secrets(
        settings=type(
            "KeySettings",
            (),
            {
                "mfa_encryption_keys": {"active": _key(1)},
                "mfa_active_key_id": "active",
            },
        )(),
        batch_size=1,
    )

    assert result == {
        "users_rotated": 0,
        "challenges_rotated": 0,
        "expired_challenges_cleared": 0,
        "users_remaining": 0,
        "challenges_remaining": 0,
    }
    assert any("NOT LIKE" in sql.upper() for sql in statements)
    assert any("PENDING_SECRET_REF=NULL" in sql.upper() for sql in statements)
    assert sum("COUNT" in sql.upper() for sql in statements) == 2


def test_rotation_cli_blocks_old_key_removal_while_references_remain(monkeypatch, capsys):
    from app.modules.identity.services import rotation

    monkeypatch.setattr(
        rotation,
        "rotate_mfa_secrets",
        lambda **_kwargs: {
            "users_rotated": 100,
            "challenges_rotated": 0,
            "expired_challenges_cleared": 0,
            "users_remaining": 1,
            "challenges_remaining": 0,
        },
    )

    assert rotation.rotate_mfa_secrets_cli() == 2
    assert "users_remaining=1" in capsys.readouterr().out


def test_rotation_cli_succeeds_only_after_inventory_reaches_zero(monkeypatch):
    from app.modules.identity.services import rotation

    monkeypatch.setattr(
        rotation,
        "rotate_mfa_secrets",
        lambda **_kwargs: {
            "users_rotated": 0,
            "challenges_rotated": 0,
            "expired_challenges_cleared": 1,
            "users_remaining": 0,
            "challenges_remaining": 0,
        },
    )

    assert rotation.rotate_mfa_secrets_cli() == 0
