# 前端 API 接入矩阵

更新日期：2026-11-03。

本文件规定 Vue 前端何时可以把本地演示替换为后端 JSON，避免仅凭页面入口或 OpenAPI 文档存在就宣称已经接入。接口返回字段以 `Service/contracts/openapi.lock.json` 生成的类型和 `docs/api/API-CONTRACT.md` 为准。

审核状态同步（2026-11-01）：REV-016–042 技术补审均已通过，修复已合并并推送；见[审核登记](REVIEW-APPROVAL-REGISTER.md)。这不新增页面接入或扩大 `connected` 的切片含义；未实现产品范围仍按下表和任务清单登记。

## 统一 JSON 处理规则

### 成功响应

单资源统一为：

```json
{
  "data": {},
  "trace_id": "request-uuid"
}
```

列表统一为：

```json
{
  "data": [],
  "page": {
    "limit": 20,
    "next_cursor": null
  },
  "trace_id": "request-uuid"
}
```

`204` 成功响应没有 JSON body。`202` 只表示已受理，响应必须按对应契约处理，例如 `Job`、MFA challenge 或隐私受理结果，不能统一伪装成已完成。`/health` 和 `/version` 是探针例外，不使用 `data + trace_id` 成功封套。

### 错误响应

所有错误使用：

```json
{
  "error": {
    "code": "VERSION_CONFLICT",
    "message": "资源版本已变化",
    "details": null
  },
  "trace_id": "request-uuid"
}
```

前端保留 HTTP status、`error.code`、`error.message`、`error.details` 和 `trace_id`。429 的 `Retry-After` 从响应头读取。错误不会转换为成功数据，也不会由通用层自动重试写请求。

### 版本、幂等和敏感字段

- 需要乐观并发控制的资源，成功读取和写入 DTO 都必须包含 `version`，响应还提供 `ETag`。
- 更新请求发送 `If-Match: "<version>"`；缺少前置条件是 428，版本冲突是 409。
- 创建、发布、作业和其他契约指定的业务命令发送 `Idempotency-Key`；未知结果不能换新 key 盲目重放。
- 前端只消费 DTO 白名单字段，不把 ORM 对象或任意 JSON 直接展示。
- secret、token、完整手机号、真实地址、消息正文和内部存储键不因为调试或错误处理进入页面状态。

## 接入状态

状态含义：

- `connected`：后端路由已实现，生成类型存在，客户端方法和页面适配器可以按契约读写。
- `adapter-ready`：契约或生成类型存在，但本轮没有足够后端实现/集成证据；可以准备适配器，不能显示为已接入。
- `demo-only`：页面和本地状态机可用，后端接口未实现或不在本轮范围；不得伪造 API 成功。

Admin 工作台的状态标签由 `vue/admin/src/features/workspace/apiIntegrationRegistry.ts` 提供，页面入口必须通过该注册表判断状态，不能在视图内自行声称“已接入”。

本地开发 API 代理通过 `vue/admin/vite.config.ts` 设置 `x-wa-origin-host`，仅用于非生产 Vite 代理保留浏览器 Origin。后端 `same_origin()` 只在非生产且客户端为 loopback 时读取该头；生产环境和远程客户端都忽略它并按真实请求 Host 校验。该头不是客户端可用于绕过 Origin 的凭据。

