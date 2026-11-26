"""G6-3c：审计/身份/授权九列枚举必须字节精确。

覆盖 `audit_logs.actor_type`/`.result`、`platform_audit_logs.actor_type`/`.result`、
`auth_challenges.audience`、`organizations.kind`、`platform_memberships.status`、
`resource_grants.subject_type`、`idempotency_records.actor_type`：旧 CHECK 用默认
`utf8mb4_0900_ai_ci` 的 `IN (...)`，大小写不敏感，raw 写入 `'API_KEY'` 能落库，
随后在响应 `Literal`（`AuditActorType`/`AuditResult`/`kind`/`subject_type`）反序列化
500，或让审计/授权按大小写判错。

口径说明：`utf8mb4_0900_ai_ci` 是 **NO PAD**，尾空格变体在 legacy `IN` 下本来就
不相等、原本就被拒，所以 `trailing_space` 那组只作不变量（收紧前后都拒），**不具
判别力**；真正的缺口是大写/混合大小写。

断言：mysql 3819 + 命中目标约束名；合法值仍过且字节不变；允许值集合不变；CHECK
子句已是 `CAST(... AS BINARY)` 形态（不含 TRIM/LOWER 归一化）；同表兄弟 CHECK
仍在——尤其 `chk_auth_challenges_purpose`/`chk_auth_challenges_status` 属 3e 内部批，
本批**不得**被收紧。
"""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

CASES: dict[str, tuple[str, str, str, str, tuple[str, ...]]] = {
    # case id: (table, constraint, column, legal, allowed values)
    "audit_logs.actor_type": (
        "audit_logs",
        "chk_audit_logs_actor_type",
        "actor_type",
        "api_key",
        ("member", "api_key", "system"),
    ),
    "audit_logs.result": (
        "audit_logs",
        "chk_audit_logs_result",
        "result",
        "failure",
        ("success", "failure"),
    ),
    "platform_audit_logs.actor_type": (
        "platform_audit_logs",
        "chk_platform_audit_logs_actor_type",
        "actor_type",
        "platform_member",
        ("platform_member", "system"),
    ),
    "platform_audit_logs.result": (
        "platform_audit_logs",
        "chk_platform_audit_logs_result",
        "result",
        "failure",
        ("success", "failure"),
    ),
    "auth_challenges.audience": (
        "auth_challenges",
        "chk_auth_challenges_audience",
        "audience",
        "platform",
        ("platform", "tenant"),
    ),
    "organizations.kind": (
        "organizations",
        "chk_organizations_kind",
        "kind",
        "department",
        ("department", "agency"),
    ),
    "platform_memberships.status": (
        "platform_memberships",
        "chk_platform_memberships_status",
        "status",
        "active",
        ("active", "disabled"),
    ),
    "resource_grants.subject_type": (
        "resource_grants",
        "chk_resource_grants_subject",
        "subject_type",
        "organization",
        ("member", "organization"),
    ),
    "idempotency_records.actor_type": (
        "idempotency_records",
        "chk_idempotency_records_actor_type",
        "actor_type",
        "visitor_tab",
        ("member", "api_key", "visitor_tab"),
    ),
}

