# API08/T05-A API Key 与 K 连接读取本地验收

日期：2026-10-23。范围：F08.01A API key 创建、列表、轮换、撤销，以及 K 身份按 `resource_scope.connection_ids` 读取连接。用量聚合、额度管理、沙箱发送和 K 会话读取/发送不在本批次。

## 环境

| 项 | 值 |
| --- | --- |
| 管理端 | `http://127.0.0.1:5174` |
| 后端 | `http://127.0.0.1:8100` |
| 后端容器 | `wa-api-t03-test` |
| 数据库 | `wa_t03_acceptance_test`，rev11 |
| 验收租户/成员 | `acme-t04` / `dev-t05`，仅本地验收库 |
| K 认证 | `X-API-Key`，请求不携带 M Cookie |

验收成员已启用 MFA。密码与 TOTP secret 只通过环境变量提供，不写入仓库、日志或本文。验收创建的密钥均为本次临时数据，结束后均为 `revoked`。

## 浏览器与真实 HTTP 结果

| 编号 | 操作 | 实际结果 |
| --- | --- | --- |
| MAN01 | 浏览器登录并进入 `/api-keys` | 通过；密码与 MFA 登录成功，页面读取真实 API key 列表和可授权连接 |
| MAN02 | 在页面创建限定一个连接的密钥 | 通过；返回 201，一次性 secret 仅在创建弹窗可见 |
| MAN03 | 关闭 secret 弹窗 | 通过；组件内存中的 secret 被清空，页面不保留 localStorage、sessionStorage 或 URL 副本 |
| MAN04 | 使用 `curl -H "X-API-Key: <secret>"` 读取连接 | 通过；返回 200，只返回该 key scope 中的 1 个连接 |
| MAN05 | 同一请求同时携带 M Cookie 与 `X-API-Key` | 通过；返回 401 `AUTH_REQUIRED`，不猜测身份优先级 |
| MAN06 | K 访问 API key 管理和连接写路由 | 通过；`GET /api/v1/api-keys` 与 `POST /api/v1/connections` 均为 401 |
| MAN07 | 页面轮换密钥 | 通过；旧 secret 立即返回 401，新 secret 返回 200 |
| MAN08 | 页面撤销轮换后的密钥 | 通过；撤销完成后新 secret 返回 401 |
| MAN09 | 核对请求审计 | 通过；`api_requests` 记录 `/api/v1/connections`、GET、200、耗时和 trace_id，不记录 header、secret、query 或正文 |
| MAN10 | 核对最终页面 | 通过；列表只显示名称、prefix、scope、状态和版本，secret/hash 不在列表响应或页面中 |
| MAN11 | 两个并发请求使用同一创建幂等键 | 通过；真实 MySQL 竞争后只产生一个 API key 和一条幂等记录，只有一个响应返回 secret |
| MAN12 | 两个并发请求使用同一轮换幂等键 | 通过；只执行一次轮换，版本只从 1 升到 2，只有一个响应返回新 secret |
| MAN13 | 有效 K 请求触发未处理异常 | 通过故障注入；`api_requests` 记录 GET `/api/v1/connections` 和状态 500，原异常继续交给统一错误处理 |

最终浏览器结果：

```json
{
  "mfa_verified": true,
  "m_connection_count": 1,
  "k_connection_status": 200,
  "k_connection_count": 1,
  "ambiguous_m_plus_k_status": 401,
  "k_management_route_status": 401,
  "k_write_route_status": 401,
  "old_key_after_rotate_status": 401,
  "new_key_after_rotate_status": 200,
  "revoked_key_status": 401,
  "secret_cleared_after_modal": true
}
```

证据：

- 页面截图：`/tmp/t05a-api-keys.png`
- 浏览器结果：`/tmp/t05a-browser.json`
- 最新 K 连接读取 trace：`1d1854e5-dc9c-4dd6-8f2c-5714d1e88074`
- 验收脚本：`scripts/t05a_browser_acceptance.py`

初次脚本运行暴露了两个验收竞态：K 请求携带 M Cookie，以及轮换/撤销后未等待页面状态完成。修复为 curl 无 Cookie 请求，并等待可见且变化后的 secret 及目标行状态后，最终运行通过。产品接口在后端轮换和撤销后已立即拒绝旧密钥。

## 自动门禁

- rev11：upgrade → downgrade → upgrade → `alembic check` 通过。
- API key 生命周期 11/11；K 连接读取 6/6；rev11 迁移 2/2；developer 域 19/19。
- Service 干净隔离库：582 passed；line 94.20%，branch 82.72%，均高于 80% 门禁。
- Ruff：通过；mypy：78 个源码文件通过。
- OpenAPI 锁连续导出两次 SHA-256 一致；API Client 29/29，typecheck、lint 通过。
- Admin 166/166，typecheck、lint、production build 通过。保留既有 UnoCSS inspector 随机端口和主包超过 500 kB 两条非失败 warning。

复查加固先以 3 个失败测试复现并发创建死锁、并发轮换版本冲突和 K 500 漏审计，再完成原子竞争收敛与异常路径落库。端点权限、CSRF、操作者 scope 上限和轮换 `no-store` 也已加入真实 MySQL 测试。

REV-001 复查发现脚本此前只记录状态而不判定，接口回归时仍可能退出 0。现逐项硬校验 M/K 读取、M+K 混用、K 管理/写入、旧/新/撤销密钥状态；平台 P 或支持 S Cookie 与 K 混用也由后端回归覆盖并统一返回 401。脚本判定负例 11/11 通过。

## 决定

F08.01A 转 `connected`。该状态只覆盖 M 管理员 API key 生命周期和 K 限范围连接读取；`api-requests` 聚合页、开发者文档、沙箱发送、K 会话读取/发送、用量与额度管理仍保持 planned/demo 状态。
