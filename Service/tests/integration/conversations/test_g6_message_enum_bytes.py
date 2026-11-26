"""G6-T1：messages.direction / kind 必须字节精确，raw 变体一律被 CHECK 拒绝。

覆盖六类「能绕过 ORM 的写法」中真正可能出现的五种：大写、尾随空格、首空格、
内嵌 NUL、制表符（非 ASCII 由 CAST AS BINARY 同源拒绝，消息两列没有现实同形字，
不单独造例）。每种都测 raw INSERT 与 raw UPDATE，并确认拒绝后行值未被改写。

FK 校验在测试内关闭：只为省掉父行，坏值拦截必须来自 CHECK（MySQL 3819），
若 CHECK 失效，这些 INSERT 会成功而不是报 FK 错——测试因此能区分两者。
注意 3819 在 SQLAlchemy 侧映射为 OperationalError（errno≥1000），不是 IntegrityError，
所以断言用 DBAPIError 兜底、再核 errno 与约束名。FK 关闭必须在同一连接的 finally
恢复：连接是池化的，泄漏会把「不校验外键」带给同进程后续用例。
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

CASES = (
    pytest.param("direction", "inbound", "chk_messages_direction", id="direction"),
    pytest.param("kind", "text", "chk_messages_kind", id="kind"),
)

BAD_EXPRESSIONS = {
    "upper": "UPPER(:v)",
    "trailing_space": "CONCAT(:v, ' ')",
    "leading_space": "CONCAT(' ', :v)",
    "nul": "CONCAT(:v, CHAR(0))",
    "tab": "CONCAT(:v, CHAR(9))",
}


def _row_ids() -> dict[str, Any]:
    now = datetime.now(UTC).replace(tzinfo=None)
    return {
        "tenant": str(uuid.uuid4()),
        "id": str(uuid.uuid4()),
        "conversation": str(uuid.uuid4()),
        "connection": str(uuid.uuid4()),
        "seq": 1,
        "now": now,
    }


def _insert_sql(column: str | None, expression: str | None) -> str:
    direction_sql = expression if column == "direction" else ":direction"
    kind_sql = expression if column == "kind" else ":kind"
    return (
        "INSERT INTO messages (tenant_id,id,created_at,updated_at,version,"
        "conversation_id,connection_id,seq,direction,kind,dispatch_generation,occurred_at)"
        " VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
        "UNHEX(REPLACE(:conversation,'-','')),UNHEX(REPLACE(:connection,'-','')),"
        f":seq,{direction_sql},{kind_sql},0,:now)"
    )


def _exec(db_engine, statement: str, params: dict[str, Any]) -> None:
    """FK 关闭只对本连接生效；连接来自池，成功与失败都必须恢复原值。"""
    with db_engine.begin() as conn:
        conn.exec_driver_sql("SET FOREIGN_KEY_CHECKS=0")
        try:
            conn.execute(text(statement), params)
        finally:
            conn.exec_driver_sql("SET FOREIGN_KEY_CHECKS=1")


def _stored(db_engine, row: dict[str, Any]) -> tuple[str, str]:
    with db_engine.connect() as conn:
        return tuple(
            conn.execute(
                text(
                    "SELECT HEX(direction), HEX(kind) FROM messages "
                    "WHERE id = UNHEX(REPLACE(:id,'-',''))"
                ),
                {"id": row["id"]},
            ).one()
        )


@pytest.mark.parametrize("column,legal,constraint", CASES)
@pytest.mark.parametrize("name,expression", list(BAD_EXPRESSIONS.items()))
def test_raw_insert_rejects_non_canonical_bytes(
    db_engine, clean_tables, column, legal, constraint, name, expression
):
    row = _row_ids()
    with pytest.raises(DBAPIError) as caught:
        _exec(
            db_engine,
            _insert_sql(column, expression),
            {**row, "direction": "inbound", "kind": "text", "v": legal},
        )
    err = caught.value.orig
    assert err.args[0] == 3819, (column, name, err)
    assert constraint in str(err), (column, name, err)


@pytest.mark.parametrize("column,legal,constraint", CASES)
@pytest.mark.parametrize("name,expression", list(BAD_EXPRESSIONS.items()))
def test_raw_update_rejects_non_canonical_bytes(
    db_engine, clean_tables, column, legal, constraint, name, expression
):
    row = _row_ids()
    _exec(
        db_engine,
        _insert_sql(None, None),
        {**row, "direction": "inbound", "kind": "text"},
    )
    with pytest.raises(DBAPIError) as caught:
        _exec(
            db_engine,
            f"UPDATE messages SET {column} = {expression} "
            "WHERE id = UNHEX(REPLACE(:id,'-',''))",
            {"id": row["id"], "v": legal},
        )
    err = caught.value.orig
    assert err.args[0] == 3819, (column, name, err)
    assert constraint in str(err), (column, name, err)
    # 拒绝后必须还是原规范值（HEX 大写字面），没有半写。
    assert _stored(db_engine, row) == (
        "696E626F756E64",  # inbound
        "74657874",  # text
    )


def test_legal_values_still_accepted(db_engine, clean_tables):
    for kind in ("text", "media", "template"):
        row = _row_ids()
        _exec(
            db_engine,
            _insert_sql(None, None),
            {**row, "direction": "inbound", "kind": kind},
        )
        assert _stored(db_engine, row)[1] == kind.encode().hex().upper()
