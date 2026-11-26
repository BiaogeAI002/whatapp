"""G6-P1：六列枚举必须字节精确。

覆盖 `keyword_rules.mode`、`keyword_rule_versions.mode`、`keyword_scan_runs.mode`、
`notification_deliveries.kind`/`channel`、`notification_attempts.outcome`：旧 CHECK
用默认 `utf8mb4_0900_ai_ci` 的 `IN (...)`，大小写不敏感，raw 写入 `'EXACT'` 能落库，
随后 DTO 的 `Literal` 反序列化 500。

口径：该 collation 是 **NO PAD**，尾空格变体（如 `'email '`）在 legacy `IN` 下
本来就不相等、原本就被拒，只作不变量，**不具判别力**。

断言：mysql 3819 + 命中目标约束名；合法值仍过且字节不变；同表其它 CHECK 仍在
（`chk_keyword_scan_runs_window`、`chk_notification_attempts_number` 等）并仍生效。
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
    "keyword_rules.mode": (
        "keyword_rules",
        "chk_keyword_rules_mode",
        "mode",
        "exact",
        ("exact", "contains"),
    ),
    "keyword_rule_versions.mode": (
        # 列宽 VARCHAR(8)：用 exact 做基准，避免基准值本身被列宽截断；尾空格
        # 变体在 NO PAD 下 legacy IN 本来就不相等，只作不变量。
        "keyword_rule_versions",
        "chk_keyword_rule_versions_mode",
        "mode",
        "exact",
        ("exact", "contains"),
    ),
    "keyword_scan_runs.mode": (
        "keyword_scan_runs",
        "chk_keyword_scan_runs_mode",
        "mode",
        "range",
        ("range", "gap_fill"),
    ),
    "notification_deliveries.kind": (
        "notification_deliveries",
        "chk_notification_deliveries_kind",
        "kind",
        "member_invitation",
        ("member_invitation", "password_reset"),
    ),
    "notification_deliveries.channel": (
        "notification_deliveries",
        "chk_notification_deliveries_channel",
        "channel",
        "email",
        ("email",),
    ),
    "notification_attempts.outcome": (
        "notification_attempts",
        "chk_notification_attempts_outcome",
        "outcome",
        "accepted",
        ("accepted", "failed", "unknown"),
    ),
}

SQL: dict[str, str] = {
    "keyword_rules.mode": (
        "INSERT INTO keyword_rules (tenant_id,id,created_at,updated_at,version,"
        "phrase,mode,enabled,rule_version,created_by) VALUES "
        "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
        ":phrase,{value},1,1,UNHEX(REPLACE(:member,'-','')))"
    ),
    "keyword_rule_versions.mode": (
        "INSERT INTO keyword_rule_versions (tenant_id,id,created_at,updated_at,"
        "version,rule_id,rule_version,phrase,mode,created_by) VALUES "
        "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
        "UNHEX(REPLACE(:rule,'-','')),1,:phrase,{value},"
        "UNHEX(REPLACE(:member,'-','')))"
    ),
    "keyword_scan_runs.mode": (
        "INSERT INTO keyword_scan_runs (tenant_id,id,created_at,updated_at,version,"
        "job_id,requested_by,mode,from_at,to_at,rule_versions) VALUES "
        "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
        "UNHEX(REPLACE(:job,'-','')),UNHEX(REPLACE(:member,'-','')),"
        "{value},:from_at,:to_at,'{{}}')"
    ),
    "notification_deliveries.kind": (
        "INSERT INTO notification_deliveries (tenant_id,id,created_at,updated_at,"
        "version,kind,channel,recipient_masked,template_key,payload_expires_at,"
        "status,attempt_count,lease_generation,retryable) VALUES "
        "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
        "{value},'email','+15550000000','g6p1-invite',:now,'pending',0,0,0)"
    ),
    "notification_deliveries.channel": (
        "INSERT INTO notification_deliveries (tenant_id,id,created_at,updated_at,"
        "version,kind,channel,recipient_masked,template_key,payload_expires_at,"
        "status,attempt_count,lease_generation,retryable) VALUES "
        "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
        "'member_invitation',{value},'+15550000000','g6p1-invite',:now,"
        "'pending',0,0,0)"
    ),
    "notification_attempts.outcome": (
        "INSERT INTO notification_attempts (tenant_id,id,notification_id,"
        "attempt_no,outcome,trace_id,created_at) VALUES "
        "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),"
        "UNHEX(REPLACE(:delivery,'-','')),1,{value},:trace,:now)"
    ),
}

BAD_EXPRESSIONS = {
    "upper": "UPPER(:v)",
    "mixed_case": "CONCAT(UPPER(SUBSTR(:v,1,1)), SUBSTR(:v,2))",
    "trailing_space": "CONCAT(:v,' ')",
}

# 同表其它 CHECK：只验证没被误删。
SIBLINGS = {
    "keyword_rules": (),
    "keyword_rule_versions": (),
    "keyword_scan_runs": ("chk_keyword_scan_runs_window",),
    "notification_deliveries": (
        "chk_notification_deliveries_status",
        "chk_notification_deliveries_attempt_count",
        "chk_notification_deliveries_lease",
    ),
    "notification_attempts": ("chk_notification_attempts_number",),
}

PARAMS = tuple(pytest.param(case, id=case) for case in CASES)


def _row() -> dict[str, Any]:
    return {"tenant": str(uuid.uuid4()), "id": str(uuid.uuid4())}


def _params(table: str, row: dict[str, Any], legal: str) -> dict[str, Any]:
    stamp = datetime.now(UTC).replace(tzinfo=None)
    base = {
        **row,
        "now": stamp,
        "v": legal,
        "phrase": f"g6p1-{uuid.uuid4().hex[:8]}",
        "member": str(uuid.uuid4()),
        "trace": uuid.uuid4().hex,
        "from_at": stamp - timedelta(minutes=5),
        "to_at": stamp,
    }
    extras = {
        "keyword_rules": {},
        "keyword_rule_versions": {"rule": str(uuid.uuid4())},
        "keyword_scan_runs": {"job": str(uuid.uuid4())},
        "notification_deliveries": {},
        "notification_attempts": {"delivery": str(uuid.uuid4())},
    }[table]
    return {**base, **extras}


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
def test_raw_insert_rejects_non_canonical_enum(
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
    # 每条值域都插一遍，防止手工抄漏取值集合。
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


def test_scan_window_sibling_still_enforced(db_engine, clean_tables):
    # to_at > from_at：证明同表复合 CHECK 没被本次 DROP+ADD 抹掉。
    params = _params("keyword_scan_runs", _row(), "range")
    params["to_at"] = params["from_at"]
    with pytest.raises(DBAPIError) as caught:
        _exec(db_engine, SQL["keyword_scan_runs.mode"].format(value="'range'"), params)
    err = caught.value.orig
    assert err.args[0] == 3819, err
    assert "chk_keyword_scan_runs_window" in str(err), err


def test_p0_status_check_still_enforced(db_engine, clean_tables):
    # 同表 P0 的 status 字节精确必须仍在：P1 只换 kind/channel 两条 CHECK。
    statement = SQL["notification_deliveries.kind"].format(
        value="'member_invitation'"
    ).replace("'pending'", "UPPER('pending')")
    params = _params(
        "notification_deliveries",
        _row(),
        "member_invitation",
    )
    with pytest.raises(DBAPIError) as caught:
        _exec(db_engine, statement, params)
    err = caught.value.orig
    assert err.args[0] == 3819, err
    assert "chk_notification_deliveries_status" in str(err), err


def test_attempt_number_sibling_still_enforced(db_engine, clean_tables):
    # attempt_no >= 1：证明同表复合 CHECK 仍在。
    params = _params("notification_attempts", _row(), "accepted")
    statement = SQL["notification_attempts.outcome"].format(value="'accepted'")
    zero_attempt = statement.replace("'-','')),", "'-','')),").replace(
        "),1,'accepted'", "),0,'accepted'"
    )
    assert zero_attempt != statement
    with pytest.raises(DBAPIError) as caught:
        _exec(db_engine, zero_attempt, params)
    err = caught.value.orig
    assert err.args[0] == 3819, err
    assert "chk_notification_attempts_number" in str(err), err
