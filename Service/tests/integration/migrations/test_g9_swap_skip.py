"""G9：真实 MySQL 上验证跳过判定，且重跑不再产生 ALTER。

覆盖三件事：
1. MySQL 实际保存的 CHECK 文本能命中本 migration 的 marker（这是之前
   `"as binary"` 子串判定的失效点）；
2. 四张表都已收紧时重跑 `_swap(exact=True)` **零 DDL**；
3. 跨表批次中途失败（只回退了第一张表）后重跑只补那一张，其余跳过。
"""

from __future__ import annotations

import importlib.util
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from sqlalchemy import event
from sqlalchemy.engine import Engine

MIGRATION_PATH = (
    Path(__file__).resolve().parents[3]
    / "migrations"
    / "versions"
    / "e8c3a7d2f5b1_g6_enum_bytes_batch.py"
)


def _load_migration():
    spec = importlib.util.spec_from_file_location("g6_enum_bytes_batch_it", MIGRATION_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


migration = _load_migration()


@contextmanager
def _record_alter_statements(engine: Engine) -> Iterator[list[str]]:
    statements: list[str] = []

    def before_cursor_execute(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith("ALTER TABLE"):
            statements.append(" ".join(statement.split()))

    event.listen(engine, "before_cursor_execute", before_cursor_execute)
    try:
        yield statements
    finally:
        event.remove(engine, "before_cursor_execute", before_cursor_execute)


@pytest.mark.parametrize(
    ("table", "column", "name", "values"),
    migration._COLUMNS,
    ids=[f"{table}.{column}" for table, column, _, _ in migration._COLUMNS],
)
def test_mysql_stored_text_matches_skip_markers(
    db_engine, migrated, table, column, name, values
):
    with db_engine.connect() as conn:
        clause = migration._current_clause(conn, table=table, name=name)
    assert clause is not None, f"{table} 上找不到 {name}"
    # 钉住 MySQL 的规范化形态：列名带反引号、值带字符集介绍符且引号被转义。
    assert f"cast(`{column}` as char charset binary)" in clause
    for value in values:
        assert f"cast(_utf8mb4\\'{value}\\' as char charset binary)" in clause
    assert migration._is_exact_clause(clause, column, values)


def test_rerun_swap_emits_no_ddl_when_all_tables_are_exact(db_engine, migrated):
    with _record_alter_statements(db_engine) as statements:
        with db_engine.begin() as conn:
            migration._swap(conn, exact=True)
    assert statements == []


def test_partial_batch_rerun_repairs_only_the_unfinished_table(db_engine, migrated):
    table, column, name, values = migration._COLUMNS[0]
    legacy = f"{column} IN ({migration._legacy_in(values)})"
    with db_engine.begin() as conn:
        conn.exec_driver_sql(
            f"ALTER TABLE {table} DROP CHECK {name}, "
            f"ADD CONSTRAINT {name} CHECK ({legacy})"
        )
    try:
        with _record_alter_statements(db_engine) as statements:
            with db_engine.begin() as conn:
                migration._swap(conn, exact=True)
        assert len(statements) == 1, statements
        assert table in statements[0]
        with db_engine.connect() as conn:
            clause = migration._current_clause(conn, table=table, name=name)
        assert migration._is_exact_clause(clause or "", column, values)
    finally:
        exact = f"CAST({column} AS BINARY) IN ({migration._exact_in(values)})"
        with db_engine.begin() as conn:
            conn.exec_driver_sql(
                f"ALTER TABLE {table} DROP CHECK {name}, "
                f"ADD CONSTRAINT {name} CHECK ({exact})"
            )
