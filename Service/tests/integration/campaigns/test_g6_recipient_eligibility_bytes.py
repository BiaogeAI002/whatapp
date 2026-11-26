"""G6-T1：campaign_recipients.eligibility 必须字节精确。

raw 大写/尾空格/首空格/NUL/制表符 INSERT 与 UPDATE 都被 CHECK 拒绝（3819），
拒绝后行值不变；合法值仍通过。FK 关闭只为免造父行；连接是池化的，关闭状态必须在同一连接
的 finally 恢复。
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
    "trailing_space": "CONCAT(:v, ' ')",
    "leading_space": "CONCAT(' ', :v)",
    "nul": "CONCAT(:v, CHAR(0))",
    "tab": "CONCAT(:v, CHAR(9))",
}


def _row() -> dict[str, Any]:
    return {
        "tenant": str(uuid.uuid4()),
        "id": str(uuid.uuid4()),
        "campaign": str(uuid.uuid4()),
        "contact": str(uuid.uuid4()),
        "now": datetime.now(UTC).replace(tzinfo=None),
    }


def _insert_sql(expression: str | None) -> str:
    eligibility = expression or ":eligibility"
    return (
        "INSERT INTO campaign_recipients (tenant_id,id,created_at,updated_at,version,"
        "campaign_id,contact_id,step,eligibility,variable_snapshot,rendered_hash) VALUES "
        "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
        "UNHEX(REPLACE(:campaign,'-','')),UNHEX(REPLACE(:contact,'-','')),1,"
        f"{eligibility},'{{}}','x')"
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
                "SELECT HEX(eligibility) FROM campaign_recipients "
                "WHERE id = UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": row_id},
        ).scalar_one()


@pytest.mark.parametrize("name,expression", list(BAD_EXPRESSIONS.items()))
def test_raw_insert_rejects_non_canonical_bytes(db_engine, clean_tables, name, expression):
    row = _row()
    with pytest.raises(DBAPIError) as caught:
        _exec(
            db_engine,
            _insert_sql(expression),
            {**row, "eligibility": "eligible", "v": "eligible"},
        )
    err = caught.value.orig
    assert err.args[0] == 3819, (name, err)
    assert "chk_campaign_recipients_eligibility" in str(err), (name, err)


@pytest.mark.parametrize("name,expression", list(BAD_EXPRESSIONS.items()))
def test_raw_update_rejects_non_canonical_bytes(db_engine, clean_tables, name, expression):
    row = _row()
    _exec(db_engine, _insert_sql(None), {**row, "eligibility": "eligible"})
    with pytest.raises(DBAPIError) as caught:
        _exec(
            db_engine,
            f"UPDATE campaign_recipients SET eligibility = {expression} "
            "WHERE id = UNHEX(REPLACE(:id,'-',''))",
            {"id": row["id"], "v": "eligible"},
        )
    err = caught.value.orig
    assert err.args[0] == 3819, (name, err)
    assert "chk_campaign_recipients_eligibility" in str(err), (name, err)
    assert _stored(db_engine, row["id"]) == b"eligible".hex().upper()


def test_legal_values_still_accepted(db_engine, clean_tables):
    for legal in ("eligible", "suppressed", "pending"):
        row = _row()
        _exec(db_engine, _insert_sql(None), {**row, "eligibility": legal})
        assert _stored(db_engine, row["id"]) == legal.encode().hex().upper()
