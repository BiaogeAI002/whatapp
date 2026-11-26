"""G6-T1：business_connections.status 必须字节精确（8 个连接状态）。

raw 大写/尾空格/首空格/NUL/制表符 INSERT 与 UPDATE 都被 CHECK 拒绝（3819），
拒绝后回读字节不变；合法值仍通过。FK 关闭只为免造父行；连接是池化的，关闭状态必须在同一连接
的 finally 恢复。
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

LEGAL = "active"
CONSTRAINT = "chk_business_connections_status"
BAD_EXPRESSIONS = {
    "upper": "UPPER(:v)",
    "trailing_space": "CONCAT(:v, ' ')",
    "leading_space": "CONCAT(' ', :v)",
    "nul": "CONCAT(:v, CHAR(0))",
    "tab": "CONCAT(:v, CHAR(9))",
}


def _row() -> dict[str, Any]:
    now = datetime.now(UTC).replace(tzinfo=None)
    return {
        "tenant": str(uuid.uuid4()),
        "id": str(uuid.uuid4()),
        "provider_config": str(uuid.uuid4()),
        "name": f"conn-{uuid.uuid4().hex[:8]}",
        "now": now,
    }


def _insert_sql(expression: str | None) -> str:
    status = expression or ":status"
    return (
        "INSERT INTO business_connections (tenant_id,id,created_at,updated_at,version,"
        "provider_config_id,provider,name,status) VALUES "
        "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
        "UNHEX(REPLACE(:provider_config,'-','')),'evolution',:name,"
        f"{status})"
    )


def _exec(db_engine, statement: str, params: dict[str, Any]) -> None:
    """FK 关闭只对本连接生效；连接来自池，成功与失败都必须恢复原值。"""
    with db_engine.begin() as conn:
        conn.exec_driver_sql("SET FOREIGN_KEY_CHECKS=0")
        try:
            conn.execute(text(statement), params)
        finally:
            conn.exec_driver_sql("SET FOREIGN_KEY_CHECKS=1")


def _stored(db_engine, row_id: str) -> str:
    with db_engine.connect() as conn:
        return conn.execute(
            text(
                "SELECT HEX(status) FROM business_connections "
                "WHERE id = UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": row_id},
        ).scalar_one()


@pytest.mark.parametrize("name,expression", list(BAD_EXPRESSIONS.items()))
def test_raw_insert_rejects_non_canonical_bytes(db_engine, clean_tables, name, expression):
    row = _row()
    with pytest.raises(DBAPIError) as caught:
        _exec(db_engine, _insert_sql(expression), {**row, "status": LEGAL, "v": LEGAL})
    err = caught.value.orig
    assert err.args[0] == 3819, (name, err)
    assert CONSTRAINT in str(err), (name, err)


@pytest.mark.parametrize("name,expression", list(BAD_EXPRESSIONS.items()))
def test_raw_update_rejects_non_canonical_bytes(db_engine, clean_tables, name, expression):
    row = _row()
    _exec(db_engine, _insert_sql(None), {**row, "status": LEGAL})
    with pytest.raises(DBAPIError) as caught:
        _exec(
            db_engine,
            f"UPDATE business_connections SET status = {expression} "
            "WHERE id = UNHEX(REPLACE(:id,'-',''))",
            {"id": row["id"], "v": LEGAL},
        )
    err = caught.value.orig
    assert err.args[0] == 3819, (name, err)
    assert CONSTRAINT in str(err), (name, err)
    assert _stored(db_engine, row["id"]) == LEGAL.encode().hex().upper()


def test_all_legal_states_still_accepted(db_engine, clean_tables):
    for legal in (
        "pending_authorization",
        "verifying",
        "active",
        "degraded",
        "disabled",
        "revoked",
        "error",
        "archived",
    ):
        row = _row()
        _exec(db_engine, _insert_sql(None), {**row, "status": legal})
        assert _stored(db_engine, row["id"]) == legal.encode().hex().upper()
