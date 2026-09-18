"""数据库基建：BINARY(16) UUID 列在真实 MySQL 上往返（DATA-MODEL-SPEC D01）。"""

import os
import uuid

import pytest
from sqlalchemy import Column, select
from sqlalchemy.orm import Session

from app.core.db_types import UUIDBinary

# CI 常规测试步骤刻意不注入 DATABASE_URL（历史教训：env 会经 pydantic-settings
# 泄漏进测试进程）；缺配置时跳过本模块而非让全套件失败
pytestmark = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"),
    reason="需要真实 MySQL（本地 make up 或 CI db 步骤）",
)


def test_uuid_binary_roundtrip(engine, fresh_tables):
    class T(fresh_tables):
        __tablename__ = "t_uuid_roundtrip"
        id = Column(UUIDBinary(), primary_key=True)

    T.__table__.create(engine)
    try:
        with Session(engine) as s:
            raw = str(uuid.uuid4())
            # 入库走标准 UUID 字符串，驱动层转 16 字节；读出必须还原成同一字符串
            s.execute(T.__table__.insert().values(id=raw))
            (got,) = s.execute(select(T.id)).one()
            assert got == raw
    finally:
        # 用例结束即删表，wa_skeleton 不留测试残留
        T.__table__.drop(engine)
