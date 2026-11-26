"""G6-T1：message_attachments.media_type / message_receipts.status 字节精确。

raw 写入大写/尾空格/首空格/NUL/制表符必须被 CHECK 拒绝（MySQL 3819），拒绝后
行值不变；合法值仍通过。3819 在 SQLAlchemy 映射为 OperationalError，故断言用
DBAPIError + errno + 约束名。FK 关闭只为免造父行，坏值拦截必须来自 CHECK。
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

BAD_EXPRESSIONS = {
    "upper": "UPPER(:v)",
    "trailing_space": "CONCAT(:v, ' ')",
    "leading_space": "CONCAT(' ', :v)",
    "nul": "CONCAT(:v, CHAR(0))",
    "tab": "CONCAT(:v, CHAR(9))",
}


def _ids() -> dict[str, Any]:
    return {
        "tenant": str(uuid.uuid4()),
        "id": str(uuid.uuid4()),
        "now": datetime.now(UTC).replace(tzinfo=None),
    }


def _attachment_sql(column: str | None, expression: str | None) -> str:
    media = expression if column == "media_type" else ":media_type"
    return (
        "INSERT INTO message_attachments (tenant_id,id,created_at,updated_at,version,"
        "message_id,media_type,status,fetch_attempt,scan_attempt,lease_generation) VALUES "
        "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
        "UNHEX(REPLACE(:message,'-','')),"
        f"{media},'pending_fetch',0,0,0)"
    )


def _attachment_params(row: dict[str, Any]) -> dict[str, Any]:
    return {**row, "message": str(uuid.uuid4()), "media_type": "image"}


def _receipt_sql(column: str | None, expression: str | None) -> str:
    status = expression if column == "status" else ":status"
    return (
        "INSERT INTO message_receipts (tenant_id,id,created_at,updated_at,version,"
        "connection_id,provider_event_id,external_message_id,status,occurred_at) VALUES "
        "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
        "UNHEX(REPLACE(:connection,'-','')),:event,:external,"
        f"{status},:now)"
    )


def _receipt_params(row: dict[str, Any]) -> dict[str, Any]:
    return {
        **row,
        "connection": str(uuid.uuid4()),
        "event": f"evt-{uuid.uuid4().hex}",
        "external": f"ext-{uuid.uuid4().hex}",
        "status": "accepted",
    }


TABLES: tuple[tuple[str, str, str, str, Callable[..., str], Callable[..., dict]], ...] = (
    (
        "message_attachments",
        "media_type",
        "image",
        "chk_message_attachments_media_type",
        _attachment_sql,
        _attachment_params,
    ),
    (
        "message_receipts",
        "status",
        "accepted",
        "chk_message_receipts_status",
        _receipt_sql,
        _receipt_params,
    ),
)

CASES = tuple(
    pytest.param(table, column, legal, constraint, sql, params, id=table)
    for table, column, legal, constraint, sql, params in TABLES
)


def _exec(db_engine, statement: str, params: dict[str, Any]) -> None:
    """FK 关闭只对本连接生效；连接来自池，成功与失败都必须恢复原值。"""
    with db_engine.begin() as conn:
        conn.exec_driver_sql("SET FOREIGN_KEY_CHECKS=0")
        try:
            conn.execute(text(statement), params)
        finally:
            conn.exec_driver_sql("SET FOREIGN_KEY_CHECKS=1")


def _stored_hex(db_engine, table: str, column: str, row_id: str) -> str:
    with db_engine.connect() as conn:
        return conn.execute(
            text(
                f"SELECT HEX({column}) FROM {table} "
                "WHERE id = UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": row_id},
        ).scalar_one()


@pytest.mark.parametrize("table,column,legal,constraint,sql,params", CASES)
@pytest.mark.parametrize("name,expression", list(BAD_EXPRESSIONS.items()))
def test_raw_insert_rejects_non_canonical_bytes(
    db_engine, clean_tables, table, column, legal, constraint, sql, params, name, expression
):
    row = _ids()
    with pytest.raises(DBAPIError) as caught:
        _exec(db_engine, sql(column, expression), {**params(row), "v": legal})
    err = caught.value.orig
    assert err.args[0] == 3819, (table, name, err)
    assert constraint in str(err), (table, name, err)


@pytest.mark.parametrize("table,column,legal,constraint,sql,params", CASES)
@pytest.mark.parametrize("name,expression", list(BAD_EXPRESSIONS.items()))
def test_raw_update_rejects_non_canonical_bytes(
    db_engine, clean_tables, table, column, legal, constraint, sql, params, name, expression
):
    row = _ids()
    _exec(db_engine, sql(None, None), params(row))
    with pytest.raises(DBAPIError) as caught:
        _exec(
            db_engine,
            f"UPDATE {table} SET {column} = {expression} "
            "WHERE id = UNHEX(REPLACE(:id,'-',''))",
            {"id": row["id"], "v": legal},
        )
    err = caught.value.orig
    assert err.args[0] == 3819, (table, name, err)
    assert constraint in str(err), (table, name, err)
    assert _stored_hex(db_engine, table, column, row["id"]) == legal.encode().hex().upper()


@pytest.mark.parametrize("table,column,legal,constraint,sql,params", CASES)
def test_legal_values_still_accepted(
    db_engine, clean_tables, table, column, legal, constraint, sql, params
):
    row = _ids()
    _exec(db_engine, sql(None, None), params(row))
    assert _stored_hex(db_engine, table, column, row["id"]) == legal.encode().hex().upper()
