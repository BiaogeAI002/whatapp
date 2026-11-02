# API10 / F10-A 联系人与同意内核本地验收

> 当前状态（2026-11-01）：REV-016 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`27ce5fd`）；见[补审报告](REV-016-024-TECHNICAL-REVIEW.md)。
> 下文环境、步骤、测试数量和截图保留原验收时点；本次仅同步审核/合并状态，未重新运行浏览器或外部服务。未覆盖项指原切片边界，后续进展见[任务清单](TASKS.md)。

日期：2026-10-26。范围：租户 M-only 联系人、标签、PII 读取边界、追加式同意历史和退订。文件导入、导出、公开订阅确认、营销发送与供应商号码注册检查不属于本切片。

## 环境

| 项 | 值 |
| --- | --- |
| 管理端 | `http://127.0.0.1:5174` |
| 后端 | `http://127.0.0.1:8101` |
| 数据库 | `wa_f10a_acceptance_test`，rev19 `e6b9c1d3f5a7` |
| 浏览器 | 隔离 headless Chrome，通过 DevTools Protocol 驱动 |
| 租户 | `acme-f10a` |
| 权限身份 | `f10a-admin`：read/write/PII/consent；`f10a-reader`：仅 read |
| 数据 | 验收号码 `+8613900001234`，标签 `browser`/`customer`，同意证据均为虚构 |

账号、密码和联系人只存在于隔离测试库；验收后停止临时服务。截图中的号码、trace 和身份均为本地合成数据。

## 浏览器流程

| 编号 | 操作 | 实际结果 |
| --- | --- | --- |
| A10-MAN01 | `f10a-admin` 登录并打开 `/contacts` | 页面显示 `F10-A · connected`，真实 API 返回空列表和联系人读取说明 |
| A10-MAN02 | 新建联系人并填写 `13900001234`、CN、名称、来源和两个标签 | 201；页面显示规范化完整号码 `+8613900001234`、标签和来源；未出现导入入口 |
| A10-MAN03 | 编辑名称与标签 | 200；联系人版本 1→2，标签由 `browser,vip` 更新为 `browser,customer` |
| A10-MAN04 | 用名称和标签筛选 | 命中同一联系人；服务端收到 `q` 与 `tag`，筛选后仍显示正确标签 |
| A10-MAN05 | 在 `/consents` 登记 marketing grant | 201；追加 `signed_form / browser-grant / policy-browser-v1` |
| A10-MAN06 | 登记 marketing withdraw | 201；联系人 `suppressed=true`，页面显示“已屏蔽”；历史按时间倒序保留 grant 与 withdraw |
| A10-MAN07 | 登记 opt-out | 确认后 204；追加 `member_request / browser opt-out / manual-opt-out-v1`，未删除旧事件 |
| A10-MAN08 | 切换到 `f10a-reader` 并打开 `/contacts` | 只显示 `+86****1234`；完整号码不进入 DOM；新建与编辑按钮均不存在 |

脚本逐项检查了页面文本，并未只依赖 API 结果。联系人页专项区域不包含导入或营销发送操作；同意页不包含公开订阅确认入口。

## 结果

```json
{
  "status": "passed",
  "admin_full_phone": true,
  "contact_create_edit_search_tag": true,
  "consent_grant_withdraw_opt_out": true,
  "reader_masked_and_read_only": true
}
```

证据：

- [管理员联系人页](artifacts/f10a/01-contacts-admin.png)
- [同意与退订历史](artifacts/f10a/02-consents-history.png)
- [只读成员遮罩视图](artifacts/f10a/03-contacts-reader-masked.png)

## 自动化门禁

- rev19 隔离库升级、schema/权限/menu 断言、downgrade→upgrade→`alembic check`：通过。
- contacts 真实 MySQL 集成：4 passed。
- Service 全量：702 passed；line 94.51% / branch 82.09%。
- API Client：35 passed；typecheck、lint 通过。
- Admin：205 passed；typecheck、lint、build 通过。
- Ruff 与 mypy 108 个源码文件：通过。
- OpenAPI lock 定向检查：4 passed。
- OpenAPI 锁双跑 SHA-256：`f6b01596838bc51b2c8eafb345febe013dbebbc70929e248b74bbd0893d78eaf`。

## 决定与边界

F10-A 的联系人、标签、PII 权限、CAS 编辑、追加式同意和退订满足 AC10.01A，注册表将 `/contacts` 与 `/consents` 标为 `connected`。`/contact-imports` 保持 `demo-only`；F10.02 的公开来源核验、F10.01/F10.03 的导入导出和后续营销发送继续独立推进。
