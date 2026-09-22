"""数据库会话与引擎。生产用 Settings.database_url；测试指向真实 MySQL 8.4 测试库。"""

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


class Base(DeclarativeBase):
    """全部业务模型基类；alembic env.py 以 Base.metadata 生成迁移。"""


def make_engine(url: str) -> Engine:
    # pool_pre_ping：MySQL 长连接被服务端断开后自动重连，避免陈旧连接报错
    return create_engine(url, pool_pre_ping=True, echo=False)


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    # API 请求内提交后仍需读对象（响应序列化），故不 expire_on_commit
    return sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)


_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None


def session() -> Session:
    """Return a request-scoped SQLAlchemy session using the configured MySQL URL."""
    global _engine, _session_factory
    if _session_factory is None:
        from app.core.config import Settings

        url = Settings().database_url
        if not url:
            raise RuntimeError("DATABASE_URL 未配置：身份数据库操作需要 MySQL 地址")
        _engine = make_engine(url)
        _session_factory = make_session_factory(_engine)
    return _session_factory()
