"""G6-3f+3h：隐私擦除/身份/策略/事件/票据/投递八列枚举必须字节精确。

覆盖 `contact_identities.identity_type`、`message_policy_checks.decision`、
`privacy_erase_files.reason`/`.status`、`privacy_erase_receipts.phase`、
`connection_events.to_state`、`download_tickets.subject_type`、
`delivery_attempts.outcome`：旧 CHECK 用默认 `utf8mb4_0900_ai_ci` 的 `IN (...)`，
大小写不敏感，raw 写入 `'MSISDN'`、`'ALLOW'`、`'FAILED'`、`'ACTIVE'` 一类变体会落库，
随后服务层按枚举字面量比较走错分支，或让擦除完成、策略放行、事件状态与库中值不一致。

口径：该 collation 是 **NO PAD**，尾空格变体在 legacy `IN` 下本来就不相等、原本就被
拒，所以 `trailing_space` 那组只作不变量，**不具判别力**；真实缺口是大小写。

关键约束：`privacy_erase_files.status` 与 `privacy_erase_receipts.phase` 被复合
shape（`status_shape`/`phase_shape`，3g #5/#6 判定为保留）引用。所有插入行都先构造得
满足这些 shape，**只让单列 CHECK 成为唯一违规点**；否则测到的是 shape 不是单列。

`delivery_attempts.outcome` 可空（调用前落空结果）：NULL 仍必须可写，且约束不得
参考 `finished_at`、列不得变 NOT NULL——本文件单独守这两条。
"""

from __future__ import annotations

import importlib.util
import re
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

CASES: dict[str, tuple[str, str, str, str, tuple[str, ...]]] = {
    # case id: (table, constraint, column, legal, allowed values)
    "contact_identities.identity_type": (
        "contact_identities",
        "chk_contact_identities_type",
        "identity_type",
        "lid",
        ("lid", "msisdn"),
    ),
    "message_policy_checks.decision": (
        "message_policy_checks",
        "chk_message_policy_checks_decision",
        "decision",
        "allow",
        ("allow", "deny"),
    ),
    "privacy_erase_files.reason": (
        "privacy_erase_files",
        "chk_privacy_erase_files_reason",
        "reason",
        "message_attachment",
        (
            "privacy_export",
            "contact_export",
            "import_source",
            "import_errors_export",
            "message_attachment",
        ),
    ),
    "privacy_erase_files.status": (
        "privacy_erase_files",
        "chk_privacy_erase_files_status",
        "status",
        "failed",
        ("pending", "deleted", "failed"),
    ),
    "privacy_erase_receipts.phase": (
        "privacy_erase_receipts",
        "chk_privacy_erase_receipts_phase",
        "phase",
        "preflight",
        ("preflight", "files", "database", "succeeded", "failed"),
    ),
    "connection_events.to_state": (
        "connection_events",
        "chk_connection_events_to_state",
        "to_state",
        "active",
        (
            "pending_authorization",
            "verifying",
            "active",
            "degraded",
            "disabled",
            "revoked",
            "error",
            "archived",
        ),
    ),
    "download_tickets.subject_type": (
        "download_tickets",
        "chk_download_tickets_subject_type",
        "subject_type",
        "member",
        ("member",),
    ),
    "delivery_attempts.outcome": (
        "delivery_attempts",
        "chk_delivery_attempts_outcome",
        "outcome",
        "accepted",
        ("accepted", "rejected", "unknown"),
    ),
}

