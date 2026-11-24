# 2026-11-04 技术审核与开发任务

## 范围与结论

用户授权完成审核，并在需要开发时下发任务。本轮审核输入为
`f9c190c..722a0da`，以及当前工作区中与审核有关的差异。
既有 `Service/app/main.py` 差异仅更新连接域说明，没有运行时行为变化。
其他用户未提交内容保持原状，不暂存、提交或推送。

本轮完成 CI、验收工具安全、REV-003 契约锁专项检查；没有重新宣称
REV-001–046 所有产品代码或尚未实现的能力通过全面审核。
三组开发任务已实际下发，修复落在工作区并通过下述定向验证；
产品决策、真实外部 SMTP、生产 OPS-001 与后续功能批准保持独立。

## 已下发并完成的定向修复

| 任务 | 已确认问题 | 实现与验收边界 | 状态 |
| --- | --- | --- | --- |
| AUD-01 CI 影响选择器 | pytest 在 `Service` 下运行，但选择器输出 `Service/tests`；删除路径被过滤；API 文档被当普通文档跳过；workflow 不触发工具/Compose；模块变更漏契约锁测试 | `scripts/test_impact.py` 输出 Service 相对路径，保留 D，三个 API 契约工件触发双端 full，workflow 启用工具/Compose，已存在的通用 OpenAPI lock 测试追加到模块切片 | done，本地定向验收；未推送新 CI |
| AUD-02 浏览器验收 | ready CDP 未验证归属；profile/PID/log 可使用宽松权限或预置链接 | 同 UID、精确 profile/port、进程持有的 loopback 监听 socket 才可复用；私有目录 0700、文件 0600，逐层拒绝链接和不安全目录 | done，合成/mock 定向验收及隔离端口真实 Chrome start/ready/stop 通过 |
| AUD-03 SMTP 捕获文件 | 敏感邮件先写后 chmod；已有目录未收紧；失败残留半成品 | 本人已有目录收紧为 0700；首次创建即 0600、独占且不跟随链接；短写循环、写/close 失败清理，保留单封 1 MiB 和 552 行为 | done，内存协议和文件系统定向验收；真实供应商邮件未发送 |

三组写集分别为 CI 选择器及其测试、浏览器工具及独立测试、
SMTP capture 及其测试，没有产品数据库/API/权限/迁移变化。
服务重启后原开发代理不可查询，主审重新阅读 diff 并自行运行组合测试，
修正 workflow 标志、契约锁追加和写/close 双故障清理三个未完成点。
不把重启前缺失的最终代理结果写为有效完成报告。

## 实际验证证据

