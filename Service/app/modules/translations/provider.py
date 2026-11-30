"""F07.03 translation provider adapter（仅 mock；真实供应商待 DEC07 合同）。

契约：translate 只接收正文与目标语言，返回译文或抛 TranslationError。
本模块日志只记录供应商名与长度，不记录正文，也不读取/输出任何密钥。
"""

import logging
import time
from typing import Protocol

from app.core.config import Settings

logger = logging.getLogger(__name__)


class TranslationError(Exception):
    """供应商错误；code 是可对外暴露的脱敏错误码。"""

    code = "TRANSLATION_PROVIDER_ERROR"


class TranslationTimeout(TranslationError):
    code = "TRANSLATION_TIMEOUT"


class TranslationProvider(Protocol):
    name: str

    def translate(self, text: str, target_locale: str) -> str: ...


class MockTranslationProvider:
    """本地确定性 mock：不联网、不花钱、不持有密钥。"""

    name = "mock"

    def __init__(
        self,
        *,
        timeout_seconds: float = 5.0,
        delay_seconds: float = 0.0,
        mode: str = "ok",
    ) -> None:
        self._timeout_seconds = timeout_seconds
        self._delay_seconds = delay_seconds
        self._mode = mode

    def translate(self, text: str, target_locale: str) -> str:
        logger.info(
            "translation provider=%s locale=%s chars=%d",
            self.name,
            target_locale,
            len(text),
        )
        if self._mode == "timeout" or self._delay_seconds > self._timeout_seconds:
            raise TranslationTimeout("翻译供应商超时")
        if self._delay_seconds > 0:
            time.sleep(self._delay_seconds)
        if self._mode == "error":
            raise TranslationError("翻译供应商返回错误")
        return f"[{target_locale}] {text}"


def build_provider(settings: Settings) -> TranslationProvider | None:
    """按配置构建供应商；未显式启用 mock 时返回 None（能力不启用）。"""

    if settings.translation_provider == "mock":
        return MockTranslationProvider(
            timeout_seconds=settings.translation_timeout_seconds,
            delay_seconds=settings.translation_mock_delay_seconds,
            mode=settings.translation_mock_mode,
        )
    return None