# 模板里 {value} 是目标列；同表其它列写死能同时满足复合 shape 的值。
SQL: dict[str, str] = {
    "contact_identities.identity_type": (
        "INSERT INTO contact_identities (tenant_id,id,created_at,updated_at,version,"
        "contact_id,identity_type,external_id,first_seen_at,last_seen_at) VALUES "
        "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
        "UNHEX(REPLACE(:rid,'-','')),{value},:external,:now,:now)"
    ),
    "message_policy_checks.decision": (
        "INSERT INTO message_policy_checks (tenant_id,id,created_at,updated_at,version,"
        "message_id,attempt_number,checked_at,initiator_authz_version,policy_version,"
        "business_basis_id,consent_event_id,decision,reason_code) VALUES "
        "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
        "UNHEX(REPLACE(:rid,'-','')),1,:now,1,'p1',UNHEX(REPLACE(:rid,'-','')),NULL,"
        "{value},'policy.ok')"
    ),
    "privacy_erase_files.reason": (
        "INSERT INTO privacy_erase_files (tenant_id,id,created_at,updated_at,version,"
        "receipt_id,file_id,reason,status,attempt,error_code) VALUES "
        "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
        "UNHEX(REPLACE(:rid,'-','')),UNHEX(REPLACE(:rid2,'-','')),{value},'pending',0,"
        "NULL)"
    ),
    "privacy_erase_files.status": (
        "INSERT INTO privacy_erase_files (tenant_id,id,created_at,updated_at,version,"
        "receipt_id,file_id,reason,status,attempt,error_code) VALUES "
        "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
        "UNHEX(REPLACE(:rid,'-','')),UNHEX(REPLACE(:rid2,'-','')),'privacy_export',"
        "{value},0,:error_code)"
    ),
    "privacy_erase_receipts.phase": (
        "INSERT INTO privacy_erase_receipts (tenant_id,id,created_at,updated_at,version,"
        "request_id,job_id,contact_id,phase,counts,files_total,files_deleted,"
        "evidence_sha256,completed_at,error_code) VALUES "
        "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
        "UNHEX(REPLACE(:rid,'-','')),UNHEX(REPLACE(:rid2,'-','')),"
        "UNHEX(REPLACE(:rid3,'-','')),{value},JSON_OBJECT(),1,0,:evidence,:completed_at,"
        ":error_code)"
    ),
    "connection_events.to_state": (
        "INSERT INTO connection_events (tenant_id,id,created_at,updated_at,version,"
        "connection_id,occurred_at,from_state,to_state,reason_code) VALUES "
        "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
        "UNHEX(REPLACE(:rid,'-','')),:now,NULL,{value},'provider.sync')"
    ),
    "download_tickets.subject_type": (
        "INSERT INTO download_tickets (tenant_id,id,created_at,updated_at,version,"
        "file_id,ticket_hash,subject_type,subject_id,auth_session_id,expires_at,"
        "revoked_at) VALUES "
        "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
        "UNHEX(REPLACE(:rid,'-','')),:token,{value},UNHEX(REPLACE(:rid2,'-','')),"
        "UNHEX(REPLACE(:rid3,'-','')),:expires,NULL)"
    ),
    "delivery_attempts.outcome": (
        "INSERT INTO delivery_attempts (tenant_id,id,created_at,updated_at,version,"
        "message_id,attempt,dispatch_generation,outcome,rejection_retryable,"
        "external_id,error_code,next_retry_at,started_at,finished_at) VALUES "
        "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
        "UNHEX(REPLACE(:rid,'-','')),1,1,{value},0,NULL,NULL,NULL,:now,:finished_at)"
    ),
}

BAD_EXPRESSIONS = {
    "upper": "UPPER(:v)",
    "mixed_case": "CONCAT(UPPER(SUBSTR(:v,1,1)), SUBSTR(:v,2))",
    "trailing_space": "CONCAT(:v,' ')",
}

# 尾空格同时违反同表复合 shape（NO PAD 下等号/IN 都不成立），MySQL 只报其中一条。
AMBIGUOUS_TRAILING_SPACE: dict[str, tuple[str, ...]] = {
    "privacy_erase_files.status": (
        "chk_privacy_erase_files_status",
        "chk_privacy_erase_files_status_shape",
    ),
    "privacy_erase_receipts.phase": (
        "chk_privacy_erase_receipts_phase",
        "chk_privacy_erase_receipts_phase_shape",
    ),
}

