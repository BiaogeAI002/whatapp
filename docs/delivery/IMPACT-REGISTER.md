# Impact Register

日期：2026-10-23；状态同步：2026-11-04。本文件集中记录已实施批次对其他功能、身份面、契约、前端、数据、观测和审核门禁的影响。这里记录的是影响范围，不替代 API 契约、验收标准或用户批准。

## IMPACT-052：F19.01-A 租户文本品牌设置

| 影响面 | 实际变化 | 边界 |
| --- | --- | --- |
| 配置数据 | 新增 configuration head/revision/settings 与 `settings.read/write` 权限、`menu.settings` | 只开放 branding 六字段，不开放 secret、媒体或其他 namespace |
| 生命周期 | per-key 候选创建、同步验证 Job、CAS 激活、defaults 和 revision rollback | 验证失败不能激活；旧 revision 不覆盖当前 active |
| 身份/并发 | `settings.write` 纳入管理员 MFA；请求级 MFA、撤权和审计失败均 fail-closed | read 保持只读；不创建通用系统设置接口 |
| 前端/契约 | `/settings` 接入真实 API；OpenAPI、Client、registry、SettingsView 和回滚提示同步 | Logo/Favicon 仍受 DEC10/DEC13 约束 |

真实 Chrome/MySQL 已完成候选、验证、激活、只读、回滚与跨租户隔离；最终独立
后端 1328 passed，line 92.90% / branch 80.61%，远端 ci-fast 与 ci-full 通过。

> 当前状态：REV-016–042 共 27 项均已由当前 GPT 技术补审通过；修复 `27ce5fd` / `c6389ac` 已合并并推送，本次进度更新前 `main` / `origin/main = 722a0da`（代码修复基线 `c6389ac`）。
> 各 IMPACT 的功能变化、测试数字和未覆盖范围记录该切片原始时点；当前后续功能状态见 [TASKS](TASKS.md) 与[进度文档](../progress/whatapp-development-progress.md)。完整产品/生产门槛不由补审自动关闭。

<a id="impact-048"></a>

## IMPACT-048：F11.01-A 收件人预览与无媒体内容预设（2026-11-04）

| 影响面 | 实际变化 | 边界 |
| --- | --- | --- |
| 收件人预览 | M-only `GET /campaigns/{id}/recipient-previews` 要求当前 `campaigns.read + contacts.read + messages.read`；只读取 draft、未过期且 `validation_hash=config_hash` 的 validation 物化结果 | 不发送、不排期、不预留额度、不调用 provider；无当前 validation 或过期返回 409 |
| 预览数据 | 返回 contact UUID、display name、遮罩号码、eligibility、reason code、固定变量、缺失变量和 snapshot_hash；cursor 绑定 tenant/campaign/config/contact filter 与当前 Campaign anchor | 不返回完整号码、密文、source row、provider/JID 或正文载荷；伪造/跨 Campaign anchor 返回 400 |
| 预览失效 | 新 validation 启动时清空旧 validation hash；相同配置但执行失败也不会使旧预览复活 | 失败 Job 不能作为新结果读取，历史物化行不自动成为当前授权 |
| 内容预设 | 新增 tenant-local `content_presets` 表及 Campaign 复合外键；名称租户内唯一、正文/语言/变量键有界，`provider_approved` 永远为 false | 首批不开放 `media_file_id`、file/upload/URL 字段；出现即 422，页面无媒体控件 |
| 版本/归档 | 编辑当前行递增 version；归档只设 `enabled=false`，GET 仍可读取状态且不物理删除 | 归档不能再绑定到新 Campaign；不支持物理 DELETE |
| Campaign 快照 | Campaign 保存 preset ID/version 与正文、locale、variable_keys 的固定快照；之后预设升级或归档不重写旧 Campaign | Campaign 配置变化清空当前 validation；旧 validation 不能用于新配置 |
| 权限/并发 | preset 读写统一要求 M 与当前 `campaigns.edit`；写请求要求同源 CSRF，PATCH 要求精确 If-Match；跨租户 404 | 不新增通用 Platform Job create/delete，不把本地预设当上游审批 |
| 契约/前端 | runtime OpenAPI、手写 `OPENAPI-31.json`（126 路径）、生成 TypeScript、API Client、registry 同时包含预览与预设；Campaign 页面展示脱敏预览表、固定预设正文、分页和归档状态 | 排期、发送、报告、带媒体预设、F19 与 F21 审计导出未进入本批 |

合并时按能力并集解决 Campaign service、OpenAPI、API Client、registry 和
CampaignView 冲突。独立复核补齐 preview stale-hash、cursor anchor、
null-phone、OpenAPI/registry 缺口，以及 fixed v1 snapshot、跨分页预设与
变量顺序无语义等回归。详细证据见
[收件人预览验收](F11.01A-RECIPIENT-PREVIEWS-TEST.md)和
[内容预设验收](F11.01A-CONTENT-PRESETS-TEST.md)。

最终唯一 MySQL 库门禁：后端 **1445 passed / 24:30**，line **92.79%** /
branch **80.51%**；迁移往返、`alembic check`、Ruff 与 mypy 222 files
通过。Admin 347、API Client 62、workspace 全量、工具 26 和 docs-check
通过。分支仍未合并 `main`。

<a id="impact-047"></a>

## IMPACT-047：F11.01-A 营销资格、模板页与 API11 边界加固（2026-11-03）

| 影响面 | 实际变化 | 边界 |
| --- | --- | --- |
| Campaign 资格 | validation 以同一租户/联系人 WhatsApp marketing 最新 `occurred_at,id` 事件为准；最新 withdraw 即使联系人聚合字段陈旧也计入 suppressed，无 grant 产生 `CONSENT_MISSING` | 不缓存永久同意；不改变 service purpose 同意；没有 grant 或变量缺失均不进入 eligible |
| 模板详情 | `GET /message-templates/{id}` 的 M 读取、同租户数据、跨租户 404 和 `ETag` 有 MySQL 回归 | 不增加模板写、审批或任意文件能力 |
| 模板同步 | 同一幂等键用于不同 connection 的并发竞争由唯一键裁决后回读，稳定返回一个 202/200 与一个 409；只保留一个 Job 和一个幂等事实 | 不重放、不创建第二 Job、不透出数据库唯一键 500 |
| 参数/契约 | `approval` 限定为 `unverified/pending/approved/rejected/disabled`，非法值 422；runtime OpenAPI、手写 OpenAPI、生成 TypeScript 同步 | provider 模板同步仍按真实 capability 失败，不伪造成功 |
| 前端 | 独立 `/message-templates` 页面消费 list/sync，展示连接、审批、locale、模板/记录版本、变量和真实失败 Job code；Campaign 页面继续展示 `CONSENT_MISSING` | 无新建/编辑/归档预设、无排期、发送、额度、媒体、F19 或 F21 审计导出 |
| Provider 证据 | 对本地 Evolution v2.3.7 仅 GET probe：8 个实例均为 Baileys，唯一 open 实例无 businessId；模板 find 正确认证仍 400 `UNKNOWN_ERROR/template_find`，send loader 明确不支持 | Meta Business 字段/审批/分页仍 unverified；send/schedule/quota/media 继续 blocked |
| 身份隔离 | Campaign/validation/template 查询均 tenant-bound；跨租户 detail/Campaign 为 404；连接号码在页面遮罩 | 不以客户端字段替代服务端租户和权限判断 |

真实 Chrome/MySQL：Campaign 同时显示 `VARIABLE_MISSING` 与
`CONSENT_MISSING`，eligible 1、suppressed 1、tenant B Campaign 0；模板页
显示 approved/rejected 和 `PROVIDER_CAPABILITY_UNSUPPORTED`，未出现发送
或预设控件。证据见
[Campaign 验收](F11.01A-CAMPAIGN-VALIDATION-TEST.md)、
[模板页验收](F11.01A-MESSAGE-TEMPLATES-PAGE-TEST.md)和
[Provider probe](artifacts/t07-provider-template-probe/README.md)。

集成分支门禁：Campaign/OpenAPI 定向 27 passed；隔离 MySQL 全量后端 1428
passed / 23:25，line 92.66% / branch 80.41%；Admin 335 passed 且
typecheck/lint/build 通过；工具测试 26 passed；Alembic 往返与 check 无
漂移。仅 `integration/f11-wave1` local accepted，不合并 `main`。

<a id="impact-046"></a>

## IMPACT-046：F11.01-A 模板读取与 Campaign 草稿预检（2026-11-03）

| 影响面 | 实际变化 | 边界 |
| --- | --- | --- |
| 数据 | 新增 `message_templates`、`campaigns`、`campaign_validations`、`campaign_recipients`；四个 tenant 复合主键表及复合 FK/唯一约束/CHECK | 不开放 schedule/send、recipient/report、media 或 content preset |
| Provider 模板 | M 同步 API 创建 `message_template_sync` Job；Evolution `templates=unsupported` 返回 failed/`PROVIDER_CAPABILITY_UNSUPPORTED` | 不写模板行、不伪造 approved；supported 但无 loader 返回 `PROVIDER_TEMPLATE_SYNC_NOT_IMPLEMENTED` |
| 权限 | 新增 `message_templates.read/sync`、`campaigns.read/edit` 和两个菜单 | M-only；MFA-managed 写会话要求同源 CSRF、If-Match 和持久 Idempotency-Key |
| Campaign | draft create/get/list/patch；approved、同租户、同连接模板；tags 内 OR、filter 三类间 AND；completed Import 仅 selected | 跨租户/未知 404，非法模板/filter 422，陈旧版本 409，非 draft PATCH/validate 409 |
| 预检 | `campaign_validate` worker 使用 60 秒 lease/generation、version/hash fence、发起人当前权限复验和原子 recipient 物化 | 缺变量形成 `VARIABLE_MISSING`，suppressed 单独计数，不发送消息或调用 provider |
| Validation DTO | 15 分钟 HMAC token 绑定 campaign/version/hash/expiry，数据库只存 SHA-256；结果仅在 succeeded、未变、未过期时可读，响应 `private, no-store` | 结果不是 schedule 授权；后者的版本/token/授权复核仍待后续切片 |
| 前端 | `/campaigns` 从 Demo 改为模板选择、诚实同步错误、draft 编辑、受众/变量和异步结果页面 | 独立 `/message-templates` 页面仍 demo-only；没有排期、发送、暂停、报告、媒体或 preset 控件 |
| 契约 | runtime OpenAPI、手写 OPENAPI-31、生成 TypeScript、API Client 和 registry 同步 | API11 只登记 F11.01-A 子集；完整 F11/AC11.01 未完成 |
| 身份隔离 | Campaign/validation/Import/模板均 tenant-bound；M-only 路由与跨租户 404 有回归 | 租户 B 真实 Campaign 计数为 0 |

