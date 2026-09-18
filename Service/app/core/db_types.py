"""BINARY(16) UUID 列：库内 16 字节，Python 侧 str(uuid)（DATA-MODEL-SPEC D01）。"""

import uuid

from sqlalchemy import BINARY, TypeDecorator


class UUIDBinary(TypeDecorator):
    impl = BINARY(16)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        # 应用层只传标准 UUID 字符串（或 uuid.UUID 对象），入库前统一转 16 字节大端
        if value is None:
            return None
        return (uuid.UUID(value) if isinstance(value, str) else value).bytes

    def process_result_value(self, value, dialect):
        # 读出还原为标准 36 位字符串，模型层不接触原始字节
        if value is None:
            return None
        return str(uuid.UUID(bytes=value))