| 功能 | API | 页面 | Demo Store | 首批客户端方法 | 状态 | 原因 |
|---|---|---|---|---|---|---|
| F01 身份、MFA、会话 | API01 | 登录、注册、账号安全、会话 | auth store / 页面状态 | `loginTenant`、`verifyTenantMfa`、`getMe`、`getCsrf`、`logout`、`listSessions`、`revokeSession` | `connected` | 后端身份路由和 OpenAPI 类型已经存在 |
| F02 组织、成员、邀请 | API02 | 成员、组织 | `organizationDemo.ts` | `listOrganizations`、`createOrganization`、`updateOrganization`、`disableOrganization`、`listMembers`、`updateMember`、`issueInvitation`、`getInvitation` | `connected` | 组织、成员和邀请页面已有 API02 适配器 |
| F02 租户、域名 | API02 | 租户、域名 | 平台认证 + `tenantDomainApiAdapter.ts` | `loginPlatform`、`verifyPlatformMfa`、`getPlatformMe`、`getPlatformCsrf`、`logoutPlatform`、`listTenants`、`createTenant`、`updateTenant`、`listTenantDomains`、`createDomain`、`verifyDomain` | `connected` | 平台 P 认证、租户/域名 Client、页面适配器和 202 Job 边界已接入 |
| F03 角色、权限、菜单、资源授权 | API03 | 角色、菜单、资源授权 | API03 适配器 | `listRoles`、`listPermissions`、`listMenus`、`createRole`、`updateRole`、`createResourceGrant`、`revokeResourceGrant` | `connected` | 角色写入、权限/菜单读取、资源授权创建/撤销已接入 |
| F03 支持访问 | API03 | 支持访问审批、S 会话 | `authorizationSupportAdapters.ts` / `supportAuthStore.ts` | `listSupportAccessRequests`、`createSupportAccessRequest`、`approveSupportAccessRequest`、`createSupportSession`、`getSupportCsrf`、`listSupportMembers`、`listSupportOrganizations`、`logoutSupportSession` | `connected` | 支持请求/审批、独立 S 会话已接入，浏览器人工流程（MAN01–MAN09）已通过验收并正式转正 |
| F04 工作台/功能目录 | API04 | 工作台概览、功能目录 | `DashboardView` / `ProductsView.vue` | `getDashboard`、`listProducts` | `connected` | 页面消费真实 API04；KPI 数据源按 T10 接入前返回显式 partial，目录未验证能力不显示已启用 |
| F05 连接与渠道 | API05 | 企业连接、渠道配置、详情、能力、状态事件、健康检查 Job 终态 | `ConnectionsView` / `ProviderConfigsView.vue` | API05 客户端全量方法 | `connected` | Evolution CRUD、真实扫码、组织分配、撤销和归档通过；F05.03-A 详情、三种能力、20+5 事件 cursor 和真实 check Job 终态通过 |
| F06 消息工作台 | API06 | 会话、消息、回复 | `ConversationsView.vue` | API06 读取/发送/归档/分配/已读 | `connected` | 真实 Evolution 入站、文本发送和回执已验收 |
| F07.02 话术库 | API07 | 话术管理、会话草稿插入 | `QuickRepliesView.vue` / `ConversationsView.vue` | `list/get/create/update/disableQuickReply` | `connected` | 租户/组织范围、CAS、幂等、软停用和草稿插入不发送已通过浏览器验收 |
| F07.01-A 网站客服管理端 | API07 | 会话、消息、状态、独立已读 | `ConversationView.vue` | web-support 11 个客户端方法 | `connected` | rev18 三表、claim/transfer/等状态 CAS、消息幂等、read/hide 和双成员真实浏览器验收通过 |
| F07.01-B/F07.03 | API07 | 公开访客入口、邀请、翻译 | 通用 Demo | 无 | `demo-only` | 公开 V 身份/publication 绑定待 T09；翻译受 DEC07 |
| F08.01A/02A 开发者中心 | API08 | API 密钥、调用记录、请求观测、K 连接/消息 scope | `ApiKeysView` / `ApiRequestsView.vue` | `list/create/rotate/revokeApiKey`、`listApiRequests`、`getApiUsage` | `connected` | secret 一次展示、K 连接/消息只读、模板化调用明细和 actor/route 观测已通过浏览器验收；计费额度和沙箱未接入 |
| F08.03-A 开发者中心 | API08 | 契约/示例工件下载、固定 read_connection 只读测试 Job | `DeveloperView.vue` | `downloadDeveloperSpecification`、`downloadDeveloperDemo`、`createApiTest`、`getJob` | `connected` | M+MFA、双权限、独立 Job、领取前复验、provider 只读和真实 Evolution/Chrome 已验收；sandbox_send、请求账单、额度 UI 和 K 发送仍未接入 |
| F09 关键词 | API09 | 规则、命中、扫描 | `KeywordRulesView` / `KeywordHitsView.vue` | `list/get/create/update/disableKeywordRule`、`getKeywordMonitorSummary`、`listKeywordHits`、`captureKeywordBaseline`、`create/getKeywordScan` | `connected` | 规则版本、双方文本命中、成员独立新增基准、24 小时有界扫描与页面自动刷新已接入 |
| F10-A 联系人与同意 | API10 | 联系人、标签、同意历史、退订 | `ContactsView.vue` / `ConsentsView.vue` | `list/create/get/updateContact`、`list/createConsent`、`optOutContact` | `connected` | 真实 Chrome 已验证 PII 双权限、CAS、grant/withdraw/opt-out |
| F10.03-A 授权联系人导出 | API10 | 联系人与 tag/source/suppressed 过滤、遮罩/PII CSV、Job、ticket、Range | `ContactsView.vue` | `createExport`、`getExport`、`createExportDownloadTicket` | `connected` | 真实 Chrome 验证遮罩与 PII 导出、公式/擦除/过滤边界、HEAD/Range 和跨会话 403；物理清理仍待 F20.02 |
| F10.01-A 联系人手工导入 | API10 | 手工行、validation/apply Job、冲突选择 | `ContactImportView.vue` | `createManualContactImport`、`getContactImport`、`listContactImportRows`、`resolveContactImport`、`confirmContactImport`、`getJob` | `connected` | 手工路径已通过真实 Chrome，并与 F10.01-B 文件来源共用当前页面 |
| F10.01-B 文件联系人导入 | API10/API20 | CSV/XLS/XLSX 上传、ClamAV ready、列映射、文件 Import | `ContactImportView.vue` | `createFileUploadIntent`、`uploadPrivateFile`、`completePrivateFile`、`getPrivateFile`、`inspectContactImportFile`、`createFileContactImport` | `connected` | 三种格式均完成真实 Chrome 冲突选择、确认和刷新恢复 |
| F10.01-C 错误清单下载 | API10/API20 | Import 错误/重复/冲突行生成脱敏 CSV、短时票据、同会话 Range 下载 | `ContactImportView.vue` | `createImportErrorExport`、`getExport`、`createExportDownloadTicket` | `connected` | 真实 Chrome 验证 239-byte CSV、BOM、公式防护、Range 206、HEAD 200 和跨会话 403；联系人全量导出仍待 F10.03 |
| F11.01-A 模板读取、活动预检、收件人预览与无媒体内容预设 | API11 | 营销活动、消息模板 | `CampaignView.vue` / `MessageTemplatesView.vue` / `RecipientPreviewTable.vue` / `ContentPresetPanel.vue` | `listMessageTemplates`、`getMessageTemplate`、`syncMessageTemplates`、`listConnections`、`listCampaigns`、`getCampaign`、`createCampaign`、`updateCampaign`、`validateCampaign`、`getCampaignValidation`、`listCampaignRecipientPreviews`、`listContentPresets`、`getContentPreset`、`createContentPreset`、`updateContentPreset`、`archiveContentPreset` | `connected` | approved/rejected、诚实同步失败、draft、受众/变量、异步预检、脱敏收件人预览与固定 v1 快照已通过真实 Chrome/MySQL；预设编辑/归档不改旧 Campaign，归档不物理删除；排期、发送、报告和带媒体预设未实现 |
| F12/F13 模板与发布 | API12/API13 | 模板市场、发布管理 | `pagePublishingDemo.ts` | 无 | `demo-only` | 审核、安装、配置 ETag、slot CAS 和发布事务未完成 |
| F14 公开站点 | API14 | 公开预览 | 通用 Demo | 无 | `demo-only` | 公开发布 API 和独立公开应用未完成 |
| F15 分析 | API15 | 分析、访问明细、透视 | `analyticsDemo.ts` | 无 | `demo-only` | 指标定义、同意、权限过滤和导出 API 未完成 |
| F16 实时访客 | API16 | 实时访客 | `visitorDemo.ts` | 无 | `demo-only` | 心跳、WebSocket、邀请票据和 ETag API 未完成 |
| F17 商业管理 | API17 | 套餐、订阅、账单 | `commerceDemo.ts` | 无 | `demo-only` | 套餐、额度、账单后端未完成 |
| F18 受控出口 | API18 | 受控网络出口 | `operationsDemo.ts` | 无 | `demo-only` | DEC07 和真实受控执行未完成 |
| F19 设置与内容 | API19 | 系统设置 | `operationsDemo.ts` | 无 | `demo-only` | 配置候选、验证和激活 API 未完成 |
| F20.01-A 私有联系人文件核心 | API20 | upload intent、一次性 PUT、complete、隔离扫描、File 读取、ready handoff | `ContactImportView.vue` 文件模式 | `createFileUploadIntent`、`uploadPrivateFile`、`completePrivateFile`、`getPrivateFile`、`listPrivateFiles` | `connected` | 真实 M 会话、ClamAV clean/EICAR、token 重放、MIME 不符、租户隔离与敏感字段不泄露已通过；通用 `/files` 页由 F20.02-A 接入 |
| F20.01-B 下载票据与字节网关 | API20 | 60 秒 member/M 会话 ticket、GET/HEAD/Range、逐请求 dataset 权限与到期校验 | 联系人导入错误清单和联系人导出 | `createExportDownloadTicket` | `connected` | 同会话 Range、跨会话 403、撤权、到期/撤销 410、跨租户 404、无重定向/对象地址和日志路径脱敏均已覆盖；仅服务受控 export File |
| F20.02-A 私有文件引用保护与安全删除 | API20 | 真实 File 列表/详情、白名单引用、CAS/幂等删除命令、独立 worker、Job 轮询 | `FilesView.vue` | `listPrivateFiles`、`getPrivateFile`、`deletePrivateFile`、`getJob` | `connected` | 真实 Chrome 验证引用/扫描阻断、跨租户 404、同键同 Job、UI/API 删除、磁盘字节移除和引用/扫描对象保留；批量到期清理由 F20.02-B 后续 |
| F20.02-B1 到期 Export File 自动清理 | API20 | File/Export 双到期、owner succeeded、system file_delete、独立 retention worker、dry-run CLI、expires_at UI | `/files` 状态展示（API-only registry） | `listPrivateFiles`、`getPrivateFile` | `connected` | 真实 Chrome/磁盘验证 dry-run 只选到期成功导出、正式清理 1 个、未到期/Contact Import/owner pending 均保留；隐私擦除仍为 B2 |
| F20.02-B2A 私有 File 下载票据 | API20 | 60 秒 member/M session ticket、Contact Import PII 门、Export dataset 回归、GET/HEAD/Range | `FilesView.vue` 下载入口 | `listPrivateFiles`、`getPrivateFile`、`createPrivateFileDownloadTicket` | `connected` | 真实 Chrome 下载 42 bytes、Range 206；跨成员/新会话和缺 PII 均 403；无固定/公开下载 URL |
| F20.03-A 公告发布核心 | API20 | 幂等草稿、显式组织 audience、发布/编辑/停用 CAS、安全纯文本、cursor | `AnnouncementsView.vue` | `listAnnouncements`、`listAnnouncementOrganizations`、`createAnnouncement`、`updateAnnouncement`、`stopAnnouncement` | `connected` | 真实 Chrome 草稿→发布→编辑→停用；只读隐藏、跨租户 404、HTML 不执行；字典仍 demo-only |
| F20.03-B 字典值管理 | API20 | 固定类别、code 归一化/不可变、幂等创建、label/启停 CAS、cursor | `DictionariesView.vue` | `listDictionaries`、`getDictionary`、`createDictionaryValue`、`updateDictionaryValue` | `connected` | 真实 Chrome `Offline_Event→offline_event`、改名与启停、重复/旧版本 409、只读隐藏、跨租户 404；无伪引用计数 |
| F19.01-A 文本品牌设置 | API19 | 六字段 per-key 候选、验证 Job、CAS 激活、defaults、revision、rollback | `SettingsView.vue` | `getSettings`、`createSettingCandidate`、`validateSettingCandidate`、`activateSettingCandidate`、`restoreBrandingDefaults`、`rollbackSettingRevision` | `connected` | 真实 Chrome/MySQL 候选、验证、激活、回滚和租户隔离；媒体、secret 与其他 namespace 未开放 |
| F21.01-A 租户审计只读查询 | API21 | `audit.read`、MFA、actor/action/time/result 过滤、cursor、白名单 DTO 与读侧脱敏 | `AuditLogsView.vue` | `listAuditLogs` | `connected` | 真实 Chrome 审批事件、UI 过滤、只读控件、403 和跨租户 0 行通过；无修改/删除/清空/导出入口 |
| F21.01-B 权限变更审计 | API21 | role create/update、member roles/status 同事务审计、actor/trace 和安全 before/after | `AuditLogsView.vue` | 既有 `listAuditLogs` | `connected` | 真实 Chrome 角色清除 `files.write` 并停用后，`role.update` 过滤和详情可见；空修改不写，审计失败回滚 |
| F21.01-C 登录与 MFA 失败审计 | API21 | P Cookie、`platform.audit.read`、action/tenant/time/result/cursor、白名单 DTO 和读侧脱敏 | `PlatformAuditLogsView.vue` | `listPlatformAuditLogs` | `connected` | 真实 Chrome 生成租户密码、租户 MFA、P 密码与限流事件；页面 MFA 登录、过滤、trace、禁止 mutation 和敏感值缺席通过 |
| F21.01-D 通知记录与受控重试 | API21 | email delivery/attempt、`notifications.read|retry`、filter/cursor、CAS/幂等 retry、unknown 禁止重发 | `NotificationLogsView.vue`、忘记/重置密码页 | `listNotificationLogs`、`getNotification`、`retryNotification`、`requestPasswordReset`、`confirmPasswordReset` | `connected` | capture provider 真实 Chrome accepted/failed/unknown、failed→pending 重试和 unknown 禁止重试通过；真实 SMTP smoke not_run |
| F21.02-A 租户 Job 只读查询 | API21 | `jobs.read`、MFA、status/kind/time 过滤、cursor、会话范围详情、白名单 Job DTO | `JobsView.vue` | `listJobs`、`getJob` | `connected` | 真实 Chrome 邀请 Job、UI 过滤、详情、403/空列表/跨租户 404 通过；无 cancel/retry/delete/clear |
| F21.02-B 待领取 Job 取消 | API21 | `jobs.cancel`、MFA、CSRF、精确 If-Match、pending/no-lease 状态门、tenant-bound 行锁 | `JobsView.vue` | `cancelJob` | `connected` | 真实 Chrome pending file_scan -> cancelled v2；worker 不再领取、File 不变、stale 409、reader 403、跨租户 404、retry 404/无按钮 |
| F21.02-C 安全内部 Job 重试 | API21 | `jobs.retry`、MFA、CSRF、源 If-Match、Idempotency-Key、五类白名单、child lineage、原发起人权限复验 | `JobsView.vue` | `retryJob` | `connected` | 真实 Chrome failed file_scan -> 新 pending child；源 Job 不变、File retrying、幂等 200、重复 key/unsupported 409、reader 403、跨租户 404 |
| F21.02-D 本地 running/retrying Job 取消 | API21 | `jobs.cancel`、MFA、CSRF、精确 If-Match、rev32 `cancel_requested_at/by`、五类本地白名单、worker 检查点、完成/取消单胜者 | `JobsView.vue` | `cancelJob` | `connected` | 真实 Chrome running Job v1 → cancel request v2、重复 202/v2、worker 后 cancelled/File failed、无 retry child；外部 409、reader 403、跨租户 404 |
| F21.03-A 隐私请求复核与 pending Job 事务 | API21 | `privacy.review/approve`、MFA、Contact 主体、持久创建幂等、self-approval/CAS、批准单 Job 事务 | `PrivacyView.vue` | `listPrivacyRequests`、`getPrivacyRequest`、`createPrivacyRequest`、`approvePrivacyRequest`、`rejectPrivacyRequest` | `connected` | 真实 Chrome 申请零 Job、他人批准一 pending erase Job、驳回零 Job；stale 409、self 403、跨租户 404、reader/restricted 403 |
| F21.03-B1 Contact 隐私导出执行 | API21 | Contact JSON 报告、独立 worker、24h 私有 File、retention、requester/approver ticket | `PrivacyView.vue` | `getPrivacyExport`、`createPrivacyExportDownloadTicket` | `connected` | 真实 Chrome 2,692-byte JSON、2 消息/1 命中；其他租户排除，requester/approver 200，reviewer/新会话 403，通用 File 404 |
| F21.03-B2 Contact 隐私擦除执行 | API21 | approved erase、数据库内容清理、派生 File、无 PII receipt、Inbox redaction、独立 worker | `PrivacyView.vue` | `getPrivacyErase` | `connected` | 真实 Chrome 与 MySQL：2 文件删除、主体 404、reason/Import/Inbox 脱敏、跨租户 404、非主体保留；页面无 retry/cancel |
| F21.02-E unknown 消息对账 | API06 | stale submitting 恢复、trusted external ID/UUID correlation、reservation consumed/released、无自动重发 | `ConversationsView.vue` | 既有 `listConversationMessages` 状态展示 | `connected` | 真实 Chrome/MySQL：两条待对账；可信 READ 后一条 read/consumed，另一条保持 reconciliation_required；无 retry 控件 |
| F21.02-I Provider 主动消息对账 | API06 | 精确 external ID 只读查询、状态投影、bounded backoff、connection/tenant 锁、额度结算 | `ConversationsView.vue` | 既有状态展示，无新 API Client 方法 | `connected` | 真实 Evolution v2.3.7 把已知 ID 推进到 read/consumed，未知 ID 保持 unknown/reconciliation_required；真实 Chrome 无 retry/重发控件 |
| F21.02-M 人工 unknown 消息补账 | API06 | M-only `messages.reconcile`、MFA/CSRF/If-Match/幂等、message/quota/audit/record 同事务 | `ConversationsView.vue` | `reconcileMessage` | `connected` | 真实 Chrome/MySQL：unknown v1 → delivered v2、quota consume、记录/审计/幂等各 1；跨租户 404、陈旧 409、provider 调用和重发控件均为 0 |
| F21.02-H1C-A 域名验证 Platform Job | API02/API21 | platform_job_runs、DNS TXT worker、lease/generation、domain version fence | `PlatformJobsView.vue` | `listPlatformJobs`、`getPlatformJob`；domain verify 沿用 `verifyDomain` | `connected` | 真实回环 UDP DNS + Chrome：success Job/domain 成功，五次失败保持未验证；页面无 mutation controls |
| F21.01-F 在线成员只读 | API02 | 最近 5 分钟 active 会话按 membership 去重、members.read、无 token/联系方式 | `MembersView.vue` | `listOnlineMembers` | `connected` | MySQL 定向 7 passed；真实 Chrome 在线卡片只显示去重成员，停用成员/demo fallback 不出现 |
| F21.01-E 运行日志 | API21 | P-only 只读安全摘要、白名单 metadata | `RuntimeLogsView.vue` | `listPlatformRuntimeLogs` | `connected` | 真实 Chrome P MFA 登录后显示安全摘要；无 method/path/query/原始消息/异常栈；多实例聚合未包含 |
| F21.02-H1C Platform Job 命令 | API21 | rev40 取消/重试字段、唯一 retry lineage、服务端 `has_retry_child`、P-only 权限、24h 幂等、P 审计 | `PlatformJobsView.vue` | `cancelPlatformJob`、`retryPlatformJob` | `connected` | 真实 Chrome/MySQL：pending 取消、current-version replay、DNS_RETRY_EXHAUSTED 单 child 重试、过滤/刷新后源行仍隐藏重试、unknown 无入口；计数 `(3,1,2)` 取消后保持、`JOB_CANCELLED` 可见；POST create/DELETE 405 |
| F21 剩余能力 | API21 | 多实例日志聚合、长期保留与告警 | 无 | 无 | `planned` | 当前运行日志仅覆盖单进程本地文件安全摘要 |
| F22 沙箱商店 | API22 | 沙箱商品、订单、模拟收银台 | `shopDemo.ts` | 无 | `demo-only` | 页面状态机完成；服务端算价、订单 token、幂等和可信沙箱事件未完成 |

## 页面数据流

```text
API success -> 使用 API DTO 渲染
API loading -> 显示 loading
API empty -> 显示 empty
API 401 -> 清除认证状态并进入登录
API 403 -> 显示无权限，不回退为成功数据
API 409/428 -> 保留用户草稿，要求重新读取后再提交
API 429 -> 读取 Retry-After，不能轮换身份绕过
API 503 -> 显示服务不可用，不伪造业务结果
未实现 API -> 使用带“本地演示，等待后端 API”标识的 Demo Store
```

## 接入完成判定

一个功能只有同时满足以下条件，才能在进度图标记为前后端已接入：

1. 后端路由已实现并通过对应后端测试。
2. OpenAPI 锁定工件包含请求、响应、错误和枚举。
3. `@wa/api-client` 有使用生成类型的方法。
4. 页面适配器处理 loading、empty、401、403、409/428、429 和 503。
5. 写操作遵守 CSRF、`If-Match` 和 `Idempotency-Key` 的契约要求。
6. 页面没有在 API 失败时把本地 Demo 成功结果冒充真实数据。
7. 客户端测试覆盖 JSON 封套和错误状态，页面测试覆盖真实 DTO 到 UI 的映射。
