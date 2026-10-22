# API04 本地浏览器人工验收记录

日期：2026-10-21。范围：F04 工作台 partial 聚合与功能目录（`GET /api/v1/dashboard`、`GET /api/v1/products`）。账号密码不入库；租户代码与用户名如下，凭据见本次本机交付记录。

## 环境与账号

| 项 | 值 |
| --- | --- |
| 前端入口 | Vite dev（5173/5174，代理至本机 8100） |
| 后端 | uvicorn 容器 `wa-api04-acceptance`（docker 网络，宿主 8100） |
| 数据库 | `wa_local_acceptance_test`（验收前重建为干净种子） |
| 租户代码 | `acme-api04` |
| 登录名 | `m-api04`（邮箱 `m.api04@example.test`） |
| 权限 | 仅 `tenant.read`；非管理员权限，登录无 MFA 挑战 |

说明：验收前测试库已被全量测试清库重建，API03 验收的旧账号（`acme-75f5cfba`）不在本库；本轮为 API04 专用种子账号。

## 步骤与结果

| 编号 | 操作 | 预期 | 实际结果 |
| --- | --- | --- | --- |
| MAN01 | `/login` 填租户代码/用户名/密码登录 | 200 直登，无 MFA 挑战，获得 `wa_session` | 通过；无 MFA 登录挑战 |
| MAN02 | 登录后查看工作台首页 | 顶部警告"数据源未接入：metrics、recent_conversations、rankings"，无占位 KPI 数字 | 通过；横幅逐字匹配，未出现占位数值 |
| MAN03 | 打开 `/products` | 4 条目录全部"未验证"，原因 `CAPABILITY_UNVERIFIED`，无启用/激活类按钮 | 通过；4 行与预期一致（按钮缺失另由 `ProductsView.test.ts` 自动化断言覆盖） |
| MAN04 | F12 Network 检查 `GET /api/v1/dashboard` | 200；`status=partial`、`metrics=null`、三个空数组、`errors` 恰为 3 条 `SOURCE_NOT_READY` | 通过；响应体逐字段核对一致，`trace_id=c8f519dd-b919-4f48-9a53-f8a6b80c8301` |
| MAN05 | 无痕窗口直开 `http://127.0.0.1:8100/api/v1/products` | 401 `AUTH_REQUIRED`，含独立 trace_id | 通过；响应体 `{"error":{"code":"AUTH_REQUIRED",...}}`，`trace_id=38701e89-3f23-4dd9-a886-009657c27a53` |

## 结论

- API04 两条端点的认证门、权限语义、partial 降级与目录白名单在真实浏览器链路上与契约一致。
- 数字状态码（200/401）经 Network 面板确认；响应体证据已逐字段记录。
- 遗留边界不变：真实 KPI/最近会话/排行数据源按 T10 计划接入（依赖 T05/T07/T09 与 DEC05）。