真实 Chrome/MySQL 结果：approved/rejected 模板并存，
`PROVIDER_CAPABILITY_UNSUPPORTED` 失败 Job，Campaign validation
`eligible_count=1`、`suppressed_count=1`、`VARIABLE_MISSING(first_name)=1`。
验收中发现并修复 Job status URL 被当作 ID、validation result URL 被正则反解
以及空受众校验后按钮锁死。证据见
[F11.01A-CAMPAIGN-VALIDATION-TEST](F11.01A-CAMPAIGN-VALIDATION-TEST.md)和
[机器结果](artifacts/f11.01a/acceptance-result.json)。
最终门禁：F11.01-A 定向 **27 passed**、隔离 MySQL 全量后端 **1423 passed**
（line 92.61% / branch 80.40%）、Admin **329**、API Client **60**，截图
SHA-256 `6b36d9475dfde3194e8076225a1eac4089f907d6c8fccded900a6f0bc7e13fbd`。
远端 [ci-full 41772235250](https://github.com/BiaogeAI002/whatapp/actions/runs/41772235250)
backend 1423 passed / 36:52、frontend 2:37，均通过。
分支 `integration/f11-wave1` 只做 local accepted；REV-050 independent review
pending，未合并 `main`。

<a id="impact-043"></a>

## IMPACT-043：F21.01-E/F 运行日志与在线成员只读（2026-11-02）

| 影响面 | 实际变化 | 边界 |
| --- | --- | --- |
| 权限 | 新增 `platform.runtime_logs.read`，只授 platform_admin | M/S/K 不可用；缺权限 403 |
| API | 新增 P-only `GET /platform-runtime-logs`，filter + limit | 无 cursor/mutation/导出；响应 private,no-store |
| 数据 | 只读本地 `app.jsonl/error.jsonl` 及数字轮转 | 无新表；单进程文件源，多实例聚合不包含 |
| DTO | `RuntimeLogView` 白名单字段与安全 metadata | 不返回 method/path/query/原始消息/异常栈/秘密 |
| 前端 | `RuntimeLogsView` 由 demo 改真实 P 页面 | 权限不足不回退 demo |
| F21.01-F | M-only `GET /online-members`，最近 5 分钟 active 会话按 membership 去重 | 复用 members.read；无 token/session/user_id/联系方式/IP，无 migration/mutation |

E/F 已合并为 `feat/f21.01-observability-batch`，代码 `7401f62` 的全量 CI
通过；分支未合并 `main`。证据见
[ACCEPTANCE](../quality/ACCEPTANCE.md)与[工作记录](../WORK-LOG.md)。

## IMPACT-042：F21.02-H1C 并发、撤权与重试资格加固（2026-11-02）

| 影响面 | 实际变化 | 边界 |
| --- | --- | --- |
| F02 域名验证 | ordinary verify 与 retry 共用 domain-first 锁和 active Job 查询 | 同 domain/version 最多一个 pending/running/retrying Job |
| F21.02-H1C Retry | 原发起人同时校验 active membership、未禁用 User、enabled role 和当前 `platform.tenant.update` | disabled User、撤权、资源变化均零 child |
| Worker | DNS 前和 domain 激活前再次复验发起人权限 | 撤权后 failed/`INITIATOR_PERMISSION_REVOKED`，domain 不启用 |
| Cancel | 保持业务 processed/succeeded/failed，写 `JOB_CANCELLED`；审计补目标租户 | 不改已发生副作用，不新增通用取消 |
| API/DTO | Platform Job 列表/详情增加服务端 `has_retry_child`，按页批量计算 | 字段只表示直接 child；不暴露 child 列表或任意 create/delete |
| 前端 | failed 筛选/刷新后，已有 child 的源 Job 仍隐藏重试入口 | 不再根据当前筛选页是否包含 child 推断 |
| 数据库 | 无新增 migration；复用 rev40 字段与全局幂等表 | 不向 tenant Job 表增加平台命令字段 |
| OpenAPI/生成类型 | `has_retry_child` 已同步 API-CONTRACT、runtime lock、生成 TypeScript、API Client；后续在 `docs/f21-h1c-openapi21-contract` 补齐手写 `OPENAPI-31.json` API21 四路径 | REV-003 独立分支收口；集成分支与 `main` 均未合并 |

集成分支由后端 hardening `85bd61c` 与前端权威状态 `83d6592` 合并，当前
为 `286ca25`，仍为独立分支，不改变 `main`。集成
[ci-full 41572481952](https://github.com/BiaogeAI002/whatapp/actions/runs/41572481952)
通过后端 1357 passed / line 92.83% / branch 80.81% 和前端全量门禁。
证据见
[F21.02H1C-COMMANDS-TEST](F21.02H1C-COMMANDS-TEST.md)和
[工作记录](../WORK-LOG.md)。

## IMPACT-041：F21.02-H1C Platform Job 命令（2026-11-02）

| 影响面 | 实际变化 | 边界 |
| --- | --- | --- |
| Platform Job 数据 | rev40 增加 retry lineage、取消请求字段、成对 NULL 约束、成员撤销引用和 `platform_idempotency_records` | 不使用 tenant 幂等表；无 tenant 列 |
| P 权限 | 新增 `platform.jobs.cancel`、`platform.jobs.retry`，与读权限分离 | `platform.jobs.read` 不隐式授权命令 |
| Cancel | pending/retrying 立即 cancelled；running 持久停止请求；当前版本同结果 replay | 已完成、失败和无取消标记的 cancelled 为 409 |
| Worker | DNS 前、DNS 后领域写前及过期租约路径响应取消，取消后 domain 零写 | 不把 202 当作副作用已撤回 |
| Retry | 只接受 failed/`DNS_RETRY_EXHAUSTED`；复验 active 原 P 发起人、`platform.tenant.update`、tenant/domain/version | unknown、其他错误码、撤权和失效资源均拒绝 |
| 幂等 | 同 P 成员+operation+key 24h 重放同一 child；唯一 `retry_of_job_id` 防并发双 child | 不同 key/hash 或已存在 child 为 409 |
| 审计 | allowlist 增加 `platform.job.cancel`、`platform.job.cancel_request`、`platform.job.retry` 和 `platform_job` 资源 | 不记录 DNS token、正文、租约或秘密 |
| API/契约 | 新增 P cancel/retry路径、200/202、If-Match、Idempotency-Key、OpenAPI 锁和生成类型 | 不增加 POST collection create 或 DELETE 物理删除 |
| 前端 | `/platform-jobs` 只对域名 Job 显示权限/状态感知取消/重试；显示 retry lineage 和取消时间 | 页面不新增通用 create/delete；unknown 无重试入口 |
| 身份隔离 | P/M/S/K 矩阵、跨租户 domain、Platform/tenant 同 UUID 均有回归 | 平台命令不 fallback 到 `job_runs` |

真实 Chrome/MySQL 证据见
[F21.02H1C-COMMANDS-TEST](F21.02H1C-COMMANDS-TEST.md)与
[机器结果](artifacts/f21.02h1c/acceptance-result.json)。

## IMPACT-040：REV-025–042 公告、隐私、通知、备份和 Job 补审（2026-11-01）

| 影响面 | 修正 | 边界 |
| --- | --- | --- |
| F20 公告 | 编辑/发布重验原组织 audience，停用组织拒绝 | 无新增公开公告/附件/推送 |
| F21 隐私 | 非法 cursor 400、分页；导出发布前权限复验；擦除字节前 Job generation/租约和当前授权复验 | 不删除 provider/备份副本，不新增隐私对象 |
| F21 通知 | 提交不明和过期 processing 变 unknown，不自动重发；复验 capability/tenant/lease；手动 retry 幂等修正 | 真实 SMTP 仍未 smoke，不增加渠道 |
| T14 备份 | WABK2 认证结束块，拒绝完整块截断/尾随和过长块；真实 MySQL 重新恢复 | 当前 CLI 拒绝旧 WABK1，需从源重建新包；生产 RPO/RTO 未通过 |
| F05/F21 连接 | 全部连接 Job provider I/O 前租户有效性复验 | 无额外 provider 写操作，unknown logout 不重放 |
| 审计/本地与平台 Job | 复核读取、权限、取消/重试/恢复及事务 | 没有新增表、迁移、API、权限或通用命令 |

逐项审阅与真实验证见[本批报告](REV-025-042-TECHNICAL-REVIEW.md)。最终后端 1305 passed，line 92.92% / branch 80.93%；18 项技术补审 passed。历史条目的 pending/未合并为当时事实，当前结论以审核登记表和本批报告为准。

## IMPACT-039：REV-016–024 联系人、导入、导出与私有文件补审（2026-11-01）

| 影响面 | 修正 | 边界 |
| --- | --- | --- |
| F10 联系人/同意 | 并发 ensure 回读唯一联系人，非法 cursor 返回 400；同意历史每页最多 100，前端继续加载并阻断旧对象响应/确认 | 不改变同意资格、退订、营销或公开订阅范围 |
| F10.01 导入 | 显式自定义表头可解析；列建议允许 null 并要求手选；XLSX 物理行/列有界；validation/apply 重验 active tenant | 不新增格式或自动推测号码列 |
| F10.03/F20 导出 | cancelled 可读取且不能下载；导出 worker 拒绝停用租户 | 不新增导出数据集、公开 URL 或账单能力 |
| F20 文件 | 成员扫描/删除重验租户；ClamAV 空响应为 error；retention 统计所有 owner，含未完成/未到期引用 | system 到期保留继续执行独立策略；下载仍绑定成员与 M 会话 |
| 契约/数据 | API-CONTRACT、运行时 OpenAPI 锁、生成类型、Client 和页面同步 | 无新增表/迁移；手写 OPENAPI-31 既有缺少 API10/20 全路径的覆盖限制明确记录 |
| 审核 | 本批逐项代码审阅和失败回归；不把旧浏览器证据写成本次重跑 | REV-025–042 的 18 项债务已由后续 IMPACT-040 补审关闭（当前 GPT 直接审查） |

证据：[REV-016–024 补审报告](REV-016-024-TECHNICAL-REVIEW.md)。最终测试与合并结论以报告和审核登记表为准。

## IMPACT-045：F08.03-A 评审工件与 read_connection Job

历史编号 `IMPACT-018` 与 F20.03-A 条目冲突；本条目以 `IMPACT-045` 为当前唯一编号。

| 影响面 | 实际变化 | 边界 |
| --- | --- | --- |
| F08.03 开发者支持 | 新增固定 OpenAPI/示例下载和 `read_connection` 只读 Job | 完整 F08.03/AC08.03 未完成，`sandbox_send` 延期 |
| M 身份 | 下载要求 `api_keys.read`；Job 还要求 MFA 与 `connections.read` | K/P/S 不可使用该入口 |
| F05 连接 | worker 复用 Evolution `fetch_status` 只读调用 | 不更新 status/version/last_checked_at/last_error_code，不调用 revoke/send |
| F21 Job | 新增独立 `api_test_read_connection` kind，复用既有 `job_runs` 与 connection worker | 无新表、列或迁移；不算作 `connection_check` |
| API Client/Admin | 新增受控下载、固定 Job 创建和 `/developer` 页面 | 无通用任意 HTTP 执行器、recipient、header 或 body 输入 |
| 契约 | 运行时锁、文档 OpenAPI、生成类型同步 | 示例只含占位值；响应 `private, no-store` |
| 审核状态 | 当前 GPT 技术复查及真实 Chrome/Evolution 验收完成，F08.03-A 为 `connected`；累计功能栈已合入本地 `main` | 完整 F08.03 仍因 `sandbox_send` 延期而未完成；累计栈和补审修复均已推送 |

直接证据：[F08.03-A 验收手册](F08.03A-DEVELOPER-READONLY-TEST.md)、[实施计划](../superpowers/plans/2026-10-30-f08.03a-developer-contract-readonly-sandbox.md)、REV-046。

<a id="impact-001"></a>

## IMPACT-001：T05-C K 会话与消息只读

### 基线

| 项 | 当前值 |
| --- | --- |
| 功能分支 | `feat/api04-dashboard-catalog` |
| 实现提交 | `c28934b` |
| `main` | `58ae02d`，已合并并推送 |
| 用户批准范围 | K 在明确连接范围内只读会话和消息正文 |
| 实现状态 | accepted |
| 独立技术复查 | REV-004 passed（2026-10-25）；用户后续已单独批准并完成 `main` 合并 |

### 直接影响

| 编号 | 功能 | 变更前 | 变更后 | 边界 |
| --- | --- | --- | --- | --- |
| F06.01 | 会话与消息读取 | K API key 无会话读取能力 | K 使用 `messages.read` 可读取授权连接内的会话列表、会话详情、消息历史和消息详情 | 不支持任何 K 写操作或 reply-bases |
| F08.01A | API key 管理 | scope 固定为 `connections.read` | `/api-keys` 支持 `connections.read`、`messages.read` 单独或组合授权 | 每个 key 仍必须选择至少一个连接 |
| F08.02A | API 请求观测 | 仅连接读取路由进入 K 请求观测 | 四个会话/消息 GET 模板进入 `api_requests` | 只记录路由模板、状态、耗时和 trace，不记录 query、正文或 secret |

### 跨层影响

| 层 | 影响 |
| --- | --- |
| K 身份鉴权 | route 按所需权限选择 `connections.read` 或 `messages.read`；M/K 身份同时出现仍拒绝 |
| M 身份鉴权 | M 仍按原 `messages.read` 权限读取，M 搜索和成员未读行为不变 |
| 会话读取 SQL | `resource_scope.connection_ids` 在列表分页、会话详情、消息历史和消息详情查询前生效 |
| K 返回 DTO | 会话不返回成员未读、负责人或原始 JID；消息不返回 caption、file_id、external_message_id；手机号保持脱敏 |
| K 搜索 | `q` 仅匹配联系人显示名；完整或部分手机号、外部 JID 均不能作为枚举入口 |
| HTTP 契约 | 四个 GET 从 M-only 调整为 M/K；所有写路径和 reply-bases 仍为 M-only |
| 开放 API | 新增 `messages.read` key scope；旧 key 不自动获得该 scope |
| 管理端页面 | `/api-keys` 增加 scope 多选；`/conversations` 工作台仍按 M 会话使用，不改为 K 登录入口 |
| API Client | 新增 `ApiConversationView`；原生 OpenAPI 类型包含 M/K 响应联合，Admin 客户端继续使用 M 形态，避免改变现有页面语义 |
| OpenAPI 与生成类型 | 运行时锁、文档 OpenAPI、生成 TypeScript 类型已同步，并通过双跑哈希和引用检查 |
| 数据模型 | 复用现有 `api_keys`、`conversations`、`messages` 和权限数据；本批没有新增表、列或 Alembic revision |
| 供应商适配 | Evolution 的扫码、连接状态、入站 webhook、发送 worker 和回执处理未修改 |

### 安全与兼容性结论

- K 会话和消息的租户及连接范围在 SQL 层收窄，范围外资源返回 404，不能借 ID 判断存在性。
- K 请求 `unread` 筛选返回 403；K 调用写接口、reply-bases、已读、归档、关注、分配或 ensure 返回 401。
- K 不能同时携带 M Cookie 使用，避免 M/K 身份歧义。
- M 原有会话、消息、发送、已读和搜索行为保持不变；M 仍可按手机号和外部会话 ID 搜索。
- `messages.read` 权限码此前已存在，本批新增的是 API key scope 接受和 K 读取路由开放，不是新的权限种子。
- 现有 API key 的 scope 不回溯变更；需要消息读取的调用方必须新建包含 `messages.read` 的 key。
- 轮换只替换 prefix、secret hash 和版本，不改变已有 key 的 scope 或连接范围。
- 消息正文向 K 开放属于用户已批准范围，REV-004 已完成独立技术复查并通过。

### 明确不受影响

- P 平台身份和 S 支持会话。
- API key 创建、轮换、撤销、过期和 `resource_scope` 数据结构。
- K 连接读取的既有 scope、分页和范围语义。
- M 会话工作台的页面设计和发送闭环。
- 媒体、模板、营销、群组、全量历史、在线状态、额度计费和沙箱发送。
- 数据库迁移版本；验收库仍使用 rev12。

### 验证证据

| 门禁 | 结果 |
| --- | --- |
| K、API key、conversation 定向回归 | 29/29 |
| Service 全量 | 598 passed；line 94.41%，branch 83.07% |
| 迁移 | `head → base → head`、`alembic check` 通过 |
| OpenAPI | 双跑一致；107 个 `$ref` 可解析 |
| API Client | 31/31；typecheck、lint 通过 |
| Admin | 171/171；typecheck、lint、build 通过 |
| 真实浏览器 | K 四个 GET 通过，外部 JID 搜索 0 条，范围外 404，权限边界 403/401，撤销后 401 |

证据入口：

- [T05-C 本地验收](API08-T05C-LOCAL-MANUAL-TEST.md)
- [T05-C 实施计划](../superpowers/plans/2026-10-23-t05c-k-conversation-read.md)
- [API 契约](../api/API-CONTRACT.md)
- [前端 API 接入矩阵](FRONTEND-API-INTEGRATION-MATRIX.md)
- [审核与批准登记](REVIEW-APPROVAL-REGISTER.md)
- [追踪矩阵](../traceability.json)

### 未关闭门禁

- REV-004 已通过；不自动批准 `main` 合并。
- REV-003 本批已完成运行时锁、手写 OpenAPI、生成类型和引用一致性检查。
- REV-001 技术复查已通过；功能分支仍未获用户合并 `main` 的批准。

## IMPACT-002：T06-A1 话术与草稿插入

### 基线

| 项 | 当前值 |
| --- | --- |
| 分支 | `feat/t06a-quick-replies` |
| 实现提交 | `46f350c` |
| 功能状态 | F07.02 connected |
| 独立技术复查 | REV-014 passed（2026-10-25）；首次授权修复见审核登记表 |
| 合并状态 | 现已合入并推送 `main`；原首次授权问题已由 REV-014 后续修复关闭 |

### 直接影响

| 编号 | 功能 | 变更前 | 变更后 | 边界 |
| --- | --- | --- | --- | --- |
| F07.02 | 话术管理 | `/quick-replies` 是通用演示页 | M 可真实列表、查看、创建、编辑和软停用话术 | 不提供外发或客服会话能力 |
| F07.02 | 范围控制 | 没有 quick reply 数据 | 支持租户公共和单一本组织话术，跨范围统一 404 | 没有组织层级继承 |
| F07.02 | 会话草稿 | 只能手工输入文本 | 可选择已启用话术填充草稿；替换非空草稿需确认 | 不自动发送，不创建 outbound message |
| API07 | 共享客户端 | 没有 quick reply 方法和 DTO | 新增 5 个客户端方法和核心 schema/信封类型 | K/P/S 客户端入口不开放 |

### 跨层影响

| 层 | 影响 |
| --- | --- |
| 数据库 | rev13 新增 `quick_replies`；tenant+id 主键、可选 organization_id、created_by、version、组合 FK 和查询索引 |
| 权限字典 | 新增 `quick_replies.read`、`quick_replies.write` 和 `menu.quick-replies` |
| 角色授权 | 迁移不自动绑定新权限；现有授权天花板又禁止成员授予自己没有的权限，新部署首次赋权尚无产品 API 闭环 |
| MFA 语义 | 两个 quick reply 权限没有加入 `ADMIN_PERMISSIONS`；持有写权限不会单独触发管理员 MFA |
| restricted 会话 | quick reply 权限不在 restricted 白名单，受限租户会话不能读取或修改话术 |
| M 鉴权 | 所有端点只接受 M 会话；读取和写入分别按 read/write 精确授权 |
| K 鉴权 | K 中间件不允许 quick reply 路由；K 请求返回 401，且不进入有效 K 调用观测 |
| P/S 身份 | P 与 S Cookie 不能使用这些端点；S 能力注册表也没有 quick reply 条目 |
| 组织语义 | `organization_id=null` 对全租户可见；非空只对当前成员完全相同 organization_id 可见；父子组织不自动继承 |
| 全局话术写权 | 任何拥有 `quick_replies.write` 的成员都可创建或修改租户公共话术；当前没有 tenant-owner 专属门 |
| HTTP | POST 要求 CSRF+Idempotency-Key；PATCH/DELETE 要求 CSRF+If-Match；GET 详情与写响应返回 ETag |
| 幂等 | POST 在同 actor+key+hash 下返回原资源，首次 201、重放 200；同 key 不同 hash 返回 409 |
| 删除语义 | DELETE 仅把 enabled 设为 false 并递增 version，可再次通过 PATCH 启用；没有物理删除接口 |
| API Client | 新增 `list/get/create/update/disableQuickReply`；管理端使用生成的 request/view 类型 |
| 管理页面 | `/quick-replies` 从 demo-only 转 connected；无读权限不展示本地假数据，无写权限隐藏变更入口 |
| 会话页面 | 有 `quick_replies.read` 时额外请求启用话术；替换草稿前确认；选择动作不调用发送接口 |
| 迁移入口 | `migrations/env.py` 注册 quick reply metadata，避免 autogenerate 误报删表 |
| 现有消息链 | M 会话读取/发送/分配/已读、Evolution adapter、message worker 和回执逻辑未改变 |

### 数据与部署影响

- rev13 是新增表，不需要回填既有业务数据；既有租户升级后话术列表为空。
- 数据库组合外键保证 organization_id 和 created_by 与 tenant_id 一致，服务层再做可访问范围校验。
- 降级到 rev12 会删除 quick_replies 表、两个权限和菜单；表内话术不会保留。
- 软停用记录永久保留在当前 schema 中，标题、分类、正文和 created_by 不会自动清理。
- 本地验收升级后的数据库为 rev13；临时权限、话术和测试身份变更已清理。
- 生产启用前必须先批准并实现 bootstrap/系统保留角色或经审计的 owner 首次授权例外；在此之前菜单不可见且 API 返回 403。

### 兼容性与性能影响

- OpenAPI 新增 2 条路径和 4 个核心 schema；旧接口返回结构和鉴权语义保持兼容。
- 新 POST 的消费者必须同时处理首次 201 和幂等重放 200，并按 ETag/Location 读取版本与资源。
- `/conversations` 对具有 quick reply 读权限的成员新增一次 `quick_replies?enabled=true&limit=100` 请求。
- `/quick-replies` 管理页使用 cursor 加载更多；会话页提供服务端标题/分类搜索，超过首批 100 条仍可访问。
- quick reply cursor 绑定 tenant、当前可见组织、q、enabled、请求组织与锚点；筛选变化或锚点失效返回 400。
- 管理页和会话页都退出时不会缓存话术正文；正文只在页面内存和正常 HTTP 响应中存在。

### 明确不受影响

- 翻译 F07.03 仍受 DEC07。
- 网站客服 F07.01、关键词 F09、真实公开访客端 T09。
- K/P/S 身份、开放 API scope、WhatsApp 外发和额度计费。

### 验证证据

- 后端 quick replies + OpenAPI 锁：15/15；Service 全量 609 passed，line 94.24%，branch 82.45%。
- API Client：32/32；Admin：181/181，typecheck/lint/build 通过。
- rev13 `upgrade → downgrade → upgrade → alembic check` 通过，权限/菜单 seed 已实查。
- OpenAPI 双跑 SHA-256 一致：`e53e73bc9ca9b20de6659bb9d5fa8d933f33beb685785439898a052577680430`；112 个 `$ref` 可解析。
- 真实浏览器：UI 创建、编辑、停用成功；草稿替换后消息数 1→1，未发送。
- [验收记录](API07-T06A1-LOCAL-MANUAL-TEST.md)

### 已记录的剩余风险

| 风险 | 影响 | 当前处理 |
| --- | --- | --- |
| 无独立审计记录 | 只能看到行内 created_by/version/时间，不能完整回答谁在何时停用/启用了什么旧值 | 本批记录；等待审计范围和 DEC05 |
| 软停用数据无清理策略 | 正文长期保留，缺少物理删除、导出入和保留期 | 本批记录；由 DEC05/隐私能力统一处理 |
| 组织权限采用精确匹配 | 父组织成员不自动看到子组织话术，子组织也不继承父组织话术 | 当前设计选择；若需要层级授权另立契约 |

T06-A1H 已关闭三项实现风险：filter-bound cursor、100 条以上话术访问、会话页 quick reply 故障隔离。浏览器验证首屏 100 条、加载更多后 105 条、筛选变化 cursor 400、服务端搜索命中第 101 条。

### 未关闭门禁

- REV-014 技术复查已完成；首次权限授权方案仍阻断生产发布。
- REV-003 本批 OpenAPI 一致性检查已完成。
- REV-001：技术复查通过；用户后续已批准并完成 `main` 合并。

<a id="impact-003"></a>

## IMPACT-003：T06-A2F 关键词规则与本地扫描

### 基线

| 项 | 当前值 |
| --- | --- |
| 功能分支 | `feat/t06-a2f-keywords` |
| 起点 | pushed `7b4feea`；本批实现提交在验收后生成 |
| `main` | `58ae02d`，已合并并推送 |
| 用户批准范围 | T06-A2F F09.01–F09.03；F07.01 网站客服暂缓 |
| 功能状态 | F09 `connected` |
| 独立技术复查 | REV-015 passed；`gpt-6-sol` 第四轮无可执行问题 |

### 直接影响

| 编号 | 功能 | 变更前 | 变更后 | 边界 |
| --- | --- | --- | --- | --- |
| F09.01 | 关键词规则 | `/keyword-rules` 为演示页 | M 可真实列表、创建、编辑和停用；phrase/mode 变化追加不可变版本 | 不提供物理删除、群组规则或自动回复 |
| F09.02 | 消息命中 | 无持久命中事实 | 入站/外发 text 消息按当前启用规则匹配；同规则版本+消息唯一 | hit 不保存正文；正文预览受 `messages.read` 约束 |
| F09.02 | 新增基准 | 无成员级新增概念 | 每成员独立 baseline，仅显式 POST 捕获 | GET/筛选/刷新/自动刷新不推进 |
| F09.03 | 历史扫描 | 无范围补扫 | `JobRun` + 独立 keyword worker 扫描最长 24 小时范围，使用规则快照 | 不无限回溯，不触碰保留策略 |
| API09 | 共享客户端 | 无方法/类型 | 新增 10 个客户端方法及生成类型/信封 | K/P/S 无入口 |

### 跨层影响

| 层 | 影响 |
| --- | --- |
| 数据库 | rev14 新增 6 张表：rules、versions、hit sequence、hits、member baselines、scan runs；rev15 增加 messages 的 tenant+occurred_at+id 扫描游标索引；迁移 metadata 已注册 |
| 约束 | tenant+rule+version 唯一；tenant+hit_seq 唯一；tenant+rule+version+message 唯一；tenant+hit_sequence 与 tenant+member baseline 唯一 |
| 权限 | seed `keyword_rules.read/write`、`keyword_hits.read`、`keyword_scan.run`，并新增两个菜单 |
| restricted 会话 | 新权限不在 restricted allowlist；受限会话无法读取或管理 F09 数据 |
| K/P/S | F09 路由只允许 M；K/P/S Cookie 和 S 注册表均不开放 |
| 消息入库 | `ingest_inbound_text` 和外发 enqueue 在消息 flush 后同事务记录命中；事务失败与消息一起回滚 |
| 外发链 | 消息 worker、Evolution sendText、回执、额度状态未改；只增加消息入队时的本地关键词事实 |
| 规则版本 | phrase/mode 实际变化才生成新版本；相同值 PATCH 和 enabled-only 不生成规则版本；worker 跳过执行时当前已停用的规则，但 phrase/mode 仍使用请求时快照 |
| 命中序号 | 租户级 sequence 行锁保证提交顺序；baseline 捕获与 hit 提交使用同一锁，避免更小序号在基准后补入 |
| 扫描 Job | kind=`keyword_scan`，租约最多 5 分钟；执行前重验发起成员、租户和 `keyword_scan.run`，按 tenant+occurred_at+id 以 500 行 keyset 分批、逐消息提交，重试依赖唯一键去重；成功才推进 `to_at` 水位 |
| HTTP | 规则写操作使用 CSRF；POST 使用 Idempotency-Key；PATCH/DELETE 使用 If-Match；扫描创建 202 |
| 前端 | `/keyword-rules`、`/keyword-hits` 从 demo-only 转 connected；自动刷新仅 GET，页面隐藏时暂停 |
| OpenAPI | runtime lock、文档 OPENAPI-31、生成 TS 类型和客户端方法同步更新，待独立 REV-003 复查 |
| 部署 | `infra/t03/compose.yml` 新增 keyword-worker，并显式挂载 `SERVICE_VENV`，避免 worktree 容器使用空 `.venv` |

### 数据与部署影响

- 既有租户升级后无关键词规则，需由有权限成员创建；迁移不自动给角色授予新权限。
- rev14 downgrade 删除六张新表、四个权限和两个菜单；已有规则、版本、命中、基线和扫描历史不会保留。
- 扫描范围按 UTC 半开区间 `[from_at,to_at)`；前端默认结束时间精确到秒，避免遗漏当前分钟消息。
- `gap_fill` 由服务端从不晚于当前服务器时间的租户最近成功 watermark 续接，以服务器当前时间封顶；超过 24 小时的积压分成连续窗口逐次推进，未来 range 水位不会阻断补扫。首次无可用成功记录时采用调用方明确的有限起点。
- 扫描失败和 worker 租约丢失不推进 watermark；每条消息写入前在同一事务验证并续期 generation 对应租约，陈旧 worker 不再产生新 hit。已逐条提交的 hit 保留，重新执行依靠唯一键保持幂等。
- REV-015 已通过；生产启用仍需部署方分配权限、升级至 rev15 并启动 keyword worker。

### 明确不受影响

- F07.01 网站客服、F07.03 翻译和公开访客端。
- 媒体、模板、营销、群发、API key 发送和 AI 自动回复。
- WhatsApp 连接、扫码、webhook、外发 worker 与回执语义。
- P/S 身份、K scope、套餐计费与 T10 看板指标。

### 验证证据

| 门禁 | 结果 |
| --- | --- |
| F09 定向集成 | 31/31 |
| 关键词模块覆盖率 | service line 94% / branch 88.33%；schema 100%/100%；API 98% / 83.33% |
| Service 全量 | 640 passed；line 94.36% / branch 82.76% |
| 迁移 | rev15 `downgrade rev14 → upgrade rev15 → alembic check` 通过；游标索引删除/恢复及列顺序实查通过 |
| Ruff / mypy | 通过；91 个 source files 无 mypy 错误 |
| API Client | 33/33；typecheck/lint 通过 |
| Admin | 190/190；typecheck/lint/build 通过 |
| OpenAPI | lock 双跑 hash 一致；运行时/文档 refs 均可解析 |
| 真实浏览器 | 规则 v1、历史扫描、v2 编辑、显式 baseline、新消息新增、重复扫描去重、停用后不命中 |

证据入口：

- [API09 本地验收](API09-T06A2F-LOCAL-MANUAL-TEST.md)
- [T06-A2F 实施计划](../superpowers/plans/2026-10-23-t06-a2f-keywords.md)
- [F09 设计](../superpowers/specs/2026-10-23-t06-a2f-keywords-design.md)
- [API 契约](../api/API-CONTRACT.md)
- [前端 API 接入矩阵](FRONTEND-API-INTEGRATION-MATRIX.md)

### 未关闭门禁

- DEC05：hit/scan/版本数据的保留、清理和容量策略尚未批准。
- REV-001 技术复查已通过；功能分支仍未获用户合并 `main` 的批准。

## IMPACT-004：REV-002/004/014 技术复查修正（2026-10-25）

### 直接行为影响

| 范围 | 修正 | 用户可见影响 |
| --- | --- | --- |
| K 会话读取 | cursor 锚点重验 connection scope；会话移除原始 JID；消息移除 caption/file/external ID | K 仍可读已批准正文与遮罩号码，不能从 DTO 恢复完整号码或供应商内部引用 |
| API key 轮换 | 增加 scopes/resource scope 保持回归 | 轮换只替换 secret/prefix，不扩大或丢失授权范围 |
| 话术创建 | 无锁幂等预检、唯一键竞争后当前读；过期键可复用 | 并发同键收敛；24 小时后可用同 key 发起新意图 |
| 话术停用/搜索 | 原 If-Match DELETE 重放保持 204；LIKE 元字符转义 | 网络重试不误报 409；`%`、`_` 只匹配字面字符 |
| API 观测页面 | 明细和 usage 权限分别加载 | usage-only 成员能查看汇总，明细明确显示缺权限 |

### 状态与未关闭影响

- REV-004 技术检查通过；运行时 OpenAPI、手写 OpenAPI 与生成客户端已随 K DTO 变化同步。
- REV-014 的确定性实现缺陷已修，但新增权限首次授权仍无纯产品 API 路径，生产启用前需批准 bootstrap/系统角色或 owner 例外。
- REV-002 已明确尽力观测和 excluded failure classes；全租户 UUID 可见范围与记录清理仍需产品决定及 DEC05。
- 数据表和迁移版本未变化；M 会话完整 DTO、外发 worker、回执、关键词和连接流程不受影响。

### 最终验证证据

| 门禁 | 结果 |
| --- | --- |
| Service 全量 | 644 passed |
| 独立覆盖率门禁 | line 94.47% / branch 82.90%，阈值 80% |
| 数据库模型 | Alembic `upgrade head`、`alembic check` 通过，无新 upgrade 操作 |
| Ruff / mypy | 通过；91 个源码文件无 mypy 错误 |
| API Client | 33/33；typecheck/lint 通过 |
| Admin | 191/191；typecheck/lint/build 通过 |
| OpenAPI | runtime lock 双跑 hash `ab37159f…a06727`；手写 OpenAPI JSON/引用解析通过；生成类型已同步 |

## IMPACT-005：REV-001 全分支技术复查修正（2026-10-25）

### 直接行为影响

| 范围 | 修正 | 用户可见影响 |
| --- | --- | --- |
| K 身份边界 | API key 请求同时携带 M/P/S 任一 Cookie 均返回 401 | 平台或支持会话不能与 K 身份叠加；纯 K 和纯 M 读取保持原行为 |
| 连接 worker | retrying Job 仅在 `next_retry_at` 到期后领取，并同时绑定 tenant_id 和 connection_id | provider 暂时失败后按退避等待，不会紧密重复检查或撤销 |
| 连接 webhook | revoked/archived 忽略迟到 open/connecting/close 的状态副作用 | 终态连接不会被乱序 provider 事件重新激活；Inbox 审计仍保留 |
| rev8–rev14 回退 | downgrade 删除权限目录前先删除相应 role_permissions | 回退功能后，旧角色不会继续获得已经不存在的动作权限 |
| 浏览器验收 | T05-A 状态逐项硬断言；F06.02A 必须到 delivered/read | 身份、轮换、撤销或真实发送失败时脚本退出失败，不再生成假阳性结果 |

### 范围和兼容性

- 没有新增 API、表、列、权限、菜单或页面；OpenAPI 和生成类型无变化。
- F05、F06.02A、F08.01A 的产品行为和 `connected` 状态不扩张。
- F06.02A 的 unknown 安全语义未改变：产品仍落 unknown 且不自动重发；真实发送验收脚本不再把 unknown 当成功证据。
- REV-002、REV-014 与 DEC05 已于后续收口批次通过；REV-001 技术复查后，用户已单独批准并完成 `main` 合并。

### 验证证据

| 门禁 | 结果 |
| --- | --- |
| Service 全量 | 670 passed |
| 覆盖率 | line 94.55% / branch 82.94%，分别高于 80% |
| REV-001 定向 | 真实 MySQL 18/18；浏览器验收判定 20/20 |
| 迁移 | rev8–rev14 随机隔离库逐级 downgrade/upgrade/check；当前库 upgrade/check 通过 |
| 静态检查 | Ruff 通过；mypy 91 个源码文件通过；diff check 通过 |
| 契约与前端 | OpenAPI 锁 4/4；API Client 33/33；Admin 191/191；typecheck/lint/build 通过 |

## IMPACT-006：REV-002/014 与 DEC05 收口（2026-10-25）

### 直接行为影响

| 范围 | 变化 | 影响 |
| --- | --- | --- |
| T06 首次授权 | 新增运维 bootstrap CLI，为现有租户角色原子追加 T06 六项权限 | 新部署无需数据库直插；无 HTTP 提权入口；实际授权变化立即使旧 M 会话失效 |
| API usage | 默认按 route 聚合；key/actor 筛选和 actor 分组要求 `api_requests.read` | usage-only 成员只能看到不带稳定身份标识的路由汇总 |
| API 请求明细 | `api_requests.read` 明确可见同租户匹配明细、内部 UUID 和 trace | 技术定位口径稳定；当前无导出，观测仍不承担安全审计或计费事实 |
| API 观测保留 | rev16 增加 `(created_at,id)` 索引和有界清理 CLI | 原始记录保留 90 天，严格删除边界前数据，重放收敛 |
| 其他数据域 | DEC05 冻结身份、支持、审计、关键词、消息、备份和恢复默认值 | 只形成后续实现基线；除 `api_requests` 外没有新增物理清理 |

### 状态影响

- REV-002 与 REV-014 转 passed；F07.02、F08.02A 的 connected 状态不扩大。
- DEC05 转 approved；REV-005 已完成百万行本地代表性容量审核，REV-011 可进入详细计划。
- OPS-001 仍 blocked：单区域要由具体环境显式选择，RPO/RTO 只是目标，必须经过备份与恢复演练才能声称达到。
- 既有 IMPACT-004/005 中关于 REV-002/014/DEC05 阻塞的描述保留为历史状态，以本条为当前结论。
- `main` 已在后续授权后合并；本批仍未启用导出、计费、额度 UI、沙箱发送或 K 消息发送。

## IMPACT-007：DEC05 分域保留清理实现（2026-10-25）

### 直接影响

| 数据域 | 默认保留 | 实现边界 |
| --- | --- | --- |
| M/P sessions、auth challenges | 30 天 | 过期按 `expires_at`、撤销/锁定按 `updated_at`、消费按 `consumed_at`；被 S 会话引用的平台会话延后 |
| support sessions/requests/grants | 90 天 | session→request→grant；pending 申请永不清理；仍被未删除子记录引用的 grant 延后 |
| tenant/platform audit logs | 365 天 | 只允许 `purge_dec05_retention.py`；不新增业务删除 API，不写清理审计行 |
| keyword hits/scan runs | 90 天 | hit→version→scan；scan 必须关联终态 Job |
| keyword rule versions | 至少 365 天 | 当前规则版本和仍被 hit 引用的版本不删除 |

### 跨层影响

- rev17 增加 16 个终态时间索引，所有索引末列为 `id`，供有界批次稳定领取。
- CLI 的 `--dry-run` 每个所选域执行一个模拟批次；真跑在空批或 `--max-batches` 停止。
- 无 API/OpenAPI/TS Client 变化，无前端接入状态变化。
- 生产调度频率、单区域选择、备份/RPO/RTO 仍归 OPS-001/T14，本实现不声称生产发布完成。

## IMPACT-008：F07.01-A 网站客服管理端（2026-10-25）

### 直接影响

| 范围 | 变化 | 边界 |
| --- | --- | --- |
| 数据 | rev18 新增 visitor_conversations/messages/conversation_views | publication_id 与 visitor_session_id 暂为内部 UUID，不建公开域 FK |
| API | 新增 M-only list/detail、claim/transfer/wait/resolve/close、messages/read/hide | CAS 缺 If-Match 428、陈旧 409；跨租户 404 |
| 消息 | member client_message_id 幂等，transaction 分配 seq | 同 ID 异正文 409；closed 拒绝回复 |
| 未读 | 每 membership 独立 read_seq/hidden_before_seq | claim/transfer/close/hide/轮询不改 read；A/B 互不影响 |
| 前端 | `/customer-service` 从演示页替换为真实管理页 | F07.01-B/T09 公开入口与邀请仍未完成 |

### 验证与状态

- 真实 MySQL migration、API、契约锁、API Client/Admin 和真实浏览器均通过。
- F07.01-A 注册表转 connected；F07.01 整体仍为部分完成。
- 没有调用 Evolution/WhatsApp；站内客服消息与渠道消息保持分离。

## IMPACT-009：F10-A 联系人与同意内核（2026-10-26）

### 直接影响

| 范围 | 变化 | 边界 |
| --- | --- | --- |
| 数据 | rev19 为 contacts 增加 JSON tags，并新增 append-only consent_events | 不创建独立 contact_tags；导入行、导出任务和公开订阅表仍未实现 |
| 号码 | 创建时以 `phonenumbers` 规范化为 E.164 | 合法格式不等于 WhatsApp 注册、活跃或可发送 |
| PII | 默认返回遮罩；`contacts.pii.read` 才返回完整号码 | `contacts.read` 不隐含 PII 权限 |
| 联系人编辑 | display_name/tags 使用 If-Match+CSRF | phone/source 不能通过 PATCH 改写；跨租户或擦除统一 404 |
| 同意 | grant/withdraw 只追加；marketing 最新事件决定 suppressed | 乱序旧 grant 不覆盖较晚 withdraw；没有修改/删除 API |
| 退订 | opt-out 追加 marketing withdraw | 不删除历史；不打 WhatsApp API，也不跨用途推断 |
| 前端 | `/contacts`、`/consents` 替换通用演示页 | `/contact-imports` 继续 demo-only；没有活动或营销发送入口 |

### 跨层影响

- OpenAPI 增加 4 条路径和联系人/同意 DTO；生成类型与文档 OpenAPI 同批更新。
- `contacts.suppressed` 继续作为 F06 服务窗口的发送抑制输入；F10-A 没有把它直接接入营销发送。
- 新四项权限默认不授予既有角色；真实验收使用隔离测试角色。
- 联系人列表 `q` 只在具备 PII 权限时搜索号码；标签筛选使用 JSON exact contains，不把号码作为枚举入口。
- 文件导入、导出、公开订阅核验、活动受众和号码注册检查继续归 F10.01/F10.02/F10.03 与 T07。

### 验证与状态

- 真实 Chrome 通过管理员完整流程和只读成员遮罩/隐藏写入口，证据见 `docs/delivery/API10-F10A-LOCAL-MANUAL-TEST.md`。
- F10-A 注册表转 connected；F10 整体仍为部分完成。
- 本次没有发送 WhatsApp 消息、调用 Evolution，也没有处理真实联系人数据。

## IMPACT-010：F10.01-A 联系人手工导入（2026-10-26）

### 直接影响

| 范围 | 变化 | 边界 |
| --- | --- | --- |
| 数据 | rev20 新增 contact_imports/contact_import_rows 与 contacts.import | 有效号码 AES-GCM 保存；非法原文不落库；无 file_id/file 表依赖 |
| 校验 | 手工行进入 validation Job，产生 error/duplicate/conflict 行 | 校验阶段不创建正式联系人；最多 1,000 行 |
| 冲突 | 同号码不同变量必须选择一个行，再重新 validation | 旧 If-Match/hash 409；未选行转 duplicate 并标记 CONFLICT_NOT_SELECTED |
| 确认 | If-Match + source/config hash + Idempotency-Key 创建 apply Job | 重复确认返回同一 Job；worker 重试不重复建联系人 |
| 联系人复用 | 按 tenant+phone 复用既有联系人 | 不覆盖名称、标签、source、同意、退订、suppression 或 erased 状态 |
| PII | rows 默认遮罩，contacts.pii.read 显示完整号码 | contacts.import 不隐含 PII |
| 前端 | `/contact-imports` 改为真实手工导入 | 文件上传/扫描/下载票据仍归 F10.01-B/F20 |

### 跨层影响

- OpenAPI 新增 4 条 contact-import 路径；API Client 新增 6 方法，包括通用 Job 读取。
- 新增 `contacts.import` 默认不授予既有角色；现有角色需受控 bootstrap 或新租户初始化。
- Import/Job 状态可刷新恢复；PATCH/confirm 仍使用 CSRF、If-Match，创建/确认使用持久幂等。
- 本地 Compose 增加独立 `contact-import-worker`；它与 connection/message/keyword worker 分开运行。
- F10.01-A 当时保持 adapter-ready，后续由 IMPACT-012 与文件来源一起收口到 connected；F11 营销发送没有被开启。

## IMPACT-011：F20.01-A 私有联系人文件核心（2026-10-26）

### 直接影响

| 范围 | 变化 | 边界 |
| --- | --- | --- |
| 数据 | rev21 `a8d10e3f5b72` 新增 `files`、`files.read/write` 与文件菜单 | 仅 `purpose=contact_import`；最多 10 MiB；storage key、token/path 不公开 |
| 上传 | intent → 15 分钟一次性 capability → 私有 `.part` 流式 PUT | 同租户/创建人/M 会话；token 只存 hash；重放/过期/跨租户拒绝 |
| 完整性 | 服务端核对 Content-Length、实际大小、SHA-256 与字节探测 MIME | 客户端声明不替代真实类型；失败清理半对象 |
| 扫描 | 独立 `file_scan_worker`、租约 generation、ClamAV `INSTREAM` | clean 才 ready；感染 rejected；扫描/存储故障最多 3 次后 failed |
| 读取 | `GET /files`、`GET /files/{id}` | 仅 `files.read`；cursor 和租户先行；DTO 无存储/secret 字段 |
| Handoff | F10.01-B 只拿 `{file_id,sha256,status}` | 仅同租户 ready CSV/XLS/XLSX；scanning/rejected/跨租户拒绝 |
| 前端 | API Client 增加 5 个私有文件方法；registry 增加 API-only F20.01-A connected | 不加产品上传页；`/files`、公告、字典仍 demo-only |

### 跨层影响

- OpenAPI 新增 upload intent、一次性 PUT、complete、File 详情/列表路径与 File/Upload DTO；API Client 和生成类型同批更新。
- 本地 Compose 增加健康门控 ClamAV 与独立 `file-scan-worker`，不混入 connection、message、keyword 或 contact-import worker。
- F10.01-B 获得稳定 handoff，但 rev21 没有改 `contact_imports.source_kind/file_id`，仍不能解析文件或创建联系人。
- F20 下载票据/网关、删除/引用/保留、品牌素材、公告、字典及产品文件页不受本批事实性转正；AC20.01 的完整下载链仍未通过。
- 真实 Chrome 已覆盖 clean→ready、token 重放、MIME 拒绝、XLSX/EICAR 感染拒绝和不泄露字段；证据见 `docs/delivery/F20.01A-PRIVATE-FILE-CORE-TEST.md`。
- 最终门禁：F20 文件域 20 passed；Service 735 passed，line 93.19% / branch 80.16%；rev21 往返/check、Ruff、mypy 124 文件、OpenAPI lock、API Client 37/37、Admin 209/209 和 Compose 均通过。

## IMPACT-012：F10.01-B 文件联系人导入（2026-10-26）

### 直接影响

| 范围 | 变化 | 边界 |
| --- | --- | --- |
| 数据 | rev22 为 contact_imports 增加 file_id、mapping、source shape CHECK 和 tenant/file 索引 | manual 的 file_id/mapping 必须为 SQL NULL；文件来源必须同时有可信 File 与 mapping |
| 文件入口 | POST `/contact-imports` 接受 ready CSV/XLS/XLSX；GET columns 只检查表头 | 同租户、purpose/type/status/hash 完整；scanning/rejected/跨租户拒绝 |
| 解析 | 有界 CSV/XLS/XLSX 解析、公式拒绝、ZIP 预算和稳定行级错误 | 不执行公式；超限/格式错误在创建 Import 前终止 |
| 内核复用 | 文件与手工来源共享加密快照、validation/conflict/apply Job | manual-v1 与 csv/xls/xlsx-v1 分离；手工 source/config hash 保持不变 |
| 幂等 | File + mapping + region 生成请求 hash，同 key 重放返回同一 Job | 不同映射/文件 409；过期记录清理后允许新的独立 Import |
| 前端 | `/contact-imports` 增加私有上传、扫描等待、列/自定义变量映射和文件创建 | 不持久化 File 对象；下载/错误导出不进入本切片 |

### 跨层影响

- OpenAPI、生成 TS 类型和 API Client 增加 file columns 与 file import 两条路径；F10.01-B registry 转 `connected`。
- 文件导入要求 `contacts.import` + `files.read`；UI 还要求 `files.write` 完成 F20 上传，worker 在文件导入的 validation/apply 重验 `files.read`。
- 真实 Chrome 的 CSV、XLS、XLSX 各自完成 ClamAV ready、冲突选择、确认和刷新恢复；数据库只新增 3 个 Import、6 个联系人和 3 个 ready File，没有同意事件或消息。
- F10.01-C 错误下载、F10.03 联系人导出、F20 通用文件页/下载票据/删除保留仍未实现；该状态为原验收时点，本切片现已合并并推送 `main`。
- 最终门禁：Service 763 passed，line 93.14% / branch 80.06%；rev22 往返/check、Ruff、mypy 125 文件、OpenAPI lock、API Client 38/38、Admin 212/212、typecheck/lint/build 和 Compose 通过。
- 后续由 IMPACT-013 取代本条的 F10.01-C 错误下载与 F20 下载票据 pending 状态；联系人全量导出、通用文件页和物理清理仍保持后续。

## IMPACT-013：F10.01-C / F20.01-B Import 错误清单下载（2026-10-26）

### 直接影响

| 范围 | 变化 | 边界 |
| --- | --- | --- |
| 数据 | rev23 `c52a8e0f3d21` 新增 `export_jobs`、`download_tickets`；`files.purpose` 增加内部 `export` | `upload_expires_at` 仅对内生成 export File 可空；ticket 只存 SHA-256，不存 URL token 明文 |
| 导出 | POST `/exports` 创建固定 `import_errors` Job，独立 export worker 生成 CSV File | 最多 1,000 行/10 MiB；只含 error/duplicate/conflict，不含 valid 行、完整号码、原始错误输入或存储键 |
| 内容安全 | UTF-8 BOM、固定列顺序、号码遮罩、`|` 连接错误码、JSON 变量规范化、公式前缀转义 | 调用方只能选择白名单列；不执行任意 SQL 或外部模板 |
| 生命周期 | export File 保留 24 小时；到期后 GET 详情仍可读，创建新 ticket 返回 410 | 物理删除、引用和 retention 编排继续归后续 OPS |
| 下载票据 | POST `/exports/{id}/download-tickets` 生成最长 60 秒 member/M auth session 绑定能力 | ticket 不是 bearer 权限；同成员新会话、S/P 混用、登出或撤权均拒绝 |
| 字节网关 | GET/HEAD `/file-downloads/{ticket}` 代理私有 File，支持单段 Range | 每次重验 tenant/member/session、`contacts.import`、export/File ready 与到期；不 302、不暴露对象地址 |
| 前端 | `/contact-imports` 增加“下载错误清单”，轮询 Job、读取 Export、申请 ticket 并打开会话绑定 URL | 不重设计页面；trace 错误保留；只显示当前 Import 的非 valid 行数 |
| 注册表 | F10.01-C 与 F20.01-B 转 `connected` | F10.03 联系人全量导出、通用 `/files` 页面和物理清理保持 planned |

### 跨层影响

- OpenAPI 新增 export create/detail、ticket 和 GET/HEAD 下载网关路径；API Client 新增创建 export、读取 export、创建 ticket 三个方法，生成类型同步更新。
- `Job` 的 resource URL 增加 `/exports/{id}`；Job 状态与 Export 状态分开读取，202 只表示 Job 已受理。
- Ticket 路径从访问日志的路由模板取值，日志中不记录 ticket 明文；浏览器测试确认请求记录使用 `/file-downloads/{ticket}` 模板。
- 独立 `export-worker` 与 contact-import、file-scan、connection、message、keyword worker 分离；Compose 配置已通过解析。
- rev23 的 `version` 列必须延续 `IDMixin` 的 MySQL `UNSIGNED` 约束；迁移测试和全库 counter 契约都会捕获手写迁移偏差。

### 验证与状态

- 真实 Chrome 对合成 4 行 Import 下载 239-byte CSV，验证 BOM、仅非 valid 行、公式防护、HEAD 200、Range 206 和跨会话 403。
- 真实 MySQL 自动化覆盖撤权 403、ticket/export 到期与撤销 410、未知/跨租户 404、Range/HEAD、权限撤销时 worker 失败和租约/generation。
- 最终门禁：Service 790 passed，line 93.07% / branch 80.07%；export/ticket 定向 26 passed；rev23 往返、OpenAPI lock 4/4、API Client 39/39、Admin 213/213、typecheck/lint/build、Ruff、mypy、Compose 和 diff check 通过。
- F10.01-C 与 F20.01-B 本地转 `connected`；证据见 `docs/delivery/API10-F1001C-LOCAL-MANUAL-TEST.md`。
- REV-020 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`27ce5fd`）；见[补审报告](REV-016-024-TECHNICAL-REVIEW.md)。

## IMPACT-014：F10.03-A 授权联系人导出（2026-10-26）

### 直接影响

| 范围 | 变化 | 边界 |
| --- | --- | --- |
| 数据集 | rev24 允许 `export_jobs.dataset=contacts` | 旧 `import_errors` Job、File 和 ticket 行为不变 |
| 权限 | contact export 要求 `contacts.read`；完整号码显式模式额外要求 `contacts.pii.read` | 两种权限在创建、worker、ticket 和每次网关请求均重验 |
| 数据范围 | tag/source/suppressed 固定过滤，按 `created_at,id` 排序 | 已擦除联系人永不导出；不输出同意历史、消息或内部快照 |
| CSV | 固定字段白名单，默认 phone/phone_masked 都遮罩；PII 模式 phone 为 E.164 | UTF-8 BOM、公式防护、10,000 行/10 MiB，超限失败不截断 |
| 生命周期 | 继续使用 24 小时私有 export File 和 60 秒 member/M auth session ticket | 不新增 bearer URL、公开链接、对象存储重定向或任意 File ticket |
| 前端 | `/contacts` 增加导出对话框和 PII 开关 | 无 PII 权限不渲染完整号码选项；错误继续显示 HTTP/code/trace |

### 跨层影响

- OpenAPI 的 `/exports` 请求改为 `import_errors` 或 `contacts` 判别联合，API Client 新增通用 `createExport`，旧 `createImportErrorExport` 保持兼容。
- Export worker 从固定 import-error 流程改为 dataset 分发；共同保持 Job lease/generation、文件 staging 和失败清理。
- Ticket/gateway 从硬编码 `contacts.import` 改为存储 dataset 对应权限策略。
- F10-A 接入记录继续拥有唯一 `/contacts` 页面，不新增重复页面注册。
- F20.02 的物理清理、引用删除和通用 `/files` 页面仍为后续范围。

### 验证与状态

- 真实 Chrome 使用遮罩成员和管理员完成 369-byte 遮罩 CSV、375-byte PII CSV、过滤/擦除排除、HEAD 200、Range 206 与跨会话 403。
- 自动化覆盖 PII 创建拒绝、worker 撤权失败、ticket PII 撤销、跨租户 404、幂等/CAS 与行列上限。
- 最终门禁：Service 808 passed，line 93.12% / branch 80.19%；API Client 40/40，Admin 215/215，OpenAPI lock 4/4，Ruff、mypy 135 文件、Compose 和 diff check 通过。
- REV-021 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`27ce5fd`）；见[补审报告](REV-016-024-TECHNICAL-REVIEW.md)。

<a id="impact-015"></a>

## IMPACT-015：F20.02-A 私有文件引用保护与安全删除（2026-10-26）

### 基线

| 项 | 当前值 |
| --- | --- |
| 功能分支 | `feat/f20.02a-file-safe-delete` |
| 基线 | `6de2938`，堆叠在 F10.03-A 之后 |
| 验收时 `main` | `29cd54a`（原验收基线）；现已合并并推送，见补审状态 |
| 用户批准范围 | F20.02-A 引用保护、异步安全删除和真实 `/files` 页面 |
| 功能状态 | F20.02-A `connected` |
| 技术补审（当前） | REV-022 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`27ce5fd`）；见[补审报告](REV-016-024-TECHNICAL-REVIEW.md) |

### 直接影响

| 编号 | 功能 | 变更前 | 变更后 | 边界 |
| --- | --- | --- | --- | --- |
| F20 File DTO | 文件读取 | 无引用信息 | 返回 `references:[{type,id,status}]`；Contact Import 使用 Import 状态，Export 使用 `export_generate` Job 状态 | 不返回 filters、正文、storage key 或任意路径 |
| F20 File list | 文件列表 | 仅接受 `contact_import` purpose | 接受 `contact_import/export`、status 和 cursor | 不提供全租户外文件搜索 |
| F20.02-A delete | 文件删除 | 无 HTTP 删除 | `DELETE /files/{id}` 返回 `202 file_delete` Job | 只允许 ready/rejected/failed、无引用 File |
| F20.02-A worker | 私有字节清理 | 仅扫描/导出 worker | 独立 file delete worker 清字节、保留 metadata 并置 `deleted` | 不物理删 File 行，不恢复已发送字节 |
| F10.01-B import | ready File handoff | 单次读取 ready File | 读取与最终落库都拒绝活动删除 Job；落库锁 File 复验版本/hash/MIME | 不允许删除与 Import 引用竞态形成悬空引用 |
| F20 UI | `/files` | 固定演示数据 | 真实列表、引用、权限、CAS 删除、Job 轮询和错误 trace | 不在本页上传；上传仍由联系人导入页控制 |

### 跨层影响

- 复用 `files`、`contact_imports.file_id`、`export_jobs.file_id` 与 `job_runs`；本批无 Alembic revision，验收库保持 rev24。
- 新增 `kind=file_delete` Job、租约/generation、expected File version 和独立 worker；Job 版本与 File 版本分开读取。
- 普通删除只识别 Contact Import 与 Export 两个白名单引用，不建立通用多态引用平台。
- 删除要求当前 `files.write`；读取和引用 DTO 继续要求 `files.read`；跨租户仍 404。
- DELETE 要求 CSRF、If-Match、持久 Idempotency-Key；同键同意图继承 Job，异意图 409。
- worker 在字节删除前后均检查 Job generation/租约、File 版本、当前权限、状态和引用；最终状态由第二次锁提交。
- `FileNotFound` 幂等成功；其他存储错误 fail Job 并保留 File metadata，不伪造删除完成。
- Contact Import 在读取和最终落库阶段拒绝活动删除 Job；已解析请求在 File 版本/状态变化后不能落库存引用。
- API Client 新增 `deletePrivateFile`，`listPrivateFiles` 接受 `export` purpose；生成类型包含 references。
- `/files` 从 F20 通用 demo 行移出，F20.02-A 单独登记 `connected`；runtime OpenAPI、生成 TS 和 Markdown 契约同步。
- 被 Export Job 引用的 File 删除返回 `RESOURCE_IN_USE`；到期下载拒绝和批量物理清理由后续处理。

### 明确不受影响

- Contact Import parser、加密行快照、validation/apply 和联系人合并语义。
- Export dataset policy、CSV 编码、ticket 绑定、GET/HEAD/Range 网关及到期拒绝。
- K/P/S 身份面、provider/Evolution 连接、消息发送、回执和额度。
- 公告、字典、品牌素材、通用媒体上传和任意 File 下载票据。
- `main` 合并和独立 GPT 技术复查结论。

### 验证证据

- 真实 Chrome：引用/扫描阻断、跨租户 404、同键同 Job、UI/API 删除、metadata 状态刷新和 connected banner。
- 磁盘核对：两个删除对象消失，Contact Import 引用与 scanning 对象保留。
- API Client/Admin：headers、真实列表、引用、read-only 隐藏、Job 轮询和 409/trace 展示。
- Service 全量 821 passed，line 92.78% / branch 83.71%；API Client 41/41，Admin 219/219；Ruff、mypy 137 文件、Compose、OpenAPI 双跑和 Admin build 通过。
- 详细记录：[F20.02A-FILE-SAFE-DELETE-TEST.md](F20.02A-FILE-SAFE-DELETE-TEST.md)。
- 证据：[验收 JSON](artifacts/f20.02a/acceptance-result.json)、[Chrome 截图](artifacts/f20.02a/01-file-delete.png)。

### 未关闭门禁

- REV-022 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`27ce5fd`）；见[补审报告](REV-016-024-TECHNICAL-REVIEW.md)。
- F20.02-B 自动到期、批量保留清理、隐私擦除和运维恢复演练未实施。
- 本切片现已合并并推送 `main`。

<a id="impact-016"></a>

## IMPACT-016：F20.02-B1 到期 Export File 自动清理（2026-10-26）

### 基线

| 项 | 当前值 |
| --- | --- |
| 功能分支 | `feat/f20.02b1-expired-file-retention` |
| 基线 | `d403980`，堆叠在 F20.02-A 之后 |
| 验收时 `main` | `29cd54a`（原验收基线）；现已合并并推送，见补审状态 |
| 用户批准范围 | F20.02-B1 到期 Export File 字节清理 |
| 功能状态 | F20.02-B1 `connected` |
| 技术补审（当前） | REV-023 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`27ce5fd`）；见[补审报告](REV-016-024-TECHNICAL-REVIEW.md) |

### 直接影响

| 范围 | 变化 | 边界 |
| --- | --- | --- |
| 文件选择 | 只选择 File/Export 均到期、File ready、owner `export_generate` Job succeeded | Contact Import、未到期、owner pending/failed 文件不清理 |
| 数据索引 | rev25 `(purpose,status,expires_at,id)` 支撑有界全局扫描 | 不改变 files 表状态、外键或租户语义 |
| Job | 系统 retention 创建或复用 `file_delete` Job，initiator=`system` | 无 HTTP API 接受 system initiator |
| Worker | 独立 retention worker 每 60 秒入队并驱动现有 delete worker | 不把 retention 逻辑混入 Export 生成 worker |
| 删除 | 成功后 File 变 deleted、私有字节移除 | File/Export/Job 行保留；不是隐私擦除或备份删除 |
| File DTO/UI | 返回 `expires_at`；成功 Export 到期后显示“已到期，等待清理” | owner pending 或 Contact Import 不误报 |
| CLI | 支持 dry-run、batch-size、max-runs、process-jobs | 默认无自动全库立即操作；1000 runs/10000 batch 上限 |

### 跨层影响

- 普通 M 删除仍要求 `files.write`、CSRF、If-Match 和 Idempotency-Key；系统分支不跳过 File 版本、到期、引用和 generation 复核。
- `FileNotFound` 保持删除幂等成功；存储错误失败 Job 并保留 metadata。
- Export ticket 在 File 到期时继续拒绝；retention 删除后 File status 进一步阻断下载。
- 撤销联系人导出权限不影响 retention，因为到期字节回收与读取权限分离；retention 只认 File/Export owner 生命周期。
- `/files` 页面不增加“立即全部清理”按钮；系统清理由运维 worker/CLI 控制。
- OpenAPI 增加 File DTO `expires_at`；registry 增加 API-only F20.02-B1 connected。

### 明确不受影响

- Contact Import、导出 CSV 内容、ticket 格式、RBAC 与租户身份。
- 消息媒体、品牌素材、模板资源、商品图片和公开下载。
- 隐私擦除、文件配额、备份对象和对象存储生命周期。

### 验证证据

- real Chrome/CLI：dry-run 1 个候选，正式清理 1 个；到期对象字节消失，其余三类对象和状态保留。
- CLI 输出、API File 状态和容器内磁盘存在性写入验收 JSON。
- Service 全量 836 passed，line 92.80% / branch 83.51%；API Client 41/41，Admin 221/221；rev25 check、Ruff、mypy 139 文件、Compose、OpenAPI 双跑与 Admin build 通过。
- 详细记录：[F20.02B1-EXPIRED-FILE-RETENTION-TEST.md](F20.02B1-EXPIRED-FILE-RETENTION-TEST.md)。
- 截图/JSON：`docs/delivery/artifacts/f20.02b1/`。

### 未关闭门禁

- REV-023 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`27ce5fd`）；见[补审报告](REV-016-024-TECHNICAL-REVIEW.md)。
- F20.02-B2 隐私擦除、文件配额和备份删除未实施。
- 本切片现已合并并推送 `main`。

<a id="impact-017"></a>

## IMPACT-017：F20.02-B2A 私有 File 下载票据（2026-10-27）

### 基线

| 项 | 当前值 |
| --- | --- |
| 功能分支 | `feat/f20.02b2a-private-file-download` |
| 基线 | `5045546`，堆叠在 F20.02-B1 之后 |
| 验收时 `main` | `29cd54a`（原验收基线）；现已合并并推送，见补审状态 |
| 用户批准范围 | DEC16 推荐权限策略和 F20.02-B2A |
| 功能状态 | F20.02-B2A `connected` |
| 技术补审（当前） | REV-024 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`27ce5fd`）；见[补审报告](REV-016-024-TECHNICAL-REVIEW.md) |

### 直接影响

| 范围 | 变化 | 边界 |
| --- | --- | --- |
| Contact Import File | 新增私有 ticket 下载 | 必须 files.read + contacts.import + contacts.pii.read |
| Export File | 既有下载改走共享策略 | 继续 dataset-specific contacts.import/read/PII |
| Ticket API | POST `/files/{id}/download-tickets` | M + CSRF，60 秒同 member/session |
| Gateway | 泛化 GET/HEAD/Range | 每次重验 File/owner/active-delete/permissions/expiry |
| Admin UI | `/files` 增加“私有下载” | 只打开服务端 ticket URL，不构造固定路径 |
| Registry | API-only F20.02-B2A connected | `/files` 页面仍由 F20.02-A 唯一拥有 |

### 跨层影响

- 无数据库 revision；复用 `download_tickets`，权限从 File/Export 动态推导。
- 既有 `/exports/{id}/download-tickets` 保留，内部委托共享 ticket issuer，错误码兼容。
- Contact Import 的 `upload_expires_at` 不再被误当 File 到期；row 已上传 ready 后 token 过期不影响下载。
- 活动 file_delete 在签发和读取两侧阻断；retention 删除后文件不可下载。
- 所有 ticket 仍不可 bearer 使用，跨 member/session 和新租户拒绝。

### 明确不受影响

- Contact data model、Export CSV 内容、RBAC 表结构和公开页面。
- P 平台 catalog assets、品牌素材、模板包、S/P/K 下载。
- 隐私擦除、文件配额、preview/缩略图、对象存储签名 URL。

### 验证证据

- 真实 Chrome：完整 42-byte 下载、Range 206/10 bytes、UI ticket open、缺 PII 403、新会话 403。
- 私有 File/Export ticket 定向 9 passed；Service 全量 845 passed，line 92.85% / branch 80.10%；rev25 check、OpenAPI 双跑、API Client 42/42、Admin 224/224、typecheck/lint/build、Ruff、mypy 139 文件和 Compose 通过。
- 详细记录：[F20.02B2A-PRIVATE-FILE-DOWNLOAD-TEST.md](F20.02B2A-PRIVATE-FILE-DOWNLOAD-TEST.md)。

### 未关闭门禁

- REV-024 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`27ce5fd`）；见[补审报告](REV-016-024-TECHNICAL-REVIEW.md)。
- Preview、配额、隐私擦除和任意公开分享未实施。
- 本切片现已合并并推送 `main`。

<a id="impact-018"></a>

## IMPACT-018：F20.03-A 公告发布核心（2026-10-27）

### 基线

| 项 | 当前值 |
| --- | --- |
| 功能分支 | `feat/f20.03a-announcements` |
| 基线 | `b88cb12`，堆叠在 F20.02-B2A 之后 |
| 验收时 `main` | `29cd54a`（原验收基线）；现已合并并推送，见补审状态 |
| 用户批准范围 | 用户要求“规划后开始”并批准 F20.03-A 公告计划 |
| 功能状态 | F20.03-A `connected` |
| 技术补审（当前） | REV-025 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md) |

### 直接影响

| 范围 | 变化 | 边界 |
| --- | --- | --- |
| 数据库 | rev26 `a4d7e9c1b260` 新增 `announcements`、`announcement_audiences` | 无平台全局公告、字典、附件或公开内容表 |
| 权限 | 新增 `announcements.read/write` 和公告菜单 | M-only；P/S/K 不可读写 |
| 创建 | POST 使用持久 Idempotency-Key，始终 draft | 同键同内容复用，异内容 409 |
| audience | 每公告至少一个显式同租户组织 | 空范围、重复、disabled、跨租户均 422 |
| 生命周期 | PATCH/DELETE 使用 If-Match；DELETE 只停用 | 保留历史；陈旧版本 409 |
| 内容 | title/body 安全纯文本 | 不执行 HTML；不将客户端声明当可执行富文本 |
| Admin UI | `/announcements` 接入真实 API | 权限控制、状态、trace、无 demo fallback |
| Registry | F20.03-A connected；F20 通用行只剩字典 demo | 不扩大为 F20.03-B |

### 跨层影响

- OpenAPI、生成 TypeScript、API Client 新增公告列表/组织选择/创建/更新/停用方法。
- 公告 audience 使用租户复合 FK；跨租户组织不能写入。
- `published` 与 `expires_at` 派生 draft/published/expired 展示，DELETE 不改写到期时间。
- 发布与停用共用资源 version；前端不自动猜测新版本，所有写操作使用服务端返回版本。
- 搜索仅匹配标题/正文文本，cursor 绑定 tenant、q、published。
- F20.03-B 字典成为 `/dictionaries` 独立后续切片。

### 明确不受影响

- Contact import/export、私有 File ticket、删除、retention 与 PII 权限。
- Content template、publication、public preview、页面客服和订单。
- 平台 P 全局公告、附件/媒体、通知、分析、字典和公开端投递。
- 品牌素材、Object storage 生命周期和生产部署。

### 验证证据

- 真实 Chrome：草稿→发布 v2→编辑 v3→停用 v4；只读成员无写入口；跨租户 404；HTML 按文本显示。
- Service 859 passed，line 92.87% / branch 80.09%；rev26 current/check 与 downgrade/upgrade 通过。
- OpenAPI 双跑、API Client 43/43、Admin 229/229、typecheck/lint/build、Ruff、mypy 144、Compose 与 diff check 通过。
- 详细记录：[F20.03A-ANNOUNCEMENTS-TEST.md](F20.03A-ANNOUNCEMENTS-TEST.md)。

### 未关闭门禁

- REV-025 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md)。
- F20.03-B 字典、平台全局公告、附件、公开投递、通知和分析未实施。
- 本切片现已合并并推送 `main`。

