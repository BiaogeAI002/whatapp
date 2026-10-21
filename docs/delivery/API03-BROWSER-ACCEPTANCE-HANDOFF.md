# API03 浏览器验收交接记录

更新日期：2026-10-19

本机可执行步骤、账号入口、租户代码/ID、表单值和预期结果见 [API03 本地人工测试清单](API03-LOCAL-MANUAL-TEST.md)。2026-10-19 已通过本机 Vite 入口跑通 24 项真实 HTTP 检查；浏览器交互仍待按清单记录，不自动标记为通过。

后续复验：已修复支持页平台会话恢复和缺少登录入口的问题，独立 Chrome 桌面正向流程（M/P 登录→刷新恢复→申请→批准→S 只读→退出）已实际通过，证据见上述本地清单末节。以下原环境缺浏览器的叙述为历史检查点，当前未完成项以本地清单为准，整体状态仍为 adapter-ready。

当前 S 恢复以 GET /support-auth/me 的服务端白名单视图为准，已移除 sessionStorage 依赖；清空本地存储后新开标签页、刷新和退出也已通过 Chrome。无须因本地会话信息缺失而重新创建 S。完整分支 MySQL 回归 494 passed，前端 Admin 144/API Client 22 passed，详见本地清单和 ACCEPTANCE 当前恢复子范围记录。

本记录用于在另一台具备 Chromium/Chrome 浏览器环境的机器上完成 API03 支持访问和 S 支持会话验收。当前代码已冻结到 F01–F03，F04–F22 不属于本次验收。

## 当前检查点

```text
仓库：BiaogeAI002/whatapp
分支：feat/log01-observability
提交：49ea10b docs: freeze f01-f03 acceptance boundary
```

当前已 push 到：

```text
origin/feat/log01-observability
```

本机已验证：

- Admin 全量测试：124/124
- API Client 测试：21/21
- Admin typecheck、lint、build：通过
- API Client typecheck、lint：通过

浏览器验收尚未通过。原运行容器缺少 Chrome 分发包，安装系统依赖需要 root，并缺少 `libglib-2.0.so.0`。

## 另一台机器启动

```bash
git clone git@github.com:BiaogeAI002/whatapp.git
cd whatapp
git checkout feat/log01-observability
git pull --ff-only origin feat/log01-observability
pnpm install --frozen-lockfile
pnpm --filter @wa/admin dev --host 0.0.0.0
```

浏览器打开：

```text
http://127.0.0.1:5173/
```

如需真实后端联调，另一个终端启动后端并准备隔离测试数据库。没有测试账号、平台管理员和测试租户时，只能验收页面状态与请求行为，不能声称业务闭环通过。

## 验收顺序

### 1. 租户 M 会话

- 打开 `/login`，使用测试租户账号登录。
- 登录返回 MFA challenge 时，输入测试 TOTP。
- 刷新页面，确认会话恢复。
- 访问成员、组织、角色页面，确认页面显示 API 数据。
- 退出后访问受保护页面，确认回到登录。

### 2. 平台 P 会话

- 打开“租户管理”或“域名验证”。
- 点击“平台登录”。
- 使用平台测试账号登录并完成 MFA。
- 确认浏览器 Cookie 使用平台会话，不复用租户 M 会话。
- 确认租户列表使用 `data + page + trace_id`。
- 创建/更新租户时确认请求包含 `X-CSRF-Token`、`Idempotency-Key`，更新还包含 `If-Match`。

### 3. 支持访问申请

- 平台 P 会话打开“支持访问审批”。
- 填写测试租户 ID、原因、动作和资源范围 JSON。
- 提交后确认申请状态为 `pending`。
- 确认页面没有显示“已建立 S 会话”。
- 确认响应使用 `201` 和 `data + trace_id`。

### 4. M 审批

- 使用具有 `support.approve` 的 M 会话打开审批列表。
- 批准一个待处理申请。
- 确认请求包含 `X-CSRF-Token`、`If-Match: "<request.version>"` 和 `Idempotency-Key`。
- 确认批准范围没有超过申请范围。
- 使用旧版本重复批准，预期 `409 VERSION_CONFLICT`。
- 没有审批权限时，预期 `403 FORBIDDEN`。

### 5. 创建 S 会话

- 回到平台 P 会话。
- 使用已批准 grant 创建 S 支持会话。
- 确认产生独立的 `wa_support_session` Cookie。
- 确认返回 DTO 只包含 `support_session_id`、`grant_id`、`tenant_code`、`allowed_actions`、`resource_scope`、`expires_at`。
- 不应返回 M/P token、token hash、数据库 tenant ID 或被支持成员凭据。

### 6. S 只读范围

- 访问支持会话页面。
- 确认 S CSRF 来自 `/api/v1/support-auth/csrf`。
- 读取 `/api/v1/support/members` 和 `/api/v1/support/organizations`。
- 只显示 grant 允许范围内的数据。
- S 页面不显示发送、编辑、授权、改密、创建任务或删除按钮。
- 使用 M Cookie 或 P Cookie 访问 S 资源，预期 `401`。
- grant 撤销后刷新 S 页面，预期 `401` 或明确会话失效。

### 7. S 退出

- 点击退出 S 会话。
- 确认请求包含 S CSRF。
- 确认只撤销当前 S 会话。
- 确认 M/P 会话没有被退出。

## JSON 和安全检查

成功响应：

```json
{"data": {}, "trace_id": "..."}
```

列表响应：

```json
{"data": [], "page": {"limit": 20, "next_cursor": null}, "trace_id": "..."}
```

错误响应：

```json
{"error": {"code": "VERSION_CONFLICT", "message": "...", "details": null}, "trace_id": "..."}
```

检查以下内容没有出现在页面、请求正文或错误提示中：密码、MFA 密钥或完整验证码、Cookie 值、token hash、完整手机号、非当前范围的 tenant ID、数据库凭据。

浏览器验收完成后，把结果补充到本文件，并同步进度矩阵。如果浏览器环境仍不可用，保持支持访问和 S 会话为 `adapter-ready`，不要标记为 `connected`。
