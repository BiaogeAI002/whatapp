from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from app.core.config import Settings

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

settings = Settings()
if not settings.database_url:
    raise RuntimeError("DATABASE_URL 未配置：迁移需要数据库地址")
config.set_main_option("sqlalchemy.url", settings.database_url)

from app import db  # noqa: E402
from app.modules.announcements import models as _announcement_models  # noqa: E402,F401
from app.modules.campaigns import models as _campaign_models  # noqa: E402,F401
from app.modules.connections import models as _connection_models  # noqa: E402,F401
from app.modules.contact_imports import models as _contact_import_models  # noqa: E402,F401
from app.modules.contacts import models as _contact_models  # noqa: E402,F401
from app.modules.content_presets import (  # noqa: E402,F401
    models as _content_preset_models,
)
from app.modules.conversations import models as _conversation_models  # noqa: E402,F401
from app.modules.developer import models as _developer_models  # noqa: E402,F401
from app.modules.dictionaries import models as _dictionary_models  # noqa: E402,F401
from app.modules.exports import models as _export_models  # noqa: E402,F401
from app.modules.files import models as _file_models  # noqa: E402,F401
from app.modules.identity import (  # noqa: E402,F401  模型注册进 Base.metadata
    models as _identity_models,
)
from app.modules.keywords import models as _keyword_models  # noqa: E402,F401
from app.modules.message_templates import models as _message_template_models  # noqa: E402,F401
from app.modules.notifications import (  # noqa: E402,F401
    models as _notification_models,
)
from app.modules.platform_jobs import (  # noqa: E402,F401
    models as _platform_job_models,
)
from app.modules.privacy import models as _privacy_models  # noqa: E402,F401
from app.modules.quick_replies import models as _quick_reply_models  # noqa: E402,F401
from app.modules.settings import models as _settings_models  # noqa: E402,F401
from app.modules.web_support import models as _web_support_models  # noqa: E402,F401

# T02+：迁移以模型 metadata 为准；后续每引入业务域，须在此 import 其 models
# 注册进 metadata，否则 autogenerate 误报删表。
target_metadata = db.Base.metadata


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(url=url, target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
