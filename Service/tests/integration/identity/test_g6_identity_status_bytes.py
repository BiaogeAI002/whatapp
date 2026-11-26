"""G6-T1：tenants.status / memberships.status 必须字节精确。

两列既是出参输入也被服务层做 Python 比较，raw 大写/空白变体必须被 CHECK 拒绝
（3819），拒绝后字节不变；合法值仍通过。FK 关闭只为免造父行；连接是池化的，关闭状态必须在同一连接
的 finally 恢复。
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


def _tenant_sql(column: str | None, expression: str | None) -> str:
    status = expression if column == "status" else ":status"
    return (
        "INSERT INTO tenants (id,created_at,updated_at,version,code,name,status,timezone)"
        " VALUES (UNHEX(REPLACE(:id,'-','')),:now,:now,1,:code,:name,"
        f"{status},'UTC')"
    )


def _tenant_params(row: dict[str, Any]) -> dict[str, Any]:
    return {**row, "code": f"t-{uuid.uuid4().hex[:8]}", "name": "G6 tenant"}


def _membership_sql(column: str | None, expression: str | None) -> str:
    status = expression if column == "status" else ":status"
    return (
        "INSERT INTO memberships (tenant_id,id,created_at,updated_at,version,user_id,"
        "login_name,display_name,status,authz_version) VALUES "
        "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
        "UNHEX(REPLACE(:user,'-','')),:login,:display,"
        f"{status},1)"
    )


def _membership_params(row: dict[str, Any]) -> dict[str, Any]:
    suffix = uuid.uuid4().hex[:8]
    return {**row, "user": str(uuid.uuid4()), "login": f"m-{suffix}", "display": "G6 member"}


TABLES: tuple[tuple[str, str, str, Callable[..., str], Callable[..., dict]], ...] = (
    ("tenants", "active", "chk_tenants_status", _tenant_sql, _tenant_params),
    ("memberships", "active", "chk_memberships_status", _membership_sql, _membership_params),
)

CASES = tuple(
    pytest.param(table, legal, constraint, sql, params, id=table)
    for table, legal, constraint, sql, params in TABLES
)


def _exec(db_engine, statement: str, params: dict[str, Any]) -> None:
    """FK 关闭只对本连接生效；连接来自池，成功与失败都必须恢复原值。"""
    with db_engine.begin() as conn:
        conn.exec_driver_sql("SET FOREIGN_KEY_CHECKS=0")
        try:
            conn.execute(text(statement), params)
        finally:
            conn.exec_driver_sql("SET FOREIGN_KEY_CHECKS=1")


def _stored(db_engine, table: str, row_id: str) -> str:
    with db_engine.connect() as conn:
        return conn.execute(
            text(f"SELECT HEX(status) FROM {table} WHERE id = UNHEX(REPLACE(:id,'-',''))"),
            {"id": row_id},
        ).scalar_one()


@pytest.mark.parametrize("table,legal,constraint,sql,params", CASES)
@pytest.mark.parametrize("name,expression", list(BAD_EXPRESSIONS.items()))
def test_raw_insert_rejects_non_canonical_bytes(
    db_engine, clean_tables, table, legal, constraint, sql, params, name, expression
):
    row = _ids()
    with pytest.raises(DBAPIError) as caught:
        _exec(db_engine, sql("status", expression), {**params(row), "status": legal, "v": legal})
    err = caught.value.orig
    assert err.args[0] == 3819, (table, name, err)
    assert constraint in str(err), (table, name, err)


@pytest.mark.parametrize("table,legal,constraint,sql,params", CASES)
@pytest.mark.parametrize("name,expression", list(BAD_EXPRESSIONS.items()))
def test_raw_update_rejects_non_canonical_bytes(
    db_engine, clean_tables, table, legal, constraint, sql, params, name, expression
):
    row = _ids()
    _exec(db_engine, sql(None, None), {**params(row), "status": legal})
    with pytest.raises(DBAPIError) as caught:
        _exec(
            db_engine,
            f"UPDATE {table} SET status = {expression} "
            "WHERE id = UNHEX(REPLACE(:id,'-',''))",
            {"id": row["id"], "v": legal},
        )
    err = caught.value.orig
    assert err.args[0] == 3819, (table, name, err)
    assert constraint in str(err), (table, name, err)
    assert _stored(db_engine, table, row["id"]) == legal.encode().hex().upper()


@pytest.mark.parametrize("table,legal,constraint,sql,params", CASES)
def test_legal_values_still_accepted(
    db_engine, clean_tables, table, legal, constraint, sql, params
):
    row = _ids()
    _exec(db_engine, sql(None, None), {**params(row), "status": legal})
    assert _stored(db_engine, table, row["id"]) == legal.encode().hex().upper()