# 模板里 {value} 是目标列；同一张表两列时另一列写死合法值。
SQL: dict[str, str] = {
    "audit_logs.actor_type": (
        "INSERT INTO audit_logs (tenant_id,id,created_at,actor_id,actor_type,action,"
        "resource_type,result,trace_id) VALUES "
        "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,"
        "UNHEX(REPLACE(:member,'-','')),{value},'g6b3c','connection','success',:token)"
    ),
    "audit_logs.result": (
        "INSERT INTO audit_logs (tenant_id,id,created_at,actor_id,actor_type,action,"
        "resource_type,result,trace_id) VALUES "
        "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,"
        "UNHEX(REPLACE(:member,'-','')),'member','g6b3c','connection',{value},:token)"
    ),
    "platform_audit_logs.actor_type": (
        "INSERT INTO platform_audit_logs (id,created_at,actor_type,action,resource_type,"
        "result,trace_id,redacted_metadata) VALUES "
        "(UNHEX(REPLACE(:id,'-','')),:now,{value},'g6b3c','tenant','success',:token,"
        "JSON_OBJECT())"
    ),
    "platform_audit_logs.result": (
        "INSERT INTO platform_audit_logs (id,created_at,actor_type,action,resource_type,"
        "result,trace_id,redacted_metadata) VALUES "
        "(UNHEX(REPLACE(:id,'-','')),:now,'system','g6b3c','tenant',{value},:token,"
        "JSON_OBJECT())"
    ),
    "auth_challenges.audience": (
        "INSERT INTO auth_challenges (user_id,audience,subject_id,challenge_hash,"
        "purpose,status,attempts,expires_at,id,created_at,updated_at,version) VALUES "
        "(UNHEX(REPLACE(:member,'-','')),{value},UNHEX(REPLACE(:subject,'-','')),:token,"
        "'login','pending',0,:expires,UNHEX(REPLACE(:id,'-','')),:now,:now,1)"
    ),
    "organizations.kind": (
        "INSERT INTO organizations (name,kind,enabled,tenant_id,id,created_at,"
        "updated_at,version) VALUES "
        "(:name,{value},1,UNHEX(REPLACE(:tenant,'-','')),"
        "UNHEX(REPLACE(:id,'-','')),:now,:now,1)"
    ),
    "platform_memberships.status": (
        "INSERT INTO platform_memberships (user_id,display_name,status,authz_version,id,"
        "created_at,updated_at,version) VALUES "
        "(UNHEX(REPLACE(:member,'-','')),:name,{value},1,UNHEX(REPLACE(:id,'-','')),"
        ":now,:now,1)"
    ),
    "resource_grants.subject_type": (
        "INSERT INTO resource_grants (subject_type,subject_id,resource_type,resource_id,"
        "actions,tenant_id,id,created_at,updated_at,version) VALUES "
        "({value},UNHEX(REPLACE(:subject,'-','')),'connection',"
        "UNHEX(REPLACE(:rid,'-','')),JSON_ARRAY(),UNHEX(REPLACE(:tenant,'-','')),"
        "UNHEX(REPLACE(:id,'-','')),:now,:now,1)"
    ),
    "idempotency_records.actor_type": (
        "INSERT INTO idempotency_records (actor_type,actor_id,operation,`key`,request_hash,"
        "expires_at,tenant_id,id,created_at,updated_at,version) VALUES "
        "({value},UNHEX(REPLACE(:member,'-','')),'g6b3c',:key,:token,:expires,"
        "UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1)"
    ),
}

BAD_EXPRESSIONS = {
    "upper": "UPPER(:v)",
    "mixed_case": "CONCAT(UPPER(SUBSTR(:v,1,1)), SUBSTR(:v,2))",
    "trailing_space": "CONCAT(:v,' ')",
}

SIBLINGS: dict[str, tuple[str, ...]] = {
    "audit_logs": (),
    "platform_audit_logs": (),
    "auth_challenges": (
        "chk_auth_challenges_purpose",
        "chk_auth_challenges_status",
    ),
    "organizations": (),
    "platform_memberships": (),
    "resource_grants": (),
    "idempotency_records": (),
}

# 3e 内部批的列：3c 当时不得收紧（必须仍是 legacy `IN`）。
# 3e（revision e5b9c3a7d2f4）合入后这两条已按计划收紧，本文件随之改为「已收紧」断言；
# 逐列值域与「大小写变体被拒」的完整覆盖在 test_b3e_auth_inbox_bytes.py。
FOLLOWUP_BATCH_NOW_EXACT = (
    "chk_auth_challenges_purpose",
    "chk_auth_challenges_status",
)

PARAMS = tuple(pytest.param(case, id=case) for case in CASES)


def _row() -> dict[str, Any]:
    return {"tenant": str(uuid.uuid4()), "id": str(uuid.uuid4())}


def _params(case: str, row: dict[str, Any], value: str) -> dict[str, Any]:
    stamp = datetime.now(UTC).replace(tzinfo=None)
    return {
        **row,
        "v": value,
        "now": stamp,
        "expires": stamp + timedelta(hours=1),
        "member": str(uuid.uuid4()),
        "subject": str(uuid.uuid4()),
        "rid": str(uuid.uuid4()),
        "token": uuid.uuid4().hex + uuid.uuid4().hex,
        "key": uuid.uuid4().hex,
        "name": f"g6b3c-{uuid.uuid4().hex[:12]}",
    }


