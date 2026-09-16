"""请求 ID 贯穿中间件、异常封套与日志：同一请求的日志与响应可对应。"""

import contextvars

request_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="-")


def get_request_id() -> str:
    return request_id_var.get()


def set_request_id(value: str) -> contextvars.Token[str]:
    return request_id_var.set(value)
