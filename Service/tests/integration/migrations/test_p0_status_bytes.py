"""G6-P0：三列状态必须字节精确。

覆盖 `contact_imports.status`、`message_attachments.status`、
`notification_deliveries.status`：旧 CHECK 用默认 `utf8mb4_0900_ai_ci` 的
`IN (...)` 比较，大小写不敏感，raw 写入 `'READY'` 这类变体会落库，然后读接口的
Literal 反序列化 500（导入/附件）或让投递状态机误判。

口径：该 collation 是 **NO PAD**，尾空格变体（如 `'pending '`）在 legacy `IN`
下本来就不相等、原本就被拒，只作不变量，**不具判别力**。

断言：mysql 3819 + 命中目标约束名；被拒后不落库；合法值仍过；同表其它
复合 CHECK（file_shape、failed_error、lease 等）仍在且仍生效。
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

TABLES: dict[str, tuple[str, str, str]] = {
    # table: (constraint, column, insert 模板：{value} 由 SQL 表达式替换)
    "contact_imports": (
        "chk_contact_imports_status",
        "status",
        "INSERT INTO contact_imports (tenant_id,id,created_at,updated_at,version,"
        "source_kind,source_hash,config_hash,status,counts,initiator_member_id) VALUES "
        "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
        "'manual',:hash,:hash,{value},'{{}}',UNHEX(REPLACE(:member,'-','')))",
    ),
    "message_attachments": (
        "chk_message_attachments_status",
        "status",
        "INSERT INTO message_attachments (tenant_id,id,created_at,updated_at,version,"
        "message_id,media_type,status,fetch_attempt,scan_attempt,lease_generation) VALUES "
        "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
        "UNHEX(REPLACE(:message,'-','')),'image',{value},0,0,0)",
    ),
    "notification_deliveries": (
        "chk_notification_deliveries_status",
        "status",
        "INSERT INTO notification_deliveries (tenant_id,id,created_at,updated_at,"
        "version,kind,channel,recipient_masked,template_key,payload_expires_at,status,"
        "attempt_count,lease_generation,retryable) VALUES "
        "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
        "'member_invitation','email','+15550000000','g6p0-invite',:now,{value},0,0,0)",
    ),
}

LEGAL = {
    "contact_imports": "validating",
    "message_attachments": "pending_fetch",
    "notification_deliveries": "pending",
}

BAD_EXPRESSIONS = {
    "upper": "UPPER(:v)",
    "mixed_case": "CONCAT(UPPER(SUBSTR(:v,1,1)), SUBSTR(:v,2))",
    "trailing_space": "CONCAT(:v,' ')",
}

# 同表其它 CHECK：只验证没被误删，不参与字节精确替换。
SIBLINGS = {
    "contact_imports": (
        "chk_contact_imports_source_kind",
        "chk_contact_imports_source_shape",
    ),
    "message_attachments": (
        "chk_message_attachments_media_type",
        "chk_message_attachments_fetch_attempt",
        "chk_message_attachments_scan_attempt",
        "chk_message_attachments_generation",
        "chk_message_attachments_file_shape",
        "chk_message_attachments_failed_error",
    ),
    "notification_deliveries": (
        "chk_notification_deliveries_kind",
        "chk_notification_deliveries_channel",
        "chk_notification_deliveries_attempt_count",
        "chk_notification_deliveries_lease",
    ),
}

CASES = tuple(pytest.param(name, id=name) for name in TABLES)


def _row() -> dict[str, Any]:
    return {"tenant": str(uuid.uuid4()), "id": str(uuid.uuid4())}


def _params(table: str, row: dict[str, Any], legal: str) -> dict[str, Any]:
    base = {**row, "now": datetime.now(UTC).replace(tzinfo=None), "v": legal}
    extras = {
        "contact_imports": {
            "hash": uuid.uuid4().hex + uuid.uuid4().hex,
            "member": str(uuid.uuid4()),
        },
        "message_attachments": {"message": str(uuid.uuid4())},
        "notification_deliveries": {},
    }[table]
    return {**base, **extras}


def _exec(db_engine, statement: str, params: dict[str, Any]) -> None:
    with db_engine.begin() as conn:
        conn.exec_driver_sql("SET FOREIGN_KEY_CHECKS=0")
        try:
            conn.execute(text(statement), params)
        finally:
            conn.exec_driver_sql("SET FOREIGN_KEY_CHECKS=1")


def _insert(db_engine, table: str, value_expression: str, legal: str) -> dict[str, Any]:
    _, _, sql = TABLES[table]
    row = _row()
    _exec(db_engine, sql.format(value=value_expression), _params(table, row, legal))
    return row


def _stored(db_engine, table: str, column: str, row_id: str) -> str:
    with db_engine.connect() as conn:
        return conn.execute(
            text(
                f"SELECT HEX({column}) FROM {table} "
                "WHERE id = UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": row_id},
        ).scalar_one()


def _check_names(db_engine, table: str) -> set[str]:
    with db_engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT constraint_name FROM information_schema.table_constraints "
                "WHERE constraint_schema = DATABASE() AND table_name = :table "
                "AND constraint_type = 'CHECK'"
            ),
            {"table": table},
        ).scalars()
        return set(rows)


@pytest.mark.parametrize("table", CASES)
@pytest.mark.parametrize("name,expression", list(BAD_EXPRESSIONS.items()))
def test_raw_insert_rejects_non_canonical_status(
    db_engine, clean_tables, table: str, name: str, expression: str
):
    constraint, _, _ = TABLES[table]
    with pytest.raises(DBAPIError) as caught:
        _insert(db_engine, table, expression, LEGAL[table])
    err = caught.value.orig
    assert err.args[0] == 3819, (table, name, err)
    assert constraint in str(err), (table, name, err)


@pytest.mark.parametrize("table", CASES)
def test_legal_status_still_accepted(db_engine, clean_tables, table: str):
    _, column, _ = TABLES[table]
    legal = LEGAL[table]
    row = _insert(db_engine, table, f"'{legal}'", legal)
    assert _stored(db_engine, table, column, row["id"]) == legal.encode().hex().upper()


@pytest.mark.parametrize("table", CASES)
def test_raw_update_rejects_upper_and_keeps_bytes(db_engine, clean_tables, table: str):
    constraint, column, _ = TABLES[table]
    legal = LEGAL[table]
    row = _insert(db_engine, table, f"'{legal}'", legal)
    with pytest.raises(DBAPIError) as caught:
        _exec(
            db_engine,
            f"UPDATE {table} SET {column}=UPPER(:v) "
            "WHERE id = UNHEX(REPLACE(:id,'-',''))",
            {"v": legal, "id": row["id"]},
        )
    err = caught.value.orig
    assert err.args[0] == 3819, (table, err)
    assert constraint in str(err), (table, err)
    assert _stored(db_engine, table, column, row["id"]) == legal.encode().hex().upper()


@pytest.mark.parametrize("table", CASES)
def test_sibling_checks_survive_the_swap(db_engine, migrated, table: str):
    constraint, _, _ = TABLES[table]
    names = _check_names(db_engine, table)
    assert constraint in names
    assert set(SIBLINGS[table]) <= names, sorted(set(SIBLINGS[table]) - names)


def test_failed_error_sibling_still_enforced(db_engine, clean_tables):
    # failed 必须带 error_code：证明同表复合 CHECK 没被本次 DROP+ADD 抹掉。
    with pytest.raises(DBAPIError) as caught:
        _insert(db_engine, "message_attachments", "'failed'", "failed")
    err = caught.value.orig
    assert err.args[0] == 3819, err
    assert "chk_message_attachments_failed_error" in str(err), err


def test_lease_sibling_still_enforced(db_engine, clean_tables):
    # lease_until 只允许非空于 processing：证明 lease 复合 CHECK 仍在。
    sql = (
        "INSERT INTO notification_deliveries (tenant_id,id,created_at,updated_at,"
        "version,kind,channel,recipient_masked,template_key,payload_expires_at,status,"
        "attempt_count,lease_generation,retryable,lease_until) VALUES "
        "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
        "'member_invitation','email','+15550000000','g6p0-lease',:now,'pending',0,0,0,:now)"
    )
    with pytest.raises(DBAPIError) as caught:
        _exec(db_engine, sql, _params("notification_deliveries", _row(), "pending"))
    err = caught.value.orig
    assert err.args[0] == 3819, err
    assert "chk_notification_deliveries_lease" in str(err), err
