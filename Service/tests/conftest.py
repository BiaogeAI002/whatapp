"""测试夹具：真实 MySQL（DATABASE_URL 注入），先提供最小 engine/fresh_tables。"""

import os

import pytest
from sqlalchemy import event


def _test_url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        # CI 常规测试步骤刻意不注入业务 env：缺配置时跳过依赖库的用例，
        # 不终止整个测试会话（全套件仍可绿）
        pytest.skip(
            "DATABASE_URL 未配置：需要真实 MySQL（本地 make up；CI 注入步骤随 T02-P1 Task 9 落地）"
        )
    return url


@pytest.fixture(scope="session")
def engine():
    url = _test_url()
    from app import db

    eng = db.make_engine(url)

    @event.listens_for(eng, "connect")
    def _fk_off(dbapi_conn, _):
        # 用例自建/自删表时顺序不定，连接级关闭外键检查，避免清理顺序引发失败
        cursor = dbapi_conn.cursor()
        cursor.execute("SET FOREIGN_KEY_CHECKS=0")
        cursor.close()

    yield eng
    eng.dispose()


@pytest.fixture()
def fresh_tables(engine):
    """每次用例给一个干净的声明基类：测试通过 T.__table__.create/drop 自管表生命周期。"""

    from sqlalchemy.orm import DeclarativeBase

    class _Holder(DeclarativeBase):
        pass

    yield _Holder
