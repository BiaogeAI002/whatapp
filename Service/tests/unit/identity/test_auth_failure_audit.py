"""F21.01-C authentication failure audit writer."""

from unittest.mock import Mock

import pytest

from app.core.request_id import request_id_var
from app.modules.identity.auth_failure_audit import record_auth_failure

TENANT = "00000000-0000-0000-0000-000000000001"


@pytest.mark.parametrize(
    ("rate_limited", "action"),
    [
        (False, "auth.login_failed"),
        (True, "auth.rate_limited"),
    ],
)
def test_login_failure_writer_uses_platform_system_actor(
    rate_limited,
    action,
):
    session = Mock()
    token = request_id_var.set("trace-auth-failure")
    try:
        row = record_auth_failure(
            session,
            realm="tenant",
            stage="password",
            reason="invalid_password",
            target_tenant_id=TENANT,
            rate_limited=rate_limited,
        )
    finally:
        request_id_var.reset(token)

    assert row.actor_id is None
    assert row.actor_type == "system"
    assert row.action == action
    assert row.target_tenant_id == TENANT
    assert row.resource_type == "auth"
    assert row.result == "failure"
    assert row.trace_id == "trace-auth-failure"
    assert row.redacted_metadata == {
        "realm": "tenant",
        "stage": "password",
        "reason": "invalid_password",
    }
    session.commit.assert_not_called()


def test_mfa_failure_writer_uses_platform_realm_and_null_tenant():
    token = request_id_var.set("trace-platform-mfa")
    try:
        row = record_auth_failure(
            Mock(),
            realm="platform",
            stage="mfa",
            reason="CHALLENGE_EXPIRED",
            target_tenant_id=None,
        )
    finally:
        request_id_var.reset(token)
    assert row.action == "auth.mfa_failed"
    assert row.target_tenant_id is None
    assert row.redacted_metadata == {
        "realm": "platform",
        "stage": "mfa",
        "reason": "CHALLENGE_EXPIRED",
    }


@pytest.mark.parametrize(
    ("realm", "stage"),
    [("tenant", "password"), ("platform", "mfa")],
)
def test_writer_does_not_accept_identity_or_secret_fields(realm, stage):
    with pytest.raises(TypeError):
        record_auth_failure(
            Mock(),
            realm=realm,
            stage=stage,
            reason="invalid",
            target_tenant_id=None,
            username="must-not-enter-audit",
        )
