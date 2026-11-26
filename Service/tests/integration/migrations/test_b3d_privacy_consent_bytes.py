"""G6-3d：隐私/支持访问/额度/同意七列枚举必须字节精确。

覆盖 `privacy_requests.subject_type`/`.action`/`.decision`、
`support_access_requests.decision`、`quota_reservations.status`、
`consent_events.purpose`/`.action`：旧 CHECK 用默认 `utf8mb4_0900_ai_ci` 的
`IN (...)`，大小写不敏感，raw 写入 `'EXPORT'`、`'PENDING'` 能落库，随后在响应
`Literal`（`PrivacySubjectType`/`PrivacyAction`/`PrivacyDecision`/审批决策/同意对）
反序列化 500，或让额度状态机按大小写判错。

口径：`utf8mb4_0900_ai_ci` 是 **NO PAD**，尾空格变体在 legacy `IN` 下本来就不相等、
原本就被拒，所以 `trailing_space` 那组只作不变量（收紧前后都拒），**不具判别力**；
真正的缺口是大写/混合大小写。

断言：mysql 3819 + 命中目标约束名；合法值仍过且字节不变；允许值集合不变；CHECK
子句已是 `CAST(... AS BINARY)` 形态（不含 TRIM/LOWER 归一化）；同表兄弟 CHECK 仍在
（`privacy_requests.decision_shape` 的结构判定、`quota_reservations.units_positive`）。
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
    "privacy_requests.subject_type": (
        "privacy_requests",
        "chk_privacy_requests_subject_type",
        "subject_type",
        "site_identity",
        ("contact", "visitor", "site_identity"),
    ),
    "privacy_requests.action": (
        "privacy_requests",
        "chk_privacy_requests_action",
        "action",
        "erase",
        ("export", "erase"),
    ),
    "privacy_requests.decision": (
        "privacy_requests",
        "chk_privacy_requests_decision",
        "decision",
        "pending",
        ("pending", "approved", "rejected"),
    ),
    "support_access_requests.decision": (
        "support_access_requests",
        "chk_support_access_requests_decision",
        "decision",
        "pending",
        ("pending", "approved", "rejected"),
    ),
    "quota_reservations.status": (
        "quota_reservations",
        "chk_quota_reservations_status",
        "status",
        "reconciliation_required",
        ("reserved", "consumed", "released", "reconciliation_required"),
    ),
    "consent_events.purpose": (
        "consent_events",
        "chk_consent_events_purpose",
        "purpose",
        "marketing",
        ("service", "marketing"),
    ),
    "consent_events.action": (
        "consent_events",
        "chk_consent_events_action",
        "action",
        "withdraw",
        ("grant", "withdraw"),
    ),
}

# 模板里 {value} 是目标列；同表其它列写死能同时满足复合 shape 的值。
SQL: dict[str, str] = {
    "privacy_requests.subject_type": (
        "INSERT INTO privacy_requests (tenant_id,id,created_at,updated_at,version,"
        "subject_type,subject_id,action,reason,decision,requested_by) VALUES "
        "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
        "{value},UNHEX(REPLACE(:subject,'-','')),'export','g6b3d','pending',"
        "UNHEX(REPLACE(:member,'-','')))"
    ),
    "privacy_requests.action": (
        "INSERT INTO privacy_requests (tenant_id,id,created_at,updated_at,version,"
        "subject_type,subject_id,action,reason,decision,requested_by) VALUES "
        "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
        "'contact',UNHEX(REPLACE(:subject,'-','')),{value},'g6b3d','pending',"
        "UNHEX(REPLACE(:member,'-','')))"
    ),
    "privacy_requests.decision": (
        "INSERT INTO privacy_requests (tenant_id,id,created_at,updated_at,version,"
        "subject_type,subject_id,action,reason,decision,requested_by,decided_by,"
        "decided_at,job_id,decision_reason) VALUES "
        "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
        "'contact',UNHEX(REPLACE(:subject,'-','')),'export','g6b3d',{value},"
        "UNHEX(REPLACE(:member,'-','')),UNHEX(REPLACE(:decided_by,'-','')),:decided_at,"
        "UNHEX(REPLACE(:jobid,'-','')),:decision_reason)"
    ),
    "support_access_requests.decision": (
        "INSERT INTO support_access_requests (tenant_id,id,created_at,updated_at,"
        "version,support_user_id,requested_actions,requested_resource_scope,reason,"
        "expires_at,decision) VALUES "
        "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
        "UNHEX(REPLACE(:member,'-','')),JSON_ARRAY(),JSON_OBJECT(),'g6b3d',:expires,"
        "{value})"
    ),
    "quota_reservations.status": (
        "INSERT INTO quota_reservations (tenant_id,id,created_at,updated_at,version,"
        "metric,units,operation_id,period_start,status,expires_at) VALUES "
        "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
        ":name,1,UNHEX(REPLACE(:rid,'-','')),:now,{value},:expires)"
    ),
    "consent_events.purpose": (
        "INSERT INTO consent_events (tenant_id,id,created_at,updated_at,version,"
        "contact_id,channel,purpose,action,source,evidence_ref,policy_version,"
        "occurred_at) VALUES "
        "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
        "UNHEX(REPLACE(:subject,'-','')),'whatsapp',{value},'grant','manual',:token,"
        "'v1',:now)"
    ),
    "consent_events.action": (
        "INSERT INTO consent_events (tenant_id,id,created_at,updated_at,version,"
        "contact_id,channel,purpose,action,source,evidence_ref,policy_version,"
        "occurred_at) VALUES "
        "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
        "UNHEX(REPLACE(:subject,'-','')),'whatsapp','service',{value},'manual',:token,"
        "'v1',:now)"
    ),
}

BAD_EXPRESSIONS = {
    "upper": "UPPER(:v)",
    "mixed_case": "CONCAT(UPPER(SUBSTR(:v,1,1)), SUBSTR(:v,2))",
    "trailing_space": "CONCAT(:v,' ')",
}

# 尾空格同时违反 privacy_requests.decision_shape（NO PAD 下等号不成立），只报一条。
AMBIGUOUS_TRAILING_SPACE: dict[str, tuple[str, ...]] = {
    "privacy_requests.decision": (
        "chk_privacy_requests_decision",
        "chk_privacy_requests_decision_shape",
    ),
}

SIBLINGS: dict[str, tuple[str, ...]] = {
    "privacy_requests": ("chk_privacy_requests_decision_shape",),
    "support_access_requests": (),
    "quota_reservations": ("chk_quota_reservations_units_positive",),
    "consent_events": (),
}

PARAMS = tuple(pytest.param(case, id=case) for case in CASES)


def _row() -> dict[str, Any]:
    return {"tenant": str(uuid.uuid4()), "id": str(uuid.uuid4())}


def _params(case: str, row: dict[str, Any], value: str) -> dict[str, Any]:
    stamp = datetime.now(UTC).replace(tzinfo=None)
    base = {
        **row,
        "v": value,
        "now": stamp,
        "expires": stamp + timedelta(hours=1),
        "member": str(uuid.uuid4()),
        "subject": str(uuid.uuid4()),
        "rid": str(uuid.uuid4()),
        "token": uuid.uuid4().hex + uuid.uuid4().hex,
        "name": f"g6b3d-{uuid.uuid4().hex[:12]}",
        # decision_shape：pending 三个字段全空，approved/rejected 需要 decided_by/at。
        "decided_by": None,
        "decided_at": None,
        "jobid": None,
        "decision_reason": None,
    }
    if case == "privacy_requests.decision":
        if value == "approved":
            base["decided_by"] = str(uuid.uuid4())
            base["decided_at"] = stamp
            base["jobid"] = str(uuid.uuid4())
        elif value == "rejected":
            base["decided_by"] = str(uuid.uuid4())
            base["decided_at"] = stamp
            base["decision_reason"] = "manual"
    return base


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


def _expected_constraints(case: str, variant: str) -> tuple[str, ...]:
    if variant == "trailing_space":
        return AMBIGUOUS_TRAILING_SPACE.get(case, (CASES[case][1],))
    return (CASES[case][1],)


@pytest.mark.parametrize("case", PARAMS)
@pytest.mark.parametrize("name,expression", list(BAD_EXPRESSIONS.items()))
def test_raw_insert_rejects_non_canonical_value(
    db_engine, clean_tables, case: str, name: str, expression: str
):
    _, _, _, legal, _ = CASES[case]
    with pytest.raises(DBAPIError) as caught:
        _insert(db_engine, case, expression, legal)
    err = caught.value.orig
    assert err.args[0] == 3819, (case, name, err)
    expected = _expected_constraints(case, name)
    assert any(item in str(err) for item in expected), (case, name, err)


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
    expected = _expected_constraints(case, "upper")
    assert any(item in str(err) for item in expected), (case, err)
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
    assert "charset binary" in clause, (case, clause)
    assert "trim(" not in clause and "lower(" not in clause, (case, clause)
    found = re.findall(r"_utf8mb4\\'([^'\\]+)\\'", clause)
    assert sorted(found) == sorted(values), (case, found, clause)
    assert clause.count("cast(") == len(values) + 1, (case, clause)


def test_privacy_decision_shape_sibling_still_enforced(db_engine, clean_tables):
    # approved 缺 decided_by/job_id 必须被 shape 拒：证明复合结构没被本次 DROP+ADD 抹掉。
    row = _row()
    params = _params("privacy_requests.decision", row, "approved")
    params["decided_by"] = None
    params["decided_at"] = None
    params["jobid"] = None
    statement = SQL["privacy_requests.decision"].format(value="'approved'")
    with pytest.raises(DBAPIError) as caught:
        _exec(db_engine, statement, params)
    err = caught.value.orig
    assert err.args[0] == 3819, err
    assert "chk_privacy_requests_decision_shape" in str(err), err


def test_quota_units_positive_sibling_still_enforced(db_engine, clean_tables):
    # units > 0 与枚举收紧无关，但必须证明同表其它 CHECK 还在。
    row = _row()
    params = _params("quota_reservations.status", row, "reserved")
    statement = SQL["quota_reservations.status"].format(value="'reserved'").replace(
        ":name,1,", ":name,0,"
    )
    with pytest.raises(DBAPIError) as caught:
        _exec(db_engine, statement, params)
    err = caught.value.orig
    assert err.args[0] == 3819, err
    assert "chk_quota_reservations_units_positive" in str(err), err
