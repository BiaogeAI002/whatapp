# Service/app/core/

## 目录作用

跨领域横切设施：应用配置与生产启动 fail-closed 校验、统一异常封套与通用错误码、BINARY(16) UUID 列类型、结构化 JSON 日志、request_id 上下文。本目录不承载业务规则；通用错误码在此单一登记，身份域业务码登记在 `modules/identity/security.py`。

## 文件列表与功能

| 文件 | 功能 |
| --- | --- |
| `__init__.py` | 包标记（空） |
| `config.py` | `Settings`（pydantic-settings，读 `.env`）：`app_env` 限 development/test/production；`LOG_LEVEL` 支持 DEBUG/INFO/WARNING/ERROR/CRITICAL（默认 INFO，不区分输入大小写，非法值拒绝启动）；生产缺 `secret_key`/`database_url`/`mfa_encryption_keys`/`mfa_active_key_id` 拒绝启动，MFA 密钥须 URL-safe base64 解出 32 字节、key id 匹配 `^[a-z0-9-]{1,32}$` 且 active id 必须在密钥表内；`signing_secret` 必须由 `secret_key` 提供（生产与非生产一致，无固定后备） |
| `errors.py` | `AppError`（code/message/status/details/headers）与通用错误码表（`INVALID_REQUEST`/`AUTH_REQUIRED`/`FORBIDDEN`/`RESOURCE_NOT_FOUND`/`METHOD_NOT_ALLOWED`/`STATE_CONFLICT`/`VALIDATION_FAILED`/`RATE_LIMITED`/`INTERNAL`）；`install_exception_handlers` 把 AppError、参数校验、HTTPException、未捕获异常统一转 `{error, trace_id}` 封套；参数校验 details 只留 field/reason，整体丢弃 pydantic 原生 input/ctx（防口令回显）；429 支持透传 `Retry-After` 响应头 |
| `db_types.py` | `UUIDBinary`：BINARY(16) 大端落库、读出还原 36 位字符串（DATA-MODEL-SPEC D01）；入参接受 str/UUID/bytes/None，迁移回填的裸字节直接放行 |
| `logging.py` | `JsonFormatter` 输出字段白名单 JSON，只有受控来源/事件可输出 method/path/status/duration_ms/code/completed；原始消息与参数省略，异常只留类型和末 20 个栈帧的文件名/行号/函数名；`configure_logging` 幂等装配 stdout handler，并统一 Uvicorn 日志出口 |
| `request_logging.py` | 纯 ASGI 请求中间件：验证或生成请求 UUID，写入 scope 和上下文；响应注入 X-Request-ID；记录路由模板、实际状态/耗时/completed；异常路径与非 HTTP scope 不泄漏上下文 |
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
- `AppError.message`/`details` 是用户可读文本：禁止携带 secret、原始 SQL、堆栈；5xx 统一映射 `INTERNAL`，日志不输出这些文本，异常诊断只留类型和栈帧位置。
- 参数校验错误的 `field` 取 pydantic `loc` 去掉首段来源前缀后按点拼接；`input`/`ctx` 永不出网。
- `Settings` 新增生产必需项时，同步补 `_production_requires_runtime_config` 的缺失清单与 `tests/unit/core/test_config.py`。
- `UUIDBinary` 列语义变更须与 `DATA-MODEL-SPEC.md` D01 和 Alembic 迁移同批修改，不得只改类型不改迁移。

## 业务逻辑

- 生产启动即 fail-closed：缺密钥、库地址或 MFA 密钥直接拒绝启动，骨架不携带可运行的假生产环境。
- 429 `RATE_LIMITED` 按契约携带 `Retry-After` 秒数，供登录节流回报剩余锁定时间（调用方见 identity 服务层）。
- 错误封套 `trace_id` 与 `X-Request-ID` 同源，认证失败、校验失败等事件可在不打印凭据的前提下按请求串联追踪。
- 未映射状态码的兜底语义固定：5xx → `INTERNAL`，其余 4xx → `INVALID_REQUEST`，只有 422 才是 `VALIDATION_FAILED`（参数校验失败不与一般客户端错误混用）。

## LOG01 日志边界

- 一次 HTTP 请求一条 `http_access`；业务错误另外记录 `business_error`，校验错误/HTTP 错误/未捕获异常分别分类。状态 >=500 或未完成的请求记 ERROR，4xx 记 WARNING，成功记 INFO。
- 日志 `path` 只取匹配路由模板（例如 `/members/{member_id}`），未匹配请求取 `<unmatched>`。不记录 URL/query、请求或响应正文、认证头、Cookie、业务 message/details、数据库参数、异常消息或源代码行。
- 日志来源白名单目前为 errors/request_logging，未知来源仅输出固定“消息已省略”标签和基础元数据；第三方源不能只通过 event 属性或 app.* 名称获得结构化字段权限。
- Uvicorn 原始文本 handler 重定向至受控 JSON handler，其原始 access logger 禁用以避免重复或原始 URL 泄漏。另行安装的自定义 handler 必须遵守相同策略，不对任意新安装的日志出口作脱敏保证。
- 流式响应/后台任务在发头后失败不能改变已发 HTTP 状态；访问日志保留实际状态并记 `completed=false`、ERROR。最外层 500 handler 用 scope 中的请求 ID 关联响应和日志，而不依赖已恢复的 ContextVar。
- LOG01 是运行诊断设施，不是业务审计表、投递日志或日志采集/保留系统；这些仍受 LOG02-LOG04 前置决策约束。
