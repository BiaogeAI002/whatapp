# F10.03-A 授权联系人导出本地验收

> 当前状态（2026-11-01）：REV-021 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`27ce5fd`）；见[补审报告](REV-016-024-TECHNICAL-REVIEW.md)。
> 下文环境、步骤、测试数量和截图保留原验收时点；本次仅同步审核/合并状态，未重新运行浏览器或外部服务。未覆盖项指原切片边界，后续进展见[任务清单](TASKS.md)。

日期：2026-10-26。范围：M 成员按联系人读取权限生成有界 CSV；默认遮罩号码，只有显式请求且当前具备 PII 权限时才包含完整 E.164。

## 环境

| 项 | 值 |
| --- | --- |
| 前端 | 当前 worktree 的 Vite `http://127.0.0.1:5173` |
| 后端 | `wa-api-t03-test` / `http://127.0.0.1:8100` |
| 数据库 | 隔离验收库 `wa_t03_acceptance_test`，rev24 `e14b8c7d925a` |
| Worker | 当前 worktree 的 `export-worker` |
| 浏览器 | 隔离 Chrome DevTools Protocol `http://127.0.0.1:19226` |
| 合成租户 | `f1003-9cc6daa5` |

验收数据全部由 `scripts/f1003a_acceptance_seed.py` 创建，不使用真实联系人。

## 浏览器流程

| 编号 | 操作 | 实际结果 |
| --- | --- | --- |
| F10.03A-01 | `contacts.read` 成员登录 `/contacts` | 页面显示 `F10-A/F10.03-A · connected` 和“导出联系人” |
| F10.03A-02 | 遮罩成员打开导出，按 `tag=vip` 导出 | 不显示完整号码选项；CSV 下载成功，369 bytes |
| F10.03A-03 | 检查遮罩 CSV | UTF-8 BOM；只含 vip 未擦除联系人；`=SUM(1,1)` 被转义；无完整 E.164、lead 或 erased 联系人 |
| F10.03A-04 | PII 管理员登录，显式勾选完整号码并导出 | CSV 375 bytes；同时包含完整 E.164 和遮罩号码 |
| F10.03A-05 | 通过同一 M 会话请求 HEAD 与单段 Range | HEAD `200`；Range `206`，返回 10 bytes |
| F10.03A-06 | 清除 Cookie 后以同一管理员重新登录，复用旧 ticket | `403 DOWNLOAD_SUBJECT_MISMATCH` |

数据库最终计数：

```text
contacts:         4 (active=3, erased=1)
export_jobs:      3
export_files:     3
download_tickets: 3
```

证据：

- [真实 Chrome 联系人导出截图](artifacts/f10.03a/01-contact-export.png)
- [机器可读验收结果](artifacts/f10.03a/acceptance-result.json)
- 复现脚本：`scripts/f1003a_acceptance_seed.py`、`scripts/f1003a_browser_acceptance.py`

## 自动化覆盖

- masked 成员可创建和下载 contact export。
- 无 `contacts.read` 不能查看或下载。
- `include_full_phone=true` 缺少 `contacts.pii.read` 时创建返回 403。
- worker 执行前重验 `contacts.read`；完整号码模式同时重验 PII。
- ticket 签发的网关每次重验 dataset 对应权限；签发后撤销 PII 返回 403。
- tag/source/suppressed 过滤、同请求幂等、异请求 409、跨租户 404。
- 擦除联系人始终排除；稳定顺序为 `created_at,id`。
- 固定字段白名单、UTF-8 BOM、公式防护、10,000 行/10 MiB 上限。
- 现有 import_errors 导出和下载行为保持通过。
- Service 全量：808 passed；独立覆盖率门禁 line 93.12% / branch 80.19%，均达到 80%。

## 冻结边界

- F10.03-A 只关闭联系人 CSV 导出与检索范围。
- 不提供任意数据库字段、消息正文、同意历史、营销发送或号码注册状态。
- 不提供公开 URL、对象存储重定向或跨模块文件浏览。
- Export File 物理清理、File 引用删除、通用 `/files` 页面继续归 F20.02 后续。
- REV-021 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`27ce5fd`）；见[补审报告](REV-016-024-TECHNICAL-REVIEW.md)。
