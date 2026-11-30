# Review and Approval Register

日期：2026-11-25（本版更新；正文记录到 2026-11-25）。本登记区分技术复查、产品批准和外部证据，避免把测试通过或 AI 复查误写成 DEC 已批准。

- GPT/独立技术复查是用户要求的代码、安全、契约和上线前质量门。
- 产品 DEC、任务范围和生产操作仍由对应用户角色批准。
- 供应商版本、许可、费用、法定保留期和真实 RPO/RTO 必须提供外部证据。
- AI 不得把 `pending` DEC 改为 `approved`，也不得以审查意见替代用户批准。

## 当前基线

| 项 | 当前值 |
| --- | --- |
| 当前分支 | `main` |
| 当前审核输入 | REV-001–REV-052；REV-047/048/049/050/051 为独立功能或集成分支审核。REV-051 窄范围复审 PASS，实现已合入 `main`，但外部验收未完成 |
| `main` / `origin/main` | `cbeba4f`（接管快照，PR #15 合并提交）；历史两批修复 `27ce5fd` / `c6389ac` 及补审收口记录均已推送 |
| 已接入范围 | T03 F05.03-A；T04 F06.01/F06.02A/F10-A/F20.01-A/B/F20.02-A/B1/B2A/F20.03-A/B；T05 F08.01A/F08.02A/F08.03-A/AC08.01K；T06-A1 F07.02；T06-A2F F09.01–F09.03；T06 F07.01-A；T07 F10.01-A/B/C/F10.03-A/F11.01-A；T12 F21.01-A/B/C/D/E/F、F21.02-A/B/C/D/E/F-A/G/H1C-A/H1C/I/H1B/人工补账、F21.03-A/B1/B2；F06.02B（仅本地验收）、F19.01-A、AUD-04 |
| 独立集成分支 | F11.01-A、F21 Wave-2、F19.01-A、AUD-04 已合并 `main`；F06.02B 已合并 `main`（PR #8，4b1b818）；REV-051 二次复查 NEW-1 已修复、窄范围复审 PASS |
| 整体状态 | T03 done；T04/T05/T06/T07 in progress；F05.03-A/F08.03-A/F10-A/F10.01-A/B/C/F10.03-A/F07.01-A/F11.01-A provider-independent 子集/F20.01-A/B/F20.02-A/B1/B2A/F20.03-A/B/F21.01-A/B/C/D/E/F/F21.02-A/B/C/D/E/F-A/G/H1C-A/H1C/I/H1B/F21.03-A/B1/B2 切片 done；F06.02B local accepted/merged main via PR #8（4b1b818），REV-051 二次复查 NEW-1 已修复，窄范围复审 PASS |
| `main` 合并 | REV-016–024 已推送 27ce5fd；REV-025–042 修复 c6389ac 已快进合并；接管时 main/origin/main=`cbeba4f` |

### REV-016–024 补审批次（2026-11-01）

原有 REV-016–042 共 27 项已合并而待补审。当前 GPT 已对首批 9 项实质审阅，修复 10 类问题，1283 项后端全量、独立 line 92.92% / branch 80.86% 门禁及扫描器最终 13 项补验通过。首批技术补审 passed 并已推送 27ce5fd；后续 18 项已由下节批次完成补审。逐项发现、修复、真实测试和复用证据见[技术补审报告](REV-016-024-TECHNICAL-REVIEW.md)。本批没有有效第二子代理报告，不声称多代理一致。

### REV-025–042 补审批次（2026-11-01）

当前 GPT 已逐项实质审阅剩余 18 项并修复确认问题；最终后端 1305 passed，line 92.92% / branch 80.93%，Admin 299 / Client 56 及静态门禁通过。REV-025–042 转为技术补审 passed，原 27 项债务均已完成当前 GPT 补审。见[报告](REV-025-042-TECHNICAL-REVIEW.md)。没有有效第二代理报告。历史 local accepted 2026-10-27、local accepted 2026-10-28、merged to local main 2026-11-01 仅代表原验收/合并事实。

## 审核登记

