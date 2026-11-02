# F10.01-B 文件联系人导入本地验收

> 当前状态（2026-11-01）：REV-019 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`27ce5fd`）；见[补审报告](REV-016-024-TECHNICAL-REVIEW.md)。
> 下文环境、步骤、测试数量和截图保留原验收时点；本次仅同步审核/合并状态，未重新运行浏览器或外部服务。未覆盖项指原切片边界，后续进展见[任务清单](TASKS.md)。

日期：2026-10-26。范围：通过同租户、扫描通过的 CSV/XLS/XLSX File 创建联系人导入，复用 validation、变量冲突、apply 和刷新恢复流程。

## 环境

| 项 | 值 |
| --- | --- |
| 前端 | 当前 worktree 的 Vite `http://127.0.0.1:5173` |
| 后端 | 当前 worktree 的 `wa-api-t03-test` / `http://127.0.0.1:8100` |
| 数据库 | 隔离库 `wa_t03_acceptance_test`，rev22 `b41f7c9d2e10` |
| Worker | `contact-import-worker` + `file-scan-worker` |
| 扫描器 | 真实 ClamAV `stable`，健康检查通过 |
| 浏览器 | 隔离 headless Chrome 与 Chrome DevTools Protocol |
| 租户 | `f10b-e8b40fd0`，仅用于合成本地验收 |

验收文件全部由脚本合成。页面通过真实浏览器文件输入上传字节，不使用直接写表或伪造行结果。

## 浏览器流程

| 编号 | 操作 | 实际结果 |
| --- | --- | --- |
| F10.01B-01 | CSV 上传 intent → 私有 PUT → complete → ClamAV ready | 页面进入列映射，未暴露存储键或上传凭据 |
| F10.01B-02 | CSV 映射 phone/display_name/first_name 与自定义 `company` | 识别冲突，选择保留行后 validation 重新进入 ready |
| F10.01B-03 | 确认 CSV 导入并刷新页面 | `completed`；2 个选中行写入 2 个联系人，刷新恢复同一 Import |
| F10.01B-04 | XLS 重复上传、扫描、映射、冲突、确认与刷新 | 同一页面流程通过，`source_kind=xls`，2 个联系人 |
| F10.01B-05 | XLSX 重复上传、扫描、映射、冲突、确认与刷新 | 同一页面流程通过，`source_kind=xlsx`，2 个联系人 |
| F10.01B-06 | pending-upload File 启动导入 | `409 FILE_NOT_READY`，不读取字节、不创建 Import |
| F10.01B-07 | 页面状态下继续手工导入、权限隐藏、冲突、trace、跨租户和幂等回归 | 自动化测试全部通过，未出现回归 |

每个格式的完整导入均验证了 `total=3`、选中 `valid=2`、未选冲突行 `duplicate=1`、未解决 `conflict=0`。三个 Import 的 `selected_contact_id` 均非空。

数据库最终计数：

```text
completed contact_imports: 3 (csv,xls,xlsx)
contacts:                   6
ready files:                3
consent_events:             0
messages:                   0
```

证据：

- [真实 Chrome 完成页截图](artifacts/f10.01b/01-file-contact-import.png)
- [机器可读验收结果](artifacts/f10.01b/acceptance-result.json)
- 复现脚本：`scripts/f1001b_acceptance_seed.py`、`scripts/f1001b_browser_acceptance.py`

## 自动化门禁

- Service 全量真实 MySQL：763 passed；独立覆盖率 line 93.14% / branch 80.06%，门槛均为 80%。
- 联系人导入定向套件：40 passed。
- rev22 独立库 `upgrade head → downgrade a8d10e3f5b72 → upgrade head → alembic check`：通过，`No new upgrade operations detected`。
- Ruff `app tests scripts`、mypy 125 个源码文件、`git diff --check`：通过。
- OpenAPI 运行时双跑 SHA-256 稳定为 `675c0c7add9bc3d511a0d5cd8310c46d6c44869d64c7c4f7125aa06478f1ed92`；OpenAPI lock 4/4 通过。生成 TS 类型 SHA-256 为 `45011e737046fde4edcd9daf0fc0561aa04b034b38dbcf131002d7ac8ff5cff0`。
- API Client：38 passed；typecheck、lint 通过。
- Admin：212 passed；typecheck、lint、production build 通过。
- `docker compose -f infra/t03/compose.yml config --quiet`：通过。

## 冻结边界

F10.01-B 标记 `connected`。错误清单下载、联系人导出和下载票据分别继续归 F10.01-C/F10.03；通用 F20 `/files` 产品页、文件删除与保留编排仍未完成。本批不创建营销同意、不发送消息、不检查号码注册或活跃状态，当时未合并 `main`，当前合并结果见上方补审状态。

后续状态：F10.01-C 错误清单下载与 F20.01-B 下载票据已在 2026-10-26 的后续切片接入并通过真实 Chrome；证据见 `docs/delivery/API10-F1001C-LOCAL-MANUAL-TEST.md`。本分支栈现已合入并推送 `main`。