<a id="impact-019"></a>

## IMPACT-019：F20.03-B 字典值管理（2026-10-27）

### 基线

| 项 | 当前值 |
| --- | --- |
| 功能分支 | `feat/f20.03b-dictionaries` |
| 基线 | `23aacce`，堆叠在 F20.03-A 之后 |
| 验收时 `main` | `29cd54a`（原验收基线）；现已合并并推送，见补审状态 |
| 用户批准范围 | 漂移分析后回复“开始”批准修正版 F20.03-B |
| 功能状态 | F20.03-B `connected` |
| 技术补审（当前） | REV-026 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md) |

### 直接影响

| 范围 | 变化 | 边界 |
| --- | --- | --- |
| 数据库 | rev27 `b5e8f0d2c361` 新增 `dictionaries` | 无通用引用表 |
| 权限 | 新增 `dictionaries.read/write` 和菜单 | M-only |
| 类别 | 固定 contact_source/service_region/customer_tier | service_region 仅为显示标签 |
| code | trim/lower、2-80 pattern、创建后不可变 | tenant+category+code 唯一 |
| 创建 | 持久 Idempotency-Key | 同内容复用、异内容/重复 409 |
| 更新 | PATCH 只改 label/enabled + If-Match | 无 DELETE，停用保留历史 |
| Admin UI | `/dictionaries` 真实 API | 移除 referenceCount/伪历史 |
| Registry | F20.03-B connected；删除 F20 通用 demo 行 | 不扩张为任意 CMS |