| ID | 触发事件 | GPT/技术复查 | 用户/产品批准 | 外部证据 | 当前状态 |
| --- | --- | --- | --- | --- | --- |
| REV-001 | 当前功能分支合入 `main` 前 | 已复审原 `main..feat/t06-a2f-keywords` 的代码、迁移、权限、测试、契约和验收；修复 K/P/S 身份混用、连接重试退避、终态 webhook、迁移孤立授权和验收脚本假阳性 | 用户已批准并执行合并 | 合并后真实 MySQL 678 passed、line 94.56% / branch 83.01%，迁移/OpenAPI/前端门禁通过 | **passed and merged 2026-10-25** |
| REV-002 | API 调用观测进入生产前 | 租户过滤、最小字段、usage-only 权限分层、UUID/trace 与尽力观测口径已复查；90 天有界清理已实现 | 用户批准租户内明细可见、身份维度双权限和 DEC05 | [REV-005 本地代表性容量审核](REV005-API-REQUEST-CAPACITY-REVIEW.md) passed；生产机器与慢查询监控归 OPS-001 | **passed 2026-10-25** |
| REV-003 | 每次运行时 OpenAPI 变化 | 核对 Markdown 手写契约、`OPENAPI-31.json`、`openapi.lock.json` 与生成 TypeScript 类型一致 | 契约范围变化需批准 | 无 | **required per change** |
| REV-004 | T05-C K 消息正文开放 | 独立技术复查完成；修复 scope 外 cursor、移除原始 JID 与供应商/媒体内部字段、澄清未来候选契约，补轮换保持 scope 回归 | 用户已批准消息正文只读与最小字段范围 | 定向 MySQL 与 OpenAPI/生成类型门禁 | **passed 2026-10-25**；不包含 main 合并 |
| REV-005 | `api_requests` 生产容量与清理前 | 百万行代表性数据完成查询计划、延迟、有界清理、中断续跑和并发影响复核 | DEC05 已批准 | [本地容量审核](REV005-API-REQUEST-CAPACITY-REVIEW.md)；生产机器与慢查询监控仍归 OPS-001 | **passed 2026-10-25** |
| REV-006 | F08.03 开发者文档和沙箱前 | 只读工件与 read_connection 已由 REV-046 技术复查并验收；发送沙箱仍需审查固定 scenario、受控连接/联系人及 Job 副作用 | 只读范围已批准；sandbox_send 行为待批准 | 已实现只读范围有验收；发送沙箱需对应 DOC04 契约 | **只读范围见 REV-046；sandbox_send planned / 待范围与契约** |
| DEC09 | F08.02B 计费型用量、额度 UI、T11 账单 | 做计量单位、ledger、幂等去重、价格版本和并发预留的结构复核 | 财务/产品批准 | 费用与供应商账单规则 | pending |
| DEC05 | 观测/审计/会话保留、容量、部署地区和 RPO/RTO | 分域终态时间、FK 删除顺序、dry-run 与引用保护已实现；identity/support/audit/keywords 合并套件 15 passed | 用户批准 2026-10-25 | 生产机器容量、慢查询、地区、备份/恢复实测仍待部署环境 | **approved and implemented 2026-10-25；OPS-001 blocked** |
| REV-007 | T06-A 网站客服、话术和关键词批次 | F07.01-A 的 M-only 租户范围、CAS、消息幂等和成员独立 view 已通过自动化/浏览器；公开 V 身份待 B | 批准 T06-A 分批范围与 AC | A 本地浏览器证据见 API07-F0701A；B/T09 仍待 | **A accepted 2026-10-25；B planned** |
| REV-008 | T06 翻译能力 | 审查原文保留、人工确认、失败降级和供应商秘密 | DEC07-B 批准（mock-only） | 正规翻译供应商合同 | mock 通道放行；真实供应商合同仍 blocked by DEC07 |
| REV-009 | T07 导入、营销和模板发送 | 审查同意/退订、逐人变量、快照、额度、暂停/unknown/retry | 批准 T07 计划和发送范围 | DEC09；真实 provider 能力 | blocked |
| REV-010 | T08/T09 模板、发布和公开互动 | 审查恶意包、版本固定、上传者不自批、素材许可和本站身份/审核 | DEC08；品牌/素材许可 | DEC10 素材与许可 | blocked |
| REV-011 | T10 分析、实时访客和导出 | 审查同意、Cookie、PV/UV、数据擦除、导出授权和保留窗口 | DEC05 前置已解决；仍需 T10 指标口径与计划批准 | 容量/保留证据 | planned |
| REV-012 | T12 邮件、短信、OAuth、翻译和受控出口 | 邮件通知实现已由 REV-039 补审；其他渠道仍需秘密、SSRF、固定目标及配置回滚复查 | DEC07-A 邮件已批准；DEC07 其他渠道 pending | capture/适配器已有本地证据，真实 SMTP smoke not_run；其他合同/端点/许可待补 | **邮件本地实现已审；真实 SMTP 待验，其他渠道 blocked** |
| REV-013 | T13 模拟商店和服务端订单 | 审查服务端算价、快照、过期、模拟支付和 production 禁用 | DEC06 | 固定虚构商品/配送资料 | blocked |
| REV-014 | T06-A1/A1H F07.02 话术库 | 缺陷复查完成；受控部署 bootstrap 可原子追加权限、失效旧会话并写系统审计，重复执行不重复失效 | 用户批准受控 bootstrap 方案 | 定向 MySQL 与全 Admin 门禁 | **passed 2026-10-25** |
| REV-015 | T06-A2F F09 关键词规则与本地扫描 | 独立 `gpt-6-sol` 四轮复查完成；发现并修复无效 PATCH 生成规则版本、gap-fill 信任客户端终点、24h 消息 ID 全量载入、超 24h 积压无法恢复、缺少 keyset 索引、未来水位阻断补扫；每项均有 RED→GREEN 回归，第四轮无可执行问题 | 用户已批准 T06-A2F 范围；F07.01 明确暂缓 | 无 | **passed 2026-10-25**；user-approved；implementation accepted |
| REV-016 | F10-A 联系人与同意内核合入前 | 当前 GPT 技术补审通过；修复并发 ensure、非法 cursor、同意历史分页和前端跨对象竞态，详见 [逐项报告](REV-016-024-TECHNICAL-REVIEW.md) | 用户要求继续开发，不等待 GPT 额度 | rev19 往返、真实 MySQL、API Client/Admin 和 Chrome 证据 | **technical review passed 2026-11-01；原实现已合并；修复已合并并推送 27ce5fd** |
| REV-017 | F10.01-A 手工导入合入前 | 当前 GPT 技术补审通过；核对 hash/CAS/幂等/快照；修复停用租户 validation/apply 和非法 cursor，详见 [逐项报告](REV-016-024-TECHNICAL-REVIEW.md) | 用户批准方案 2 并要求开始 | rev20 往返、真实 MySQL、Client/Admin 和 Chrome 证据 | **technical review passed 2026-11-01；原实现已合并；修复已合并并推送 27ce5fd** |
| REV-018 | F20.01-A 功能过度设计复查 | 当前 GPT 技术补审通过；核对私有上传/扫描/handoff；修复空扫描响应 fail-open 与租户停用边界，详见 [逐项报告](REV-016-024-TECHNICAL-REVIEW.md) | F20.01-A 批准切片已实现；本次不新增产品批准；用户后续已授权技术门禁通过后合并 | rev21 往返、Service 735 passed、真实 ClamAV/Chrome、OpenAPI/Client/Admin 门禁 | **technical review passed 2026-11-01；原实现已合并；修复已合并并推送 27ce5fd** |
| REV-019 | F10.01-B 文件联系人导入合入前 | 当前 GPT 技术补审通过；修复自定义列映射/nullable 建议及 XLSX 物理行预算，详见 [逐项报告](REV-016-024-TECHNICAL-REVIEW.md) | 用户要求按计划继续开发，不等待 GPT 额度 | rev22 往返、Service 763 passed、line 93.14% / branch 80.06%、API Client/Admin、真实 ClamAV/Chrome | **technical review passed 2026-11-01；原实现已合并；修复已合并并推送 27ce5fd** |
| REV-020 | F20.01-B / F10.01-C Import 错误清单下载合入前 | 当前 GPT 技术补审通过；核对 CSV/票据权限；修复 cancelled DTO 与导出前租户复验，详见 [逐项报告](REV-016-024-TECHNICAL-REVIEW.md) | 用户批准 DEC14 并要求开始 F20.01-B/F10.01-C | rev23 往返、Service 790 passed、line 93.07% / branch 80.07%、OpenAPI/Client/Admin、真实 Chrome 与失败路径测试 | **technical review passed 2026-11-01；原实现已合并；修复已合并并推送 27ce5fd** |
| REV-021 | F10.03-A 授权联系人导出合入前 | 当前 GPT 技术补审通过；核对数据集/PII/下载逐次授权；共享导出 worker 修复已回归，详见 [逐项报告](REV-016-024-TECHNICAL-REVIEW.md) | 用户批准 DEC15 并要求开始 F10.03-A | rev24 往返、Service 808 passed、line 93.12% / branch 80.19%、OpenAPI/Client/Admin、真实 Chrome | **technical review passed 2026-11-01；原实现已合并；修复已合并并推送 27ce5fd** |
| REV-022 | F20.02-A 私有文件引用保护与安全删除合入前 | 当前 GPT 技术补审通过；核对 CAS/引用/租约和文件删除前后检查；补停用租户拒绝，详见 [逐项报告](REV-016-024-TECHNICAL-REVIEW.md) | 用户批准 F20.02-A 范围并要求开始实施 | 无 schema 变更；Service 821 passed、line 92.78% / branch 83.71%、OpenAPI 双跑、API Client 41/41、Admin 219/219、Chrome 与磁盘证据 | **technical review passed 2026-11-01；原实现已合并；修复已合并并推送 27ce5fd** |
| REV-023 | F20.02-B1 到期 Export File 自动清理合入前 | 当前 GPT 技术补审通过；修复所有 Export owner 参与唯一引用判定，pending/未到期 owner 均保护文件，详见 [逐项报告](REV-016-024-TECHNICAL-REVIEW.md) | 用户批准 F20.02-B1 范围并要求开始实施 | rev25 往返/check、Service 836 passed、line 92.80% / branch 83.51%、OpenAPI 双跑、API Client 41/41、Admin 221/221、Chrome、CLI 与磁盘保留证据 | **technical review passed 2026-11-01；原实现已合并；修复已合并并推送 27ce5fd** |
| REV-024 | F20.02-B2A 私有 File 下载票据合入前 | 当前 GPT 技术补审通过；核对 purpose-aware/session-bound ticket、逐请求权限、状态和下载边界，详见 [逐项报告](REV-016-024-TECHNICAL-REVIEW.md) | 用户批准 DEC16/F20.02-B2A 并要求开始 | 私有 File/Export ticket 定向 9 passed、Service 845 passed / line 92.85% / branch 80.10%、OpenAPI/Client/Admin、Chrome 与权限/会话拒绝证据 | **technical review passed 2026-11-01；原实现已合并；修复已合并并推送 27ce5fd** |
| REV-025 | F20.03-A 公告发布核心合入前 | 当前 GPT 已逐项实质审阅，发现与修复见[报告](REV-025-042-TECHNICAL-REVIEW.md)；历史验收见右列 | 用户回复“规划后开始”批准 F20.03-A 计划并实施 | rev26 往返、Service 859 passed / line 92.87% / branch 80.09%、OpenAPI/Client/Admin、Chrome 与跨租户拒绝证据 | **technical review passed 2026-11-01；原实现已合并；修复已合并并推送 c6389ac** |
| REV-026 | F20.03-B 字典值管理合入前 | 当前 GPT 已逐项实质审阅，发现与修复见[报告](REV-025-042-TECHNICAL-REVIEW.md)；历史验收见右列 | 用户在漂移分析后回复“开始”批准修正版 F20.03-B | rev27 往返、Service 873 passed / line 92.83% / branch 80.11%、OpenAPI/Client/Admin、Chrome 与跨租户拒绝证据 | **technical review passed 2026-11-01；原实现已合并；修复已合并并推送 c6389ac** |
| REV-027 | F21.01-A 租户审计只读查询合入前 | 当前 GPT 已逐项实质审阅，发现与修复见[报告](REV-025-042-TECHNICAL-REVIEW.md)；历史验收见右列 | 用户批准 F21.01-A 计划并要求开始 | Service 882 passed / line 92.88% / branch 80.15%、OpenAPI、API Client 45/45、Admin 238/238、Chrome 与跨租户拒绝证据 | **technical review passed 2026-11-01；原实现已合并；修复已合并并推送 c6389ac** |
| REV-028 | F21.02-A 租户 Job 只读查询合入前 | 当前 GPT 已逐项实质审阅，发现与修复见[报告](REV-025-042-TECHNICAL-REVIEW.md)；历史验收见右列 | 用户批准 F21.02-A 计划并要求开始实施 | Service 888 passed + updated register assertion passed / total 889、line 92.91% / branch 80.23%、OpenAPI/Client/Admin、Chrome 与跨租户拒绝证据 | **technical review passed 2026-11-01；原实现已合并；修复已合并并推送 c6389ac** |
| REV-029 | F21.02-B pending Job 取消合入前 | 当前 GPT 已逐项实质审阅，发现与修复见[报告](REV-025-042-TECHNICAL-REVIEW.md)；历史验收见右列 | 用户批准 F21.02-B 计划并要求快速解决后继续开发 | Service 894 passed、line 92.98% / branch 80.31%、OpenAPI 双跑、API Client 47/47、Admin 244/244、真实 Chrome 与跨租户拒绝证据 | **technical review passed 2026-11-01；原实现已合并；修复已合并并推送 c6389ac** |
| REV-030 | F21.02-C 安全内部 Job 重试合入前 | 当前 GPT 已逐项实质审阅，发现与修复见[报告](REV-025-042-TECHNICAL-REVIEW.md)；历史验收见右列 | 用户要求记录并开始实施批准计划 | rev31 往返、retry policy/API 42 passed、并发 MySQL 幂等与过期限界、Service 941 passed / line 93.21% / branch 80.56%、OpenAPI 双跑/Client/Admin、真实 Chrome 与权限拒绝证据 | **technical review passed 2026-11-01；原实现已合并；修复已合并并推送 c6389ac** |
| REV-031 | F21.02-D 本地 running/retrying Job 取消 | 当前 GPT 已逐项实质审阅，发现与修复见[报告](REV-025-042-TECHNICAL-REVIEW.md)；历史验收见右列 | 用户批准 `2026-10-28-f21.02c-hardening-and-f21.02d-local-inflight-cancel.md` 并要求开始计划 | rev32 往返、worker 12 passed、四域 137 passed、Service 961 passed / line 93.18% / branch 80.68%、OpenAPI/Client/Admin、真实 Chrome 与权限拒绝证据 | **technical review passed 2026-11-01；原实现已合并；修复已合并并推送 c6389ac** |
| REV-032 | F21.03-A 隐私请求复核与 pending Job 事务合入前 | 当前 GPT 已逐项实质审阅，发现与修复见[报告](REV-025-042-TECHNICAL-REVIEW.md)；历史验收见右列 | 用户要求开始并尽量快；范围来自已冻结 F21.03-A 计划 | privacy API 6 passed、rev33 往返 2 passed、Service 970 passed / line 93.03% / branch 80.36%、OpenAPI/Client/Admin、真实 Chrome 与权限拒绝证据 | **technical review passed 2026-11-01；原实现已合并；修复已合并并推送 c6389ac** |
| REV-033 | F21.03-B1 Contact 隐私导出执行合入前 | 当前 GPT 已逐项实质审阅，发现与修复见[报告](REV-025-042-TECHNICAL-REVIEW.md)；历史验收见右列 | 用户明确要求完成 F21.03-B1 | rev34 3 passed、报告 4 passed、worker/retention 10 passed、API 4 passed、Service 992 passed / line 93.02% / branch 80.22%、OpenAPI 6 passed、API Client 51、Admin 259、真实 Chrome 文件下载与权限隔离证据 | **technical review passed 2026-11-01；原实现已合并；修复已合并并推送 c6389ac** |
| REV-034 | F21.03-B2 Contact 隐私擦除执行合入前 | 当前 GPT 已逐项实质审阅，发现与修复见[报告](REV-025-042-TECHNICAL-REVIEW.md)；历史验收见右列 | 用户确认本地生命周期完成口径并要求开始实施 | Service 1012 passed / line 92.87% / branch 80.07%、API Client 52、Admin 260、真实 Chrome/磁盘/MySQL、OpenAPI 双跑、Ruff/mypy/Alembic/Compose | **technical review passed 2026-11-01；原实现已合并；修复已合并并推送 c6389ac** |
| REV-035 | F21.02-E unknown 消息对账合入前 | 当前 GPT 已逐项实质审阅，发现与修复见[报告](REV-025-042-TECHNICAL-REVIEW.md)；历史验收见右列 | 用户要求先漂移评估再开始；范围收敛后要求继续 | 1030 full + 3 boundary passed / line 92.73% / branch 80.02%、真实 Chrome/MySQL、Ruff/mypy 170/Alembic/pnpm/Compose | **technical review passed 2026-11-01；原实现已合并；修复已合并并推送 c6389ac** |
| REV-036 | F21.02-F-A AC21.02 本地 Job 恢复证据合入前 | 当前 GPT 已逐项实质审阅，发现与修复见[报告](REV-025-042-TECHNICAL-REVIEW.md)；历史验收见右列 | 用户要求开始修正版 AC21.02 证据收口 | 20 targeted passed；full 1038 passed + stale register assertion；coverage line 92.75% / branch 80.15%；真实 Chrome/MySQL | **technical review passed 2026-11-01；原实现已合并；修复已合并并推送 c6389ac** |
| REV-037 | F21.01-B 权限变更审计合入前 | 当前 GPT 已逐项实质审阅，发现与修复见[报告](REV-025-042-TECHNICAL-REVIEW.md)；历史验收见右列 | 用户回复“F21.01-B开始 superpower” | 角色/成员 77、邀请 19、全量 1048 passed；角色降权 Chrome/MySQL；Ruff/mypy 与全量门禁 | **technical review passed 2026-11-01；原实现已合并；修复已合并并推送 c6389ac** |
| REV-038 | F21.01-C 认证失败审计合入前 | 当前 GPT 已逐项实质审阅，发现与修复见[报告](REV-025-042-TECHNICAL-REVIEW.md)；历史验收见右列 | 用户要求继续 F21.01-C 计划并开始 | Service 1067 passed / line 92.77% / branch 80.30%；writer 5、认证/MFA 54、API/migration 与真实 P MFA Chrome 通过；Ruff/mypy/Alembic/pnpm/Compose | **technical review passed 2026-11-01；原实现已合并；修复已合并并推送 c6389ac** |
| REV-039 | F21.01-D 通知记录与受控重试合入前 | 当前 GPT 已逐项实质审阅，发现与修复见[报告](REV-025-042-TECHNICAL-REVIEW.md)；历史验收见右列 | 用户回复“开始，注意漂移”批准 DEC07-A/F21.01-D | Service 1103 passed / line 92.76% / branch 80.01%；capture Chrome；Ruff/mypy 184/Alembic/pnpm/Compose | **technical review passed 2026-11-01；原实现已合并；修复已合并并推送 c6389ac** |
| REV-040 | T14-A 本地加密备份与隔离恢复合入前 | 当前 GPT 已逐项实质审阅，发现与修复见[报告](REV-025-042-TECHNICAL-REVIEW.md)；历史验收见右列 | 用户回复“开始”批准 T14-A 计划 | Docker MySQL/文件双租户真实恢复：2 会话/2 消息、1 FileRecord+私有字节、1 pending Job、3 类通知；2.296 秒；corruption/existing-target fail-closed；production RPO/RTO not_run | **technical review passed 2026-11-01；原实现已合并；修复已合并并推送 c6389ac** |
| REV-041 | F21.02-G 外部连接 Job 恢复合入前 | 当前 GPT 已逐项实质审阅，发现与修复见[报告](REV-025-042-TECHNICAL-REVIEW.md)；历史验收见右列 | 用户回复“开始”批准 F21.02-G 计划 | 真实 MySQL 并发/权限/unknown/耗尽证据；真实 Chrome；Evolution v2.3.7 只读 check；平台 Job 与主动对账 not_run | **technical review passed 2026-11-01；原实现已合并；修复已合并并推送 c6389ac** |
| REV-042 | F21.02-H1A、F21.02-H1B Platform Job 只读链路合入前 | 当前 GPT 已逐项实质审阅，发现与修复见[报告](REV-025-042-TECHNICAL-REVIEW.md)；历史验收见右列 | 用户要求推进功能开发 | rev39 往返；全量产品 1166 passed + 修复旧台账断言后定向 37 passed；Client 55、页面/registry 24；coverage line 92.72% / branch 80.20%；真实 MySQL/Chrome；Workers/commands not_run | **technical review passed 2026-11-01；原实现已合并；修复已合并并推送 c6389ac** |
| REV-043 | F21.02-I Provider 主动消息对账合入前 | 当前 GPT 技术复查发现额度结算与消息终态可能半提交、空标识候选可造成合法消息饥饿；已修复为同事务先结算再推进、SQL 前置过滤外部 ID/实例，并补失败边界回归 | 用户要求加快；回复“能快点吗？”后直接实施已提出的 F21.02-I 计划 | 修复后纳入 affected-domain 与 F08.03-A 组合回归，Ruff、mypy、compileall 和 diff check 通过 | **passed and merged 2026-11-01** |
| REV-044 | F21.02-H1C-A 域名验证 Platform Job worker 合入前 | 当前 GPT 技术复查发现 DNS 响应来源/question/answer 边界、租户终态复验和第五次租约恢复缺口；已修复 connected UDP、question/answer 校验、最终 Tenant 行锁、耗尽任务终结并补回归 | 用户要求继续下一个开发计划并回复“开始” | 修复后真实回环 UDP DNS 23 passed；affected-domain 与 F08.03-A 组合回归、Ruff、mypy、compileall 和 diff check 通过 | **passed and merged 2026-11-01** |
| REV-045 | F05.03-A 连接详情、能力与状态事件合入前 | 当前 GPT 技术复查发现详情号码未脱敏、请求/分页响应跨连接混入、health-check 终态可切换当前详情、只读成员证据缺失；已修复 mask、request generation、连接 ID fence 并补竞态与只读权限回归 | 用户回复“开始”批准 F05.03-A 计划 | Admin 竞态/权限回归；真实 Chrome/Evolution health-check、能力和 25 条分页事件复验通过，provider write 为 0 | **passed and merged 2026-11-01** |
| REV-046 | F08.03-A 评审工件下载与 read_connection 只读 Job 合入前 | 当前 GPT 复查实现边界：M+MFA、`api_keys.read`+`connections.read` 双权限、租户/成员/连接版本领取复验、独立 Job kind、provider 只读、成功/失败零连接事实写入；前端无任意 URL/body、发送、账单或额度入口 | 用户明确要求当前 GPT 直接处理审核并继续推进既定 F08.03-A | 独立 MySQL；受影响后端 62 passed；Client/Admin 全 workspace lint/typecheck/test/build；真实 Evolution `fetch_status` + Chrome 按钮下载/轮询/权限拒绝；连接四项事实不变 | **reviewed, connected and merged 2026-11-01** |
| REV-052 | F19.01-A 租户文本品牌设置合入前 | 两轮复审修复 MySQL RR 并发 revision、validation/defaults 幂等、URL 控制字符、请求级 MFA、失败路径证据、Job 状态展示与切换清理；最终 READY | 用户要求开始实施并以 tenant name/description 作为默认值 | Settings 21；全量后端 1328 passed，line 92.90% / branch 80.61%；Admin 306、Client 57；真实 Chrome/MySQL 与远端 ci-fast/ci-full 通过 | **reviewed READY, connected and merged into current main** |
| REV-047 | F21.02-H1C Platform Job cancel/retry 合入前 | 当前 GPT/Codex 复查 rev40、P 权限、cancel 状态机、worker 取消检查点、retry lineage/幂等、审计回滚与身份隔离；复现并修复 replay 撤权仍返回旧 child。后续复审补齐同域活动 Job 串行化、disabled User、DNS/激活前撤权、取消计数与审计租户、服务端 `has_retry_child` 和 API21 手写 OpenAPI 四条路径 | 用户要求完成 F21.02-H1C 闭环并明确只推送功能分支、不合并 `main` | 原分支定向 66 / 全量 1351；hardening 全量 1356；集成分支 `286ca25` 定向 80、全量 1357、line 92.83% / branch 80.81%，[ci-full 41572481952](https://github.com/BiaogeAI002/whatapp/actions/runs/41572481952) 通过；API21 手写 OPENAPI-31 契约回归通过；真实 Chrome 复验取消计数 `(3,1,2)` 保持不变、`JOB_CANCELLED` 展示、replay 200 与 retry child | **独立批次已复核；`286ca25`、`7c048e8` 已进入 `main`** |
| REV-048 | F21.02 人工 unknown 消息补账合入前 | M-only permission/MFA/CSRF/If-Match/幂等、事务与并发 replay、observed_at 窗口、不可变记录、quota/消息/审计同事务、K 隔离和无重发/provider 调用已完成实现与真实 Chrome/MySQL 验收；随后独立技术复查和修复见右栏 | 用户批准人工补账契约并明确不新增通用 Platform Job create/delete、不开放 Job 物理删除 | 最终 CI 全量后端 1330 passed / line 92.89% / branch 80.94%、frontend 2m09s；定向 30、Client 57、ConversationsView 17、全 workspace build；真实 Chrome/MySQL 证据 | **implementation merged `main`；independent review CHANGES_REQUESTED 2026-11-25；Important-1/2/3 与 Minor 已修复；narrow recheck PASS 2026-11-25；merged `main` via PR #12 (`9ffd8ae`)** |
| REV-049 | F21 Wave-2 累计集成合入前 | 独立复核覆盖 P/M/S/K audience、rev40→41→42 链、Platform Job 命令头、runtime-log 最新性、online-member authz_version、对话框错误和组合 Chrome；首轮 3 Important / 2 Minor 已修复，复评 0/0/0 | 用户明确要求开始 Wave-2 多会话集成；不合并 `main` | CI 全量后端 1408 passed / line 92.79% / branch 80.77%；Admin 318、Client 59、frontend 2m52s、workspace build；组合 Chrome/MySQL 四页通过；迁移单 head；代码 HEAD run 41642739119、docs HEAD run 41648824369 | **独立集成复核通过；`dc2c0d6` 和两个 CI 对应提交均已进入 `main`** |
| REV-050 | F11.01-A 模板读取、独立模板页、营销资格、Campaign 预检、收件人预览与无媒体内容预设合入前 | 首轮独立复审无 Critical、5 Important；canonical audience、有界受众查询、并发唯一键测试、组合 Chrome 和流程纠正全部修复；基于 `dab1f19` 的独立复评无 Critical/Important，Ready to merge Yes | 用户要求按项目文档继续推进主线 | 合并后唯一 MySQL 后端 1471 passed，line 92.80% / branch 80.37%；API Client 63、Admin 355、workspace 全量、Alembic 单 head/往返、Ruff/mypy； Campaign/模板/预设/F19/F21 六面真实 Chrome/MySQL smoke；证据见 [复审任务](F11-WAVE1-GPT-REVIEW-TASK.md)和[流程纠正](F11-WAVE1-PROCESS-CORRECTION.md) | **独立复评通过（`dab1f19`）；已入 `main`，`ae8069c` 全量本地门禁通过；远端 CI 未执行** |
| OPS-001 | 生产部署、域名、备份恢复 | 审查 TLS/代理、秘密、数据库/Redis、迁移、告警、备份和故障演练 | 发布批准 | DEC05 已批准；部署地区、备份与 T14 恢复演练仍需真实证据 | blocked |

## 当前立即需要提交的审核包

### REV-001 已合并基线

审阅入口：

- `docs/api/API-CONTRACT.md`
- `docs/architecture/DATA-MODEL.md`
- `docs/delivery/IMPACT-REGISTER.md`
- `docs/delivery/API08-T05A-LOCAL-MANUAL-TEST.md`
- `docs/delivery/API08-T05B-LOCAL-MANUAL-TEST.md`
- `docs/delivery/API08-T05C-LOCAL-MANUAL-TEST.md`
- `docs/delivery/API07-T06A1-LOCAL-MANUAL-TEST.md`
- `docs/delivery/API09-T06A2F-LOCAL-MANUAL-TEST.md`
- `docs/superpowers/plans/2026-10-23-t05a-api-keys-k-connection-read.md`
- `docs/superpowers/plans/2026-10-23-t05b-api-request-observability.md`
- `docs/superpowers/plans/2026-10-23-t05c-k-conversation-read.md`
- `docs/superpowers/plans/2026-10-23-t06a1-quick-replies.md`
- `docs/superpowers/plans/2026-10-23-t06a1h-quick-replies-hardening.md`
- `docs/superpowers/plans/2026-10-23-t06-a2f-keywords.md`
- `docs/superpowers/specs/2026-10-23-t06a1-quick-replies-design.md`
- `docs/superpowers/specs/2026-10-23-t06-a2f-keywords-design.md`
- 原 `main..feat/t06-a2f-keywords` 全部代码、迁移、测试和文档；最终已 fast-forward 到 `main`=`58ae02d`

重点结论必须回答：

- K/M/P/S 身份边界是否闭合。
- API key 创建、轮换、撤销、过期和并发重放是否安全。
- `resource_scope.connection_ids` 是否在 SQL 分页前生效。
- API 请求审计、异常路径和观测指标是否可能泄露秘密或 PII。
- rev8–rev12 迁移链在已有数据和非空库上的回退风险。
- 静态契约、运行时契约和生成类型是否存在语义漂移。

技术复查结果：

- K 请求现在拒绝 M、P、S 任一会话 Cookie，保持单一身份来源；已有 API key 生命周期、SQL 范围过滤和最小请求记录边界未改变。
- connection worker 只领取到期的 retrying Job，并用 tenant+connection 复合范围处理；provider 迟到的 open/connecting/close 事件仍落 Inbox，但不能让 revoked/archived 连接离开终态。
- rev8–rev14 downgrade 在移除权限目录前同步删除角色授权；随机隔离 MySQL 库逐级 downgrade、重新 upgrade 和 `alembic check` 通过。
- T05-A 浏览器脚本现在硬校验 M/K 状态、混合身份、管理/写入拒绝、轮换和撤销结果；F06.02A 发送脚本只有在幂等 202 且目标消息到达 delivered/read 时成功，failed/unknown/超时不能伪装真实发送验收通过。
- 运行时 OpenAPI 锁、手写 JSON、生成 TypeScript 类型和前端接入状态未发现语义漂移；connected/demo 状态没有扩大。
- 尝试调用独立代理复查时模型通道返回 402/404，未产生可采信报告，也未计作独立复查证据；REV-001 结论来自当前代理逐项代码审查和实际门禁。

最终门禁：Service 670/670，line 94.55% / branch 82.94%；真实 MySQL 定向 18/18；验收判定 20/20；Ruff、91 个源码文件 mypy 通过；Alembic upgrade/check 和 rev8–rev14 往返通过；OpenAPI 锁 4/4；API Client 33/33；Admin 191/191，typecheck/lint/build 通过。该记录是 REV-001 当时的证据；REV-002/014 与 DEC05 后续由 2026-10-25 收口批次取代。用户随后批准合并，`main` 与 `origin/main` 已同步至 `58ae02d`。

### REV-002 观测数据访问与隐私

需要补的明确批准项：

- 有 `api_requests.read` 的管理员是否可以看到同一租户全部 key 的调用记录。
- 有 `api_usage.read` 但无 `api_requests.read` 的用户是否可以看到 actor/key UUID 分组。
- `trace_id`、API key UUID 和 actor UUID 是否允许进入页面与导出。
- `api_requests` 是否只用于运行观测，不作为完整安全审计或计费事实。
- K 无效/歧义/未授权路由不写入 `api_requests` 的口径是否接受。

2026-10-25 收口：用户批准同租户全量明细与内部 UUID/trace 可见；usage-only 只可 route 聚合，身份筛选或 actor 分组须同时具备 `api_requests.read`。DEC05 冻结 90 天原始记录保留，rev16 与有界清理 CLI 已落地。当前没有导出，观测仍不是安全审计或计费事实。REV-002 转 passed；真实容量留给 REV-005。

### REV-003 OpenAPI 一致性

每次 API 变更至少执行：

```text
runtime OpenAPI 导出两次并核对哈希
文档 OPENAPI-31 与 runtime 锁定工件引用检查
openapi-typescript 重新生成
API Client typecheck/test
```

只有完成 REV-003，F08.03 才可开始 SDK/Demo 下载。

#### REV-003 AUD-04 本地独立审查（2026-11-23）

- 审查对象：`feat/aud04-rebaseline-20261123-180445`，基线 `8f7ef00`，复审 HEAD `92a4cfb`。
- 3 轮全新只读 Codex 会话：Round 1 CHANGES_REQUESTED（1 High/2 Medium/1 Low）、Round 2 CHANGES_REQUESTED（1 Medium/1 Low）、Round 3 **PASS（0 findings）**。
- 结论：AUD-04 当时手写 OpenAPI 203 operations / 253 schemas；platform-job 的 operationId/参数/响应表示按运行时锁对齐，旧中文说明恢复并由测试锁定；同步器未改写既有内容；权限/DTO/ErrorBody/敏感字段/产品边界未变。F06.02B 合并后为 204/254；D1 batch2 拆分组件后该复审视点为 204/256；D11 合入后 2026-11-26 手写文档为 205 operations / 262 schemas（见 README；D11 之前的 204/260 见上一条记录）。
- 未验证：远端 CI **not_run**（Actions billing）、复审员未重跑全量测试、Chrome/全部 203 operation 运行时语义；最终本地门禁见 [AUD-04 交付记录](AUD04-OPENAPI-COVERAGE.md)。
- 状态：**local independent review PASS；merged into main via PR #3 (`bc3fed1`) on 2026-11-24；remote CI not_run**。见 [审查报告](AUD04-REV003-REVIEW.md)。PR #14 的机读增量另行签审，不重开 AUD-04。

#### REV-003 PR #14 机读增量及首批声明修复签审

- PR #14 `29cfedb`：**机读增量独立签审 PASS（已合并）**。范围限于附件票据响应（撤下 410、补 400/429/503，429 含整数 `Retry-After`）及 `MessageView` 必填性；不把既有共享响应差异或真实 Evolution/Chrome 计入本次通过，也不替代 REV-051。
- `contract/rev003-decl@f71dfa7fcc61efb5a626489f4c5e04688d5a01f9`（基线 `92527cd`）：**首批声明修复独立窄审 PASS（当时未推送、未合并；后随候选 `7c1ef822` 合入 `main@d2dfc6d`）**。锁仅变更 7 个 operation，无 schema 定义变更。核对了 `MessageView` 四字段可省略且可为 `null`、`file_id` 必有键但可为 `null`；连接 PATCH 的必填 `If-Match` 与 428、onboarding 的 200/201；`POST /conversations` 保留 200/201 及 400，仅此 operation 去掉不可达的 428；租户 Job cancel/retry、API key rotate 的必填头及缺头宣告、文件删除的 428 声明；手写平台 Job retry 的必填 `Idempotency-Key` 与运行时 16–128 ASCII 要求对齐；密码重置 confirm 的 Markdown 补录未知令牌 404、已消费 409、过期 410，与既有机读声明一致。路由改动仅是 OpenAPI 声明，未改运行时校验、权限或错误码。
- 独立复跑（固定 SHA 的归档快照）：双导出与锁逐字节相同，SHA-256 `5e5e5e02a38f8e4d6cac3db3d142ddab712ce954bcc89441033553a61bf5053e`；`openapi-typescript 7.13.0` 重生成零漂移；定向契约与 If-Match 单测通过、API Client typecheck 通过及 64 tests passed；文档检查 266 个追踪路径、0 错，覆盖检查 204 operations / 254 schemas。未跑真实 MySQL 全量、远端 CI 或外部验收；声明回归不等于端到端 HTTP 执行。
- REV-003 继续按变更触发。上面 `f71dfa7` 的“identity 四条 PATCH 缺声明与全局 428 筛查列入下批、本轮不修”是该批的历史事实：batch2 候选 `7c1ef822`（`3c85d90` 等）已补齐 identity 四条 PATCH 的 `If-Match` 声明，四源齐全、缺 0 处，实现本就强制（缺头 428），补的是声明与生成类型，不是业务守卫变更；全局 428 筛查（可达漏报／不可达多报）仍留待下批。合并门禁按轻量口径（`check-fast` + 定向契约 + `docs-check`；该批时点 38 项，现 50 项），全量 MySQL、双覆盖率、远端 CI 记 `not_run`；外部验收不被替代。

### REV-004 T05-C K 消息读取最终复查

用户已批准 K 消息正文只读和最小字段范围，实现已在 `c28934b` 完成并通过本地验收。GPT/独立技术复查需要确认：

- `messages.read` 是否只允许文本消息，还是同时允许媒体元数据。
- 是否返回消息正文、`phone_masked`、`external_chat_id` 和联系人展示名。
- K 是否只能读取 `resource_scope.connection_ids` 内会话。
- `reply-bases`、mark-read、archive/star、assign、ensure 和 send 是否继续禁止。
- key scope 组合、新建 key 后 scope 是否即时生效，以及轮换是否保持原 scope。
- 外部 JID、手机号片段和联系人显示名搜索是否仍构成枚举 oracle。

该复查本身不授权 `main` 合并；用户随后已单独批准并完成合并。

技术复查结果：连接授权继续在 SQL `LIMIT` 前过滤，cursor 锚点也重验 connection scope；K 会话不再返回 `external_chat_id`，消息只保留正文/方向/类型/时间/状态/版本，不再返回 caption、file_id、external_message_id。四个 GET、M/K 互斥和全部写面禁用保持不变；key 轮换保持原 scopes/resource scope 有回归证据。后文 K-create/K-send/媒体模板段已标为未来候选，不再冒充 runtime。

### REV-014 话术库最终复查

已完成的技术修复：

- 首次并发创建采用无锁预检、唯一键竞争后锁定重读，避免不存在键上的 InnoDB 间隙锁。
- 24 小时过期幂等记录可删除后复用；同有效 key 的同意图重放和异意图 409 保持不变。
- 第一次 DELETE 成功后，网络重试携原 If-Match 仍返回 204 且不重复递增版本。
- `q` 对 `%`、`_` 和 escape 字符按字面子串匹配。

2026-10-25 收口：采用受控部署 bootstrap，不开放 owner 提权例外或 HTTP bootstrap。CLI 只处理现有租户和角色，先完整校验权限字典再原子追加缺项；实际授权变化时递增绑定成员 `authz_version`，重复执行不再次递增，并以 system actor 写平台审计。T06 六项权限已列入部署命令。REV-014 转 passed。

### REV-015 T06-A2F 关键词与扫描最终复查

本批实现已通过 F09 集成、真实 MySQL 迁移往返、API Client/Admin 门禁和真实浏览器验收。独立 `gpt-6-sol` 四轮复查实际覆盖：

- 规则 phrase/mode 变更只在规则行锁内追加版本，相同值与 enabled-only 更新不制造无意义规则版本。
- hit 唯一键、tenant sequence 行锁和 baseline 捕获是否在所有并发顺序下形成稳定前缀。
- `content_query` 是否始终额外要求 `messages.read`，`%`/`_` 是否保持字面含义。
- 扫描请求时规则快照与执行时 enabled 的双重语义是否满足产品预期。
- worker 租约/generation、逐消息提交、重试唯一键和失败不推进 watermark。
- 24 小时限制覆盖 API 手工参数、页面和 gap-fill；积压由服务端连续分段。
- rev14 六表回退以及 rev15 扫描索引 downgrade/upgrade。

复查共发现并修复 6 项：相同 phrase/mode 仍追加版本、gap-fill 信任客户端终点、24 小时消息 ID 全量载入、超过 24 小时的积压无法恢复、keyset 查询缺少复合索引、未来 range 水位阻断补扫。每项均以真实 MySQL 回归验证 RED→GREEN；第四轮结论为无可执行正确性问题。最终 F09 定向集成 31/31，Service 640/640，REV-015 状态为 passed。

该复查本身不授权 `main` 合并；用户随后已单独批准并完成合并。

### REV-016 F10-A 联系人与同意内核

本地实现已按批准切片完成，本次技术补审已逐项核对：

- `contacts.tags` JSON 结构与唯一/长度边界，以及不存在独立 `contact_tags` 漂移。
- `contacts.read/write/pii.read/consent` 的 route、菜单和前端入口是否一致，默认是否不授予既有角色。
- tenant 过滤、cursor 筛选指纹、跨租户 404 和 PII 搜索/返回边界。
- duplicate create 的并发唯一键竞争、联系人 CAS 与擦除联系人行为。
- append-only consent 的 `occurred_at,id` 最终状态、乱序 grant、跨 channel/purpose 语义和 opt-out。
- 运行时/文档 OpenAPI、生成类型、API Client 和页面字段是否同批一致。

当前证据：`docs/delivery/API10-F10A-LOCAL-MANUAL-TEST.md`、三张真实 Chrome 截图和本批自动化门禁。本次技术补审 passed；修复与最终门禁见[补审报告](REV-016-024-TECHNICAL-REVIEW.md)，按用户既有授权合入。

### REV-017 F10.01-A 联系人手工导入

本地实现和浏览器验收已完成，本次技术补审已逐项核对：

- `contacts.import` 权限、菜单、CSRF、tenant 查询和 PII 双权限。
- validation/apply Job 的领取、租约 generation、权限重验、失败恢复和终态单调性。
- source/config hash、If-Match、持久 Idempotency-Key，以及同键异请求 409。
- 无效号码原文不落库、有效的加密快照、row cursor 和完整号码返回边界。
- duplicate/error/conflict 分组与冲突解决后未选行语义。
- apply 复用既有联系人且不覆盖标签、来源、同意、退订、suppression 或擦除状态。

当前证据：`docs/delivery/API10-F1001A-LOCAL-MANUAL-TEST.md`、三张 Chrome 截图及本批门禁。本次当前 GPT 技术补审 passed；修复与真实回归见[补审报告](REV-016-024-TECHNICAL-REVIEW.md)，按用户既有授权合入。

### REV-018 F20.01-A 功能过度设计复查

本地复查文档：`docs/delivery/F20.01A-OVERDESIGN-REVIEW.md`。

结论：

- 隔离上传、单次 capability、服务端 hash/MIME、ClamAV、租约 generation、安全 DTO 和 ready handoff 均属于必要安全闭环。
- `GET /files` cursor、capability 轮换幂等语义、`PrivateStorage` protocol、完整内部状态与未使用的 `expires_at` 是轻度超前，但当前代码规模可控，不建立通用文件平台。
- F20.01-A 冻结：后续只允许 F10.01-B 通过 ready handoff 消费文件；不得把下载票据、删除/引用/保留、品牌素材、媒体或公告/字典塞入本切片。
- 本次当前 GPT 已完成技术补审，修复扫描空响应 fail-open 等问题；最终回归及边界见[补审报告](REV-016-024-TECHNICAL-REVIEW.md)。未新增产品批准。

### REV-019 F10.01-B 文件联系人导入

本地实现和浏览器验收已完成，本次技术补审已逐项核对：

- rev22 的 `file_id/mapping` 可选列在 manual/file source 下是否严格保持 SQL NULL 与 source-shape 一致性。
- CSV/XLS/XLSX 的字节、行、列、ZIP 条目、解压总量、压缩比和公式限制是否可以绕过。
- ready File 是否始终先校验同租户、purpose、status、MIME 与 hash，且 storage key 不越过 files 域。
- manual-v1 和 csv/xls/xlsx-v1 的 source/config hash 是否稳定，映射或选择变化是否触发新 hash/version。
- 文件来源是否复用同一加密行快照、validation、冲突、apply、租约 generation 和幂等内核。
- 文件导入 worker 是否在 validation/apply 前同时重验 `contacts.import` 与 `files.read`。
- `/contact-imports` 是否在缺失任一上传/读取/导入权限时隐藏文件模式，并保留 trace 错误。

当前证据：`docs/delivery/API10-F1001B-LOCAL-MANUAL-TEST.md`、验收 JSON、真实 Chrome 截图和本批门禁。本次当前 GPT 技术补审 passed；修复与真实回归见[补审报告](REV-016-024-TECHNICAL-REVIEW.md)，按用户既有授权合入。

### REV-020 F20.01-B / F10.01-C Import 错误清单下载

本地实现、远程检查输入和真实浏览器验收已完成，本次技术补审已逐项核对：

- rev23 的 `export_jobs`、`download_tickets`、`files.purpose=export`、复合外键、索引和 `version UNSIGNED` 是否与模型及 rev22 回退兼容。
- `dataset` 是否严格限定 `import_errors`，字段、过滤、行数和字节上限是否不可绕过，valid 行、完整号码、原始非法输入和存储键是否始终排除。
- CSV UTF-8 BOM、错误码连接、变量 JSON 规范化和公式前缀转义是否覆盖所有文本单元格。
- Export 创建、Job 领取、worker lease/generation、当前 `contacts.import` 重验、权限撤销失败和同幂等键重放是否正确。
- download ticket 是否只存 hash、最长 60 秒、绑定同 tenant/member/M auth session，并在 GET/HEAD/Range 每次重验 export/File 状态与到期。
- 跨会话与撤权 403、过期/撤销 410、未知/跨租户 404、无 302/对象地址、日志和前端状态不含 ticket 明文是否成立。
- F10.01-C 与 F20.01-B connected 是否没有扩大为 F10.03 联系人导出、通用 `/files` 页面、任意 File ticket 或物理清理授权。

当前证据：`docs/delivery/API10-F1001C-LOCAL-MANUAL-TEST.md`、验收 JSON、真实 Chrome 截图和本批门禁。本次当前 GPT 技术补审 passed；修复与真实回归见[补审报告](REV-016-024-TECHNICAL-REVIEW.md)，按用户既有授权合入。

### REV-021 F10.03-A 授权联系人导出

本次技术补审已逐项核对：

- rev24 dataset CHECK、模型 metadata、upgrade/downgrade/check，以及 downgrade 对 contact export ticket/File 的 FK 清理顺序。
- `contacts.read` 与显式 `contacts.pii.read` 是否在创建、worker、detail、ticket 和每次 GET/HEAD/Range 全部生效。
- 字段、tag/source/suppressed 过滤、擦除排除和稳定 `(created_at,id)` 排序是否不可绕过。
- 10,000 行/10 MiB 上限、UTF-8 BOM、公式防护、JSON tags 和完整/遮罩号码输出是否正确。
- `Idempotency-Key` 是否按 dataset 隔离，同请求复用、异请求 409、并发唯一键竞争是否安全。
- worker lease/generation、权限撤销、失败 File 清理和 Job 单调终态是否保持。
- `/contacts` 是否只显示与当前权限相符的导出入口，且没有扩张成公开下载、通用 File ticket 或任意导出。

当前证据：`docs/delivery/API10-F1003A-LOCAL-MANUAL-TEST.md`、验收 JSON、真实 Chrome 截图和本批门禁。本次当前 GPT 技术补审 passed；修复与真实回归见[补审报告](REV-016-024-TECHNICAL-REVIEW.md)，按用户既有授权合入。

### REV-022 F20.02-A 私有文件引用保护与安全删除

本次技术补审已逐项核对：

- `DELETE /files/{id}` 是否始终要求当前 `files.write`、CSRF、`If-Match` 和持久 Idempotency-Key。
- ready/rejected/failed 状态白名单、处理中 `FILE_STATE_CONFLICT` 和 Contact Import/Export `RESOURCE_IN_USE` 是否没有旁路。
- 同键同 File/version 是否复用原 Job，异意图 409；失败 Job 是否不会被新请求误复用。
- file delete worker 是否在字节删除前后复核 Job generation/租约、当前成员权限、File 版本、状态和引用。
- 文件系统删除是否在数据库事务外执行，最终 metadata CAS 是否不会被过期 worker 覆盖。
- `FileNotFound` 是否幂等成功；其他存储错误是否 fail Job 且保留 metadata，不输出伪成功。
- Contact Import handoff 与最终落库是否同时阻断活动删除 Job，并在 File 锁内重验解析时版本/hash/MIME。
- DTO 是否只暴露白名单 reference type/id/status，完全不含 storage key、路径、filters 或行内容。
- `/files` 是否真实加载、按权限控制删除、轮询 Job、显示 HTTP/code/trace，且无 demo fallback。
- `/files` 从 F20 通用 demo 行移出，只有 F20.02-A 登记 `connected`；OpenAPI、生成类型和手写契约无漂移。

当前证据：`docs/delivery/F20.02A-FILE-SAFE-DELETE-TEST.md`、验收 JSON、真实 Chrome 截图、磁盘删除/保留核对和本批门禁。本次当前 GPT 技术补审 passed；修复与真实回归见[补审报告](REV-016-024-TECHNICAL-REVIEW.md)，按用户既有授权合入。

### REV-023 F20.02-B1 到期 Export File 自动清理

本次技术补审已逐项核对：

- rev25 `(purpose,status,expires_at,id)` 索引的 upgrade/downgrade/check 和模型 metadata 零漂移。
- candidate 是否同时要求 File/Export 到期、File ready、owner `export_generate` Job succeeded。
- system Job 入口是否仅由内部 retention 创建，HTTP/M/P/S/K 身份不能伪造 system initiator。
- worker 是否在字节删除前后复核 File version、File/Export 到期、唯一所有权、Contact Import 引用和 generation。
- 存储 FileNotFound/OSError、Job 重放、失败 Job 和活动 Job 复用是否保持 metadata 与状态单调。
- CLI 是否真正有界、dry-run 无副作用、`--process-jobs` 才执行删除，默认 worker 调度清晰。
- `/files` 是否只在成功 Export 到期后显示待清理，owner pending 或 Contact Import 不误报。
- privacy erase、配额、任意 File 下载、预览和备份删除是否仍明确不在本切片。

当前证据：`docs/delivery/F20.02B1-EXPIRED-FILE-RETENTION-TEST.md`、验收 JSON、真实 Chrome 截图、CLI 输出和容器内磁盘核对。本次当前 GPT 技术补审 passed；修复与真实回归见[补审报告](REV-016-024-TECHNICAL-REVIEW.md)，按用户既有授权合入。

### REV-024 F20.02-B2A 私有 File 下载票据

本次技术补审已逐项核对：

- Contact Import 原文件是否始终要求 `files.read + contacts.import + contacts.pii.read`，upload token 过期是否不误伤 ready File。
- Export 是否继续要求唯一 owning ExportJob、成功 JobRun 和 dataset/PII 当前权限。
- ticket 是否只存 SHA-256、最长 60 秒、绑定 member/M auth session，并逐 GET/HEAD/Range 重验权限与 File 状态。
- 活动 file_delete、非 ready、到期、存储缺失、跨成员/会话/租户是否返回稳定错误。
- 既有 `/exports/{id}/download-tickets` 是否保持兼容且没有权限漂移。
- `/files` 是否只打开服务端 ticket URL，不构造固定下载路径、公开分享或 bearer URL。
- S/P/K 下载、preview、对象存储 302 和任意 storage key 是否仍不可用。

当前证据：`docs/delivery/F20.02B2A-PRIVATE-FILE-DOWNLOAD-TEST.md`、真实 Chrome 截图/JSON、私有 File/Export 定向回归、Service 845 passed / line 92.85% / branch 80.10%、OpenAPI 双跑和前后端全量门禁。本次当前 GPT 技术补审 passed；修复与真实回归见[补审报告](REV-016-024-TECHNICAL-REVIEW.md)，按用户既有授权合入。

### REV-025 F20.03-A 公告发布核心

技术补审核对清单（历史验收和本次结论分别记录）：

- rev26 公告/audience 表、复合租户外键、唯一约束、权限/菜单 seed 和 downgrade/upgrade/check。
- 创建是否始终是 draft，持久 Idempotency-Key 同请求复用、异请求 409，过期记录可安全复用。
- audience 是否始终非空、去重、同租户且 enabled；空集合是否绝不解释为全租户。
- title/body 边界、纯文本展示、naive/aware UTC 到期处理、发布时未来到期校验。
- PATCH/DELETE 是否要求精确 If-Match，陈旧版本 409，DELETE 是否只停用并保留历史。
- cursor 是否绑定 tenant/q/published 筛选，LIKE 元字符是否保持字面匹配。
- `/announcements` 是否只使用真实 API、按权限隐藏写入口、显示 trace、无 demo fallback。
- 平台全局公告、附件、公开投递、通知、字典和公告分析是否仍不可用。

当前证据：`docs/delivery/F20.03A-ANNOUNCEMENTS-TEST.md`、真实 Chrome 截图/JSON、rev26 往返、Service 859 passed / line 92.87% / branch 80.09%、OpenAPI 双跑和前后端全量门禁。本次当前 GPT 技术补审与最终门禁通过；见[本批报告](REV-025-042-TECHNICAL-REVIEW.md)。

### REV-026 F20.03-B 字典值管理

技术补审核对清单（历史验收和本次结论分别记录）：

- rev27 表、唯一键、索引、权限/菜单 seed 和 downgrade/upgrade/check。
- 固定类别与 `service_region` 仅为显示标签的边界，未篡夺 F13 ISO2/地区事实源。
- code trim/lower/pattern、category+code 不可变、label 边界和重复 code 409。
- 持久 Idempotency-Key、同内容复用、异内容 409 和过期记录复用。
- PATCH 只改 label/enabled、If-Match CAS、未知/跨租户 404 和陈旧版本 409。
- cursor 是否绑定 q/category/enabled，锚点是否在筛选内重验。
- `/dictionaries` 是否真实调用 API、权限隐藏、trace 错误、无 demo fallback，且没有 referenceCount/伪历史。

当前证据：`docs/delivery/F20.03B-DICTIONARIES-TEST.md`、真实 Chrome 截图/JSON、rev27 往返、Service 873 passed / line 92.83% / branch 80.11%、OpenAPI 双跑和前后端全量门禁。本次当前 GPT 技术补审与最终门禁通过；见[本批报告](REV-025-042-TECHNICAL-REVIEW.md)。

### REV-027 F21.01-A 租户审计只读查询

技术补审核对清单（历史验收和本次结论分别记录）：

- `audit.read` 是否只授予 M 会话，命中 `ADMIN_PERMISSIONS` 并在受限租户会话被裁剪。
- `GET /audit-logs` 是否始终从会话取得租户，cursor 是否绑定租户和完整过滤条件。
- actor/action/from/to/result/limit 边界、UTC 时间处理和稳定倒序分页是否正确。
- DTO 是否只返回白名单字段，读侧是否继续丢弃遗留 JSON 中的秘密键。
- `audit_logs` 仍在写入侧只增，本切片没有修改、删除、清空、导出或平台审计入口。
- `/audit-logs` 是否只使用真实 API、正确处理 401/403/错误 trace，且没有 demo fallback。
- 是否明确保持 AC21.01、F21 其余页面、通知、Job、运维和隐私审批未完成。

当前证据：`docs/delivery/F21.01A-AUDIT-LOG-READ-TEST.md`、验收 JSON、真实 Chrome 截图、rev28 往返、Service 882 passed / line 92.88% / branch 80.15%、OpenAPI 双跑及前后端全量门禁。本次当前 GPT 技术补审与最终门禁通过；见[本批报告](REV-025-042-TECHNICAL-REVIEW.md)。

### REV-028 F21.02-A 租户 Job 只读查询

技术补审核对清单（历史验收和本次结论分别记录）：

- `jobs.read` 是否只授予 M 会话，命中 `ADMIN_PERMISSIONS`，并从 restricted 会话移除。
- `GET /jobs` 是否始终从会话取得 tenant，cursor 是否绑定 tenant、status、kind 和 UTC 时间窗。
- 最新优先排序、同时间 ID 次序、边界时间、无效状态、篡改 cursor 和锚点消失是否正确。
- 既有 `GET /jobs/{id}` 是否继续保持当前租户 M 会话可读，没有破坏领域 `status_url` 轮询。
- Job DTO 是否仍不返回 tenant/initiator/lease/payload/secret。
- `/jobs` 是否只显示服务端列表和详情，没有 cancel、retry、delete、clear、伪总数或伪进度。
- AC21.02、F21 运行日志、通知、隐私和平台 Job 是否仍明确未完成。

当前证据：`docs/delivery/F21.02A-JOB-READ-TEST.md`、验收 JSON、真实 Chrome 截图、rev29 往返、Service 888 passed + updated review-register assertion passed（当前总计 889）、line 92.91% / branch 80.23%、OpenAPI 双跑及前后端全量门禁。本次当前 GPT 技术补审与最终门禁通过；见[本批报告](REV-025-042-TECHNICAL-REVIEW.md)。

### REV-029 F21.02-B pending Job 取消

技术补审核对清单（历史验收和本次结论分别记录）：

- `jobs.cancel` 是否只授予 M 会话，命中 `ADMIN_PERMISSIONS`，并从 restricted 会话移除。
- Route 是否要求 CSRF、精确 If-Match、tenant-bound 行锁和 pending/no-lease 双条件。
- stale version、running/retrying、leased pending、未知和跨租户是否返回规定错误且零状态写入。
- 成功是否只改 status/version，不修改资源、计数、result resource、error code 或调用者。
- worker 的 pending/retrying 领取条件是否无法再领取已 cancelled Job。
- `/jobs` 是否只向有权限成员显示 pending 取消入口，并明确不撤回副作用。
- retry、running/retrying cancel、unknown 结果和平台 Job 是否仍未实现。

当前证据：`docs/delivery/F21.02B-PENDING-JOB-CANCEL-TEST.md`、验收 JSON、真实 Chrome 截图、rev30 往返、Cancel API、Service 894 passed / line 92.98% / branch 80.31%、OpenAPI 双跑及前后端全量门禁。本次当前 GPT 技术补审与最终门禁通过；见[本批报告](REV-025-042-TECHNICAL-REVIEW.md)。

### REV-030 F21.02-C 安全内部 Job 重试

技术补审核对清单（历史验收和本次结论分别记录）：

- `jobs.retry` 是否只授予 M 会话，命中管理员 MFA 语义并从 restricted 会话移除。
- 源 Job 是否必须为 failed、无租约、无 next_retry_at，且整个终态行保持不可变。
- 新 Job 是否只复制 tenant/kind/resource/initiator，并由 `retry_of_job_id` 唯一关联源 Job。
- 白名单是否只为 `file_scan`、`contact_import_validate`、`contact_import_apply`、`export_generate`、`keyword_scan` 放行。
- 外部写、unknown 结果、file_delete、连接撤销、域名验证、通知和平台 Job 是否全部拒绝。
- 原 member initiator 是否仍 active 且保有对应业务权限，调用者权限不能替代原发起人权限。
- 资源状态/指针/到期、stale If-Match、重复 key 和重复 child 是否 409 且零写入或返回同一 child。
- 重试创建、资源重置、审计和幂等记录是否同事务提交，worker 是否能领取 child 而不能领取源 Job。
- `/jobs` 是否只向有权限白名单 failed 行显示重试入口，并明确原 Job 历史保留。

当前证据：`docs/delivery/F21.02C-SAFE-INTERNAL-JOB-RETRY-TEST.md`、验收 JSON、真实 Chrome 截图、rev31 往返、retry policy/API 42 passed、并发 MySQL 幂等与过期限界、Service 941 passed / line 93.21% / branch 80.56%、OpenAPI 双跑及前后端全量门禁。本次当前 GPT 技术补审与最终门禁通过；见[本批报告](REV-025-042-TECHNICAL-REVIEW.md)。

### REV-031 F21.02-D 本地 running/retrying Job 取消

技术补审核对清单（历史验收和本次结论分别记录）：

- rev32 是否只新增 nullable `cancel_requested_at/by` 和同租户成员复合 FK，不把请求成员 ID 暴露给 DTO。
- `jobs.cancel` 是否继续要求 M 会话、管理员 MFA、CSRF、精确 If-Match 和 tenant-bound 行锁。
- pending/retrying 是否立即 cancelled；running 白名单是否返回 202 且只持久化停止请求，重复当前版本不增加 version。
- worker 是否在领取和不可逆提交前检查取消；完成先提交是否保持 succeeded，取消先提交是否防止后续成功结果。
- 过期租约是否只被领取用于完成取消，不会重新执行 file/import/export/keyword 业务。
- contact validation/apply 是否回滚未提交行或联系人；export 是否不产生结果 File；keyword 是否保留已提交命中且不推进水位。
- 外部写、unknown、连接检查/撤销、file_delete、域名验证、通知和平台 Job 是否仍拒绝取消。
- `/jobs` 是否只向有权限本地 Job 显示正确动作，cancel-requested 是否无重复按钮，reader 是否无入口。

当前证据：`docs/delivery/F21.02D-LOCAL-INFLIGHT-CANCEL-TEST.md`、验收 JSON、真实 Chrome 截图、rev32 往返、worker 竞态 12 passed、四域 137 passed、Service 961 passed / line 93.18% / branch 80.68%、OpenAPI 双跑及前后端全量门禁。本次当前 GPT 技术补审与最终门禁通过；见[本批报告](REV-025-042-TECHNICAL-REVIEW.md)。

### REV-032 F21.03-A 隐私请求复核与 pending Job 事务

技术补审核对清单（历史验收和本次结论分别记录）：

- `privacy.review` 是否只控制申请/列表/详情，`privacy.approve` 是否只控制批准/驳回，且两项都要求 MFA并从 restricted 会话裁剪。
- 创建是否持久化 Idempotency-Key，首次 201、同意图重放 200，且申请阶段绝不能创建 Job。
- requester 自审批是否 403；精确 If-Match 陈旧时是否 409；跨租户详情/批准是否统一 404。
- 批准是否在请求行锁内复核 pending/version/self-approval，并在同一事务只创建一个 pending `privacy_export` 或 `privacy_erase` Job。
- 驳回是否只保存原因和 terminal decision，不创建 Job；批准与驳回审计是否同事务提交。
- DTO 是否只返回白名单字段，不泄露 tenant、权限、Cookie、CSRF 或受限会话信息。
- `visitor` 与 `site_identity` 是否在 T09 来源存在前明确 409，未用假主体或占位数据冒充支持。
- `/privacy` 是否无 demo fallback、无实际导出/擦除/恢复执行入口，并正确处理权限、trace、pending Job 和只读手册。
- Alembic fresh-process metadata 是否注册 `privacy_requests`，避免 CLI `alembic check` 误报删表。

当前证据：`docs/delivery/F21.03A-PRIVACY-REQUEST-REVIEW-TEST.md`、验收 JSON、真实 Chrome 截图、privacy API 6 passed、rev33 往返 2 passed、Service 970 passed / line 93.03% / branch 80.36%、OpenAPI 双跑及前后端全量门禁。本次当前 GPT 技术补审与最终门禁通过；见[本批报告](REV-025-042-TECHNICAL-REVIEW.md)。

### REV-033 F21.03-B1 Contact 隐私导出执行

技术补审核对清单（历史验收和本次结论分别记录）：

- `privacy_contact` 是否只能由 approved Contact export Job 产生，erase 和跨租户不能复用。
- 报告是否只含冻结的 Contact 数据清单，附件字节、其他联系人/租户、内部负责人/已读、秘密和备份是否排除。
- 10,000 消息/10 MiB 等上限是否使用 count-before-materialize 并在超限时 failed，绝不静默截断。
- worker 是否核对 approved request、Job kind/status、ExportJob、Contact、approver 当前权限和 lease/generation。
- 同一 worker 重跑是否不产生第二个 File，陈旧 generation 是否零写入。
- File 是否 24 小时到期并被 retention 清理，未到期/失败 owner 是否保留。
- requester/approver 是否可下载，其他 reviewer、跨 M session 和跨租户是否拒绝。
- 隐私 File 是否从通用 `/files` 列表、详情和 metadata 面隐藏。
- `/privacy` 是否只展示真实状态，不伪造生成结果或恢复执行。
- 本切片是否明确保留 erase、附件、visitor/site identity、平台请求和备份恢复。

当前证据：`docs/delivery/F21.03B1-CONTACT-PRIVACY-EXPORT-TEST.md`、验收 JSON、
真实 Chrome 截图、rev34 3 passed、报告 4 passed、worker/retention 10 passed、
API 4 passed、Service 992 passed / line 93.02% / branch 80.22%、OpenAPI
双跑、API Client 51/51、Admin 259/259、Ruff、mypy 163 files、Alembic
check 和 Compose。本次当前 GPT 技术补审与最终门禁通过；见[本批报告](REV-025-042-TECHNICAL-REVIEW.md)。

### REV-034 F21.03-B2 Contact 隐私擦除执行

技术补审核对清单（历史验收和本次结论分别记录）：

- `succeeded` 是否严格代表当前本地域完成，且明确不撤回 provider/备份副本。
- preflight 是否在写操作前拒绝跨租户、active Import/export、未知外发、
  非文本媒体、未知 File 和超过 200 Files。
- File 阶段是否 tenant+receipt 双绑定，FileNotFound 幂等，存储失败保留
  ready，成功删除字节并撤销 ticket。
- 数据库删除顺序是否覆盖 keyword、消息子表、消息、成员状态、会话、同意和
  identity，并只保留无 PII Contact tombstone。
- Import 行、匹配 Inbox payload 和同主体 PrivacyRequest reason 是否脱敏，
  非主体与跨租户数据、审计、Job、额度和金额事实是否保留。
- worker 是否复核 approver 当前权限、lease/generation；审计失败是否回滚
  数据库擦除；成功后重复 worker 是否零写。
- API/UI 是否只返回无 PII counts，跨租户 404、reader 403、错误 action
  409，且无 retry/cancel/download。
- rev35 downgrade 是否在 succeeded receipt 存在时拒绝，避免丢失擦除证据。
- 备份 30 天保留和恢复重放是否仍明确归 T14，不虚报 AC21.03。

当前证据：`docs/delivery/F21.03B2-CONTACT-PRIVACY-ERASE-TEST.md`、验收 JSON、
真实 Chrome 截图、Service 1012 passed / line 92.87% / branch 80.07%、
API Client 52/52、Admin 260/260、OpenAPI 双跑、Ruff、mypy 168 files、
Alembic rev35 零漂移和 Compose。本次当前 GPT 技术补审与最终门禁通过；见[本批报告](REV-025-042-TECHNICAL-REVIEW.md)。

### REV-035 F21.02-E unknown 消息对账

技术补审核对清单（历史验收和本次结论分别记录）：

- stale 条件是否同时要求 Message 仍 `submitting`、attempt outcome null、
  started_at 到 cutoff 且 dispatch generation 精确一致。
- Message、DeliveryAttempt 和 QuotaReservation 是否在单事务收敛；unknown
  是否保留 bucket reserved 且不触发 provider 调用或重新入队。
- external ID/correlation 是否只匹配同 tenant+connection outbound；UUID 是否
  合法且 correlation 只用于已领取的 submitting/unknown intent。
- accepted/delivered/read 是否消耗待对账预留，confirmed failed 是否只释放
  未投递事实；delivered/read 后迟到 failure 是否零回退、零重复释放。
- submitting 在途回执是否封口当前 attempt，queued intent 是否拒绝被 provider
  correlation 提前推进。
- 独立 CLI 是否能加载所有外键 metadata，Compose 是否与 outbound message
  worker 分离，`--once/--interval/--older-than-seconds` 边界是否有效。
- `/conversations` 是否只显示“提交中/待对账”和不可自动重发说明，无任何
  retry/重发/人工成功控件。
- 外部 provider 主动查询、人工补账、通知重试、外部 Job/平台 Job 和 T14
  恢复演练是否仍明确排除。

当前证据：`docs/delivery/F21.02E-MESSAGE-RECONCILIATION-TEST.md`、验收 JSON、
真实 Chrome 截图、Service 1030 full + 3 boundary passed / line 92.73% /
branch 80.02%、Ruff、mypy 170 files、Alembic check、`pnpm check`、Compose
和 diff check。本次当前 GPT 技术补审与最终门禁通过；见[本批报告](REV-025-042-TECHNICAL-REVIEW.md)。

### REV-036 F21.02-F-A AC21.02 本地 Job 恢复证据

技术补审核对清单（历史验收和本次结论分别记录）：

- 五类本地 Job 的双线程测试是否使用独立 Session 和真实行锁，而非串行模拟。
- 每个领取点只允许一个 generation 成功，最终 `attempt` 和
  `lease_generation` 只递增一次。
- Contact validation/apply 与 Export 的旧 generation 是否零业务写入。
- 权限撤销、取消先到、replay、retry lineage 与终态不可重新领取是否引用已有
  证据而没有重复造机制。
- 是否确实没有新增 migration、API、权限、状态、worker 或统一重试次数。
- 浏览器是否只读取五类真实 succeeded Job，没有伪数据、跨租户行或错误 mutation
  控件。
- 外部 provider Job、平台 Job、通知和 AC21.03 恢复演练是否仍明确排除。

当前证据：[F21.02FA-LOCAL-JOB-RECOVERY-TEST.md](F21.02FA-LOCAL-JOB-RECOVERY-TEST.md)、
验收 JSON、真实 Chrome 截图、目标文件 20 passed、全量首跑 1038 passed +
旧台账断言、更新后断言 passed、coverage line 92.75% / branch 80.15%。本次当前 GPT 技术补审与最终门禁通过；见[本批报告](REV-025-042-TECHNICAL-REVIEW.md)。

### REV-037 F21.01-B 权限变更审计

技术补审核对清单（历史验收和本次结论分别记录）：

- `role.create`、`role.update`、`member.roles_changed` 和
  `member.status_changed` 是否只从当前 M 会话 actor 写入。
- 邀请接受首次授予角色是否也写 `member.roles_changed`，且审计失败回滚
  invitation consumed、user、membership 和 member_roles。
- 角色和成员业务变更、`authz_version` 更新与审计 INSERT 是否同一事务，审计
  失败是否零业务落库。
- role diff 是否完整保留 before/after 的安全名称、权限码和 enabled；member
  diff 是否只含角色 UUID/status。
- 空 PATCH、仅 display_name/organization 修改是否不冒充权限审计。
- 权限天花板、CAS 和状态机失败是否仍零审计。
- 查询是否继续按 tenant/action/actor/time/result 精确过滤并再次脱敏。
- 登录失败、通知重试、平台审计/Job 和角色历史恢复是否仍明确排除。

当前证据：`docs/delivery/F21.01B-PERMISSION-AUDIT-TEST.md`、验收 JSON、
真实 Chrome 截图、角色/成员 77 passed、邀请 19 passed、全量 1048 passed、
coverage line 92.77% / branch 80.28% 和安全差异测试。本次当前 GPT 技术补审与最终门禁通过；见[本批报告](REV-025-042-TECHNICAL-REVIEW.md)。

### REV-048 F21.02 人工 unknown 消息补账

技术复查待核对：

- `messages.reconcile` 是否仅在 ADMIN_PERMISSIONS/MFA-managed M 会话可用，
  K/S/匿名/普通 reader 是否在查找和写入前拒绝。
- 仅 outbound text unknown 且存在 `reconciliation_required` 预留可执行；
  accepted/delivered/read consume、failed release，且状态不可重开。
- Message、QuotaReservation、MessageReconciliationRecord、AuditLog 与
  IdempotencyRecord 是否在同一事务提交，任何 insert/audit 失败是否零业务写入。
- MySQL REPEATABLE READ 下 preflight/current/replay 锁顺序是否阻止同 key
  双记录，且过期 key、不同 hash、撤权后 replay 是否 fail-closed。
- tenant/message/member 复合绑定、跨租户 404、同 UUID 跨表隔离、observed_at
  窗口和 target/evidence 闭集是否以服务层为准而非只依赖 DTO。
- HTTP 层 M-only security、CSRF/Origin、Idempotency-Key 400、If-Match 428、
  陈旧 409、非法 422、no-store/ETag 是否与 OpenAPI/Client 一致。
- K `ApiMessageView` 是否不泄露资格字段；Conversations UI 是否只依据服务端
  `reconciliation_required=true` 展示，且无原始证据、重发、通用修改或删除面。
- 真实 Chrome/MySQL 是否证明 provider attempt/receipt/call 为 0、tenant B
  零写入，并保留截图、JSON 和 SHA 证据。

当前证据：
[F21.02-MANUAL-RECONCILIATION-TEST.md](F21.02-MANUAL-RECONCILIATION-TEST.md)、
验收 JSON、截图、定向 30 passed、Client 57、ConversationsView 17。
旧验收的 REV-048 pending 已被实际状态取代。F21.02 实现已合并 `main`，Important-1/2/3 与 Minor 修复后窄范围复审 PASS；PR #12 已合并 `main@9ffd8ae`。

### REV-049 F21 Wave-2 累计集成

- H1C、F21.01-E/F 与人工 unknown 补账按 rev40→rev41→rev42 合并为单
  Alembic head；不重写源功能提交。
- Platform Job 继续只有域名业务意图创建的 cancel/retry；通用 collection
  create 和物理 Job delete 均 405。
- Runtime logs 预算改为优先读取最新文件和文件尾部，避免高日志量时展示旧
  事件；仍保持 20 MiB/行数/字节上限。
- Online members 必须满足当前 session 与 membership 的 `authz_version`
  相等，撤销授权后的旧会话不再计入在线。
- Platform Job runtime OpenAPI、手写 OPENAPI-31 与生成 TypeScript 现在一致
  声明 cancel/retry 的 If-Match，retry 另声明 Idempotency-Key。
- 对话框内错误、手写路径总数与组合 Chrome 证据已补齐。
- 复评结论：首轮 `0 Critical / 3 Important / 2 Minor` 全部关闭，剩余
  `0/0/0`。这是当时独立集成分支的复评；旧验收的「待合并」已被实际状态取代，`dc2c0d6` 和两次 CI 对应提交均已进入 `main`。

### REV-043 F21.02-I Provider 主动消息对账

技术补审核对清单（历史验收和本次结论分别记录）：

- adapter 是否只接受非空精确 provider message key ID；空条件、空响应、
  多 record、record/key 不匹配和 `fromMe` 非 true 是否 fail-closed。
- provider 响应中的正文、remote JID、push name、context 和原始 payload
  是否全部被丢弃，不进入领域对象、DTO 或日志。
- candidate selector 是否只选择 active evolution connection 下、有外部 ID、
  due 的 outbound unknown 文本，并使用既有 `next_attempt_at` 做有界退避。
- claim 提交后 provider I/O、应用阶段 tenant+connection 后置锁和
  status/external ID 当前性检查是否阻止新 webhook/旧 worker 覆盖。
- read > delivered > accepted、纯 failed release、正向证据 consume、空结果/
  超时/5xx/无效响应/连接失效保持 reconciliation_required 是否一致。
- 是否完全不重发 unknown，也没有人工成功、通用 retry 或平台 Job 命令。
- Evolution v2.3.7 无客户端 correlation 字段的边界是否真实记录，并阻止按
  手机号、正文、时间或 provider DB 行 ID 猜测。
- 真实 Chrome 是否只反映“已读/待对账”状态且无重发控件。

当前证据：
[F21.02I-PROVIDER-ACTIVE-RECONCILIATION-TEST.md](F21.02I-PROVIDER-ACTIVE-RECONCILIATION-TEST.md)、
[provider capability probe](F21.02I-PROVIDER-CAPABILITY-PROBE.md)、验收 JSON、
真实 Chrome 截图、定向 63 passed、affected-domain 91 passed、
coverage line 93.58% / branch 88.78%、Evolution v2.3.7 known/unknown ID。
当前 GPT 技术复查已完成：修复 SQL 候选过滤和 quota/message 同事务顺序后，
纳入 affected-domain 与 F08.03-A 组合回归验证。本项 **passed 2026-11-01**，
并随累计功能栈合入本地 `main`。

### REV-044 F21.02-H1C-A 域名验证 Platform Job worker

技术补审核对清单（历史验收和本次结论分别记录）：

- verify 是否在 domain 行锁内只创建/复用同域同版本 active Platform Job，
  已验证域返回 409，且不再写 tenant `job_runs`。
- `JobView` 与 `verifyDomain()` 兼容时，`status_url` 是否只指向真实
  `/platform-jobs/{id}`，页面是否没有任何 create/cancel/retry/delete。
- DNS adapter 是否只查精确 host TXT，不访问 HTTP URL，并对 nameserver、
  timeout、response bytes、TXT record/value count 做有界限制。
- database token hash 是否与剥离固定前缀后的 TXT token 比较，比较是否使用
  constant-time primitive，未知/无关 TXT 是否不落库。
- worker claim 是否先提交 lease/generation 再 DNS I/O，finalize 是否重新锁
  Job/domain 并验证 generation、attempt、tenant active 与 domain version。
- 成功是否同事务设置 verified_at/enabled/version 和 Job result；五次失败是否
  `DNS_RETRY_EXHAUSTED` 且 domain 保持未验证；已验证域的重复执行是否零 DNS。
- 真实 UDP DNS、成功/失败 Chrome、Ruff/mypy/Compose 证据是否一致。

当前证据：
[F21.02H1CA-DOMAIN-VERIFICATION-TEST.md](F21.02H1CA-DOMAIN-VERIFICATION-TEST.md)、
验收 JSON、截图、定向 72 passed、coverage line 90.60% / branch 83.33%、
Admin 281 passed。当前 GPT 技术复查补充真实回环 UDP DNS 23 passed，并验证
connected UDP、唯一 question、answer-only TXT、最终 Tenant 行锁和第五次耗尽
不再发第六次 DNS。本项 **passed 2026-11-01**，并随累计功能栈合入本地 `main`。

### REV-045 F05.03-A 连接详情与状态事件

技术补审核对清单（历史验收和本次结论分别记录）：

- 页面是否只经当前 tenant/M/`connections.read` 读取 capabilities/events，
  是否没有新 API 或越权 fallback。
- supported/unsupported/unverified 是否保持原值且不作为“已启用”；
  secret、instanceName、apikey、provider payload 是否不出现在 DOM。
- event cursor 是否原样续页、API 顺序不被前端重排，且没有伪造总数。
- health check 202 是否进入 Job 轮询；succeeded/failed/cancelled 后才刷新，
  unknown/failed 是否展示 error_code 而不是 healthy。
- 真实 provider 为 degraded 时，Job succeeded 是否仍被页面如实显示为异常。
- read-only 场景是否没有 mutation 控件，外部 cancel/retry 是否仍排除在本切片。

当前证据：
[F05.03A-CONNECTION-OBSERVABILITY-TEST.md](F05.03A-CONNECTION-OBSERVABILITY-TEST.md)、
原始验收 JSON、截图、Admin 286 passed、真实 Evolution read-only check 与 Chrome；
修正后复验见 [REV-045 acceptance result](artifacts/rev045/acceptance-result.json)
和 [Chrome screenshot](artifacts/rev045/01-connections-review.png)。真实 health-check
Job succeeded，页面如实显示 degraded，能力三态和 25 条分页事件一致，provider
write 为 0；竞态栅栏、号码 mask 与只读成员由自动化回归覆盖。本项
**passed 2026-11-01**，并随累计功能栈合入本地 `main`。

### REV-047 F21.02-H1C Platform Job 命令

技术补审核对清单：

- rev40 是否只增加 global Platform Job command metadata，不使用 tenant
  幂等表，也不向 tenant `job_runs` 增加平台命令字段；通用 create/delete
  是否保持 405。
- cancel 是否只接受 P 会话与当前 `platform.jobs.cancel`，正确覆盖
  pending/retrying/running、current-version replay、完成态 409 和 stale CAS。
- worker 是否在 DNS 前、DNS 后领域写前、活动租约和过期租约路径响应取消；
  取消先提交时 domain 的 verified/enabled/version 是否零写。
- retry 是否只接受 failed/`DNS_RETRY_EXHAUSTED`；首次和幂等 replay 是否都
  复验 active 原 P 发起人、`platform.tenant.update`、tenant 与 domain
  version；child 是否继承源发起人且 source 保持不变。
- 同一 P 成员、operation、key 的并发请求是否只产生一个 child；不同 key/
  hash 是否拒绝；审计失败是否使 child、lineage 和幂等记录同时回滚。
- P/M/S/K、只读 P、跨租户 domain、Platform/tenant 同 UUID 是否保持身份与
  物理隔离；平台命令是否从不 fallback 到 tenant Job。
- OpenAPI、生成 TypeScript、API Client 和页面是否只开放 cancel/retry，
  unknown 无重试入口，且响应具备 ETag 与 `private, no-store`。
- 普通 verify 与 retry 是否共用 domain-first 锁和活动 Job 查询；disabled
  User、撤权、tenant/domain/version 变化是否在被领任务前 fail closed。
- worker 是否在 DNS 查询前和 domain 激活前复验原发起人；取消是否保持业务
  processed/succeeded/failed 不变、以 `JOB_CANCELLED` 表示非失败终态。
- 列表/详情是否返回服务端权威 `has_retry_child`；筛选或刷新后，不得因当前页
  不包含 child 而重新显示重试入口。

复查先复现 retry replay 在原发起人撤销 `platform.tenant.update` 后仍返回
200 旧 child，再调整为先锁源 Job、复验源状态/发起人/tenant/domain，最后
查询幂等结果，回归转绿。后续 hardening `85bd61c` 与 retry authority
`83d6592` 已合并为集成提交 `286ca25`；当前证据：
[F21.02H1C-COMMANDS-TEST.md](F21.02H1C-COMMANDS-TEST.md)、验收 JSON、
[取消截图](artifacts/f21.02h1c/01-platform-job-cancel.png)、
[重试截图](artifacts/f21.02h1c/02-platform-job-retry.png)、H1C 定向
66 passed、隔离 MySQL 全量 1351 passed、coverage line 92.84% / branch
80.83%、真实 Chrome/MySQL 与全套静态/前端/迁移/契约门禁。集成后重新执行
Platform Jobs/worker/迁移/OpenAPI 定向 80 passed、Admin 303、Client 57；
[`ci-full` run 41572481952](https://github.com/BiaogeAI002/whatapp/actions/runs/41572481952)
通过 backend 1357 passed / line 92.83% / branch 80.81%，frontend 2m12s；
收口批次代码提交 `7c048e8` 的
[`ci-full` run 41586388509](https://github.com/BiaogeAI002/whatapp/actions/runs/41586388509)
再通过 backend 1358 passed / 同覆盖率门槛，frontend 2m28s。

REV-003 本次已确认 API-CONTRACT、runtime lock、生成 TypeScript、API Client
和 CI 重新生成结果一致；并在独立契约分支补齐手写
`docs/api/OPENAPI-31.json` 的 API21 四路径、`PlatformJobView` 关键字段和
cancel/retry 的 `If-Match`/`Idempotency-Key`，契约回归 RED→GREEN 通过。
`test/f21-h1c-cancel-chrome` 另以真实 Chrome/MySQL 复验取消计数保持不变、
`JOB_CANCELLED` 展示、replay 200 与 retry child。早期 H1C 运行时锁未声明命令头；Wave-2 已补齐 cancel/retry 的 `If-Match` 与 retry 的 `Idempotency-Key`。历史验收的「未合并」已被实际状态取代：REV-047 技术复核通过，`286ca25` 和 `7c048e8` 已入 `main`。

### REV-050 F11.01-A 模板读取、Campaign 预检、收件人预览与内容预设

技术复查核对清单：

- provider `templates != supported` 是否只创建明确失败 Job，绝不写模板行或
  伪造 approved；provider 声称 supported 但本切片无 loader 时是否返回
  `PROVIDER_TEMPLATE_SYNC_NOT_IMPLEMENTED`。
- 模板读取、Campaign CRUD、validate 与 result 是否全部 M-only，分别要求
  `message_templates.read/sync`、`campaigns.read/edit`，写命令具备同源
  CSRF、精确 If-Match 和 16-128 位 ASCII Idempotency-Key。
- Campaign 是否只接受同租户、同连接、approved 模板；受众 tags 内 OR，
  tags/contact_ids/import_id 间 AND，completed Import 仅读取 selected 行。
- 变量绑定是否与模板 `body_schema.variables` 完全同集，source 闭集，
  fallback 有界，缺少 source 且无 fallback 是否如实形成
  `VARIABLE_MISSING` 而不是放行。
- worker 是否使用 60 秒 lease/generation、campaign version/hash fence，
  并在领取后复核 active membership、未禁用 User 和当前 `campaigns.edit`；
  撤权或配置变化是否 fail closed。
- validation token 是否为 campaign/version/hash/expiry 的 15 分钟 HMAC，
  数据库是否只存 SHA-256；结果是否仅在 Job succeeded 且 campaign
  version/hash 未变、未过期时可读，并返回 `private, no-store`。
- 重复 validation 是否同事务替换 recipient facts；跨租户 Campaign/
  validation/Import/模板是否 404；同 UUID 身份与页面错误路径是否无泄漏。
- 页面是否只开放 draft/template/filter/binding/preflight，不出现 schedule、
  send、pause/resume/cancel、report、media 或 demo fallback。
- 收件人预览是否只读取当前 draft、未过期且 hash 未失效的 validation；
  三权限是否同时要求，cursor 是否绑定 tenant/campaign/config/contact 与
  当前 anchor，结果是否不泄露完整号码/provider payload。
- 失败重验证是否清空旧 hash 并让旧预览 fail closed；预览是否零消息、
  零投递、零额度预留和零 provider 调用。
- 内容预设是否 tenant-local、无媒体、provider approval 永远 false；名称
  租户内唯一；编辑递增 version；归档不物理删除；跨租户 GET/PATCH/DELETE
  是否均 404。
- Campaign 是否保存固定 preset 快照；后续编辑/归档是否不改旧 Campaign；
  模板 `body_schema` 中同名 `content_preset` 字段是否不会被误识别为预设。
- 页面是否同时保留脱敏预览与预设固定快照，且不增加发送、排期、媒体控件
  或 demo fallback。

实现期间先复现页面把 `getJob(status_url)` 当作 Job ID、再从 result URL
反解 ID 的真实 404，改为使用 `job.data.id` 与
`{campaign.id,result_resource.id}`；随后补齐空受众错误后按钮锁死回归。
真实 Chrome/MySQL、截图与边界见
[F11.01A-CAMPAIGN-VALIDATION-TEST.md](F11.01A-CAMPAIGN-VALIDATION-TEST.md)。
后续并行审查补齐三项实质边界：

- Campaign validation 对“联系人 suppressed 聚合字段陈旧、最新 marketing
  action 已 withdraw”先写失败回归，再改为最新事件优先。
- 独立模板页接入真实 list/sync，显示 approved/rejected、locale、版本、
  变量、遮罩连接和失败 Job `error_code`；不增加预设、发送或排期控件。
- 同一幂等键并发用于不同 connection 时，由唯一键竞争后的回读稳定返回
  one Job / one idem / `409 STATE_CONFLICT`；同时补 detail 跨租户 404、
  `ETag` 与非法 approval 422。

Evolution v2.3.7 真实只读 probe 记录在
[Provider probe](artifacts/t07-provider-template-probe/README.md)：当前
Baileys 实例不支持模板读取/发送，Meta Business DTO/分页保持 unverified。
因此 schedule/send/quota 仍 blocked。

本项只登记 F11.01-A provider-independent 切片，不关闭完整 F11.01/AC11.01。
历史验收文档的「GPT 合并审查 pending / 未合并」已被实际状态取代。独立复评、六面组合 Chrome/MySQL 和最终主线本地门禁（1474 passed，记录 `8f7ef00`）见[复审任务](F11-WAVE1-GPT-REVIEW-TASK.md)。独立模板页缺少事前冻结 TDD 计划的流程例外不追认。预览与预设的历史独立验收见
[F11.01A-PREVIEW-PRESETS-INTEGRATION-TEST.md](F11.01A-PREVIEW-PRESETS-INTEGRATION-TEST.md)。

## 关闭规则

一个审核项只有以下证据齐全才能转 `passed`：

1. 技术审查意见及对应修复/接受理由。
2. 用户或责任角色批准记录。
3. 自动化、人工或外部证据路径。
4. 影响的 F/T/API/AC/DEC 文档同步完成。

测试通过只关闭该次实现验证，不自动关闭上述任何审核或 DEC。

### REV-051 F06.02B 入站图片与文档

技术审核待核对：

- image/document webhook 是否只创建消息元数据和 pending attachment，
  不把 base64 或 provider URL 写入 Inbox、日志或 DTO。
- 媒体 worker 是否只按同 tenant+connection 的精确 external message ID 拉取，
  在解码前和真实字节阶段均执行 10 MiB 上限，并校验声明/探测 MIME。
- fetch/scan attempt、lease、generation 是否阻止旧 worker 覆盖；scan 重试是否
  不重复 provider fetch，感染/未知/超限是否 fail-closed。
- `files.created_by=null` 是否只允许 `message_attachment`，普通导入/导出
  是否仍必须是成员创建人。
- 附件 ticket 是否绑定同 member/M auth session，并在每次 GET/HEAD/Range
  重验 `messages.read`、消息/attachment/File 状态。
- 通用 File 列表/详情/票据/删除是否统一隔离消息附件；隐私擦除是否仍能删
  字节、撤销 ticket 并保留无正文审计事实。
- 共享 OpenAPI、生成 TS、API/DATA/STATES/AC/FLOW/TASKS/traceability 是否同步；
  K 是否继续不返回 caption/file_id/attachment。

当前证据：
[F06.02B-INBOUND-MEDIA-TEST.md](F06.02B-INBOUND-MEDIA-TEST.md)、定向后端测试、
真实隔离 MySQL、审核修正后最终后端 1345 passed / 39m54s、line 92.42% /
TOTAL 90%、真实 ClamAV clean/EICAR、API Client/Admin 全量门禁。
历史阶段为 **technical review passed / external smoke not_run / merge pending GPT**。其中待合并已被下文 PR #8 的实际状态取代；当时缺少已授权 `open` 实例，真实 Evolution/Chrome 仍为 `not_run`，不标为 connected。

首轮审核于 2026-11-20 判定不可合并。已修复两个 P1：真实 Contact
`kind=media` 擦除链路及 `MessageAttachment` 删除顺序；感染字节删除失败不再
静默成功。同步关闭 HTML/SVG `text/plain`、408/425/429、Provider 流式限长和
请求精确 ID、响应 media type 绑定、迁移 downgrade fail-closed、`ProviderMedia` repr、
附件 ticket 428 和结构化媒体日志问题。

第二轮窄范围复审确认两个 P1 已关闭，但又发现 Evolution 官方响应不回显
`key.id`、活动媒体扫描期间隐私擦除短重试可能失败，以及 `<` 普通文本误拒绝。
已删除响应 key 强校验，保留请求精确 ID 与响应 media type 绑定；隐私擦除
在活动媒体扫描期间保持 retrying，扫描终态后完成；活动文档只按已知
HTML/SVG 等根元素判定。三项均有直接回归。

最终窄范围复审于 2026-11-20 批准
`feat/f06.02b-inbound-media@3eaf08b` 进入后续 GPT 合并审查，未发现剩余
合入阻断项。审核方接受最终隔离 MySQL `1345 passed / 39m54s`、line
`92.42%`、TOTAL `90%`；真实 Evolution/Chrome 仍为 `not_run`，因此后续
合并审查不等于 connected 或外部验收完成。

#### 2026-11-24 集成合并复审

F06.02B 合入当前 `main@777f631` 后，独立复审结论为 CHANGES_REQUESTED，
发现 3 个 High：媒体 webhook 未脱敏 provider URL/缩略图/mediaKey；
`message-media-worker` 未配置 `CLAMAV_HOST`；审批台账复用了 REV-048。
另有关联 Medium/Low：通用 File ticket 存在状态枚举、崩溃孤儿字节、
TASKS/traceability/README/AC 状态未对齐。

已修复并补回归：

- Evolution webhook 对 `url`、`directPath`、`mediaKey`、`jpegThumbnail`、
  `fileSha256` 递归脱敏；保留 `mimetype`/`caption` 供归一化。
- t03 compose 的 `message-media-worker` 显式设置 `CLAMAV_HOST=clamav`。
- F06.02B 审批编号改为 REV-051；REV-048 保持 F21.02 人工补账专用。
- 通用 File ticket 在读取 File 状态前拒绝 `purpose=message_attachment`，
  非 ready 附件统一 404，不再暴露 409/存在性差异；附件 ticket 仍走
  message-ticket 网关。
- 新增 worker CLI 生命周期、媒体定位符脱敏和非 ready 附件隔离回归。
- 第二轮复审新增 NEW-1：worker 在 fetch/scan 第 5 次租约过期后再次领取时
  会把 attempt 增到 6，触发 MySQL CHECK 并永久 crash-loop；claim 现在在
  递增前 fail-closed，并补租约过期回归；compose 同时让 media worker 等待
  ClamAV healthy。
- 私有字节 finalize 与 FileRecord 提交之间的硬崩溃窗口仍无启动孤儿扫描；
  已在验收记录中列为残余风险，不宣称强一致隐私擦除。

修复后全量 `make check`（隔离 schema `wa_f0602b_full_r4_20261124_test`）：
迁移 upgrade→downgrade→upgrade 通过，**1538 passed / 49m44s**，
line **92.54% / branch 80.25%**，Ruff、mypy 231 files、docs-check 265 paths、
OpenAPI **204/254**、Admin **358**、API Client **64**、workspace build 通过。

当前状态：**已合并 main（PR #8，4b1b818）/ REV-051 二次复查 NEW-1 已修复、窄范围复审 PASS /
external smoke not_run / remote CI not_run**。

窄范围复审于 2026-11-24 返回 **PASS，0 剩余 findings**；PR #8 于 2026-11-25T01:32:06Z
合并到 `main@4b1b818`，远端集成分支已删除。确认 attempt=5
且租约过期时 fetch/scan 均不再递增、不会触发 CHECK；LOW-1/2/3 均已关闭。
复审独立执行了两条租约过期回归和 docs-check（265 paths，0 errors）；
完整 1538-test 门禁由本地 `make check` 记录。

后续 PR #14（`29cfedb`）已合入附件票据及消息 DTO 的三源契约对齐，PR #15（`cbeba4f`）补录文档；见[工作记录](../WORK-LOG.md#L3-L19)。REV-051 窄审不涵盖 PR #14 增量；该增量另经 [REV-003](#rev-003-openapi-一致性) 独立签审 PASS。真实 Evolution/Chrome 仍为 `not_run`。
