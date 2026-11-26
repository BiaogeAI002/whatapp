"""G6-3e：认证挑战/会话/配置/事件收件箱六列枚举必须字节精确。

覆盖 `auth_challenges.purpose`/`.status`、`auth_sessions.access_mode`、
`configuration_revisions.origin`/`.validation`、`connection_event_inbox.status`：旧
CHECK 用默认 `utf8mb4_0900_ai_ci` 的 `IN (...)`，大小写不敏感，raw 写入 `'LOGIN'`、
`'PASSED'`、`'PROCESSED'` 一类变体会落库，随后服务层按枚举字面量比较走错分支，或让
「挑战已消费」「配置已生效」「事件已处理」的判断与库中值不一致。这六列都不进响应
`Literal`，收益在库层状态机与审计一致性。

口径：该 collation 是 **NO PAD**，尾空格变体在 legacy `IN` 下本来就不相等、原本就被
拒，所以 `trailing_space` 那组只作不变量，**不具判别力**；真实缺口是大小写。

关键约束：`configuration_revisions` 两列被复合 CHECK 引用（`validation_shape`、
`initial_shape`、`active_passed`）。所有插入行都先构造得满足这些 shape，**只让单列
CHECK 成为唯一违规点**；否则测到的是 shape 不是单列。

`origin` 的变体轴基准值是 `candidate` 而不是 `initial`：`initial` 的任何大小写变体都
必然同时触发 `initial_shape`（该 shape 判定用的是等号，ai_ci 下 `'Initial'<>'initial'`
为假，两支都落空），无法隔离成单列违规；`initial` 的合法写入由允许值用例覆盖。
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
    "auth_challenges.purpose": (
        "auth_challenges",
        "chk_auth_challenges_purpose",
        "purpose",
        "login",
        ("login", "mfa_enrollment"),
    ),
    "auth_challenges.status": (
        "auth_challenges",
        "chk_auth_challenges_status",
        "status",
        "pending",
        ("pending", "consumed", "expired", "locked"),
    ),
    "auth_sessions.access_mode": (
        "auth_sessions",
        "chk_auth_sessions_access_mode",
        "access_mode",
        "normal",
        ("normal", "restricted"),
    ),
    "configuration_revisions.origin": (
        "configuration_revisions",
        "chk_configuration_revisions_origin",
        "origin",
        "candidate",
        ("initial", "candidate", "defaults", "rollback"),
    ),
    "configuration_revisions.validation": (
        "configuration_revisions",
        "chk_configuration_revisions_validation",
        "validation",
        "pending",
        ("pending", "passed", "failed"),
    ),
    "connection_event_inbox.status": (
        "connection_event_inbox",
        "chk_connection_event_inbox_status",
        "status",
        "pending",
        ("pending", "processing", "processed", "failed"),
    ),
}

# 模板里 {value} 是目标列；同表其它列写死能同时满足复合 shape 的值。
SQL: dict[str, str] = {
    "auth_challenges.purpose": (
        "INSERT INTO auth_challenges (id,created_at,updated_at,version,user_id,audience,"
        "tenant_id,subject_id,challenge_hash,purpose,pending_secret_ref,status,attempts,"
        "expires_at,consumed_at) VALUES "
        "(UNHEX(REPLACE(:id,'-','')),:now,:now,1,UNHEX(REPLACE(:user,'-','')),'tenant',"
        "UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:subject,'-','')),:hash,{value},"
        "NULL,'pending',0,:expires,NULL)"
    ),
    "auth_challenges.status": (
        "INSERT INTO auth_challenges (id,created_at,updated_at,version,user_id,audience,"
        "tenant_id,subject_id,challenge_hash,purpose,pending_secret_ref,status,attempts,"
        "expires_at,consumed_at) VALUES "
        "(UNHEX(REPLACE(:id,'-','')),:now,:now,1,UNHEX(REPLACE(:user,'-','')),'tenant',"
        "UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:subject,'-','')),:hash,'login',"
        "NULL,{value},0,:expires,NULL)"
    ),
    "auth_sessions.access_mode": (
        "INSERT INTO auth_sessions (tenant_id,id,created_at,updated_at,version,user_id,"
        "membership_id,token_hash,status,expires_at,last_seen_at,authz_version,"
        "access_mode,mfa_verified) VALUES "
        "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
        "UNHEX(REPLACE(:member,'-','')),UNHEX(REPLACE(:member,'-','')),:token,'active',"
        ":expires,:now,1,{value},1)"
    ),
    "configuration_revisions.origin": (
        "INSERT INTO configuration_revisions (tenant_id,id,created_at,updated_at,version,"
        "namespace,revision,base_version,`values`,validation,validation_errors,origin,"
        "active,created_by) VALUES "
        "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
        ":name,1,0,JSON_OBJECT(),:validation,JSON_ARRAY(),{value},0,"
        "UNHEX(REPLACE(:created_by,'-','')))"
    ),
    "configuration_revisions.validation": (
        "INSERT INTO configuration_revisions (tenant_id,id,created_at,updated_at,version,"
        "namespace,revision,base_version,`values`,validation,validation_errors,origin,"
        "active,created_by) VALUES "
        "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
        ":name,1,0,JSON_OBJECT(),{value},:errors,'candidate',0,"
        "UNHEX(REPLACE(:member,'-','')))"
    ),
    "connection_event_inbox.status": (
        "INSERT INTO connection_event_inbox (tenant_id,id,created_at,updated_at,version,"
        "connection_id,provider_event,provider_event_at,dedupe_key,payload_hash,payload,"
        "status,attempt,last_error_code,processed_at) VALUES "
        "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
        "UNHEX(REPLACE(:conn,'-','')),'connection.update',:now,:dedupe,:payload_hash,"
        "JSON_OBJECT(),{value},0,NULL,NULL)"
    ),
}

BAD_EXPRESSIONS = {
    "upper": "UPPER(:v)",
    "mixed_case": "CONCAT(UPPER(SUBSTR(:v,1,1)), SUBSTR(:v,2))",
    "trailing_space": "CONCAT(:v,' ')",
}

# 尾空格同时违反同表复合 shape（NO PAD 下等号/IN 都不成立），MySQL 只报其中一条。
AMBIGUOUS_TRAILING_SPACE: dict[str, tuple[str, ...]] = {
    "configuration_revisions.validation": (
        "chk_configuration_revisions_validation",
        "chk_configuration_revisions_validation_shape",
    ),
}

SIBLINGS: dict[str, tuple[str, ...]] = {
    "auth_challenges": ("chk_auth_challenges_audience",),
    "auth_sessions": ("chk_auth_sessions_status",),
    "configuration_revisions": (
        "chk_configuration_revisions_validation_shape",
        "chk_configuration_revisions_initial_shape",
        "chk_configuration_revisions_active_passed",
        "chk_configuration_revisions_numbers",
    ),
    "connection_event_inbox": (),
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
        "user": str(uuid.uuid4()),
        "subject": str(uuid.uuid4()),
        "conn": str(uuid.uuid4()),
        "token": uuid.uuid4().hex + uuid.uuid4().hex,
        "hash": uuid.uuid4().hex + uuid.uuid4().hex,
        "dedupe": uuid.uuid4().hex + uuid.uuid4().hex,
        "payload_hash": uuid.uuid4().hex + uuid.uuid4().hex,
        "name": f"g6b3e-{uuid.uuid4().hex[:12]}",
        # configuration_revisions 的复合 shape 需要同表其它列配合：
        # initial_shape：initial 要求 created_by 为空；其余非空。
        "created_by": None,
        "validation": "passed",
        # validation_shape：failed 要求 errors 非空；pending/passed 要求为空。
        "errors": "[]",
    }
    if case == "configuration_revisions.origin":
        if value != "initial":
            base["created_by"] = str(uuid.uuid4())
    if case == "configuration_revisions.validation":
        base["created_by"] = str(uuid.uuid4())
        if value == "failed":
            base["errors"] = '[{"field":"x","code":"invalid"}]'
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


_VIOLATED = re.compile(r"Check constraint '([^']+)' is violated")


def _expected_constraints(case: str, variant: str) -> tuple[str, ...]:
    if variant == "trailing_space":
        return AMBIGUOUS_TRAILING_SPACE.get(case, (CASES[case][1],))
    return (CASES[case][1],)


def _violated(err: BaseException) -> tuple[str, ...]:
    # MySQL 3819 文本是 "Check constraint '名字' is violated"，按完整名字精确比对；
    # 不能用子串——`chk_configuration_revisions_validation` 是
    # `…_validation_shape` 的前缀，shape 先拒时子串断言会假绿。
    return tuple(_VIOLATED.findall(str(err)))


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
    violated = _violated(err)
    expected = _expected_constraints(case, name)
    assert violated, (case, name, err)
    assert CASES[case][1] in violated, (case, name, violated)
    assert set(violated) <= set(expected), (case, name, violated, expected)
    if name != "trailing_space":
        # 大小写变体只让单列 CHECK 成为违规点（shape 必须已被造数满足）。
        assert violated == (CASES[case][1],), (case, name, violated)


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
    assert _violated(err) == (constraint,), (case, _violated(err))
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
    # 3g #4 的三条复合 shape 必须仍是等号/IN 结构判定，本次只收紧单列；
    # 3c/3a 已收紧的单列 CHECK 也必须原样存活（本批 DROP+ADD 不能顺手改别的）。
    clauses = _check_rows(db_engine)
    for name in (
        "chk_configuration_revisions_validation_shape",
        "chk_configuration_revisions_initial_shape",
        "chk_configuration_revisions_active_passed",
    ):
        assert name in clauses, (name, sorted(clauses))
        assert "charset binary" not in clauses[name].lower(), (name, clauses[name])
    for name in ("chk_auth_challenges_audience", "chk_auth_sessions_status"):
        assert name in clauses, (name, sorted(clauses))
        assert "charset binary" in clauses[name].lower(), (name, clauses[name])


def test_validation_shape_sibling_still_enforced(db_engine, clean_tables):
    # failed 但 validation_errors 为空必须被 validation_shape 拒。
    row = _row()
    params = _params("configuration_revisions.validation", row, "failed")
    params["errors"] = "[]"
    statement = SQL["configuration_revisions.validation"].format(value="'failed'")
    with pytest.raises(DBAPIError) as caught:
        _exec(db_engine, statement, params)
    err = caught.value.orig
    assert err.args[0] == 3819, err
    assert _violated(err) == ("chk_configuration_revisions_validation_shape",), err


def test_initial_shape_sibling_still_enforced(db_engine, clean_tables):
    # initial 但 created_by 非空必须被 initial_shape 拒：证明复合结构没被本次抹掉。
    row = _row()
    params = _params("configuration_revisions.origin", row, "initial")
    params["created_by"] = str(uuid.uuid4())
    statement = SQL["configuration_revisions.origin"].format(value="'initial'")
    with pytest.raises(DBAPIError) as caught:
        _exec(db_engine, statement, params)
    err = caught.value.orig
    assert err.args[0] == 3819, err
    assert _violated(err) == ("chk_configuration_revisions_initial_shape",), err