### 跨层影响

- OpenAPI、生成 TypeScript 与 API Client 增加字典列表/详情/创建/更新。
- 固定 category 在 Pydantic 枚举、UI 选项和 migration seed 契约中一致。
- F13 `service_regions` 继续负责 ISO2 和访问说明；字典不构成地区权限。
- 业务消费者继续保存自身标签快照；当前不计算真实引用数量。
- cursor 绑定 q/category/enabled，陈旧锚点返回 400。

### 明确不受影响

- Contact source 现有自由字符串字段和导入/导出语义。
- F13 页面地区配置、权限和公开访问行为。
- 公告、文件、隐私擦除、配额、preview 和对象存储。
- 平台全局字典、层级字典和物理删除。

### 验证证据

- 真实 Chrome：`Offline_Event→offline_event`、改名、停用/启用 v4、重复 code/旧版本 409、只读隐藏、跨租户 404。
- Service 873 passed，line 92.83% / branch 80.11%；rev27 current/check。
- OpenAPI 双跑、API Client 44/44、Admin 233/233、全 workspace 门禁、Ruff、mypy 149、Compose 与 diff check 通过。
- 详细记录：[F20.03B-DICTIONARIES-TEST.md](F20.03B-DICTIONARIES-TEST.md)。

### 未关闭门禁

