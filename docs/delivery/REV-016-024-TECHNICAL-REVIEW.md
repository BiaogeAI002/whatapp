# REV-016–REV-024 技术补审

日期：2026-11-01。审核输入：`main=d097554383eadbc91c5c8fc067a7f0cab01994a1`；修复分支：`fix/rev016-024-review`。

本报告由当前 GPT 直接审阅既有实现、冻结计划、API 契约、迁移、前端与回归测试产生。尝试的独立子代理通道没有返回有效报告，未计作第二位审查人的证据。本次不能追溯声称原实现已通过独立复查，也不以历史测试替代当前代码审查。用户已授权技术门禁通过后合入 main。

结论：REV-016–REV-024 当前 GPT 技术补审通过。10 类已确认问题均已修正并验证；无新增产品范围。1283 项完整后端回归及独立覆盖率门禁通过，随后扫描器最终修正以 13 项受影响回归补验。用户已授权合并，实际合并提交由 Git 历史与工作记录确认。

## 逐项检查

| 审核项 | 实际审阅对象与关键边界 | 发现及处理 |
| --- | --- | --- |
| REV-016 联系人与同意 | contacts API/service/schema、rev19、ContactsView/ConsentsView；M 身份、tenant SQL、PII、CAS、append-only、乱序 grant/withdraw | 修复并发唯一键竞争、JSON 标量游标 500、同意历史无界、旧请求跨联系人覆盖及退订确认对象改变 |
| REV-017 手工导入 | contact_imports service/worker、rev20、source/config hash、幂等创建/确认、加密行快照、冲突选择、apply 不覆盖既有联系人 | validation/apply 增加 active tenant 复核；非法行游标返回 400 |
| REV-018 私有文件内核 | files API/service/storage/scanner/handoff、rev21；单次 capability、hash/MIME、隔离存储、ClamAV fail-closed、租约 generation、DTO | 扫描及成员删除复核 active tenant；ClamAV 空响应改为 error；现有存储/租约边界保留，不另建通用文件平台 |
| REV-019 文件导入 | rev22、CSV/XLS/XLSX parser、ready handoff、final persist File 锁、mapping/config hash、ContactImportView | 显式自定义表头不再依赖自动建议；列检查无法建议时返回 null，UI 要求手选；XLSX 增加物理行与列预算 |
| REV-020 错误清单下载 | rev23、export API/worker、CSV、会话票据、GET/HEAD/Range；非 valid 行、号码遮罩、公式防护、当前 contacts.import | 修复取消导出后详情响应 DTO 报 500；导出执行前重验 active tenant |
| REV-021 联系人导出 | rev24、contact_export、dataset policy、稳定排序/上限、PII 权限及每次下载复核、ContactsView | 共享导出执行检查同步修正；未改变完整号码授权或扩大数据集 |
| REV-022 文件安全删除 | DELETE CAS/幂等、references、delete worker、存储删除与 metadata 最终化、File handoff/FilesView | 成员删除执行前/后沿既有检查点复核 active tenant；system retention 与成员动作分开 |
| REV-023 Export 文件到期保留 | rev25、candidate/CLI/worker、双到期、唯一 owner、ContactImport 引用、重复/失败/generation | 修复预先过滤 owner 造成额外 pending/未到期引用被漏算；enqueue 和 worker 共用全部 owner 检查 |
| REV-024 私有下载票据 | files/downloads、DEC16、member/M-session hash ticket、raw import 三权限、dataset 权限、状态/活动删除/到期、FilesView | 现有权限闭环与 rev016–024 修复回归共同核对；无公开分享、storage key、任意对象 URL 或 S/P/K 下载扩张 |

以上对应各项原计划及登记表检查清单。F10/F20 整域尚有其他切片；本报告只补审以上已实现范围，不将整域宣布完工。

## 已复现并修复的问题

1. 两个真实 MySQL 请求同时创建同 tenant/phone：原实现一方触发 1062 并返回服务器错误；现在唯一键竞争后回读已提交联系人，保持 ensure，不覆盖姓名、标签或退订。回归：`test_concurrent_contact_creation_returns_the_same_contact`。
2. contacts/import-rows 的 cursor 是可解码 JSON 数组、null 或数字：原实现 `.get` 抛异常；现在统一 400 `INVALID_REQUEST`。并补 JSON 对象内 UUID 字段为数字的类型边界。
3. 同意历史返回全部事件，却宣称 page.limit=100：101 条事件回归先失败。现在默认/最大 100，按 occurred_at,id 倒序 keyset 翻页，锚点限定同 tenant/contact；页面可继续加载。
4. ConsentsView 切换联系人后 A 的迟到 detail/history 覆盖 B；或退订确认期间切到 B 后提交给 B。现在用选择代次隔离响应，确认前固定对象/内容，对象变化必须重新确认。
5. 显式 phone 映射为自定义中文表头时，被自动列建议拦截。parse 与 inspect 分开处理建议缺失，inspect 返回列名和 null；UI 不猜号码列，保留手动选择。
6. 稀疏 XLSX 只限制非空数据行，缺少物理行工作量上限。新增 10,001 物理行（含表头）和 50 列预算；超预算拒绝。回归只使用 10,002 行边界的小型本地工作簿。
7. 通过既有 Job 取消导出后 GET ExportView 不接受 cancelled。现在 DTO/生成类型包含 cancelled，已取消导出仍不可下载。
8. 租户 suspended/expired/archived 后，已排队的 validation、apply、export、scan 和成员 delete 仍可能执行。现在按执行检查点复核 active tenant，沿既有权限失效错误失败；system retention 独立。三类租户状态覆盖五种动作共 15 个回归。
9. 同一个到期 File 还有 pending 或未到期 Export 引用时，retention 过滤掉第二 owner 后误认为唯一。现在全部引用参与唯一判定；enqueue 跳过，worker preflight 返回 RESOURCE_IN_USE。两种真实 MySQL owner 状态回归均先失败后通过。
10. ClamAV 库的 instream 在响应为空时返回 None，适配器原来把它解释为 clean。最小回归确认 None 错判（1 failed / 4 passed）；独立挂载候选修复通过 8 个 scanner 测试。正式修正后，scanner 与真实 MySQL 上传扫描链路 13 passed；空响应保持文件 retrying/隔离，Job 记录 FILE_SCAN_INVALID_RESPONSE。该修正在完整回归结束后落入，因此完整回归证据与补充回归分开记录。

