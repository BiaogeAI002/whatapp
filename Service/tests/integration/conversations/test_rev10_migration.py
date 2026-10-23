"""T04-B rev10：出站意图、策略检查、投递尝试、回执与最小额度原语。"""

import os
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url


@pytest.fixture(scope="module")
def isolated_rev10_engine():
    """独立 schema 升级到当前 head，验证真实 MySQL 约束与种子数据。"""

    base_url = make_url(os.environ["DATABASE_URL"])
    database_name = f"wa_t04_rev10_{uuid.uuid4().hex[:12]}_test"
    server_engine = create_engine(base_url.set(database=None))
    isolated_url = base_url.set(database=database_name)
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setenv(
        "DATABASE_URL",
        isolated_url.render_as_string(hide_password=False),
    )

    with server_engine.begin() as connection:
        connection.exec_driver_sql(
            f"CREATE DATABASE `{database_name}` "
            "CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci"
        )

    cfg = Config()
    cfg.set_main_option(
        "script_location",
        str(Path(__file__).resolve().parents[3] / "migrations"),
    )
    cfg.set_main_option(
        "sqlalchemy.url",
        isolated_url.render_as_string(hide_password=False),
    )
    command.upgrade(cfg, "head")
    engine = create_engine(isolated_url, pool_pre_ping=True)

    try:
        yield engine
    finally:
        engine.dispose()
        monkeypatch.undo()
        with server_engine.begin() as connection:
            connection.exec_driver_sql(f"DROP DATABASE IF EXISTS `{database_name}`")
        server_engine.dispose()


def test_rev10_outbound_schema_and_seed_data(isolated_rev10_engine):
    inspector = inspect(isolated_rev10_engine)
    assert {
        "message_policy_checks",
        "delivery_attempts",
        "message_receipts",
        "quota_buckets",
        "quota_reservations",
    } <= set(inspector.get_table_names())

    message_columns = {
        column["name"]: column for column in inspector.get_columns("messages")
    }
    assert {
        "client_message_id",
        "purpose",
        "initiator_type",
        "initiator_id",
        "business_basis_type",
        "business_basis_id",
        "policy_version",
        "recipient_snapshot_ciphertext",
        "intent_hash",
        "dispatch_generation",
        "next_attempt_at",
    } <= set(message_columns)
    assert message_columns["dispatch_generation"]["nullable"] is False

    policy_columns = {
        column["name"]
        for column in inspector.get_columns("message_policy_checks")
    }
    assert {
        "tenant_id",
        "id",
        "message_id",
        "attempt_number",
        "checked_at",
        "initiator_authz_version",
        "policy_version",
        "business_basis_id",
        "consent_event_id",
        "decision",
        "reason_code",
    } <= policy_columns

    attempt_columns = {
        column["name"] for column in inspector.get_columns("delivery_attempts")
    }
    assert {
        "tenant_id",
        "id",
        "message_id",
        "attempt",
        "dispatch_generation",
        "outcome",
        "rejection_retryable",
        "external_id",
        "error_code",
        "next_retry_at",
        "started_at",
        "finished_at",
    } <= attempt_columns

    receipt_columns = {
        column["name"] for column in inspector.get_columns("message_receipts")
    }
    assert {
        "tenant_id",
        "id",
        "connection_id",
        "message_id",
        "provider_event_id",
        "external_message_id",
        "correlation_ref",
        "status",
        "occurred_at",
        "matched_at",
    } <= receipt_columns

    with isolated_rev10_engine.connect() as connection:
        permission = connection.execute(
            text(
                "SELECT description FROM permissions "
                "WHERE code = 'messages.send'"
            )
        ).scalar_one_or_none()
    assert permission == "M 发送会话消息"


def test_rev10_unique_keys_and_quota_states(isolated_rev10_engine):
    inspector = inspect(isolated_rev10_engine)
    message_uniques = {
        tuple(constraint["column_names"])
        for constraint in inspector.get_unique_constraints("messages")
    }
    policy_uniques = {
        tuple(constraint["column_names"])
        for constraint in inspector.get_unique_constraints("message_policy_checks")
    }
    attempt_uniques = {
        tuple(constraint["column_names"])
        for constraint in inspector.get_unique_constraints("delivery_attempts")
    }
    receipt_uniques = {
        tuple(constraint["column_names"])
        for constraint in inspector.get_unique_constraints("message_receipts")
    }
    quota_uniques = {
        tuple(constraint["column_names"])
        for constraint in inspector.get_unique_constraints("quota_reservations")
    }

    assert (
        "tenant_id",
        "initiator_type",
        "initiator_id",
        "client_message_id",
    ) in message_uniques
    assert ("tenant_id", "message_id", "attempt_number") in policy_uniques
    assert ("tenant_id", "message_id", "attempt") in attempt_uniques
    assert ("tenant_id", "connection_id", "provider_event_id") in receipt_uniques
    assert ("tenant_id", "metric", "operation_id") in quota_uniques

    quota_checks = " ".join(
        str(constraint.get("sqltext", ""))
        for constraint in inspector.get_check_constraints("quota_reservations")
    )
    assert "reserved" in quota_checks
    assert "consumed" in quota_checks
    assert "released" in quota_checks
    assert "reconciliation_required" in quota_checks