- REV-026 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md)。
- 真实消费方历史快照、平台全局字典、任意类别和层级字典未实施。
- 本切片现已合并并推送 `main`。

<a id="impact-020"></a>

## IMPACT-020：F21.01-A 租户审计只读查询（2026-10-27）

### 基线

| 项 | 当前值 |
| --- | --- |
| 功能分支 | `feat/f21.01a-audit-log-read` |
| 基线 | `5b0923a`，堆叠在 F20.03-B 之后 |
| 验收时 `main` | `29cd54a`（原验收基线）；现已合并并推送，见补审状态 |
| 用户批准范围 | 批准 F21.01-A 计划并回复“开始任务” |
| 功能状态 | F21.01-A `connected`；F21 其余页面仍 `demo-only` |
| 技术补审（当前） | REV-027 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md) |

### 直接影响

| 范围 | 变化 | 边界 |
| --- | --- | --- |
| 数据库 | rev28 `d2a7f9c4e610` 新增 `(tenant_id,action,created_at,id)` 索引 | audit 行仍只增；不新增查询表 |
| 权限 | 新增 `audit.read` 和审计菜单；权限属于管理员 MFA 语义 | 不加入 restricted 会话允许集 |
| API | M-only `GET /audit-logs`，actor/action/from/to/result/limit/cursor | 无 POST/PATCH/DELETE、详情、导出或 clear |
| 查询范围 | tenant 取自 M 会话；cursor 绑定 tenant 与完整过滤条件 | 跨租户过滤返回空结果 |
| DTO | 只返回 id、时间、actor、action、resource、result、trace 和脱敏差异 | 读侧再次丢弃遗留 JSON 禁止键 |
| Admin UI | `/audit-logs` 使用真实 API、服务端过滤和 cursor | 无伪造总数、成功/失败 KPI 或 demo fallback |
| Registry | F21.01-A connected；F21 剩余页面独立 demo-only | 不宣称 F21/API21/AC21.01 完成 |