## 契约、漂移与影响

- 修复限定于已有功能的正确性、权限和资源边界。无新表/迁移，无媒体、营销、公开访客、账单、通用重试或对象存储扩张。
- 同意历史增加可选 limit/cursor；现有不传参请求仍可用，每页最多 100，页面补加载更多。列检查的 suggested_mapping 变为 nullable；服务端、Client 类型和页面必须同批发布。
- 同步 API-CONTRACT、运行时 OpenAPI lock、生成 TypeScript、API Client、页面、traceability 和流程推演；影响登记为 IMPACT-039。
- 手写 `docs/api/OPENAPI-31.json` 既有工件未完整覆盖 API10/20；本次不将它冒充运行时完整契约，也不盲目用运行时工件整体替换。当前可生成 Client 的事实契约是 `Service/contracts/openapi.lock.json`。既有 consents 路径的 limit/cursor 已精确同步；缺失路径的补全仍是文档覆盖债务。

## 验证记录

数据库：专用 `wa_rev016_024_review_test`，未对运行中的浏览器验收库执行清表测试。
后端使用与既有项目相同的 Python 3.12 venv，通过临时容器加入 MySQL 网络；设置 `REQUIRE_MYSQL_TESTS=1`，不将缺少数据库的 skip 当成通过。

可重跑入口（先将 DATABASE_URL 指向独立测试库）：

```sh
python -m pytest -q -p no:cacheprovider --cov-report=json:coverage-review-final.json --cov-report=term:skip-covered
python scripts/check_coverage.py coverage-review-final.json
python -m ruff check app tests scripts
python -m mypy app
```

覆盖率按 line、branch 各 80% 判定，不使用合并百分比替代。

| 检查 | 实际结果 |
| --- | --- |
| 第一轮受影响四域及取消/契约回归 | 202 passed；含真实 MySQL rev19–25 downgrade → upgrade → alembic check；发生在最终分页/nullable 建议修正之前 |
| 最终 parser 防御边界 | 12 passed；自定义列检查、物理行预算均先 RED 后 GREEN |
| Admin 全量组件测试 | 49 文件 / 297 passed |
| API Client 全量测试 | 56 passed |
| Ruff | app/tests/scripts 通过 |
| mypy | app 196 文件通过 |
| 第一轮 backend 全量 | 1276 passed / 2 failed；登记表旧推送文案断言已修正，metadata 子进程依赖路径在容器启动方式修正后通过；运行中改过源码，该轮 coverage 不作为最终证据 |
| 冻结源码 backend 全量 | 1283 passed / 0 failed，1171.72 秒；398 个 app/test Python 文件哈希复核无运行中改动 |
| 独立覆盖率门禁 | line 92.92% / branch 80.86%，两项均超过 80%；报告为 coverage-review-final.json，包含扫描器最后修正之前的完整源码 |
| 扫描器最终修正补验 | scanner + 真实 MySQL 上传/complete/scan 13 passed；明确空响应不会变为 ready；Ruff/mypy 随后重新通过 |
| 最终 OpenAPI/生成类型 | 双跑稳定：lock b107fdf256c57d3c7e2c05de279be60cd98b4387291ea73470f39f21cbae8d78；types 3a2ee1eda8a1a2c3ce4460778a1c23a984b8be46a3aad515d0460919a75e9f97；最终契约/台账 18 passed |
| 最终前端静态与构建 | Admin/Client typecheck、lint 和 Admin production build 通过 |

本次未重跑真实 Chrome/ClamAV。原切片已有浏览器、扫描、迁移和下载证据，分别在 API10-F10A、API10-F1001A/B/C、API10-F1003A、F20.02A、F20.02B1、F20.02B2A 对应 delivery 文档及 artifacts；这些只作为既有验收证据引用。外部服务在新增自动化回归中使用 mock。UnoCSS inspector 沙箱端口、测试 router-link 提示和 production bundle 大小警告单独保留，不视为新的真实浏览器验收。

## 仍保留的限制

- 同意页面联系人选择当前取前 100 个，没有服务器搜索/继续加载联系人；这是既有管理端可用性限制，与本次修正的同意事件分页不同。
- 导出生成先复核权限，最终下载每次再次授权；本批没有新增跨完整生成过程持锁的授权快照保证。
- 已取消导出的前端下载轮询仍可能等待超时才提示；不会生成成功下载或绕过授权，后续可改善取消提示。
- 不存在有效第二子代理报告，不得以“多代理一致”背书。
- 本报告原范围不含 REV-025–REV-042；后续 18 项已由[第二批技术补审](REV-025-042-TECHNICAL-REVIEW.md)逐项完成并通过，修复 `c6389ac` 已合并并推送。
