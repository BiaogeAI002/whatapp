"""G9：跨表批次重跑的跳过判定必须认 MySQL 规范化后的真实 CHECK 文本。

`CAST(x AS BINARY)` 落库后被 MySQL 改写成
``cast(`x` as char charset binary)``、值带 `_utf8mb4` 介绍符，旧的
`"as binary"` 子串判定永远不命中，重跑会多执行一次 DDL。这里用实测文本
钉住判定；真实数据库上的端到端断言在
`tests/integration/migrations/test_g9_swap_skip.py`。
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

MIGRATION = (
    Path(__file__).resolve().parents[3]
    / "migrations"
    / "versions"
    / "e8c3a7d2f5b1_g6_enum_bytes_batch.py"
)


def _load_migration():
    spec = importlib.util.spec_from_file_location("g6_enum_bytes_batch", MIGRATION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MIGRATION_MODULE = _load_migration()

# MySQL 8 针对本迁移 DDL 实际保存的文本（探针实测，压空白并转小写后）。
# 注意值引号前有反斜杠转义：`_utf8mb4\'valid\'`，这是 MySQL 自己加的。
MYSQL_NORMALIZED = (
    "(cast(`disposition` as char charset binary) in "
    "(cast(_utf8mb4\\'valid\\' as char charset binary),"
    "cast(_utf8mb4\\'error\\' as char charset binary),"
    "cast(_utf8mb4\\'duplicate\\' as char charset binary),"
    "cast(_utf8mb4\\'conflict\\' as char charset binary)))"
)
VALUES = ("valid", "error", "duplicate", "conflict")


def test_mysql_normalized_text_is_recognized_as_exact():
    assert MIGRATION_MODULE._is_exact_clause(MYSQL_NORMALIZED, "disposition", VALUES)


def test_unescaped_introducer_form_is_also_accepted():
    clause = (
        "(cast(`sender_type` as char charset binary) in "
        "(cast(_utf8mb4'visitor' as char charset binary),"
        "cast(_utf8mb4'member' as char charset binary)))"
    )
    assert MIGRATION_MODULE._is_exact_clause(clause, "sender_type", ("visitor", "member"))


def test_older_cast_form_without_charset_introducer_is_accepted():
    clause = (
        "(cast(`sender_type` as binary) in "
        "(cast('visitor' as binary),cast('member' as binary)))"
    )
    assert MIGRATION_MODULE._is_exact_clause(clause, "sender_type", ("visitor", "member"))


def test_legacy_ai_ci_in_is_not_exact():
    legacy = (
        "(`disposition` in "
        "(_utf8mb4'valid',_utf8mb4'error',_utf8mb4'duplicate',_utf8mb4'conflict'))"
    )
    assert not MIGRATION_MODULE._is_exact_clause(legacy, "disposition", VALUES)


def test_missing_allowed_value_is_not_exact():
    partial = (
        "(cast(`disposition` as char charset binary) in "
        "(cast(_utf8mb4'valid' as char charset binary),"
        "cast(_utf8mb4'error' as char charset binary)))"
    )
    assert not MIGRATION_MODULE._is_exact_clause(partial, "disposition", VALUES)


def test_cast_column_with_plain_values_is_not_exact():
    mixed = (
        "(cast(`disposition` as char charset binary) in "
        "(_utf8mb4'valid',_utf8mb4'error',_utf8mb4'duplicate',_utf8mb4'conflict'))"
    )
    assert not MIGRATION_MODULE._is_exact_clause(mixed, "disposition", VALUES)


def test_wrong_column_cast_is_not_exact():
    other_column = MYSQL_NORMALIZED.replace("`disposition`", "`status`")
    assert not MIGRATION_MODULE._is_exact_clause(other_column, "disposition", VALUES)


def test_missing_constraint_is_not_exact():
    assert not MIGRATION_MODULE._is_exact_clause(None, "disposition", VALUES)
    assert not MIGRATION_MODULE._is_exact_clause("", "disposition", VALUES)


def test_every_column_has_a_canonical_marker_set():
    for _table, column, _name, values in MIGRATION_MODULE._COLUMNS:
        column_forms, value_forms = MIGRATION_MODULE._canonical_forms(column, values)
        assert f"cast(`{column}` as char charset binary)" in column_forms
        assert len(value_forms) == len(values)
        assert all(
            f"cast(_utf8mb4'{value}' as char charset binary)" in forms
            for value, forms in zip(values, value_forms, strict=True)
        )
