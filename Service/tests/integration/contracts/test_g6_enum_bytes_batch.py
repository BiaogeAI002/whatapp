"""G6 下一批：四个封闭枚举列必须字节精确。

覆盖 `contact_import_rows.disposition`、`visitor_conversations.status`、
`visitor_messages.sender_type`、`message_templates.approval`：这四列都是响应
DTO 的 Literal 输入，raw 大写变体在 `utf8mb4_0900_ai_ci` 下能过旧 CHECK，随后
读接口反序列化 500。断言 mysql 3819 + 约束名，且被拒后字节不变；合法值仍过。

四表都按 raw INSERT 造行，FK 关闭只为免造父行；连接是池化的，关闭状态必须在
同一连接的 finally 恢复。
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

BAD_EXPRESSIONS = {
    "upper": "UPPER(:v)",
    "mixed_case": "CONCAT(UPPER(SUBSTR(:v,1,1)), SUBSTR(:v,2))",
}

TABLES: dict[str, tuple[str, str, str]] = {
    # table: (constraint, column, insert 模板：{value} 由 SQL 表达式替换)
    "contact_import_rows": (
        "chk_contact_import_rows_disposition",
        "disposition",
        "INSERT INTO contact_import_rows (tenant_id,id,created_at,updated_at,"
        "version,import_id,`row_number`,variables,disposition,selected,error_codes) "
        "VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,"
        "1,UNHEX(REPLACE(:import,'-','')),1,'{{}}',{value},1,'[]')",
    ),
    "visitor_conversations": (
        "chk_visitor_conversations_status",
        "status",
        "INSERT INTO visitor_conversations (tenant_id,id,created_at,updated_at,"
        "version,visitor_session_id,status,last_message_seq) VALUES "
        "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
        "UNHEX(REPLACE(:session,'-','')),{value},0)",
    ),
    "visitor_messages": (
        "chk_visitor_messages_sender_type",
        "sender_type",
        "INSERT INTO visitor_messages (tenant_id,id,created_at,updated_at,version,"
        "conversation_id,sender_type,sender_id,client_message_id,seq,body,occurred_at)"
        " VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,"
        "1,UNHEX(REPLACE(:conversation,'-','')),{value},"
        "UNHEX(REPLACE(:sender,'-','')),UNHEX(REPLACE(:client,'-','')),1,'hi',:now)",
    ),
    "message_templates": (
        "chk_message_templates_approval",
        "approval",
        "INSERT INTO message_templates (tenant_id,id,created_at,updated_at,version,"
        "connection_id,name,locale,template_version,approval,body_schema) VALUES "
        "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
        "UNHEX(REPLACE(:connection,'-','')),:name,'en',1,{value},'{{}}')",
    ),
}

LEGAL = {
    "contact_import_rows": "valid",
    "visitor_conversations": "open",
    "visitor_messages": "visitor",
    "message_templates": "unverified",
}

CASES = tuple(pytest.param(name, id=name) for name in TABLES)


def _row() -> dict[str, Any]:
    return {"tenant": str(uuid.uuid4()), "id": str(uuid.uuid4())}


def _params(table: str, row: dict[str, Any], legal: str) -> dict[str, Any]:
    stamp = datetime.now(UTC).replace(tzinfo=None)
    base = {**row, "now": stamp, "v": legal}
    extras = {
        "contact_import_rows": {"import": str(uuid.uuid4())},
        "visitor_conversations": {"session": str(uuid.uuid4())},
        "visitor_messages": {
            "conversation": str(uuid.uuid4()),
            "sender": str(uuid.uuid4()),
            "client": str(uuid.uuid4()),
        },
        "message_templates": {
            "connection": str(uuid.uuid4()),
            "name": f"g6-{uuid.uuid4().hex[:8]}",
        },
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


@pytest.mark.parametrize("table", CASES)
@pytest.mark.parametrize("name,expression", list(BAD_EXPRESSIONS.items()))
def test_raw_insert_rejects_non_canonical_enum(
    db_engine, clean_tables, table: str, name: str, expression: str
):
    constraint, _, _ = TABLES[table]
    with pytest.raises(DBAPIError) as caught:
        _insert(db_engine, table, expression, LEGAL[table])
    err = caught.value.orig
    assert err.args[0] == 3819, (table, name, err)
    assert constraint in str(err), (table, name, err)


@pytest.mark.parametrize("table", CASES)
def test_legal_value_still_accepted(db_engine, clean_tables, table: str):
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
            f"UPDATE {table} SET {column} = UPPER(:v) "
            "WHERE id = UNHEX(REPLACE(:id,'-',''))",
            {"id": row["id"], "v": legal},
        )
    err = caught.value.orig
    assert err.args[0] == 3819, (table, err)
    assert constraint in str(err), (table, err)
    assert _stored(db_engine, table, column, row["id"]) == legal.encode().hex().upper()