### 跨层影响

- API Contract、DATA-MODEL、DATA-MODEL-SPEC、OpenAPI lock、生成 TypeScript 和 API Client 同步审计查询契约。
- `audit.read` 命中 `ADMIN_PERMISSIONS`，因此持有该权限的成员登录必须完成 MFA；受限租户会话不会保留该权限。
- action 精确过滤使用新索引；result 仍为低基数字段，按 tenant+created 和时间窗有界扫描。
- 时间参数必须带时区并转换为 UTC；`from > to`、非法 cursor、篡改过滤或已消失锚点返回 400/422。
- 读侧 `_sanitize_json` 是写入校验之外的防御层；legacy 行中的 token/cookie/authorization/secret 等键不会进入响应。
- 审计页面只显示当前页结果，不计算全租户总数；无 `audit.read` 时停在权限错误，不回退演示数据。

### 明确不受影响

- `platform_audit_logs`、平台 P 查询和平台 Job。
- `GET /jobs` 列表、cancel/retry、运行日志、通知记录、online members。
- 隐私请求、审批、擦除、恢复手册、外部日志采集和生产备份演练。
- 审计写入白名单；本切片不扩展登录失败、角色撤销或通知重试的新审计事件。
- F20 文件、联系人、消息发送、连接 worker 和账单额度。

### 验证证据

- 真实 Chrome：支持审批返回 201 并写入 `support_access.approve`；页面按 actor/action/result 查询 1 行；只读成员可见；无权限 403；跨租户 0 行；无可见 mutation 按钮；秘密值缺席。
- rev28 权限/菜单/索引 upgrade→downgrade→upgrade→check 通过。
- 完整 Service 套件、line/branch coverage、OpenAPI 双跑、Ruff、mypy、API Client、Admin 和全 workspace 门禁通过。
- 详细记录：[F21.01A-AUDIT-LOG-READ-TEST.md](F21.01A-AUDIT-LOG-READ-TEST.md)。

### 未关闭门禁

- REV-027 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md)。
- AC21.01 尚缺登录失败、角色撤销、通知重试和完整跨日志追踪证据。
- F21 运行日志、通知记录、Job 管理、隐私审批、运维和恢复仍未实施。
- 本切片现已合并并推送 `main`。

<a id="impact-021"></a>

## IMPACT-021：F21.02-A 租户 Job 只读查询（2026-10-27）

### 基线

| 项 | 当前值 |
| --- | --- |
| 功能分支 | `feat/f21.02a-job-read` |
| 基线 | `9780937`，堆叠在 F21.01-A 之后 |
| 验收时 `main` | `29cd54a`（原验收基线）；现已合并并推送，见补审状态 |
| 用户批准范围 | 批准 F21.02-A 计划并回复“开始实施” |
| 功能状态 | F21.02-A `connected`；AC21.02 仍部分 |
| 技术补审（当前） | REV-028 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md) |

### 直接影响

| 范围 | 变化 | 边界 |
| --- | --- | --- |
| 数据库 | rev29 `e3b8a1c5d720` 新增三个 `job_runs` 列表索引 | 不新增 Job 表或状态 |
| 权限 | 新增 `jobs.read` 和 Job 菜单；权限属于管理员 MFA 语义 | 不加入 restricted 会话允许集 |
| API | M-only `GET /jobs`，status/kind/from/to/limit/cursor | 无 POST/DELETE、cancel、retry、clear |
| 详情兼容 | 现有 `GET /jobs/{id}` 保持当前租户 M 会话可读 | 用于既有 202 `status_url` 轮询 |
| 查询范围 | tenant 取自 M 会话；cursor 绑定 tenant、status、kind 和时间窗 | 跨租户列表为空，详情 404 |
| DTO | 复用现有 Job DTO | 无 tenant、initiator、lease、payload 或 secret |
| Admin UI | `/jobs` 使用真实列表、过滤、cursor 和详情 | 不伪造总数、进度或 mutation 命令 |
| Registry | F21.02-A connected；F21 其余页面独立 demo-only | 不宣称 F21.02/AC21.02 完成 |

### 跨层影响

- API Contract、DATA-MODEL、DATA-MODEL-SPEC、OpenAPI lock、生成 TypeScript 与 API Client 同步 Job 列表查询。
- `jobs.read` 只约束可枚举列表；详情继续支持任何当前租户 M 会话通过已知 UUID 读取，避免破坏领域状态轮询。
- 新索引分别支撑 tenant 时间序、status+时间和 kind+时间查询；既有租约索引保留。
- invalid status、naive time、反向时间、limit 越界由路由/服务层拒绝；cursor 篡改或锚点消失返回 400。
- `/jobs` 不计算页面级总数或百分比，避免在 JobView 无 `total` 字段时制造伪指标。

### 明确不受影响

- Job cancel/retry、worker 重复领取、租约失效、unknown 外部结果和权限撤销。
- 平台 Job、运行日志、通知记录、在线成员、隐私请求、擦除和恢复。
- 邀请、导出、文件、连接和消息业务自身的 202 Job 轮询。
- F20 内容管理、F10 导入导出、开发者 API 和计费额度。

### 验证证据

- 真实 Chrome：邀请发放生成 succeeded `member_invitation`；列表过滤和详情通过；无 `jobs.read` 的旧 detail URL 仍 200；列表 403；跨租户列表 0 行、详情 404；无 mutation 控件。
- rev29 权限/菜单/索引 upgrade→downgrade→upgrade→check 通过。
- 详细记录：[F21.02A-JOB-READ-TEST.md](F21.02A-JOB-READ-TEST.md)。

### 未关闭门禁

- REV-028 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md)。
- AC21.02 尚缺重复领取、租约失效、retry/cancel、unknown 外部结果和权限撤销证据。
- F21 运行日志、通知记录、隐私审批、平台 Job 和运维恢复仍未实施。
- 本切片现已合并并推送 `main`。

<a id="impact-022"></a>

## IMPACT-022：F21.02-B 待领取 Job 取消（2026-10-27）

### 基线

| 项 | 当前值 |
| --- | --- |
| 功能分支 | `feat/f21.02b-pending-job-cancel` |
| 基线 | `a49307b`，堆叠在 F21.02-A 之后 |
| 验收时 `main` | `29cd54a`（原验收基线）；现已合并并推送，见补审状态 |
| 用户批准范围 | 批准 F21.02-B 计划并要求快速解决后继续开发 |
| 功能状态 | F21.02-B `connected`；AC21.02 仍部分 |
| 技术补审（当前） | REV-029 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md) |

### 直接影响

| 范围 | 变化 | 边界 |
| --- | --- | --- |
| 数据库 | rev30 `f4c9b2d6e831` 新增 `jobs.cancel` 权限 | 无新表、列、索引或菜单 |
| 权限 | `jobs.cancel` 命中管理员 MFA 语义 | restricted 会话不保留该权限 |
| API | M-only `POST /jobs/{id}/cancel`，CSRF + 精确 If-Match | 无 retry、通用状态修改或批量取消 |
| 状态机 | `pending + lease_until IS NULL -> cancelled`，version +1 | running/retrying/已租约 pending 返回 409，不设置假终态 |
| 资源完整性 | 只修改 Job status/version 和时间戳 | 不改 File、计数、result resource、error code 或调用者 |
| Admin UI | `/jobs` 的权限感知 pending-only 取消确认 | 以服务端响应更新行，不做乐观取消 |
| Registry | F21.02-B 单独标记 `connected`，方法为 `cancelJob` | F21.02-A 保持列表/详情读取边界 |

### 跨层影响

- API Contract、OpenAPI lock、生成 TypeScript、API Client、frontend registry 和 `/jobs` 同步同一条取消命令。
- tenant 从 M 会话取得；行锁同时约束 tenant 与 Job ID，跨租户统一 404。
- stale version 返回 `VERSION_CONFLICT`；非 pending 或已租约 pending 返回 `STATE_CONFLICT`，避免 worker 与取消同时获胜时覆盖状态。
- cancelled Job 不再满足 file scan worker 的 pending/retrying 领取条件，真实 Chrome 后 one-shot claim 返回空。
- 页面明确取消只适用于 worker 领取前且不撤回既有副作用；retry 与 in-flight cancel 保持独立后续切片。

### 明确不受影响

- retry、running/retrying 取消、cancel-requested 协议、租约丢失注入和 unknown 外部结果。
- 平台 Job、运行日志、通知记录、隐私审批、运维和恢复。
- 邀请、文件、导出、连接和消息业务自身的 Job 创建与 status polling。
- F20 内容管理、F10 导入导出、开发者 API 和计费额度。

### 验证证据

- 真实 Chrome：pending file_scan `657839c9-298b-4c60-b535-a9f8e6c1e799` 取消为 cancelled/version 2；worker claim 为空、File 不变、stale 409、reader 403、跨租户 404、retry path 404 且无按钮。
- rev30 权限/迁移 2 passed；Cancel API 3 passed，与 OpenAPI 合计 7 passed；旧只读路由更新后定向复跑 4 passed。
- 完整 Service 894 passed；coverage line 92.98% / branch 80.31%；API Client 47/47、Admin 244/244、全 workspace lint/typecheck/build 通过。
- 详细记录：[F21.02B-PENDING-JOB-CANCEL-TEST.md](F21.02B-PENDING-JOB-CANCEL-TEST.md)。

### 未关闭门禁

- REV-029 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md)。
- AC21.02 尚缺 retry、running/retrying cancel、unknown 外部结果、租约丢失和权限撤销证据。
- F21 运行日志、通知记录、隐私审批、平台 Job 和运维恢复仍未实施。
- 本切片现已合并并推送 `main`。

<a id="impact-023"></a>

## IMPACT-023：F21.02-C 安全内部 Job 重试（2026-10-28）

### 基线

| 项 | 当前值 |
| --- | --- |
| 功能分支 | `feat/f21.02c-safe-internal-job-retry` |
| 基线 | `6ed8353`，堆叠在 F21.02-B 之后 |
| 验收时 `main` | `29cd54a`（原验收基线）；现已合并并推送，见补审状态 |
| 用户批准范围 | 审阅计划后要求“记录并开始” |
| 功能状态 | F21.02-C `connected`；AC21.02 仍部分 |
| 技术补审（当前） | REV-030 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md) |

### 直接影响

| 范围 | 变化 | 边界 |
| --- | --- | --- |
| 数据库 | rev31 `a6f1c8d2e947` 新增 `jobs.retry` 与 `retry_of_job_id` 唯一谱系 | 不重开源 Job，不建立通用状态修改 |
| API | `POST /jobs/{id}/retry`，CSRF + If-Match + Idempotency-Key | 只接白名单内 failed 本地 Job |
| Job 状态 | 创建新 pending 子 Job，attempt 从 0 开始 | 源 failed Job status/version/result/error/initiator 不变 |
| 业务资源 | file/import/export/keyword 按 kind 重置到可领取状态 | 不重放外部写，不延长 export 到期，不改规则快照 |
| 权限 | `jobs.retry` + 原 member initiator 当前权限复验 | 调用者权限不能替代原发起人权限 |
| 审计 | `job.retry` 记录源/子 Job 关系 | 不记录秘密、正文或调用者可控事务 ID |
| Admin UI | `/jobs` 对白名单 failed Job 提供确认重试 | 原 failed 行保留；外部 unknown 与破坏性 Job 无入口 |

### 跨层影响

- F20.01 `file_scan`、F10.01 validate/apply、F10.03 export、F09.03 keyword scan 将获得失败恢复入口。
- F21.01 审计新增 `job.retry` action，可按 actor/action/time 查询重试链。
- F21.03 恢复对账获得“旧 Job 不可变、显式新 Job、原发起人仍授权”的内部任务恢复原语。
- running/retrying cancel、外部 unknown 对账和平台 Job 重试仍不包含。

### 未关闭门禁

- 真实 Chrome 已完成：源 Job 不可变、File retrying、child 可领取、幂等 200、重复 key/unsupported 409、reader 403、跨租户 404。
- 完整 Service 922 passed；coverage line 93.17% / branch 80.39%；API Client 48/48；Admin 247/247。
- AC21.02 仍缺外部重试、running/retrying cancel、unknown 外部结果、租约丢失和权限撤销证据。
- REV-030 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md)。

<a id="impact-024"></a>

## IMPACT-024：F21.02-D 本地 running/retrying Job 取消（2026-10-28）

### 基线

| 项 | 当前值 |
| --- | --- |
| 功能分支 | `feat/f21.02d-local-inflight-cancel` |
| 基线 | `8dc8370`，堆叠在 F21.02-C hardening 之后 |
| 验收时 `main` | `29cd54a`（原验收基线）；现已合并并推送，见补审状态 |
| 用户批准范围 | 批准 F21.02-C hardening 与 F21.02-D 合并计划并要求开始 |
| 功能状态 | F21.02-D `connected`；AC21.02 仍部分 |
| 技术补审（当前） | REV-031 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md) |

### 直接影响

| 范围 | 变化 | 边界 |
| --- | --- | --- |
| 数据库 | rev32 `b7c2d9e3f104` 新增 `cancel_requested_at/by` 和同租户成员复合 FK | 不新增通用取消表、计划表或消息协议 |
| API | 复用 `POST /jobs/{id}/cancel`，新增 202 running request 响应位 | 不支持 force cancel、批量 cancel 或外部 Job cancel |
| 状态机 | pending/retrying 立即 cancelled；running 持久停止请求 | 完成先提交保持 succeeded；取消先提交后 worker 不再推进成功 |
| worker | file/import/export/keyword 在领取和最终提交前检查取消 | connection/message/notification/platform worker 不进入该协议 |
| 资源完整性 | Contact apply 回滚未提交联系人；Export 不产 File；Keyword 不推进水位 | 已提交事实和资产不会伪装撤回 |
| Job DTO | 只新增 `cancel_requested_at` | `cancel_requested_by`、lease、CSRF 和会话秘密不对外 |
| Admin UI | retrying 显示“取消任务”，running 显示“请求取消”，请求后显示“取消请求已提交” | 外部 Job 和 reader 没有入口 |
| Registry | F21.02-D 独立标记 connected | F21 运行日志/通知/隐私仍 demo-only |

### 跨层影响

- F20 文件、F10.01 Import、F10.03 Export、F09 Keyword Scan 的本地 Job 获得停止原语。
- F21.01 audit 新增 `job.cancel` / `job.cancel_request` action。
- API Contract、OpenAPI、生成 TypeScript、API Client 和 `/jobs` 同步 200/202 取消语义。
- contact import worker 在权限门后释放 Job 锁，业务事务最终重新加锁检查取消，允许取消请求在长处理中先提交。
- keyword worker 使用逐消息租约事务检查取消，保留已提交命中并停止后续批次。

### 明确不受影响

- 外部消息发送 unknown 对账、连接检查/撤销、file_delete、域名验证、通知和平台 Job 取消。
- 外部 Job cancel、租约丢失故障注入、权限撤销恢复和运维恢复演练。
- 邀请、文件、导出、连接和消息的其他成功路径及 Job status polling。
- F20 内容管理、开发者 API、计费额度和其他非本地 Job 域。

### 验证证据

- 真实 Chrome：running file_scan v1 → request v2，重复 202/v2；worker 后 cancelled，File failed/`FILE_SCAN_CANCELLED`，无 retry child；外部 409、reader 403、跨租户 404。
- rev32 往返 2 passed；worker 取消竞态 12 passed；文件/联系人/导出/关键词四域 137 passed。
- 完整 Service 961 passed；coverage line 93.18% / branch 80.68%；API Client 49/49、Admin 252/252、全 workspace、Ruff、mypy 155 文件和 Alembic 通过。
- OpenAPI 双跑 SHA-256 `2ea929d641322b842086e006bca8bc1f118f6d738052283d4c2669eef2a4e8ea`。
- 详细记录：[F21.02D-LOCAL-INFLIGHT-CANCEL-TEST.md](F21.02D-LOCAL-INFLIGHT-CANCEL-TEST.md)。

### 未关闭门禁

- REV-031 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md)。
- AC21.02 尚缺外部 unknown 对账、外部 Job 取消、租约丢失故障注入、权限撤销恢复和平台 Job 证据。
- F21 运行日志、通知、隐私审批和运维恢复仍未实施。
- 本切片现已合并并推送 `main`。

<a id="impact-025"></a>

## IMPACT-025：F21.03-A 隐私请求复核与 pending Job 事务（2026-10-28）

### 基线

| 项 | 当前值 |
| --- | --- |
| 功能分支 | `feat/f21.03a-privacy-request-review` |
| 基线 | `ccc7cf3`，堆叠在 F21.02-D 之后 |
| 验收时 `main` | `29cd54a`（原验收基线）；现已合并并推送，见补审状态 |
| 用户批准范围 | 用户要求开始 F21.03-A 并尽量快；按已冻结计划执行 |
| 功能状态 | F21.03-A `connected`；F21.03 与 AC21.03 仍部分 |
| 技术补审（当前） | REV-032 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md) |

### 直接影响

