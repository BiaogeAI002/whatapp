"""BINARY(16) UUID 列：库内 16 字节，Python 侧 str(uuid)（DATA-MODEL-SPEC D01）。"""

import uuid

from sqlalchemy import BINARY, TypeDecorator


class UUIDBinary(TypeDecorator):
    """BINARY(16) UUID 列类型。

    入参接受 str(uuid)/uuid.UUID/bytes（含 bytearray）/None，统一落库为 16 字节大端；
    读出还原为标准 36 位字符串，模型层不接触原始字节。
    """

    impl = BINARY(16)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        # 已携带 16 字节原始值的输入（如迁移回填、行复制）直接放行，
        # 避免落入 uuid.UUID(str) 分支抛晦涩 AttributeError
        if isinstance(value, (bytes, bytearray)):
            return bytes(value)
        return (uuid.UUID(value) if isinstance(value, str) else value).bytes

    def process_result_value(self, value, dialect):
        # 读出还原为标准 36 位字符串，模型层不接触原始字节
        if value is None:
            return None
        return str(uuid.UUID(bytes=value))
