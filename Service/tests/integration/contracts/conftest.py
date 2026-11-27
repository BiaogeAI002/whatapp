"""contracts 目录专用夹具覆盖：清表用批量 DELETE 代替逐表 TRUNCATE。

root conftest 的 ``clean_tables`` 每个用例对 84 张表逐条执行 ``TRUNCATE``（DDL 隐式提交），
实测约 0.99s/例，是本目录 setup 的主要成本；全部用例合计占轮次时长的近一半。
本 schema 没有任何 AUTO_INCREMENT 列（主键全为 UUID），因此 DELETE 与 TRUNCATE 在隔离上
等价——每个用例开始前表为空，无需重置自增计数器。同一连接内批量 DELETE 实测 0.063s。

作用域仍为 function 级，隔离语义与 root 版本一致；仅本目录生效，其他目录保持原样。

若将来 schema 新增 AUTO_INCREMENT 列，DELETE 不会重置自增计数器，本覆盖即失效，
必须改回逐表 TRUNCATE（或显式重置自增），否则用例之间会因自增值延续而互相污染。
当前校验：`grep -rn "AUTO_INCREMENT\|autoincrement=True" Service/app Service/migrations` 为 0 处。
"""

import pytest


@pytest.fixture()
def clean_tables(db_engine, migrated):
    """每例前清空全部业务表（排除 alembic_version，保留迁移状态）。"""
    with db_engine.connect() as conn:
        conn.exec_driver_sql("SET FOREIGN_KEY_CHECKS=0")
        try:
            tables = conn.exec_driver_sql(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = DATABASE() AND table_type = 'BASE TABLE' "
                "AND table_name <> 'alembic_version'"
            ).scalars().all()
            for table in tables:
                conn.exec_driver_sql(f"DELETE FROM `{table}`")
        finally:
            conn.exec_driver_sql("SET FOREIGN_KEY_CHECKS=1")
            conn.commit()
    yield