| 范围 | 变化 | 边界 |
| --- | --- | --- |
| 数据库 | rev33 `c8d3e0f2a501` 新增 `privacy_requests`、decision shape CHECK、同租户 member/Job FK 和查询索引 | 不支持平台请求、批量审批或计划删除表 |
| 权限 | 新增 `privacy.review`、`privacy.approve` 与 `menu.privacy` | 两项均 MFA，restricted 会话不保留；S/K 无权 |
| API | 新增创建、列表、详情、批准、驳回；创建幂等且批准 202 | visitor/site_identity 在来源完成前 409 |
| 事务 | 批准锁请求并原子创建唯一 pending privacy Job | 创建/驳回/拒绝路径零 Job；实际执行不在本切片 |
| 审计 | 新增 create/approve/reject action | 不记录正文秘密、Cookie、CSRF 或 MFA secret |
| Admin UI | `/privacy` 从演示替换为真实 Contact 请求、审批和 pending Job 状态 | 保留只读恢复手册；无 shell、上传、任意恢复或执行按钮 |
| Registry | F21.03-A 独立 `connected` | F21 运行日志/通知仍 `demo-only` |

### 跨层影响

- F21.02 Job 查询可按前端返回的 Job ID读取本切片创建的 pending Job；本切片
  worker 尚不消费 `privacy_export` / `privacy_erase`。
- F21.01 审计可按 `privacy_request.create/approve/reject` 查询操作记录。
- F20.02-B2A 的私有文件删除与未来 privacy erase 仍是不同执行域；批准请求不会
  直接删除文件、缓存、对象或备份。
- OpenAPI、生成 TypeScript、API Client、`/privacy` 和 registry 同步；
  `migrations/env.py` 注册 privacy models，CLI 零漂移检查通过。

### 明确不受影响

- 实际隐私导出、擦除、缓存/对象存储/备份删除和恢复演练。
- visitor/site identity、平台隐私请求、批量审批和调度删除。
- 消息、连接、联系人、文件、任务、通知和计费的既有成功/拒绝路径。

### 验证证据

- privacy API 真实 MySQL **6 passed**；rev33 往返 **2 passed**。
- Service **970 passed**；coverage line **93.03%** / branch **80.36%**。
- OpenAPI lock **5 passed**，连续双跑 SHA-256
  `565c899a30db1ccd397eba51dc800c18948732630c46a03faf92e4b519d73895`。
- API Client **50 passed**、Admin **257 passed**、`pnpm check`、Ruff、mypy 160
  文件和 Compose 通过；Alembic head `c8d3e0f2a501` 且 check 无新操作。
- 真实 Chrome：申请零 Job；他人批准一 pending `privacy_erase`；驳回零 Job；
  stale 409、self 403、unsupported 409、跨租户 404、reader/restricted 403。
- 详细记录：[F21.03A-PRIVACY-REQUEST-REVIEW-TEST.md](F21.03A-PRIVACY-REQUEST-REVIEW-TEST.md)。

### 未关闭门禁

- REV-032 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md)。
- F21.03 实际 export/erase execution、worker、visitor/site identity、平台请求、
  缓存/对象/备份处理和恢复演练仍未完成。
- F21 运行日志、通知和运维恢复仍待后续；本切片现已合并并推送 `main`。

<a id="impact-026"></a>

## IMPACT-026：F21.03-B1 Contact 隐私导出执行（2026-10-28）

### 基线

| 项 | 当前值 |
| --- | --- |
| 功能分支 | `feat/f21.03b1-contact-privacy-export` |
| 基线 | F21.03-A `81ce7a3` |
| 验收时 `main` | 原记录未指定提交；现已合并并推送，见补审状态 |
| 功能状态 | F21.03-B1 `connected`；F21.03/AC21.03 仍部分 |
| 技术补审（当前） | REV-033 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md) |

### 直接影响

| 范围 | 变化 | 边界 |
| --- | --- | --- |
| 数据库 | rev34 扩展 dataset `privacy_contact`，回填既有 approved export | 不新增隐私导出表或附件字节 |
| 审批事务 | export approval 同时创建 Job 和 ExportJob | erase 不创建导出工件 |
| worker | 独立 `privacy_worker` 执行 approved Contact export | 不消费 erase，不执行备份/缓存/对象处理 |
| 报告 | 有界 JSON：Contact、身份、同意、会话、文本、关键词命中 | 10,000 消息/10 MiB 等超限失败，不截断 |
| File | 复用 private export File、24 小时到期和 retention | 通用 `/files` 列表/详情隐藏 |
| 下载 | requester/approver 可签发 60 秒同 M session ticket | 其他 reviewer、跨会话、跨租户拒绝 |
| UI | `/privacy` 显示生成状态、元数据和下载 | 不伪造导出执行或恢复完成 |

### 跨层影响

- F21.02 Job 列表可读取 `privacy_export` 状态；本切片不增加 privacy Job
  retry，pending 仍可由既有 cancel 取消。
- F21.01 审计新增 `privacy_export.complete/fail`，不记录正文或 File 内容。
- F20 File 下载/retention 增加 privacy_contact 策略，复用短时票据和
  `file_delete` worker。
- API Client、OpenAPI、Vue 和 Compose 新增 privacy worker。

### 验证证据

- 真实 Chrome 生成 2,692-byte JSON，2 条消息、1 个命中；
  requester/approver 200，其他 reviewer/跨会话 403，通用 File/跨租户 404。
- rev34 往返、回填与生成文件降级保护 3 passed、报告 4 passed、
  worker/retention 10 passed、
  API 4 passed，OpenAPI lock/TypeScript 连续双跑哈希一致。
- Service 真实 MySQL 全量 992 passed；line 93.02% / branch 80.22%。
  API Client 51/51、Admin 259/259、`pnpm check`、Ruff、mypy 163 files、
  Alembic `d9e4f1a2b603 (head)` 零漂移和 Compose 通过。
- 详细记录：[F21.03B1-CONTACT-PRIVACY-EXPORT-TEST.md](F21.03B1-CONTACT-PRIVACY-EXPORT-TEST.md)。

### 未关闭门禁

- Contact erase、附件字节、visitor/site identity、平台请求、缓存/对象/
  备份处理和恢复演练。
- F21.03/AC21.03 不整体关闭；REV-033 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md)。

<a id="impact-027"></a>

## IMPACT-027：F21.03-B2 Contact 隐私擦除执行（2026-10-28）

### 基线

| 项 | 当前值 |
| --- | --- |
| 功能分支 | `feat/f21.03b2-contact-privacy-erase` |
| 基线 | F21.03-B1 `b3a6a47` |
| 验收时 `main` | 原记录未指定提交；现已合并并推送，见补审状态 |
| 功能状态 | F21.03-B2 `connected`；F21.03/AC21.03 仍部分 |
| 技术补审（当前） | REV-034 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md) |

### 直接影响

| 范围 | 变化 | 边界 |
| --- | --- | --- |
| 数据库 | rev35 新增 erase receipt/file task | 有 succeeded receipt 时拒绝 downgrade |
| Contact | 清空电话/姓名/标签和 identities，保留 tombstone | 不伪造远端删除 |
| Consent | privacy erase 删除历史 | append-only 仅对普通写入继续生效 |
| 会话/消息 | 删除正文、消息子记录、会话成员状态 | 日期自动清理策略不变 |
| Import/Inbox | Import 行清 PII；provider payload 固定 redaction | dedupe/hash/运行状态保留 |
| File | 删除 privacy/contact/Import 派生字节并撤销 ticket | 非主体 File 保留 |
| API/UI | 只读 erase 状态和远端副本提示 | 无 retry/cancel/download |

### 跨层影响

- F21.02 Job 可读取 `privacy_erase` 终态；该 kind 不加入通用 retry 白名单。
- F21.01 新增 `privacy_erase.complete/fail` 脱敏审计。
- F20 File/下载网关增加 privacy erase 字节清理消费，不改变公开下载规则。
- F10-A/F10.01/F09 provider import、同意和关键词需遵守 tombstone 与擦除结果。
- T14 恢复必须重放 succeeded erase receipt，再开放恢复批次。

### 验证证据

- 真实 Chrome：erase succeeded；identities/consent/conversation/messages/
  keyword/Import/File 全部按范围清理；Contact 404；reason/Import/Inbox 脱敏。
- 2 个派生 File 字节删除，非主体 File 保留；跨租户 404；页面无 retry/cancel。
- Service 完整 1012 passed；最终 coverage line 92.87% / branch 80.07%。
- API Client 52、Admin 260、OpenAPI 双跑、Ruff、mypy 168、Alembic、Compose。
- 详细记录：
  [F21.03B2-CONTACT-PRIVACY-ERASE-TEST.md](F21.03B2-CONTACT-PRIVACY-ERASE-TEST.md)。

### 未关闭门禁

- Provider 远端副本、既有备份物理改写、对象存储/缓存和真实恢复演练。
- visitor/site identity 与平台主体。
- F21.03/AC21.03 不整体关闭；REV-034 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md)。

<a id="impact-028"></a>

## IMPACT-028：F21.02-E unknown 消息对账（2026-10-28）

### 基线

| 项 | 当前值 |
| --- | --- |
| 功能分支 | `feat/f21.02e-message-unknown-reconciliation` |
| 基线 | F21.03-B2 `9f535e4` |
| 验收时 `main` | `29cd54a`（原验收基线）；现已合并并推送，见补审状态 |
| 用户批准范围 | 先完成漂移评估，再按 F21.02-E 收敛范围开始 |
| 功能状态 | F21.02-E `connected`；AC21.02 external unknown 子项补充 |
| 技术补审（当前） | REV-035 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md) |

### 直接影响

| 范围 | 变化 | 边界 |
| --- | --- | --- |
| 数据库 | 无 migration、无新表、无新 Job kind | 复用 messages/delivery_attempts/message_receipts/quota reservations |
| 恢复 | stale `submitting` -> `unknown/worker_lease_lost` | 只处理同 generation、未结束、超过 cutoff 的 attempt |
| 额度 | reservation -> `reconciliation_required`，bucket reserved 保持 | 不从 created_at/expiry 猜测释放 |
| 回执 | external ID 或合法 UUID correlation 精确绑定 | 同 tenant+connection；不做电话/正文/时间模糊匹配 |
| 配额结算 | accepted/delivered/read -> consumed；confirmed failed -> released | delivered/read 后迟到 failure 不回退或重复释放 |
| worker | 独立 10 秒调度，CLI 支持 once/interval/cutoff | 不与 outbound message worker 混用，不调用 provider |
| UI | submitting“提交中”，unknown“待对账”及解释 | 无 retry、重发或人工标记成功控件 |

### 跨层影响

- F06.02A 的 sending intent、attempt、receipt 和额度机件获得本地 unknown
  恢复闭环，不改变既有 queued/sending/provider API。
- F21.02 后续仍不包含 provider 主动查询、人工补账运维、外部 Job/平台 Job
  命令；本切片只接受可信 webhook evidence。
- `/conversations` 仅调整状态文案和说明，不重设计页面。
- 独立 worker 启动时显式注册 business connection 外键元数据，避免 CLI
  单独运行时报 `NoReferencedTableError`。

### 验证证据

- Service 全量 **1030 passed** + 新增边界回归 **3 passed**；聚合
  coverage **line 92.73% / branch 80.02%**。
- Ruff、mypy **170 source files**、Alembic check、`pnpm check`、Compose 和
  diff check 通过。
- 真实 Chrome：两条 stale submitting → 两个“待对账”；可信 READ correlation
  后一条 read/consumed，另一条 unknown/reconciliation_required；最终 bucket
  `reserved=1 / consumed=1`，receipt 1、attempt 2、retry button 0。
- 详细记录：[F21.02E-MESSAGE-RECONCILIATION-TEST.md](F21.02E-MESSAGE-RECONCILIATION-TEST.md)。

### 未关闭门禁

- Provider 主动状态查询、人工补账运维流程和 T14 恢复重放。
- 外部 Job/平台 Job 命令、通知重试与运行日志。
- REV-035 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md)。

<a id="impact-029"></a>

## IMPACT-029：F21.02-F-A AC21.02 本地 Job 恢复证据（2026-10-28）

### 基线

| 项 | 当前值 |
| --- | --- |
| 功能分支 | `feat/f21.02fa-job-recovery-evidence` |
| 基线 | F21.02-E `d13eb32` |
| 验收时 `main` | `29cd54a`（原验收基线）；现已合并并推送，见补审状态 |
| 用户批准范围 | 漂移与影响分析后回复“开始” |
| 功能状态 | F21.02-F-A 本地恢复证据 connected；AC21.02 外部部分仍待后续 |
| 技术补审（当前） | REV-036 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md) |

### 直接影响

| 范围 | 变化 | 边界 |
| --- | --- | --- |
| 数据库 | 无 migration、无字段、无状态 | 复用 `job_runs.lease_generation` |
| API | 无路由、权限或 OpenAPI 变化 | 复用 `/jobs` |
| Worker | 无 runtime 行为变化 | 新增并发/stale 测试；缺陷未暴露 |
| File scan | 双领取测试和已有 stale/permission/cancel 证据 | 不调整三次扫描上限 |
| Contact Import | validation/apply 双领取和 generation fence | 不改变 ready/processing/completed |
| Export | 双领取和 generation fence，旧 worker 不生成 File | 不改变 ticket/retention |
| Keyword | 双领取；引用已有 stale/permission/cancel/replay 证据 | 不推进未成功 watermark |
| UI | 五类 succeeded Job 只读展示 | 无新控件、registry 或 demo 回退 |

### 跨层影响

- F21.02-A Job 查询继续复用同一 DTO；不增加 tenant/lease/payload 字段。
- F21.02-B/C/D 的取消、重试和终态生命周期获得真实并发领取佐证。
- F10.01/B/C、F10.03-A、F20.01/B1 和 F09 的资源提交点保持原版本、权限和
  幂等规则。
- 外部 provider Job、平台 Job、通知、远程运行日志和 AC21.03 恢复演练不属于
  本切片。

### 验证证据

- 目标本地 Job 并发/取消文件 **20 passed**。
- 完整 Service 首跑 **1038 passed + 1 stale register assertion**；更新
  REV-036 后该断言复跑通过。
- Coverage **line 92.75% / branch 80.15%**。
- 真实 Chrome 五类 succeeded Job、无 mutation 控件、无敏感值、无跨租户行。
- 详细记录：
  [F21.02FA-LOCAL-JOB-RECOVERY-TEST.md](F21.02FA-LOCAL-JOB-RECOVERY-TEST.md)。

### 未关闭门禁

- 外部 Job unknown/cancel/retry、平台 Job、通知与远程运行日志。
- AC21.03 备份恢复、RPO/RTO 和恢复后 unknown 不重放演练。
- REV-036 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md)。

<a id="impact-030"></a>

## IMPACT-030：F21.01-B 权限变更审计（2026-10-28）

### 基线

| 项 | 当前值 |
| --- | --- |
| 功能分支 | `feat/f21.01b-permission-audit` |
| 基线 | F21.02-F-A `130a689` |
| 验收时 `main` | `29cd54a`（原验收基线）；现已合并并推送，见补审状态 |
| 用户批准范围 | 用户明确要求开始 F21.01-B superpower 流程 |
| 功能状态 | F21.01-B `connected`；AC21.01 的登录失败/通知重试仍部分 |
| 技术补审（当前） | REV-037 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md) |

### 直接影响

| 范围 | 变化 | 边界 |
| --- | --- | --- |
| 数据库 | 无 migration，复用 `audit_logs` | 不新增权限/action 表 |
| Role API | create/update 写 `role.create/update` 安全差异 | 现有权限天花板/CAS 不变 |
| Member API | role_ids/status 写独立审计并共享 trace | display/org-only 修改不写 |
| 事务 | 业务变化 + authz_version + audit 同事务 | audit 失败整批回滚 |
| Job 执行 | 权限撤销 worker 失败证据继续复用现有回归 | 不新增 worker/recovery 机制 |
| UI | `/audit-logs` 按 action 过滤和安全详情 | 无新页面/写控件 |

### 跨层影响

- F03 角色/成员权限变更现在可在 F21.01-A 审计页追溯。
- F21.02-A/C/D 的权限撤销和 retry 判断可关联 actor 与变更时间。
- 文件、联系人导入/导出和关键词 worker 的 revoked-permission 错误继续作为
  执行侧事实，不复制审计事实到 Job DTO。
- 登录失败、MFA 失败、通知重试、平台审计/Job 和角色历史恢复不在本切片。

### 验证证据

- 角色/成员完整集成 **77 passed**、邀请完整回归 **19 passed**；
  完整 Service **1048 passed**。
- Coverage **line 92.77% / branch 80.28%**。
- 真实 Chrome 清除 `files.write` 并停用角色后，role.update before/after
  在审计页可见；无秘密值。
- 详细记录：
  [F21.01B-PERMISSION-AUDIT-TEST.md](F21.01B-PERMISSION-AUDIT-TEST.md)。

### 未关闭门禁

- 登录失败/MFA 失败/未知主体安全审计。
- 通知重试/通知日志、平台审计查询和平台 Job。
- AC21.01 不由本项补审整体关闭；REV-037 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md)。

<a id="impact-031"></a>

## IMPACT-031：F21.01-C 认证失败审计（2026-10-29）

### 基线

