# F10.01-C / F20.01-B Import 错误清单下载本地验收

> 当前状态（2026-11-01）：REV-020 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`27ce5fd`）；见[补审报告](REV-016-024-TECHNICAL-REVIEW.md)。
> 下文环境、步骤、测试数量和截图保留原验收时点；本次仅同步审核/合并状态，未重新运行浏览器或外部服务。未覆盖项指原切片边界，后续进展见[任务清单](TASKS.md)。

日期：2026-10-26。范围：为已完成的联系人 Import 生成有界、脱敏的错误清单 CSV，并通过绑定当前 M 成员与当前认证会话的短时票据下载。

## 环境

| 项 | 值 |
| --- | --- |
| 前端 | 当前 worktree 的 Vite `http://127.0.0.1:5173` |
| 后端 | 当前 worktree 的 `wa-api-t03-test` / `http://127.0.0.1:8100` |
| 数据库 | 隔离验收库 `wa_t03_acceptance_test`，rev23 `c52a8e0f3d21` |
| Worker | 当前 worktree 的 `contact-import-worker` 与 `export-worker` |
| 浏览器 | 隔离 headless Chrome 与 Chrome DevTools Protocol `http://127.0.0.1:19226` |
| 合成租户 | `f10b-526998df`，仅用于本地验收 |
| Import | `451aa78b-8823-49f3-a226-d913e6af1a0e` |

验收数据全部由脚本生成，不使用真实联系人、真实手机号或生产文件。

## 浏览器流程

| 编号 | 操作 | 实际结果 |
| --- | --- | --- |
| F10.01C-01 | M 登录 `/contact-imports`，提交 4 行混合数据 | `total=4`、`valid=2`、`error=1`、`duplicate=1`、`conflict=0` |
| F10.01C-02 | 解决变量冲突并确认 Import | Import 进入 `completed` |
| F10.01C-03 | 点击“下载错误清单” | 实际下载 `contact-import-errors-df3cdf6b.csv`，239 bytes |
| F10.01C-04 | 检查 CSV | UTF-8 BOM 存在；只含 error/duplicate 行；无 valid 行 |
| F10.01C-05 | 检查公式防护 | `=SUM(1,1)` 在 CSV 中序列化为 `'=SUM(1,1)` |
| F10.01C-06 | 用同一会话请求 `HEAD` 和单段 Range | HEAD `200`；Range `206`，返回 `bytes 0-9` 共 10 bytes |
| F10.01C-07 | 清 Cookie 后以同一成员重新登录，再使用原票据 URL | `403 DOWNLOAD_SUBJECT_MISMATCH`，票据不能跨认证会话复用 |
| F10.01C-08 | 检查页面状态与网络响应 | 页面显示 `F10.01-B/C · connected`；响应和页面均无存储键、对象存储 URL 或票据明文持久化状态 |

数据库最终计数：

```text
contact_imports: 1 (completed=1)
export_jobs:     2
export_files:    2
download_tickets: 2
consent_events:  0
messages:        0
```

证据：

- [真实 Chrome 完成页截图](artifacts/f10.01c/01-error-export.png)
- [机器可读验收结果](artifacts/f10.01c/acceptance-result.json)
- 复现脚本：`scripts/f1001b_acceptance_seed.py`、`scripts/f1001c_browser_acceptance.py`

## 安全与失败路径

真实 Chrome 覆盖主下载链、同会话 Range 和跨会话拒绝。以下需要精确控制数据库时间或权限的失败路径由真实 MySQL 集成测试覆盖：

- 到期或撤销的 ticket 返回 `410`。
- export 到期后不能创建新 ticket，返回 `410 DOWNLOAD_EXPORT_EXPIRED`。
- 当前 `contacts.import` 被撤销后，已签发 ticket 返回 `403 DOWNLOAD_SUBJECT_MISMATCH`。
- 跨租户或未知 ticket 返回 `404`，不泄露记录是否存在。
- worker 在生成前或生成中失去权限时把 export Job 置为失败，不产出可用文件。
- GET/HEAD 与 Range 每次重走同一套会话、成员、租户、权限、export 和 File 状态校验。

## 自动化门禁

最终门禁在提交前复核；本文件不把进行中的测试写成通过。

- F10 联系人导入、export、ticket 与 CSV 聚焦套件：56 passed；最终 export/ticket 定向复验：26 passed。
- Download ticket/gateway 定向安全测试：7 passed。
- rev23 独立库 `upgrade head → downgrade b41f7c9d2e10 → upgrade head → alembic check`：通过。
- rev23 明确断言 `export_jobs.version` 与 `download_tickets.version` 为 MySQL `UNSIGNED`。
- API Client：39 passed；typecheck、lint 通过。
- Admin：213 passed；typecheck、lint、production build 通过。
- Ruff `app tests scripts`、mypy、Compose config、`git diff --check`：通过。
- OpenAPI runtime lock 连续导出两次，SHA-256 均为 `9db51ba45b80bec79828f60cb40532c2f7817afe8b9e6f1ef4835d0db2ec1cc9`。
- Service 全量真实 MySQL：790 passed；独立覆盖率门禁 line 93.07% / branch 80.07%，门槛均为 80%。

## 冻结边界

F10.01-C 与 F20.01-B 标记 `connected`。本切片只支持固定数据集 `import_errors`：

- 不提供联系人全量导出；该能力仍归 F10.03。
- 不提供通用 `/files` 产品页、任意 File ticket 或公开下载链接。
- 不把 ticket 当 bearer token；复制 URL 不能脱离原 member/M auth session 使用。
- 不返回 302、对象存储签名 URL、storage key 或完整号码。
- 导出 File 到期后拒绝下载，但物理删除、引用与保留编排仍归后续 retention/OPS。
- REV-020 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`27ce5fd`）；见[补审报告](REV-016-024-TECHNICAL-REVIEW.md)。
