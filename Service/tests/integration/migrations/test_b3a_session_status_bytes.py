"""G6-3a：会话/密钥/作业八列状态必须字节精确。

覆盖 `job_runs.status`/`initiator_type`、`platform_job_runs.status`/
`initiator_type`、`api_keys.status`、`auth_sessions.status`、
`platform_sessions.status`、`support_sessions.status`：旧 CHECK 用默认
`utf8mb4_0900_ai_ci` 的 `IN (...)`，大小写不敏感，raw 写入 `'ACTIVE'` 能落库，
随后响应 `Literal` 反序列化 500 或状态机判错。

口径：该 collation 是 **NO PAD**，尾空格变体在 legacy `IN` 下本来就不相等、原本
就被拒，所以尾空格用例只作不变量（收紧前后都拒），**不具判别力**；真正的缺口是
大写/混合大小写。

断言：mysql 3819 + 命中目标约束名；合法值仍过且字节不变；同表其它 CHECK 仍在
（`chk_platform_job_runs_cancel_request_pair`、`chk_auth_sessions_access_mode`）。
坏值基准都取短值，避免列宽截断（`VARCHAR(12)` 对 `'failed '` 放得下）；尾空格
用例只作不变量，不作为缺口证据。
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

CASES: dict[str, tuple[str, str, str, str, tuple[str, ...]]] = {
    # case id: (table, constraint, column, legal, allowed values)
    "job_runs.status": (
        "job_runs",
        "chk_job_runs_status",
        "status",
        "failed",
        ("pending", "running", "retrying", "succeeded", "failed", "cancelled"),
    ),
    "job_runs.initiator_type": (
        "job_runs",
        "chk_job_runs_initiator",
        "initiator_type",
        "member",
        ("member", "api_key", "system"),
    ),
    "platform_job_runs.status": (
        "platform_job_runs",
        "chk_platform_job_runs_status",
        "status",
        "failed",
        ("pending", "running", "retrying", "succeeded", "failed", "cancelled"),
    ),
    "platform_job_runs.initiator_type": (
        "platform_job_runs",
        "chk_platform_job_runs_initiator",
        "initiator_type",
        "system",
        ("platform_member", "system"),
    ),
    "api_keys.status": (
        "api_keys",
        "chk_api_keys_status",
        "status",
        "active",
        ("active", "revoked", "expired"),
    ),
    "auth_sessions.status": (
        "auth_sessions",
        "chk_auth_sessions_status",
        "status",
        "active",
        ("active", "revoked", "expired"),
    ),
    "platform_sessions.status": (
        "platform_sessions",
        "chk_platform_sessions_status",
        "status",
        "active",
        ("active", "revoked", "expired"),
    ),
    "support_sessions.status": (
        "support_sessions",
        "chk_support_sessions_status",
        "status",
        "active",
        ("active", "revoked", "expired"),
    ),
}

# 模板里 {value} 是目标列；同一张表两列时另一列写死合法值。
SQL: dict[str, str] = {
    "job_runs.status": (
        "INSERT INTO job_runs (tenant_id,id,created_at,updated_at,version,kind,"
        "resource_type,resource_id,initiator_type,initiator_id,"
        "expected_resource_version,processed,succeeded,failed,status,attempt,"
        "lease_generation) VALUES "
        "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
        "'g6b3a','connection',UNHEX(REPLACE(:rid,'-','')),'member',"
        "UNHEX(REPLACE(:rid,'-','')),1,0,0,0,{value},1,0)"
    ),
    "job_runs.initiator_type": (
        "INSERT INTO job_runs (tenant_id,id,created_at,updated_at,version,kind,"
        "resource_type,resource_id,initiator_type,initiator_id,"
        "expected_resource_version,processed,succeeded,failed,status,attempt,"
        "lease_generation) VALUES "
        "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
        "'g6b3a','connection',UNHEX(REPLACE(:rid,'-','')),{value},"
        "UNHEX(REPLACE(:rid,'-','')),1,0,0,0,'failed',1,0)"
    ),
    "platform_job_runs.status": (
        "INSERT INTO platform_job_runs (id,created_at,updated_at,version,kind,"
        "resource_type,resource_id,initiator_type,initiator_id,"
        "expected_resource_version,processed,succeeded,failed,status,attempt,"
        "lease_generation) VALUES "
        "(UNHEX(REPLACE(:id,'-','')),:now,:now,1,'g6b3a','platform_job',"
        "UNHEX(REPLACE(:rid,'-','')),'system',UNHEX(REPLACE(:rid,'-','')),1,0,0,0,"
        "{value},1,0)"
    ),
    "platform_job_runs.initiator_type": (
        "INSERT INTO platform_job_runs (id,created_at,updated_at,version,kind,"
        "resource_type,resource_id,initiator_type,initiator_id,"
        "expected_resource_version,processed,succeeded,failed,status,attempt,"
        "lease_generation) VALUES "
        "(UNHEX(REPLACE(:id,'-','')),:now,:now,1,'g6b3a','platform_job',"
        "UNHEX(REPLACE(:rid,'-','')),{value},UNHEX(REPLACE(:rid,'-','')),1,0,0,0,"
        "'failed',1,0)"
    ),
    "api_keys.status": (
        "INSERT INTO api_keys (tenant_id,id,created_at,updated_at,version,name,"
        "prefix,secret_hash,scopes,resource_scope,status,created_by) VALUES "
        "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
        "'g6b3a',:prefix,:token,'[]','{{}}',{value},UNHEX(REPLACE(:member,'-','')))"
    ),
    "auth_sessions.status": (
        "INSERT INTO auth_sessions (tenant_id,id,created_at,updated_at,version,"
        "user_id,membership_id,token_hash,status,expires_at,last_seen_at,"
        "authz_version,access_mode,mfa_verified) VALUES "
        "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
        "UNHEX(REPLACE(:member,'-','')),UNHEX(REPLACE(:member,'-','')),:token,"
        "{value},:expires,:now,1,'normal',1)"
    ),
    "platform_sessions.status": (
        "INSERT INTO platform_sessions (id,created_at,updated_at,version,"
        "platform_membership_id,token_hash,status,expires_at,last_seen_at,"
        "authz_version) VALUES "
        "(UNHEX(REPLACE(:id,'-','')),:now,:now,1,UNHEX(REPLACE(:member,'-','')),"
        ":token,{value},:expires,:now,1)"
    ),
    "support_sessions.status": (
        "INSERT INTO support_sessions (tenant_id,id,created_at,updated_at,version,"
        "grant_id,platform_session_id,token_hash,status,expires_at) VALUES "
        "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
        "UNHEX(REPLACE(:grant,'-','')),UNHEX(REPLACE(:pss,'-','')),:token,{value},"
        ":expires)"
    ),
}

BAD_EXPRESSIONS = {
    "upper": "UPPER(:v)",
    "mixed_case": "CONCAT(UPPER(SUBSTR(:v,1,1)), SUBSTR(:v,2))",
    "trailing_space": "CONCAT(:v,' ')",
}

SIBLINGS = {
    "job_runs": (),
    "platform_job_runs": ("chk_platform_job_runs_cancel_request_pair",),
    "api_keys": (),
    "auth_sessions": ("chk_auth_sessions_access_mode",),
    "platform_sessions": (),
    "support_sessions": (),
}

PARAMS = tuple(pytest.param(case, id=case) for case in CASES)


def _row() -> dict[str, Any]:
    return {"tenant": str(uuid.uuid4()), "id": str(uuid.uuid4())}


def _params(table: str, row: dict[str, Any], legal: str) -> dict[str, Any]:
    stamp = datetime.now(UTC).replace(tzinfo=None)
    base = {
        **row,
        "now": stamp,
        "expires": stamp + timedelta(hours=1),
        "v": legal,
        "rid": str(uuid.uuid4()),
        "member": str(uuid.uuid4()),
        "grant": str(uuid.uuid4()),
        "pss": str(uuid.uuid4()),
        "token": uuid.uuid4().hex + uuid.uuid4().hex,
        "prefix": uuid.uuid4().hex[:20],
    }
    return base


def _exec(db_engine, statement: str, params: dict[str, Any]) -> None:
    with db_engine.begin() as conn:
        conn.exec_driver_sql("SET FOREIGN_KEY_CHECKS=0")
        try:
            conn.execute(text(statement), params)
        finally:
            conn.exec_driver_sql("SET FOREIGN_KEY_CHECKS=1")


def _insert(db_engine, case: str, value_expression: str, legal: str) -> dict[str, Any]:
    table = CASES[case][0]
    row = _row()
    _exec(db_engine, SQL[case].format(value=value_expression), _params(table, row, legal))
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
        return set(
            conn.execute(
                text(
                    "SELECT constraint_name FROM information_schema.table_constraints "
                    "WHERE constraint_schema = DATABASE() AND table_name = :table "
                    "AND constraint_type = 'CHECK'"
                ),
                {"table": table},
            ).scalars()
        )


@pytest.mark.parametrize("case", PARAMS)
@pytest.mark.parametrize("name,expression", list(BAD_EXPRESSIONS.items()))
def test_raw_insert_rejects_non_canonical_status(
    db_engine, clean_tables, case: str, name: str, expression: str
):
    _, constraint, _, legal, _ = CASES[case]
    with pytest.raises(DBAPIError) as caught:
        _insert(db_engine, case, expression, legal)
    err = caught.value.orig
    assert err.args[0] == 3819, (case, name, err)
    assert constraint in str(err), (case, name, err)


@pytest.mark.parametrize("case", PARAMS)
def test_legal_value_still_accepted(db_engine, clean_tables, case: str):
    table, _, column, legal, _ = CASES[case]
    row = _insert(db_engine, case, f"'{legal}'", legal)
    assert _stored(db_engine, table, column, row["id"]) == legal.encode().hex().upper()


@pytest.mark.parametrize("case", PARAMS)
def test_allowed_values_are_accepted(db_engine, clean_tables, case: str):
    _, _, _, _, values = CASES[case]
    for value in values:
        assert _insert(db_engine, case, f"'{value}'", value)["id"]


@pytest.mark.parametrize("case", PARAMS)
def test_raw_update_rejects_upper_and_keeps_bytes(db_engine, clean_tables, case: str):
    table, constraint, column, legal, _ = CASES[case]
    row = _insert(db_engine, case, f"'{legal}'", legal)
    with pytest.raises(DBAPIError) as caught:
        _exec(
            db_engine,
            f"UPDATE {table} SET {column}=UPPER(:v) "
            "WHERE id = UNHEX(REPLACE(:id,'-',''))",
            {"v": legal, "id": row["id"]},
        )
    err = caught.value.orig
    assert err.args[0] == 3819, (case, err)
    assert constraint in str(err), (case, err)
    assert _stored(db_engine, table, column, row["id"]) == legal.encode().hex().upper()


@pytest.mark.parametrize("case", PARAMS)
def test_sibling_checks_survive_the_swap(db_engine, migrated, case: str):
    table, constraint, _, _, _ = CASES[case]
    names = _check_names(db_engine, table)
    assert constraint in names
    missing = set(SIBLINGS[table]) - names
    assert not missing, (case, sorted(missing))


def test_cancel_pair_sibling_still_enforced(db_engine, clean_tables):
    # cancel_requested_at/by 必须成对：证明同表复合 CHECK 没被本次 DROP+ADD 抹掉。
    statement = (
        "INSERT INTO platform_job_runs (id,created_at,updated_at,version,kind,"
        "resource_type,resource_id,initiator_type,initiator_id,"
        "expected_resource_version,processed,succeeded,failed,status,attempt,"
        "lease_generation,cancel_requested_at) VALUES "
        "(UNHEX(REPLACE(:id,'-','')),:now,:now,1,'g6b3a','platform_job',"
        "UNHEX(REPLACE(:rid,'-','')),'system',UNHEX(REPLACE(:rid,'-','')),1,0,0,0,"
        "'failed',1,0,:now)"
    )
    with pytest.raises(DBAPIError) as caught:
        _exec(db_engine, statement, _params("platform_job_runs", _row(), "failed"))
    err = caught.value.orig
    assert err.args[0] == 3819, err
    assert "chk_platform_job_runs_cancel_request_pair" in str(err), err


def test_access_mode_sibling_still_enforced(db_engine, clean_tables):
    # access_mode 非法值仍被拒：证明同表 CHECK 在。
    statement = SQL["auth_sessions.status"].format(value="'active'").replace(
        "'normal'", "'weird'"
    )
    with pytest.raises(DBAPIError) as caught:
        _exec(
            db_engine,
            statement,
            _params("auth_sessions", _row(), "active"),
        )
    err = caught.value.orig
    assert err.args[0] == 3819, err
    assert "chk_auth_sessions_access_mode" in str(err), err
