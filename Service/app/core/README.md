# Service/app/core/

## 目录作用

跨领域横切设施：应用配置与生产启动 fail-closed 校验、统一异常封套与通用错误码、BINARY(16) UUID 列类型、结构化 JSON 日志、request_id 上下文。本目录不承载业务规则；通用错误码在此单一登记，身份域业务码登记在 `modules/identity/security.py`。

## 文件列表与功能

| 文件 | 功能 |
| --- | --- |
| `__init__.py` | 包标记（空） |
| `config.py` | `Settings`（pydantic-settings，读 `.env`）：`app_env` 限 development/test/production；生产缺 `secret_key`/`database_url`/`mfa_encryption_keys`/`mfa_active_key_id` 拒绝启动，MFA 密钥须 URL-safe base64 解出 32 字节、key id 匹配 `^[a-z0-9-]{1,32}$` 且 active id 必须在密钥表内；`signing_secret` 非生产回退 `dev-insecure-<env>` |
| `errors.py` | `AppError`（code/message/status/details/headers）与通用错误码表（`INVALID_REQUEST`/`AUTH_REQUIRED`/`FORBIDDEN`/`RESOURCE_NOT_FOUND`/`METHOD_NOT_ALLOWED`/`STATE_CONFLICT`/`VALIDATION_FAILED`/`RATE_LIMITED`/`INTERNAL`）；`install_exception_handlers` 把 AppError、参数校验、HTTPException、未捕获异常统一转 `{error, trace_id}` 封套；参数校验 details 只留 field/reason，整体丢弃 pydantic 原生 input/ctx（防口令回显）；429 支持透传 `Retry-After` 响应头 |
| `db_types.py` | `UUIDBinary`：BINARY(16) 大端落库、读出还原 36 位字符串（DATA-MODEL-SPEC D01）；入参接受 str/UUID/bytes/None，迁移回填的裸字节直接放行 |
| `logging.py` | `JsonFormatter` 输出 ts/level/logger/msg/request_id/exc 单行 JSON；`configure_logging` 幂等装配 stdout handler，日志不携带 secret |
| `request_id.py` | `ContextVar` 与 `get/set` 助手；默认 `"-"`，中间件每请求 set、请求结束 reset，不泄漏给同 context 的后续任务 |

## 必要流程

```bash
cd Service
uv run pytest --no-cov tests/unit/core     # config/errors/request_id/coverage_gate 单测
uv run ruff check app/core && uv run mypy app
# 生产配置 fail-closed 自检：缺运行时密钥应拒绝启动（抛 ValidationError 即符合预期）
APP_ENV=production uv run python -c 'from app.core.config import Settings; Settings()'
```

## 开发指导规范

- 通用错误码只在 `errors.py` 登记；新增或改名必须同步 `docs/api/API-CONTRACT.md` §1 错误表。业务码（如 `INVALID_CREDENTIALS`、`CHALLENGE_LOCKED`）不得写进本目录。
- `AppError.message`/`details` 是用户可读文本：禁止携带 secret、原始 SQL、堆栈；5xx 统一映射 `INTERNAL`，细节走 `logger.exception`。
- 参数校验错误的 `field` 取 pydantic `loc` 去掉首段来源前缀后按点拼接；`input`/`ctx` 永不出网。
- `Settings` 新增生产必需项时，同步补 `_production_requires_runtime_config` 的缺失清单与 `tests/unit/core/test_config.py`。
- `UUIDBinary` 列语义变更须与 `DATA-MODEL-SPEC.md` D01 和 Alembic 迁移同批修改，不得只改类型不改迁移。

## 业务逻辑

- 生产启动即 fail-closed：缺密钥、库地址或 MFA 密钥直接拒绝启动，骨架不携带可运行的假生产环境。
- 429 `RATE_LIMITED` 按契约携带 `Retry-After` 秒数，供登录节流回报剩余锁定时间（调用方见 identity 服务层）。
- 错误封套 `trace_id` 与 `X-Request-ID` 同源，认证失败、校验失败等事件可在不打印凭据的前提下按请求串联追踪。
- 未映射状态码的兜底语义固定：5xx → `INTERNAL`，其余 4xx → `INVALID_REQUEST`，只有 422 才是 `VALIDATION_FAILED`（参数校验失败不与一般客户端错误混用）。