SIBLINGS: dict[str, tuple[str, ...]] = {
    "contact_identities": (),
    "message_policy_checks": ("chk_message_policy_checks_attempt_positive",),
    "privacy_erase_files": (
        "chk_privacy_erase_files_status_shape",
        "chk_privacy_erase_files_attempts",
    ),
    "privacy_erase_receipts": (
        "chk_privacy_erase_receipts_phase_shape",
        "chk_privacy_erase_receipts_file_counts",
    ),
    "connection_events": (),
    "download_tickets": (),
    "delivery_attempts": (
        "chk_delivery_attempts_attempt_positive",
        "chk_delivery_attempts_generation_positive",
    ),
}

PARAMS = tuple(pytest.param(case, id=case) for case in CASES)


def _row() -> dict[str, Any]:
    return {
        "tenant": str(uuid.uuid4()),
        "id": str(uuid.uuid4()),
        "rid": str(uuid.uuid4()),
        "rid2": str(uuid.uuid4()),
        "rid3": str(uuid.uuid4()),
    }


def _params(case: str, row: dict[str, Any], value: str) -> dict[str, Any]:
    stamp = datetime.now(UTC).replace(tzinfo=None)
    base = {
        **row,
        "v": value,
        "now": stamp,
        "expires": stamp + timedelta(hours=1),
        "finished_at": stamp,
        "token": uuid.uuid4().hex + uuid.uuid4().hex,
        "external": uuid.uuid4().hex,
        # privacy_erase_files.status_shape：failed 需要 error_code，其余必须为空。
        "error_code": "E" if value == "failed" and case == "privacy_erase_files.status" else None,
        # privacy_erase_receipts.phase_shape：
        #   succeeded → evidence(64) + completed_at + error NULL
        #   failed    → completed_at + error
        #   其余      → completed_at/error 都为空
        "evidence": None,
        "completed_at": None,
    }
    if case == "privacy_erase_receipts.phase":
        if value == "succeeded":
            base["evidence"] = "a" * 64
            base["completed_at"] = stamp
        elif value == "failed":
            base["completed_at"] = stamp
            base["error_code"] = "E"
    return base


def _exec(db_engine, statement: str, params: dict[str, Any]) -> None:
    with db_engine.begin() as conn:
        conn.exec_driver_sql("SET FOREIGN_KEY_CHECKS=0")
        try:
            conn.execute(text(statement), params)
        finally:
            conn.exec_driver_sql("SET FOREIGN_KEY_CHECKS=1")


def _insert(db_engine, case: str, value_expression: str, value: str) -> dict[str, Any]:
    row = _row()
    _exec(db_engine, SQL[case].format(value=value_expression), _params(case, row, value))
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


def _stored_is_null(db_engine, table: str, column: str, row_id: str) -> bool:
    with db_engine.connect() as conn:
        return bool(
            conn.execute(
                text(
                    f"SELECT {column} IS NULL FROM {table} "
                    "WHERE id = UNHEX(REPLACE(:id,'-',''))"
                ),
                {"id": row_id},
            ).scalar_one()
        )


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


def test_shapes_stay_structural(db_engine, migrated):
    # 3g #5/#6 的两条 shape 必须仍是等号/IN 结构判定，本次只收紧单列。
    clauses = _check_rows(db_engine)
    for name in (
        "chk_privacy_erase_files_status_shape",
        "chk_privacy_erase_receipts_phase_shape",
    ):
        assert name in clauses, (name, sorted(clauses))
        assert "charset binary" not in clauses[name].lower(), (name, clauses[name])


def test_status_shape_sibling_still_enforced(db_engine, clean_tables):
    # failed 缺 error_code 必须被 status_shape 拒：证明复合结构没被本次 DROP+ADD 抹掉。
    row = _row()
    params = _params("privacy_erase_files.status", row, "failed")
    params["error_code"] = None
    statement = SQL["privacy_erase_files.status"].format(value="'failed'")
    with pytest.raises(DBAPIError) as caught:
        _exec(db_engine, statement, params)
    err = caught.value.orig
    assert err.args[0] == 3819, err
    assert "chk_privacy_erase_files_status_shape" in str(err), err


