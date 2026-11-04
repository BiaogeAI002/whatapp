"""F11.01-A campaign validation worker entrypoint.

当前切片只处理 `campaign_validate`。message_template_sync 在 provider 不支持
模板能力时由同步 API 直接落 failed 作业，不经过本 worker。
"""

from app.main import create_app as _create_app  # noqa: F401
from app.modules.campaigns.validation import process_next_campaign_validation


def run_one() -> bool:
    return process_next_campaign_validation()