| 项 | 当前值 |
| --- | --- |
| 功能分支 | `feat/f21.01c-auth-failure-audit` |
| 基线 | F21.01-B `a7401b1` |
| 验收时 `main` | `29cd54a`（原验收基线）；现已合并并推送，见补审状态 |
| 用户批准范围 | 用户要求继续 F21.01-C 计划并开始 |
| 功能状态 | F21.01-C `connected`；AC21.01 仅剩通知重试/通知日志 |
| 技术补审（当前） | REV-038 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md) |

### 直接影响

| 范围 | 变化 | 边界 |
| --- | --- | --- |
| 平台审计 | 新增 `auth.login_failed`、`auth.mfa_failed`、`auth.rate_limited` | actor 固定 system，metadata 仅 realm/stage/reason |
| 租户/P 登录 | 失败与 throttle 同事务写审计 | 外部错误码/文案不变；审计失败回滚计数 |
| MFA | 无效码、失效/消费/锁定 challenge 写审计 | 第五次错误同时写失败与限流事件；attempts 可回滚 |
| 数据库 | rev36 新增 platform action/time/index | 无新表、无业务字段扩张 |
| API | P `GET /platform-audit-logs` | M/S/K 拒绝；`private, no-store` |
| UI | P `/platform-audit-logs` | 只读；无删除、清空、导出或登录重试 |

### 跨层影响

- F01 的租户/P 认证失败从仅返回错误升级为可追溯、脱敏的平台审计。
- API21 的 P 审计查询与 M 租户审计共享 cursor、时区与读侧脱敏口径，但使用
  独立 Cookie、权限和表，不把 null tenant 当作超权。
- F03 权限变更审计保持租户表；本切片不复制角色/成员事件。
- 成功登录、通知重试/日志、平台 Job、审计导出/物理删除仍排除。

### 验证证据

- writer 单测 5 passed；认证失败集成、平台审计 API、M/S/K 隔离和 rev36
  迁移定向测试通过。
- 最终 Service 全量 **1067 passed**；coverage **line 92.77% / branch
  80.30%**；Ruff、mypy 174 source files、Alembic、`pnpm check`、Compose、
  JSON 和 diff check 通过。
- 真实 Chrome/MySQL 生成租户密码、租户 MFA、P 密码与限流事件；P MFA
  页面登录、过滤、trace、`private, no-store` 和敏感值缺席通过。
- 详细记录：
  [F21.01C-AUTH-FAILURE-AUDIT-TEST.md](F21.01C-AUTH-FAILURE-AUDIT-TEST.md)。

### 未关闭门禁

- 成功登录审计、通知重试/通知日志、平台 Job、审计导出和证据包执行。
- AC21.01 不由本项补审整体关闭；REV-038 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md)。

<a id="impact-032"></a>

## IMPACT-032：F21.01-D 通知记录与受控重试（2026-10-29）

| 项 | 当前值 |
| --- | --- |
| 功能分支 | `feat/f21.01d-notification-logs-retry` |
| 基线 | F21.01-C `b0946b3` |
| 功能状态 | F21.01-D `connected`；真实 SMTP smoke `not_run` |
| 技术补审（当前） | REV-039 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md) |

### 影响

| 范围 | 变化 | 边界 |
| --- | --- | --- |
| 身份通知 | 邀请和密码重置事务写加密通知载荷 | 失败回滚；令牌不进入 DTO/日志 |
| 数据库 | rev37 delivery/attempt，rev38 权限/菜单 | unknown 永不重发；载荷到期清除 |
| Worker | 独立 notification worker 与 Compose 服务 | accepted 仅表示供应商受理 |
| API | M-only list/detail/retry | retry 需 MFA 权限、CSRF、If-Match、幂等键 |
| UI | 真实通知页与找回/重置密码页 | unknown 无重试控件 |

真实 SMTP、短信/OAuth/翻译/出口、最终送达回执和完整保留清理仍在后续。
AC21.01 本地通知部分通过，但不等于真实供应商生产验收。

<a id="impact-050"></a>

## IMPACT-050：F21 Wave-2 累计集成（2026-11-03）

| 项 | 当前值 |
| --- | --- |
| 集成分支 | `integration/f21-wave2` |
| 功能状态 | H1C + F21.01-E/F + 人工 unknown 补账组合 local accepted |
| 独立技术复查 | REV-049 reviewed/connected；未合并 `main` |

- 合并后只保留一条线性迁移链：
  rev40 H1C → rev41 runtime logs → rev42 manual reconciliation。
- Independent review 的三个 Important 已关闭：日志预算优先最新记录、
  online members 校验 authz_version、Platform Job cancel/retry runtime
  OpenAPI 声明必需头；两个 Minor 的对话框错误展示和路径计数也修复。
- 通用 `POST /platform-jobs` 与物理 `DELETE /platform-jobs/{id}` 仍为 405；
  Job 记录不开放网页物理删除。
- 真实 Chrome/MySQL 组合验证四类页面；人工补账保持零 provider 调用和
  tenant-B 零写入。
- 全量后端 1408 passed、line 92.79% / branch 80.77%；Admin 318、
  Client 59、全 workspace 构建通过。
- 证据：[F21-WAVE2-INTEGRATION-TEST.md](F21-WAVE2-INTEGRATION-TEST.md)、
  `artifacts/f21-wave2/acceptance-result.json` 与四张截图；代码 HEAD
  [CI 41642739119](https://github.com/BiaogeAI002/whatapp/actions/runs/41642739119)、
  最终 docs HEAD
  [CI 41648824369](https://github.com/BiaogeAI002/whatapp/actions/runs/41648824369)。

<a id="impact-044"></a>

## IMPACT-044：F21.02 人工 unknown 消息补账（2026-11-03）

| 项 | 当前值 |
| --- | --- |
| 功能分支 | `feat/f2102-manual-unknown-reconciliation` |
| 功能状态 | F21.02 人工补账 implementation merged `main` / connected |
| 独立技术复查 | REV-048 CHANGES_REQUESTED 2026-11-25；Important-1/2/3 与 Minor 修复后 narrow recheck PASS，merged `main` via PR #12 (`9ffd8ae`) |

- rev42 新增不可变 `message_reconciliation_records` 和
  `messages.reconcile`。M 消息视图派生 `reconciliation_required`，K 视图不暴露。
- M-only 命令只处理同租户 outbound text unknown 且仍有待对账预留的消息；
  accepted/delivered/read consume，failed release。
- 消息状态、quota、不可变记录、租户审计和持久幂等同事务；同 key/hash
  replay 返回原 data，不同 hash、陈旧版本、无预留或跨租户均 fail-closed。
- OpenAPI、API Client、生成 TypeScript 和 Conversations UI 同步。UI 仅按服务器
  资格字段显示，不展示原始证据，不提供重发、通用修改、物理删除或 demo fallback。
- 真实 Chrome/MySQL 完成 version 1→2、consume 1、记录/审计/幂等各 1、
  replay 200、跨租户 404、陈旧 409；tenant B 零写入，
  DeliveryAttempt/MessageReceipt/provider 调用和重发控件均为 0。
- 证据：[F21.02-MANUAL-RECONCILIATION-TEST.md](F21.02-MANUAL-RECONCILIATION-TEST.md)、
  `artifacts/f2102-manual-reconciliation/acceptance-result.json` 和截图。
- 禁止面保持：通用 Platform Job create/delete、网页物理删除 Job、provider
  远端删除、批量补账和备份回写均未开放。

<a id="impact-038"></a>

## IMPACT-038：F05.03-A 连接详情与状态事件（2026-10-29）

| 项 | 当前值 |
| --- | --- |
| 功能分支 | `feat/f05.03a-connection-observability` |
| 功能状态 | F05.03-A local accepted / connected |
| 独立技术复查 | REV-045 技术复查与修复已通过，2026-11-01 已合并并推送；逐项证据见审核登记 |

- `/connections` 复用现有 capabilities/events API 增加只读详情，无 migration、
  API、权限或后端业务变化。
- 能力原值 supported/unsupported/unverified 与中文说明同时显示；不泄露 secret、
  instanceName、apikey 或 provider payload。
- 事件使用现有 cursor 分页；首屏 20、第二页 5，不渲染伪总数。
- health check 202 只触发 Job 轮询，终态后才刷新连接和详情。真实 Job
  succeeded 但 provider 为 degraded 时，页面如实显示“异常”。
- Admin 全量 286 passed；真实 Evolution + Chrome 通过。

<a id="impact-037"></a>

## IMPACT-037：F21.02-H1C-A 域名验证 Platform Job worker（2026-10-29）

| 项 | 当前值 |
| --- | --- |
| 功能分支 | `feat/f21.02h1c-domain-verification-worker` |
| 功能状态 | F21.02-H1C-A local accepted / connected |
| 独立技术复查 | REV-044 技术复查与修复已通过，2026-11-01 已合并并推送；逐项证据见审核登记 |

- P `verify` 在 domain 行锁内复用当前 domain version 的 active Platform Job；
  已验证域 409，不再创建租户 `job_runs` 占位行。
- `JobView.status_url` 指向 `/api/v1/platform-jobs/{id}`，现有 Client 与页面
  DTO 兼容；`/platform-jobs` 真实显示域名任务但无 create/cancel/retry/delete。
- 标准库 UDP DNS adapter 只查询精确 host TXT；无 HTTP URL 探测，响应、
  record、value、timeout 和 nameserver fallback 都有界。
- worker 使用 60 秒 lease/generation；DNS I/O 后重新锁 Job/domain。成功才
  设置 verified_at/enabled 并递增 domain version；五次失败保持 domain 未验证。
- 真实验收发现并修复 token 哈希口径：库存是 token SHA-256，worker 必须先
  剥离 `wa-domain-verification=` 展示前缀。
- 定向 72 passed，coverage line 90.60% / branch 83.33%；Admin 281 passed；
  真实 UDP DNS + Chrome success/failure 通过。

<a id="impact-036"></a>

## IMPACT-036：F21.02-I Provider 主动消息对账（2026-10-29）

| 项 | 当前值 |
| --- | --- |
| 功能分支 | `feat/f21.02i-provider-active-reconciliation` |
| 功能状态 | F21.02-I local accepted / connected |
| 独立技术复查 | REV-043 技术复查与修复已通过，2026-11-01 已合并并推送；逐项证据见审核登记 |

- Evolution adapter 新增精确 message key ID 只读查询，只投影
  accepted/delivered/read/failed；正文、JID、push name、context 和原始响应
  不进入领域对象或日志。
- unknown worker 复用 `messages.next_attempt_at`，batch 1–100、默认 20、
  retry 30–86400 秒、默认 300；无 migration、公共 API、权限或 Job kind。
- 应用证据重新锁 tenant+connection+message；正向状态 consume reservation，
  纯 failed release，空结果/故障/连接失效保持 reconciliation_required。
- Evolution v2.3.7 `sendText` 无客户端 correlation 字段；没有 external ID
  的发送响应丢失恢复仍不可安全实现，禁止按号码、正文、时间或 provider DB
  内部行 ID 猜测。
- 真实 Evolution known ID -> read/consumed，unknown ID ->
  unknown/reconciliation_required，bucket `reserved=1 / consumed=1`，
  provider write 0。
- 真实 Chrome“已读/待对账”和无 retry/重发控件通过；受影响域 91 passed，
  定向 coverage line 93.58% / branch 88.78%。

<a id="impact-035"></a>

## IMPACT-035：F21.02-H1A Platform Job 只读基础（2026-10-29）

| 项 | 当前值 |
| --- | --- |
| 功能分支 | `feat/f21.02h1a-platform-jobs-read` |
| 功能状态 | H1A backend local accepted |
| 技术补审（当前） | REV-042 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md) |

- 新增 global `platform_job_runs`，与 tenant `job_runs` 物理分离；不迁移现有
  `domain_verification`。
- `platform.jobs.read` 只开放 P 列表/详情，DTO 不包含 tenant、initiator、
  lease、payload 或秘密。
- 平台资源 URL 在存在真实 P-readable 路由前保持 null。
- 本切片不新增 worker、创建、cancel、retry、delete 或 H1B 页面；完整
  AC21.02 不因只读 API 关闭。
- H1B 已补齐 P 只读 `/platform-jobs` 页面、Client 方法和路由/catalog；
  页面仍不提供任何命令，H1C worker/commands 保持后续。

<a id="impact-034"></a>

## IMPACT-034：F21.02-G 外部连接 Job 恢复（2026-10-29）

| 项 | 当前值 |
| --- | --- |
| 功能分支 | `feat/f21.02g-connection-job-recovery` |
| 功能状态 | F21.02-G local accepted / connected |
| 技术补审（当前） | REV-041 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md) |

- `connection_check` / `connection_revoke` 的 Job claim 增加 60 秒租约、
  单调 generation 和单连接 live-lease 串行化。
- check 暂态失败最多五次；4xx 直接失败。revoke 的网络、5xx、408/429、
  无效响应和 running worker 死亡均落 unknown，不自动重放 logout。
- worker 在主执行前复核发起成员 active 与当前连接权限；权限撤销时零外部调用。
- Evolution `open` 映射 active，`connecting/close` 映射 verifying/degraded；
  后台实际状态变化推进 connection version。
- `/jobs` 展示固定安全错误文案，外部 connection Job 不进入本地 cancel/retry
  白名单；平台 Job、provider 主动对账和人工 unknown 补账仍在后续。
- 真实 Evolution smoke 只执行只读 connection check，没有执行 provider logout。

<a id="impact-033"></a>

## IMPACT-033：T14-A 本地加密备份与隔离恢复（2026-10-29）

| 项 | 当前值 |
| --- | --- |
| 功能分支 | `feat/t14a-drift-fixes` |
| 功能状态 | T14-A local accepted |
| 技术补审（当前） | REV-040 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md) |

### 影响

- 新增无 HTTP、无 migration 的运维 CLI；只允许 `_test` schema 与私有文件目录。
- 备份包含 AES-256-GCM 加密包、数据库 dump hash、文件 hash manifest、关键表
  计数和 external state。
- 恢复要求 workers stopped，失败时删除新 schema，never-start-worker/provider。
- 通知 accepted/pending/unknown、消息和 Job 状态在恢复后必须保持；unknown
  不获得下次尝试时间，不会因恢复自动重放。
- 本地 2.296 秒往返覆盖 2 租户、2 会话/消息、1 FileRecord+私有字节、
  1 pending Job 和 3 类通知状态，但不构成生产 RPO/RTO；真实对象存储、
  密钥托管、告警、跨区域
  恢复和最终冻结后演练仍归 OPS-001。

<a id="impact-aud04"></a>

## IMPACT-AUD04：手写 OpenAPI 覆盖与漂移门禁（2026-11-23）

| 项 | 当前值 |
| --- | --- |
| 功能分支 | `feat/aud04-rebaseline-20261123-180445` |
| 功能状态 | AUD-04 local connected；REV-003 independent review pending |
| 技术审核 | local independent review PASS 2026-11-23（3 轮，0 findings）；远端 CI not_run；最终人工/main 决定 pending |

- 手写 OpenAPI 从 163 operations / 205 schemas 增至 203 / 253；运行时锁保持 203 / 293。
- 新增 40 个已实现 operation 和 48 个依赖 schema；既有手写 operation/schema 未被同步器改写。
- `GET /platform-jobs` 与 `GET /platform-jobs/{id}` 的 operationId/参数/响应表示（inline ErrorBody、429 Retry-After）对齐当前运行时锁；旧中文响应说明已恢复并由快照测试锁定。
- 新增标准库 checker/synchronizer、`check-contract-coverage` Make 目标、ci-fast/ci-full 门禁。
- 不新增/修改产品 endpoint、权限、错误码、运行时 DTO、数据库模型、迁移或前端调用行为。
- `make check-fast`、全量 `make check-db`（1474 passed，line 92.82% / branch 80.44%）、`make docs-check`、生成 TypeScript 无漂移、workspace build 均通过；远端 CI（not_run，Actions billing）与 REV-003 尚未完成。

## IMPACT-041：F06.02B 入站图片与文档（2026-11-20）

| 影响面 | 实际变化 | 边界 |
| --- | --- | --- |
| F06 消息 | 新增 image/document webhook 归一化、`message_attachments`、精确 provider 媒体读取、ClamAV 扫描和 M UI | 不开放媒体外发、音频/视频/贴纸、模板、营销或群组 |
| F20 私有 File | 新增 `purpose=message_attachment`，只允许系统创建人；复用私有存储、扫描和下载网关 | 不进入通用 `/files` 列表/详情/票据/删除，不公开 URL |
| F21 隐私 | Contact 擦除可通过消息 file_id 删除附件字节并撤销下载票据 | 不改写 provider/WhatsApp 远端副本或既有备份 |
| API/前端 | M `MessageView.attachment`、`POST /messages/{id}/attachment-tickets`、附件卡片 | K 不返回附件字段；票据绑定同 member/M auth session |
| 数据/迁移 | 新增 `message_attachments`，挂接既有 messages/files | 没有通用 Platform Job 创建/删除 |

F06.02B 关闭不等于 F06.02 完整关闭；媒体发送、模板、营销、K 发送、群组和历史全量仍在后续。

2026-11-24 集成合并后的 REV-051 复审修复了媒体定位符脱敏、worker 的
`CLAMAV_HOST`、审批编号冲突和通用 File ticket 状态枚举；崩溃孤儿字节
列为残余风险。全量门禁 1538 passed / line 92.54% / branch 80.25%；
`main` 合并待批准。