- 修复前工具测试 14 passed；原 socket 测试在沙箱内被拒，批准后沙箱外复跑通过。
- 重启恢复后的组合检查 42 tests，3 failures：workflow 两个子用例和 SMTP 写/close 双故障。新增模块契约锁用例先观察到预期 assertion failure，再实现修复。
- 修复后 `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s scripts/tests -p 'test_*.py' -v`：44 tests，全部通过。测试中的 SMTP 协议流仍是合成输入，另以隔离 `127.0.0.1:11025` 完成真实 TCP 会话和落盘验证；本地 capture 不能替代真实供应商投递。
- 六个本轮 Python 源码/测试文件 `python3 -m py_compile` 通过；定向 `git diff --check` 通过。
- CLI 实测 identity `schemas.py` 选择同域两目录与 `tests/integration/contracts/test_openapi_lock.py`；`docs/api/OPENAPI-31.json` 选择 backend/frontend full；workflow 同时启用 full、Compose 与 tooling。
- 契约审查代理在 HEAD 的临时快照导出 runtime 两次、生成 TypeScript 两次，分别逐字节等于 committed lock/TS；OpenAPI lock 8、API Client 56、registry 17 项通过；registry 153 个唯一声明方法无缺失。文档/运行时本地引用均可解析。
- runtime/lock SHA-256：`b107fdf256c57d3c7e2c05de279be60cd98b4387291ea73470f39f21cbae8d78`；生成类型 SHA-256：`3a2ee1eda8a1a2c3ce4460778a1c23a984b8be46a3aad515d0460919a75e9f97`。
- 实际查询 HEAD `722a0da` 的远端 [push full CI](https://github.com/BiaogeAI002/whatapp/actions/runs/41433734295) 与 [nightly full CI](https://github.com/BiaogeAI002/whatapp/actions/runs/41685993757) 均成功，backend/frontend 实际执行，external acceptance skipped。这不覆盖当前未提交补丁。
- SMTP provider fake 单测 11 项及 Compose config 通过，来自本轮安全审查代理；根测试夹具缺少 xlrd，故该 provider 测试绕过无关根夹具执行，不能称为完整 Service 测试通过。
- 独立补丁复审最终未发现可确证 P1/P2；曾指出 `/proc` 与 macOS 候选的条件性兼容问题，后撤回重大定级，因为没有 macOS 支持承诺。主审仍以失败回归明确 Linux-only 并移除误导候选；加入该用例后最终 44 tests 全部通过，六份 Python 编译和定向 diff check 再次通过。
- `make check-fast` 复跑通过：后端 unit 338 passed，Ruff 通过，mypy 检查 196 个源文件无问题；前端 workspace lint/typecheck/test 通过，其中 API Client 56、Admin 299，其余 workspace 测试亦通过。devframe 端口占用和 Vue `router-link` 为非失败警告。
- 三个前端应用 `admin`、`daili`、`vuedemo` production build 全部通过。
- 专用 MySQL 测试库 `wa_audit_20261104_test` 完成 upgrade → downgrade baseline → upgrade；全量后端 **1305 passed**、2 条既有弃用警告、退出码 0，line **92.92%** / branch **80.93%**，覆盖率双门槛通过。`alembic check` 无新增操作，current 为 `b8f3d1a6c942 (head)`。
- 隔离 `127.0.0.1:19227` 真实 Chrome 完成 start → ready → stop，运行/profile 目录 0700、log 0600、停止后 PID 文件移除；隔离 SMTP TCP capture 完成发送/接收，目录 0700、`.eml` 0600。
- 完整复跑发现本地 `Service/.env` 会污染配置默认值单测；两项默认值测试现显式传入 `_env_file=None`，该文件 14 passed。该修复只隔离测试环境，不改变运行时配置加载。

本轮已执行完整后端 MySQL/覆盖率、全前端构建、真实本地 Chrome 生命周期和
本地 SMTP TCP capture；仍未执行真实供应商发信或生产恢复。上述本地证据不替代
AUD-08/AUD-09 的外部验收，也不关闭 AUD-04–07 或 REV-006–013 的开放范围。

## 后续开发任务单

以下任务已经明确交付物和验收条件；没有指派给不存在的团队或声称外部系统已领单。
`planned` 表示待执行，`blocked` 写明实际前置；技术修复授权不替代产品 DEC。

| ID / 优先级 | 执行角色与交付物 | 验收条件 | 状态 / 前置 |
| --- | --- | --- | --- |
| AUD-04 / P1 | 契约开发：补齐手写 OpenAPI 对已实现 operation 的覆盖，增加 JSON/ref 与覆盖校验；逐项核对权限、错误码、DTO | 归一化 API 前缀/参数名后，当前缺少的 42 个 operation 有明确处理；锁/生成类型双跑一致；下载工件解析和反例回归通过 | planned；基准已有债务，不新增 endpoint 或改动未批准产品契约 |
| AUD-05 / P1 | CI 开发：文件等共享领域的反向依赖映射或保守 full 回退 | files handoff/service 变化涵盖 contact_imports、jobs、privacy 等已证实依赖；新增/删除依赖不会静默漏跑 | planned；需明确维护映射还是 full 的成本方案 |
| AUD-06 / P1 | 仓库维护者：可强制的合并前全门禁与聚合状态 | 无标签 PR 不能以 skipped 冒充全门禁；验证 PR、synchronize、merge_group；main ruleset/保护实际生效 | blocked：当前仓库方案不支持既定保护；现有 premerge 标签只是人工流程，先评估可用方案，不擅改仓库设置 |
| AUD-07 / P2 | 验收工具开发：capture TTL、总量上限、有界清理及专用网络方案 | 过期清理/容量耗尽/并发写清理和网络边界回归；不丢失尚需核验的邮件证据 | planned；运维/安全先确定测试邮件保留窗口和容量，不直接套用生产观测 90 天 |
| AUD-08 / P1 | 通知集成：专用验收邮箱真实 SMTP smoke，归 REV-012 | 记录 TLS/auth、服务商接受与收件箱到达、失败及提交不明边界；不在日志/报告泄露正文或 capability | blocked：专用邮箱、供应商端点/凭证和授权目标未提供；capture 通过不能关闭 |
| AUD-09 / P1 | 运维：OPS-001 生产容量与恢复验收 | 实机容量/慢查询、备份调度、告警、隔离恢复、RPO≤24h/RTO≤8h 证据；明确对象存储和跨区策略 | blocked：生产规格、地区、环境和恢复演练条件未落实；本地 WABK2 不替代 |

## 尚未实现能力的审查处置

| 审核项 | 本轮结论与待下发产品开发范围 | 必需前置 |
| --- | --- | --- |
| REV-006 | F08.03 只读部分已有 REV-046；发送沙箱先冻结固定 scenario、受控连接/联系人和 Job 副作用，再下发实现 | sandbox_send 范围与 DOC04 契约批准 |
| REV-007-B | F07.01-B 公开访客/邀请/发布绑定按 T09 身份链路成批设计，验收跨租户、权限和失效 | T09 范围、公开身份和对应契约批准 |
| REV-008 | 翻译保留原文、人工确认、失败降级和供应商秘密边界可作为技术验收项 | DEC07 其他渠道与翻译供应商合同 |
| REV-009 | T07 营销/模板发送必须冻结同意退订、逐人变量、快照、额度、暂停/unknown/retry | DEC09、发送计划及真实 provider 能力 |
| REV-010 | T08/T09 固定版本、恶意包防护、上传者不自批、公开身份审核与素材许可逐项验收 | DEC08、DEC10 素材许可及对应计划 |
| REV-011 | T10 先冻结 PV/UV/Cookie/同意、擦除、导出授权、保留窗口与容量 | 指标口径和任务计划批准；DEC05 不代替 T10 批准 |
| REV-012 | 邮件本地实现已审；真实 SMTP 归 AUD-08，其他渠道不得连带开放 | DEC07 其他渠道、合同/端点/许可 |
| REV-013 | T13 先冻结固定虚构商品、服务端算价、快照、过期、模拟支付和 production 禁用 | DEC06 及任务计划批准 |

上述条目已完成当前可做的前置核对，但尚无实现的专项技术验收仍保持
planned/blocked；不得把本报告解读为新增能力开发或生产上线通过。