def _exec(db_engine, statement: str, params: dict[str, Any]) -> None:
    with db_engine.begin() as conn:
        conn.exec_driver_sql("SET FOREIGN_KEY_CHECKS=0")
        try:
            conn.execute(text(statement), params)
        finally:
            conn.exec_driver_sql("SET FOREIGN_KEY_CHECKS=1")


def _insert(
    db_engine, case: str, value_expression: str, value: str
) -> dict[str, Any]:
    row = _row()
    _exec(
        db_engine,
        SQL[case].format(value=value_expression),
        _params(case, row, value),
    )
    return row


def _insert_value(db_engine, case: str, value: str) -> dict[str, Any]:
    return _insert(db_engine, case, f"'{value}'", value)


def _stored(db_engine, table: str, column: str, row_id: str) -> str:
    with db_engine.connect() as conn:
        return conn.execute(
            text(
                f"SELECT HEX({column}) FROM {table} "
                "WHERE id = UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": row_id},
        ).scalar_one()


def _check_rows(db_engine) -> dict[str, str]:
    with db_engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT constraint_name, check_clause "
                "FROM information_schema.check_constraints "
                "WHERE constraint_schema = DATABASE()"
            )
        ).all()
    return {name: clause for name, clause in rows}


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
def test_raw_insert_rejects_non_canonical_value(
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
    row = _insert_value(db_engine, case, legal)
    assert _stored(db_engine, table, column, row["id"]) == legal.encode().hex().upper()


@pytest.mark.parametrize("case", PARAMS)
def test_allowed_values_are_accepted(db_engine, clean_tables, case: str):
    table, _, column, _, values = CASES[case]
    for value in values:
        row = _insert_value(db_engine, case, value)
        assert _stored(db_engine, table, column, row["id"]) == value.encode().hex().upper()


@pytest.mark.parametrize("case", PARAMS)
def test_raw_update_rejects_upper_and_keeps_bytes(db_engine, clean_tables, case: str):
    table, constraint, column, legal, _ = CASES[case]
    row = _insert_value(db_engine, case, legal)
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


@pytest.mark.parametrize("case", PARAMS)
def test_check_clause_is_byte_exact_and_value_set_unchanged(db_engine, migrated, case: str):
    _, constraint, _, _, values = CASES[case]
    clauses = _check_rows(db_engine)
    assert constraint in clauses, (case, sorted(clauses))
    clause = clauses[constraint].lower()
    # 比较方式改成字节：CAST(col AS CHAR CHARSET binary)，不允许归一化函数。
    assert "charset binary" in clause, (case, clause)
    assert "trim(" not in clause and "lower(" not in clause, (case, clause)
    # 值集不增删：从子句里解析出的字面量集合必须与允许值集合逐一相等。
    found = re.findall(r"_utf8mb4\\'([^'\\]+)\\'", clause)
    assert sorted(found) == sorted(values), (case, found, clause)
    # 每列一次 CAST + 每个值一次 CAST，没有额外比较分支。
    assert clause.count("cast(") == len(values) + 1, (case, clause)


def test_followup_batch_columns_are_now_byte_exact(db_engine, migrated):
    # 3e 已收紧 auth_challenges.purpose/status：这里反向守住「本批之后它们确实收紧了」。
    clauses = _check_rows(db_engine)
    for name in FOLLOWUP_BATCH_NOW_EXACT:
        assert name in clauses, (name, sorted(clauses))
        clause = clauses[name].lower()
        assert "charset binary" in clause, (name, clause)
        assert "trim(" not in clause and "lower(" not in clause, (name, clause)


def test_followup_batch_raw_upper_is_now_rejected(db_engine, clean_tables):
    # 3e 收紧后 'LOGIN' 必须 3819；3c 当时这条是「可写入」的正向断言。
    statement = SQL["auth_challenges.audience"].format(value="'platform'").replace(
        "'login'", "'LOGIN'"
    )
    with pytest.raises(DBAPIError) as caught:
        _exec(db_engine, statement, _params("auth_challenges", _row(), "platform"))
    err = caught.value.orig
    assert err.args[0] == 3819, err
    assert "chk_auth_challenges_purpose" in str(err), err