def test_phase_shape_sibling_still_enforced(db_engine, clean_tables):
    # succeeded 但 evidence 为空必须被 phase_shape 拒。
    row = _row()
    params = _params("privacy_erase_receipts.phase", row, "succeeded")
    params["evidence"] = None
    statement = SQL["privacy_erase_receipts.phase"].format(value="'succeeded'")
    with pytest.raises(DBAPIError) as caught:
        _exec(db_engine, statement, params)
    err = caught.value.orig
    assert err.args[0] == 3819, err
    assert "chk_privacy_erase_receipts_phase_shape" in str(err), err


def test_nullable_outcome_still_accepts_null(db_engine, clean_tables):
    # 调用前落空结果：outcome=NULL 配**非空** finished_at 必须仍可写（不加 NOT NULL）。
    row = _insert(db_engine, "delivery_attempts.outcome", "NULL", "accepted")
    assert _stored_is_null(db_engine, "delivery_attempts", "outcome", row["id"])


def test_outcome_legal_value_accepts_null_finished_at(db_engine, clean_tables):
    # 合法 outcome 配 finished_at=NULL 必须可写：证明约束没有绑定 finished_at。
    row = _row()
    params = _params("delivery_attempts.outcome", row, "accepted")
    params["finished_at"] = None
    _exec(
        db_engine,
        SQL["delivery_attempts.outcome"].format(value="'accepted'"),
        params,
    )
    stored = _stored(db_engine, "delivery_attempts", "outcome", row["id"])
    assert stored == b"accepted".hex().upper()


def test_outcome_constraint_keeps_null_branch_and_ignores_finished_at(db_engine, migrated):
    clause = _check_rows(db_engine)["chk_delivery_attempts_outcome"].lower()
    assert "finished_at" not in clause, clause
    # MySQL 回显形如 ((`outcome` is null) or (cast(...) in (...)))，按结构判定而不是子串。
    assert re.search(r"\(`outcome` is null\)\s+or\s+\(", clause), clause
    assert "charset binary" in clause, clause
    with db_engine.connect() as conn:
        nullable = conn.execute(
            text(
                "SELECT is_nullable FROM information_schema.columns "
                "WHERE table_schema = DATABASE() AND table_name = 'delivery_attempts' "
                "AND column_name = 'outcome'"
            )
        ).scalar_one()
    assert nullable == "YES", nullable


def _migration_module():
    path = (
        Path(__file__).resolve().parents[3]
        / "migrations"
        / "versions"
        / "f6c1d4b8e3a7_g6_b3f3h_privacy_policy_bytes.py"
    )
    spec = importlib.util.spec_from_file_location("g6_3f3h_migration", path)
    assert spec and spec.loader, path
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_downgrade_restores_original_clause_forms():
    # down 必须逐字恢复原式：单值列是等号、可空列带 IS NULL OR、多值列是 IN (...)。
    expression = _migration_module()._expression
    assert expression("subject_type", ("member",), exact=False, nullable=False) == (
        "subject_type='member'"
    )
    assert expression(
        "outcome", ("accepted", "rejected", "unknown"), exact=False, nullable=True
    ) == "outcome IS NULL OR outcome IN ('accepted', 'rejected', 'unknown')"
    assert expression("identity_type", ("lid", "msisdn"), exact=False, nullable=False) == (
        "identity_type IN ('lid', 'msisdn')"
    )
    # upgrade 方向仍只换比较方式，单值也保持 CAST 形。
    assert expression("subject_type", ("member",), exact=True, nullable=False) == (
        "CAST(subject_type AS BINARY) IN (CAST('member' AS BINARY))"
    )
