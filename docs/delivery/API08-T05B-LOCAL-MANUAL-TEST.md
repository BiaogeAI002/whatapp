# API08/T05-B API 请求观测本地验收

日期：2026-10-23。范围：F08.02A API 请求明细和基础观测指标。本批只展示已持久化有效 K 请求的 HTTP 观测，不包含价格、套餐额度、usage ledger、账单、导出或沙箱。

## 环境

| 项 | 值 |
| --- | --- |
| 管理端 | `http://127.0.0.1:5174` |
| 后端 | `http://127.0.0.1:8100` |
| 后端容器 | `wa-api-t03-test` |
| 数据库 | `wa_t03_acceptance_test`，rev12 |
| 验收成员 | `acme-t04` / `dev-t05`，仅本地验收库 |
| 观测权限 | `api_requests.read`、`api_usage.read` |

密码和 TOTP secret 只通过环境变量提供，不写入仓库或本文。验收创建的临时 K key 已在结束时撤销。

## 真实浏览器与 K 流量

| 编号 | 操作 | 实际结果 |
| --- | --- | --- |
| MAN01 | M 密码 + MFA 登录 | 通过 |
| MAN02 | M 创建仅允许一个连接的临时 K key | 通过；secret 只在创建响应中存在 |
| MAN03 | K 读取 `/api/v1/connections` | 通过；200，返回范围内连接 |
| MAN04 | K 读取随机范围的连接详情 | 通过；404，使用 route 模板 `/api/v1/connections/{id}` |
| MAN05 | M 按 key 和时间窗读取 `/api/v1/api-requests` | 通过；返回 2 条记录，状态为 200、404，trace 与 K 响应一致 |
| MAN06 | M 按 key 读取 `/api/v1/api-usage`，group_by=route | 通过；2 请求、1 成功、1 客户端错误、成功率 0.5 |
| MAN07 | 打开 `/api-requests` 真实页面 | 通过；显示明细、状态标签、耗时、Key、Actor、Trace、汇总和 route 分组 |
| MAN08 | 检查页面敏感字段 | 通过；页面不包含 API key secret |
| MAN09 | 撤销临时 key 后再次调用 K | 通过；返回 401 |
| MAN10 | 清理本地验收数据 | 通过；T05B acceptance active key 数为 0 |

最新验收结果：

```json
{
  "request_count": 2,
  "request_statuses": [200, 404],
  "request_trace_ids": [
    "ace6029e-1adb-4e59-8be4-1925f8fa6f37",
    "bbe8e915-4e8f-4bfe-bfda-22a0d385c8a5"
  ],
  "usage_totals": {
    "request_count": 2,
    "success_count": 1,
    "client_error_count": 1,
    "server_error_count": 0,
    "other_count": 0,
    "success_rate": 0.5
  },
  "usage_routes": [
    "/api/v1/connections",
    "/api/v1/connections/{id}"
  ],
  "secret_leaked": false,
  "revoked_key_status": 401
}
```

证据：

- 页面截图：`/tmp/t05b-api-requests.png`
- 浏览器结果：`/tmp/t05b-browser.json`
- 验收脚本：`scripts/t05b_browser_acceptance.py`

## 自动门禁

- rev12：upgrade → downgrade → upgrade → `alembic check` 通过。
- 迁移测试 1/1；观测 API 6/6；developer 与 OpenAPI 契约定向 39/39。
- 请求明细：租户隔离、默认 24h、90 天上限、筛选、倒序分页、cursor 绑定筛选、模板 route 和 trace。
- 聚合：2xx/4xx/5xx/other 分类、actor/route 分组、空窗口 0/null、无占位数据。
- 权限：无 M 401；缺 `api_requests.read` / `api_usage.read` 403；usage 缺失时明细保持可见。
- Service 干净隔离库：590 passed；line 94.29%，branch 82.80%。
- Ruff、mypy 通过。
- OpenAPI 锁双跑 SHA-256 一致；API Client 31/31，typecheck/lint 通过。
- Admin 171/171，typecheck/lint/build 通过。保留既有 UnoCSS inspector 随机端口和主包体积 warning。

## 决定

F08.02A 转 `connected`。F08.02 的计费用量、价格和额度口径仍等待 DEC09；F08.03 沙箱、开发者文档、导出、K 会话读取/发送和计费后台不在本批。

## REV-002 复查增补（2026-10-25）

- 修复管理页把 `api_requests.read` 当整页总门禁的问题；仅有 `api_usage.read` 的成员现在可独立查看汇总，明细区域单独显示缺权限。
- 明确 `api_requests` 是有效 K 身份建立后的尽力运行观测。未知、撤销、过期、缺 scope、资源范围非法、M/K 混用和禁止路由不入表，观测写失败不改变业务响应。
- `trace_id` 是 correlation metadata；有效 UUID 格式的 `X-Request-ID` 可由调用方指定和复用，不能当唯一安全审计事件 ID。
- 2026-10-25 已批准：`api_requests.read` 可看同租户全部匹配明细和内部 UUID/trace；usage-only 只允许 route 聚合，身份筛选/actor 分组需要明细权限；当前不提供导出。
- DEC05 冻结原始记录 90 天；rev16 与有界清理 CLI 严格删除边界前数据，真实容量与慢查询证据继续归 REV-005。
- 最终回归包含 Service 全量 644 passed、line 94.47% / branch 82.90%、Admin 191/191 和 Alembic 零漂移。

REV-002 已于 2026-10-25 转 passed；这不等于生产容量或 OPS-001 发布证据完成。
