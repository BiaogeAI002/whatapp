# Service/app/contracts/

## 目录作用

全局契约层：所有接口共用的错误封套、成功包装、分页与版本 DTO，以及不依赖数据库的契约面路由（health/version）。本目录是 `Service/contracts/openapi.lock.json` 锁定工件的内容源；业务 API 组一律不在此接入。

## 文件列表与功能

| 文件 | 功能 |
| --- | --- |
| `__init__.py` | 包标记（空） |
| `routes.py` | `GET /health`（`HealthStatus`，无 DB 依赖，供进程探活）与 `GET /version`（`VersionInfo`）；`tags=["contracts"]`，业务路由禁止写入 |
| `schemas.py` | `ErrorEnvelope`（封套内部形状）、`ErrorDetail`（field+reason）、`Error`/`ErrorBody`（传输层 `{error, trace_id:UUID}`）、`SingleEnvelope[T]`（单资源 `{data, trace_id}`）、`ListEnvelope[T]`+`PageMeta`（游标分页：limit 1-100、`next_cursor` 为空即末页）、`Page[T]`（T01 遗留偏移分页，未被任何路由引用，仅存于既有测试）、`API_VERSION="0.3.0"`（`/version` 与 OpenAPI info.version 的单一来源）、`VersionInfo`、`IDEMPOTENCY_KEY_HEADER`（`Idempotency-Key` 头名常量） |

## 必要流程

```bash
# 仓库根：契约变更后重导出锁定工件
make export-contract
# 等价于：cd Service && uv run python scripts/export_openapi.py

# 从锁工件生成 TS 类型并确认无漂移（仓库根）
pnpm --filter @wa/api-client run generate
git diff --exit-code packages/api-client/src/generated

# 契约测试（Service 下）
uv run pytest --no-cov tests/integration/contracts tests/unit/contracts
```

## 开发指导规范

- 只放全接口共用的形状；领域 DTO 留在 `modules/<domain>/schemas.py`，不得搬进本目录。
- 新端点分页一律用 `PageMeta`/`ListEnvelope` 游标形状；`Page` 偏移分页仅保留给既有测试，新代码禁止引用。
- 版本只改 `API_VERSION` 一处：`main.py` 的 OpenAPI info.version 与 `/version` 响应自动跟随。
- 改动任何 DTO 或契约路由后必须重跑 `make export-contract` 并同批生成客户端；锁工件与实现不同批视为违约。
- 错误体 `message` 用户可读且永不回显 secret；`details` 只能是 `ErrorDetail` 列表。

## 业务逻辑

- 成功封套固定 `{data, trace_id}`；列表再加 `page{limit, next_cursor}`；错误封套固定 `{error:{code,message,details}, trace_id}`，`trace_id` 与 `X-Request-ID` 同源且不在 `error` 内重复。
- `/health` 不触达数据库：数据库故障时仍可返回 `{"status":"ok"}`，用于区分“进程存活”与“依赖可用”，避免探活被下游故障拖垮。
- 登录/MFA 等单次预认证凭据不使用 `Idempotency-Key` 机制；该头留给业务创建类端点（相关端点未实现，常量先行登记）。
