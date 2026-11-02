# API10 / F10.01-A 联系人手工导入本地验收

> 当前状态（2026-11-01）：REV-017 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`27ce5fd`）；见[补审报告](REV-016-024-TECHNICAL-REVIEW.md)。
> 下文环境、步骤、测试数量和截图保留原验收时点；本次仅同步审核/合并状态，未重新运行浏览器或外部服务。未覆盖项指原切片边界，后续进展见[任务清单](TASKS.md)。

日期：2026-10-26。范围：最多 1,000 行的手工号码列表/结构化行、行级校验、变量冲突选择、确认 Job 和联系人复用。CSV/XLSX 文件上传、扫描、下载票据与导出不在本切片。

## 环境

| 项 | 值 |
| --- | --- |
| 管理端 | `http://127.0.0.1:5174/contact-imports` |
| 后端 | `http://127.0.0.1:8101` |
| 数据库 | `wa_f10a_acceptance_test`，rev20 `f7ca0b2d4e61` |
| 租户 | `acme-f10a` |
| 完整权限 | `f10a-admin`，含 `contacts.import` 与 `contacts.pii.read` |
| 非 PII 权限 | `f10a-reader`，含 `contacts.import`，不含 `contacts.pii.read` |
| 浏览器 | 隔离 headless Chrome + DevTools Protocol |
| Worker | `app.workers.contact_import_worker`，验收时按阶段执行 `--once`；Compose 已增加常驻服务 |

验收数据均为合成号码。既有抑制联系人为 `+8613900001234`；本次输入同时包含新号码、格式错误行、完全重复行、同号码变量冲突和既有抑制联系人。

## 浏览器流程

| 编号 | 操作 | 实际结果 |
| --- | --- | --- |
| F10.01A-MAN01 | 以结构化行提交 6 行 | 202；创建 Import 与 `contact_import_validate` Job，页面记录 Import ID |
| F10.01A-MAN02 | 运行 validation worker | 结果为 2 valid、1 error、1 duplicate、1 conflict group；确认前新号码联系人写入数为 0 |
| F10.01A-MAN03 | 查看冲突预览 | 两组冲突行显示同一掩码号码，必须明确选择保留行 |
| F10.01A-MAN04 | 选择“冲突 C”并重新校验 | config hash/version 更新；选中行转为 valid，未选行转为 duplicate 且标记 `CONFLICT_NOT_SELECTED`；冲突组归零 |
| F10.01A-MAN05 | 点击确认导入 | 202 `contact_import_apply` Job；worker 开始前刷新页面仍恢复 `processing` 状态和 URL 中的 Import ID |
| F10.01A-MAN06 | 运行 apply worker | Import → completed；新号码创建 2 个联系人，既有联系人被复用 |
| F10.01A-MAN07 | 检查既有抑制联系人 | `suppressed=true` 保持，导入中的显示名称没有覆盖原名称、标签或同意状态 |
| F10.01A-MAN08 | 无 PII 权限身份打开同一 Import | 行号码显示 `+86****3101`，完整号码不进入页面 |

浏览器脚本同时确认页面没有文件上传控件、营销发送或同意创建入口。

## 结果

```json
{
  "status": "passed",
  "pre_confirm_new_contacts": 0,
  "completed_new_contacts": 2,
  "existing_suppressed": true,
  "existing_name_overwritten": false,
  "reader_phone_masked": true,
  "processing_refresh_restored": true
}
```

证据：

- [冲突预览与逐行结果](artifacts/f10.01a/01-conflict-preview.png)
- [确认并处理完成](artifacts/f10.01a/02-import-completed.png)
- [无 PII 权限的脱敏视图](artifacts/f10.01a/03-import-masked-reader.png)

## 自动化门禁

- 联系人导入 + F10-A 真实 MySQL 定向：16 passed。
- contacts.import 真实 MySQL 合并套件：12 passed。
- Service 全量：714 passed；line 93.82% / branch 81.43%。
- rev20 隔离库 upgrade→downgrade→upgrade→`alembic check`：通过。
- API Client：36 passed；typecheck、lint 通过。
- Admin：209 passed；typecheck、lint、build 通过。
- Ruff、mypy：通过。
- `docker compose -f infra/t03/compose.yml config --quiet`：通过。
- OpenAPI lock 双跑 SHA-256：`fed45063017d68267f29c776446cb4fa597e7b7d7e611e88a22238cb58ca7ec3`。

## 决定与边界

F10.01-A 手工导入满足手工行/号码列表、服务端校验、行级错误、显式冲突决议、Hash/If-Match、持久幂等、worker 恢复、PII 权限和 suppression 保留，可标记为本地 connected。

F10.01 整体仍未完成。CSV/XLSX 文件导入需在 F20 通用文件域提供可信 `file.ready` 后接入同一验证内核；错误清单下载、联系人导出与下载票据继续归 F10.01-C/F10.03。本切片不创建营销同意、不发送消息、不检查 WhatsApp 注册或活跃状态。

后续状态：F10.01-C 错误清单下载与 F20.01-B 下载票据已在 2026-10-26 的后续切片接入并通过真实 Chrome；证据见 `docs/delivery/API10-F1001C-LOCAL-MANUAL-TEST.md`。联系人全量导出仍归 F10.03。
