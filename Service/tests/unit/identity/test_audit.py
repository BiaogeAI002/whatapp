from unittest.mock import Mock

import pytest

from app.core.request_id import request_id_var
from app.modules.identity.audit import record_platform_audit, record_tenant_audit
from app.modules.identity.services.common import ServiceError

TENANT = "00000000-0000-0000-0000-000000000001"
ACTOR = "00000000-0000-0000-0000-000000000002"
RESOURCE = "00000000-0000-0000-0000-000000000003"


def writer(**overrides):
    values = {
        "session": Mock(), "tenant_id": TENANT, "actor_id": ACTOR,
        "action": "arbitrary", "resource_type": "support_access_request",
        "resource_id": RESOURCE, "trace_id": "trace-fixed",
    }
    values.update(overrides)
    return values


def test_tenant_audit_requires_registered_action_and_safe_diff():
    with pytest.raises(ServiceError, match="unsupported audit action"):
        record_tenant_audit(**writer())


def test_nested_secret_key_is_rejected_before_flush():
    session = Mock()
    with pytest.raises(ServiceError, match="forbidden audit field"):
        record_tenant_audit(
            **writer(
                session=session,
                action="support_access.approve",
                redacted_diff={"profile": {"Password": "x"}},
            )
        )
    session.flush.assert_not_called()


def test_writer_flushes_but_does_not_commit():
    session = Mock()
    row = record_tenant_audit(
        **writer(
            session=session,
            action="support_access.approve",
            redacted_diff={"decision": "approved"},
        )
    )
    assert row.trace_id == "trace-fixed"
    session.add.assert_called_once_with(row)
    session.flush.assert_called_once_with()
    session.commit.assert_not_called()
    session.rollback.assert_not_called()


@pytest.mark.parametrize(
    "action",
    [
        "platform.job.cancel",
        "platform.job.cancel_request",
        "platform.job.retry",
    ],
)
def test_platform_job_command_audit_actions_are_registered(action):
    session = Mock()
    row = record_platform_audit(
        session=session,
        actor_id=ACTOR,
        actor_type="platform_member",
        action=action,
        target_tenant_id=None,
        resource_type="platform_job",
        resource_id=RESOURCE,
        redacted_metadata={"kind": "domain_verification"},
        trace_id="trace-platform-command",
    )
    assert row.action == action
    assert row.resource_type == "platform_job"
    session.flush.assert_called_once_with()


@pytest.mark.parametrize(
    ("action", "resource_type"),
    [
        ("role.create", "role"),
        ("role.update", "role"),
        ("member.roles_changed", "member"),
        ("member.status_changed", "member"),
        ("message.reconcile", "message"),
    ],
)
def test_permission_change_actions_are_registered(action, resource_type):
    row = record_tenant_audit(
        **writer(
            session=Mock(),
            action=action,
            resource_type=resource_type,
            redacted_diff={"safe": True},
        )
    )
    assert row.action == action
    assert row.resource_type == resource_type


def test_writer_uses_request_trace_id_and_requires_explicit_non_http_trace():
    session = Mock()
    token = request_id_var.set("trace-context")
    try:
        row = record_tenant_audit(
            **writer(session=session, action="support_access.approve", trace_id=None)
        )
    finally:
        request_id_var.reset(token)
    assert row.trace_id == "trace-context"
    token = request_id_var.set("-")
    try:
        with pytest.raises(ServiceError, match="trace_id"):
            record_tenant_audit(
                **writer(session=Mock(), action="support_access.approve", trace_id=None)
            )
    finally:
        request_id_var.reset(token)


@pytest.mark.parametrize(
    "value",
    [
        {"items": [{"token": "x"}]},
        {"sql": "select 1"},
        {"deep": {"authorization": "x"}},
        {"value": float("nan")},
    ],
)
def test_audit_rejects_forbidden_or_non_finite_values(value):
    with pytest.raises(ServiceError):
        record_tenant_audit(
            **writer(session=Mock(), action="support_access.approve", redacted_diff=value)
        )
