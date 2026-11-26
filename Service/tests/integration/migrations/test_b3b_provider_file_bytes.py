"""G6-3b：会话/连接/文件七列枚举必须字节精确。

覆盖 `message_reconciliation_records.target_status`/`evidence_kind`、
`provider_configs.provider`、`business_connections.provider`、`files.purpose`、
`contact_imports.source_kind`、`export_jobs.dataset`：旧 CHECK 用默认
`utf8mb4_0900_ai_ci` 的 `IN (...)`，大小写不敏感，raw 写入 `'EVOLUTION'` 能落库，
随后响应 `Literal` 反序列化 500，或让 provider/purpose 分支选错。

口径：`utf8mb4_0900_ai_ci` 是 **NO PAD**，尾空格变体在 legacy `IN` 下本来就不相等、
原本就被拒，所以 `trailing_space` 那组只作不变量（收紧前后都拒），**不具判别力**；
真正的缺口是大写/混合大小写。

断言：mysql 3819 + 命中目标约束名；合法值仍过且字节不变；允许值集合不变；CHECK
子句已是 `CAST(... AS BINARY)` 形态（不含 TRIM/LOWER 归一化）；同表复合 CHECK
（`files.creator_shape`、`files.upload_terminal_shape`、`contact_imports.source_shape`、
`business_connections.status`）仍在且仍生效。

`files.purpose` 与 `contact_imports.source_kind` 的**尾空格**变体会同时违反复合
shape（NO PAD 下 `purpose='message_attachment '` 既不等于 `message_attachment`
也不等于 `contact_import`），MySQL 只报其中一条，故这两个 case 的尾空格断言接受
该表任一相关约束名；大写/混合大小写变体在 `ai_ci` 下复合 shape 判定为真，只可能
命中单列约束，仍逐个钉死。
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
    "message_reconciliation_records.target_status": (
        "message_reconciliation_records",
        "chk_message_reconciliation_records_target",
        "target_status",
        "failed",
        ("accepted", "delivered", "read", "failed"),
    ),
    "message_reconciliation_records.evidence_kind": (
        "message_reconciliation_records",
        "chk_message_reconciliation_records_evidence",
        "evidence_kind",
        "support_ticket",
        ("provider_export", "support_ticket"),
    ),
    "provider_configs.provider": (
        "provider_configs",
        "chk_provider_configs_provider",
        "provider",
        "evolution",
        ("evolution",),
    ),
    "business_connections.provider": (
        "business_connections",
        "chk_business_connections_provider",
        "provider",
        "evolution",
        ("evolution",),
    ),
    "files.purpose": (
        "files",
        "chk_files_purpose",
        "purpose",
        "message_attachment",
        ("contact_import", "export", "message_attachment"),
    ),
    "contact_imports.source_kind": (
        "contact_imports",
        "chk_contact_imports_source_kind",
        "source_kind",
        "manual",
        ("manual", "csv", "xls", "xlsx"),
    ),
    "export_jobs.dataset": (
        "export_jobs",
        "chk_export_jobs_dataset",
        "dataset",
        "privacy_contact",
        ("import_errors", "contacts", "privacy_contact"),
    ),
}

# 模板里 {value} 是目标列；同一张表两列时另一列写死合法值。
SQL: dict[str, str] = {
    "message_reconciliation_records.target_status": (
        "INSERT INTO message_reconciliation_records (tenant_id,id,created_at,updated_at,"
        "version,message_id,actor_membership_id,target_status,evidence_kind,evidence_ref,"
        "observed_at,request_hash) VALUES "
        "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
        "UNHEX(REPLACE(:msg,'-','')),UNHEX(REPLACE(:member,'-','')),{value},"
        "'support_ticket','g6b3b',:now,:token)"
    ),
    "message_reconciliation_records.evidence_kind": (
        "INSERT INTO message_reconciliation_records (tenant_id,id,created_at,updated_at,"
        "version,message_id,actor_membership_id,target_status,evidence_kind,evidence_ref,"
        "observed_at,request_hash) VALUES "
        "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
        "UNHEX(REPLACE(:msg,'-','')),UNHEX(REPLACE(:member,'-','')),'read',{value},"
        "'g6b3b',:now,:token)"
    ),
    "provider_configs.provider": (
        "INSERT INTO provider_configs (tenant_id,id,created_at,updated_at,version,"
        "provider,name,capabilities,enabled) VALUES "
        "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
        "{value},:name,JSON_OBJECT(),1)"
    ),
    "business_connections.provider": (
        "INSERT INTO business_connections (tenant_id,id,created_at,updated_at,version,"
        "provider_config_id,provider,name,status) VALUES "
        "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
        "UNHEX(REPLACE(:pcid,'-','')),{value},:name,'active')"
    ),
    "files.purpose": (
        "INSERT INTO files (tenant_id,id,created_at,updated_at,version,purpose,"
        "storage_key,filename,declared_mime,size_bytes,status,sha256,upload_token_hash,"
        "upload_expires_at,created_by) VALUES "
        "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
        "{value},:storage,:name,'text/csv',1,'ready',:token,NULL,:upexp,"
        "UNHEX(REPLACE(:member,'-','')))"
    ),
    "contact_imports.source_kind": (
        "INSERT INTO contact_imports (tenant_id,id,created_at,updated_at,version,"
        "source_kind,file_id,mapping,source_hash,config_hash,status,counts,"
        "initiator_member_id) VALUES "
        "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
        "{value},UNHEX(REPLACE(:fileid,'-','')),:mapping,:token,:token,'ready',"
        "JSON_OBJECT(),UNHEX(REPLACE(:member,'-','')))"
    ),
    "export_jobs.dataset": (
        "INSERT INTO export_jobs (tenant_id,id,created_at,updated_at,version,job_id,"
        "dataset,requested_by,filters,fields,expires_at) VALUES "
        "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
        "UNHEX(REPLACE(:job,'-','')),{value},UNHEX(REPLACE(:member,'-','')),"
        "JSON_OBJECT(),JSON_ARRAY(),:expires)"
    ),
}

BAD_EXPRESSIONS = {
    "upper": "UPPER(:v)",
    "mixed_case": "CONCAT(UPPER(SUBSTR(:v,1,1)), SUBSTR(:v,2))",
    "trailing_space": "CONCAT(:v,' ')",
}

# 尾空格同时违反同表复合 shape 时，MySQL 只报其中一条。
AMBIGUOUS_TRAILING_SPACE: dict[str, tuple[str, ...]] = {
    "files.purpose": (
        "chk_files_purpose",
        "chk_files_creator_shape",
        "chk_files_upload_terminal_shape",
    ),
    "contact_imports.source_kind": (
        "chk_contact_imports_source_kind",
        "chk_contact_imports_source_shape",
    ),
}

SIBLINGS: dict[str, tuple[str, ...]] = {
    "message_reconciliation_records": (),
    "provider_configs": (),
    "business_connections": ("chk_business_connections_status",),
    "files": (
        "chk_files_status",
        "chk_files_detected_mime",
        "chk_files_creator_shape",
        "chk_files_upload_terminal_shape",
    ),
    "contact_imports": (
        "chk_contact_imports_status",
        "chk_contact_imports_source_shape",
    ),
    "export_jobs": (),
}

PARAMS = tuple(pytest.param(case, id=case) for case in CASES)


def _row() -> dict[str, Any]:
    return {"tenant": str(uuid.uuid4()), "id": str(uuid.uuid4())}


def _params(case: str, row: dict[str, Any], value: str) -> dict[str, Any]:
    stamp = datetime.now(UTC).replace(tzinfo=None)
    base = {
        **row,
        "now": stamp,
        "expires": stamp + timedelta(hours=1),
        "v": value,
        "msg": str(uuid.uuid4()),
        "member": str(uuid.uuid4()),
        "pcid": str(uuid.uuid4()),
        "job": str(uuid.uuid4()),
        "token": uuid.uuid4().hex + uuid.uuid4().hex,
        "name": f"g6b3b-{uuid.uuid4().hex[:12]}",
        "storage": f"g6b3b/{uuid.uuid4().hex}",
        # files：export 终态要求 upload_expires_at 为空，其余非空。
        "upexp": None if value == "export" else stamp + timedelta(hours=1),
        # contact_imports：manual 要求 file_id/mapping 都为空，文件类都非空。
        "fileid": None if value == "manual" else str(uuid.uuid4()),
        "mapping": None if value == "manual" else "{}",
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
    row = _row()
    _exec(
        db_engine,
        SQL[case].format(value=value_expression),
        _params(case, row, legal),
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
    # 多值仍是单一 IN 列表；单值被 MySQL 归一成等号，两种都接受。
    if len(values) > 1:
        assert clause.count(" in (") == 1, (case, clause)
    else:
        assert " in (" in clause or " = " in clause, (case, clause)


def test_files_creator_shape_sibling_still_enforced(db_engine, clean_tables):
    # contact_import 必须有 created_by：证明复合 CHECK 仍生效、未被本次 DROP+ADD 抹掉。
    row = _row()
    params = _params("files.purpose", row, "contact_import")
    params["member"] = str(uuid.uuid4())
    statement = SQL["files.purpose"].format(value="'contact_import'").replace(
        "UNHEX(REPLACE(:member,'-',''))", "NULL"
    )
    with pytest.raises(DBAPIError) as caught:
        _exec(db_engine, statement, params)
    err = caught.value.orig
    assert err.args[0] == 3819, err
    assert "chk_files_creator_shape" in str(err), err


def test_contact_imports_source_shape_sibling_still_enforced(db_engine, clean_tables):
    # manual 带 file_id 必须被拒：证明 source_shape 与单列值域是两件事、两者都在。
    row = _row()
    params = _params("contact_imports.source_kind", row, "csv")
    statement = SQL["contact_imports.source_kind"].format(value="'manual'")
    with pytest.raises(DBAPIError) as caught:
        _exec(db_engine, statement, params)
    err = caught.value.orig
    assert err.args[0] == 3819, err
    assert "chk_contact_imports_source_shape" in str(err), err
