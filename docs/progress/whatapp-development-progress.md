# WhatApp 前端 / 后端开发进度

## 当前整体进度（接管基线 `main@cbeba4f`）

当前处于**核心业务切片已落地、继续完成功能域闭环**的阶段。原 REV-016–042 共 **27 / 27** 项技术补审债务已关闭，可以按产品功能继续推进；全部产品功能与生产发布仍有未完成范围。

F19.01-A、F21 Wave-2 和 F11 Wave-1 已入主线。F11 Wave-1 独立复评、六面组合 Chrome/MySQL 及最终主线本地全量已有证据；远端 CI 未执行。F11/F21 早期验收文档中的「未合并 / 待复审」已被实际状态取代，原证据保留；当前待办见[接管债务台账](../delivery/DEBT-LEDGER.md)。

### 功能域全景

| 功能域 | 已有真实实现与验收 | 尚未完成的范围 | 当前结论 |
| --- | --- | --- | --- |
| F01–F03 身份、组织、权限 | M/P/S 身份、MFA、会话、组织、成员、角色、资源授权、支持访问及域名验证任务的活动版本串行化与执行前撤权复验 | 短信/OAuth 等未批准渠道 | 3 个功能域当前批准范围完成 |
| F04 工作台 | 产品目录、显式 partial 聚合 | KPI、最近会话、排行和完整指标时间范围 | 部分完成，后续 T10 |
| F05 企业连接 | Evolution 扫码、分配、检查、撤销、归档、能力及事件详情 | 实时推送和其他后续扩展 | 当前批准范围完成 |
| F06 消息 | 入站文本/图片/文档归一化、私有附件扫描与下载、会话/消息读取、成员独立已读、文本服务回复、回执与 unknown 对账；K 只读 | F06.02B 真实 provider/Chrome smoke；媒体外发（T04-C，`a552fa5`）与 F06.02C 模板发送（`8a7dea3`）的真实 provider 未验（本地/mock 已实现并合入 main）；营销、K 发送、群组及历史全量 | 部分完成；F06.02B 本地实现 accepted、已合并 main（PR #8）、REV-051 二次复审 NEW-1 已修复、窄范围复审 PASS，外部待补；媒体外发与模板发送本地/mock accepted、真实 provider `not_run`、能力保持 `unverified` |
| F07 客服 | 管理端会话内核、claim/CAS、转交、状态流转、独立未读、话术 | 公开访客入口、邀请、发布页绑定及翻译 | 部分完成，F07.01-B 依赖 T09 |
| F08 开发者 | Key 生命周期、请求记录/观测、K 只读、评审工件下载及 read_connection 测试 | sandbox_send、计费型用量/账单、额度 UI、K 发送 | 部分完成，后续 T05/DEC09 |
| F09 关键词 | 规则版本、命中、本地有界扫描 | 不包含未来未批准扩展 | 当前批准范围完成 |
| F10 联系人 | 联系人/同意/退订、手工与文件导入、错误清单、授权导出 | 活动受众及公开订阅来源等 | 部分完成，后续 T07/T09 |
| F11 营销活动 | approved/rejected 模板读取、独立消息模板页、诚实同步失败、Campaign draft、最新 marketing consent 资格、AND 受众、逐人变量、异步预检、验证后脱敏收件人预览和无媒体本地内容预设 | schedule/send、recipient/report、带媒体预设、上游模板同步成功 | 部分完成；F11.01-A provider-independent 子集 local accepted |
| F12–F14 模板、发布、公开页面 | 有历史 Demo 或设计资料 | 对应真实业务 API 与完整链路 | 尚未形成真实业务闭环，后续 T08–T09 |
| F15–F19 分析、访客、套餐、出口、配置 | 有历史 Demo 或共用基础设施 | 对应独立功能的真实业务 API 与完整页面 | 尚未形成真实业务闭环，后续 T10–T12 |
| F20 内容资源 | 私有文件扫描/下载票据/引用保护/删除/保留、公告及字典 | 配额、预览/缩略图、公开分享、平台全局内容 | 部分完成，后续 T12 |
| F19 配置 | F19.01-A 六字段文本品牌候选、验证、激活、defaults、revision 与 rollback | 媒体、secret、其他 namespace、平台设置 | 部分完成，T12 后续 |
| F21 运维审计 | 审计、P-only 单进程运行日志安全摘要、在线成员只读、受控 Job 操作/恢复/对账、Platform Job 域名验证取消/重试、人工 unknown 补账、Wave-2 累计集成、同域活动 Job 唯一性与执行前撤权复验、Contact 隐私审批/导出/本地擦除、本地加密备份及隔离恢复 | 通知 capture/SMTP 适配器（已有实现、验收未完成；真实 SMTP smoke `not_run`）、生产 RPO/RTO、对象存储/跨区恢复、多实例日志聚合及剩余平台命令 | 部分完成，后续 T12/T14；按 AC21.01「不把 AC21.01 整体标为通过」 |
| F22 演示商店 | 历史本地 Demo | 服务端商品/订单与模拟支付闭环 | 尚未开始真实业务实现，后续 T13/DEC06 |

按 F01–F22 统计：**5 个当前批准范围完成、8 个部分完成、9 个 Demo/尚无对应真实 API 页面**；共 13 个功能域有真实实现。这是范围分类，不是按工时加权的产品完成百分比。页面注册表中的 `connected` 只覆盖登记切片，不能据此把整个功能域标为完成。

### 工作包与剩余阶段

| 工作包状态 | 数量 | 范围与下一阶段 |
| --- | ---: | --- |
| done | 3 | T01 工程、T02 身份权限、T03 企业连接 |
| in progress | 6 | T04 消息、T05 开发者、T06 客服/关键词、T07 导入/营销、T12 内容/运维、T14 生产准备；各包仍有剩余范围 |
| planned | 6 | T08 模板/发布、T09 公开页面/访客、T10 分析、T11 套餐/账单、T13 商店、T15 全范围集成发布 |

近期从未完成范围中选择获批切片，冻结契约和验收后执行；本次进度更新不新增功能批准。F07.01-B 随 T09 公开身份链路推进；营销/模板/计费、公开模板和商店分别保留 DEC09、DEC08/素材许可、DEC06 等前置条件。DEC05 分域清理已实现，业务会话和消息不按年龄自动删除。Contact 隐私导出与本地备份恢复已有实现，完整对话归档/迁移产品仍未完成。

下一任务执行前必须先通过[开发方向门禁](../delivery/DEVELOPMENT-DIRECTION-GUARD.md)。
当前 F11.01-A 只关闭 AC11.01-A provider-independent 子集，T07 和完整
AC11.01 未完成；provider 模板能力与 DEC09 额度口径未解决前不得实现
schedule/send/quota。F19 系统设置和 F21 审计导出不属于本批主线。

### 审核、推送与证据

- **已核对基线**：`main = origin/main = cbeba4f`。历史补审的起点是 `722a0da`。`27ce5fd` / `c6389ac` 为两批代码修复，`833aab6` 为补审合并/推送收口记录；本次后续 docs-only 提交编号以 Git 历史为准。
- **审核**：REV-016–042 的 27 项完成当前 GPT 直接代码补审；REV-043–046 已复查并合并。没有有效第二代理报告。REV-003 仍按契约变更触发；未实现能力的专项审查及生产 OPS-001 保留。
- **REV-016–042 补审的历史代码门禁**：后端真实 MySQL **1305 passed**，line **92.92%** / branch **80.93%**；Admin **299**、Client **56**；合并后定向 **67 passed**。来自已保存报告，本次文档更新未重跑全量或浏览器。
- **PR #14 已记录的本地门禁**：1546 passed，line 92.53% / branch 80.21%，Admin 358、API Client 64；附件票据和消息 DTO 契约对齐已合入 `29cfedb`。见[工作记录](../WORK-LOG.md#L3-L19)。F06.02B 真实 Evolution/Chrome 仍未执行。
- **历史文档阶段补验**：delivery/contracts 共 **15 passed**；HTTP TestClient 沙箱内停滞已定位为 socketpair/AnyIO 通信受限，同环境沙箱外通过。没有为此修改产品代码或安装依赖。
- **生产边界**：WABK2 已做真实隔离 MySQL 恢复，不代表生产 RPO/RTO 通过；当前 CLI 拒绝 WABK1。真实 SMTP smoke、跨区/对象存储恢复、生产部署及尚未批准的 DEC 均未因技术补审关闭。
- **F21.02-H1C 集成分支**：后端 hardening 与前端 `has_retry_child`
  权威状态已合并到 `fix/f21.02h1c-integration`，覆盖同域版本活动 Job
  串行化、全局 User/角色/权限撤权、worker DNS/激活前复验、取消计数语义和
  筛选刷新后的重试入口。[ci-full 41572481952](https://github.com/BiaogeAI002/whatapp/actions/runs/41572481952)
  通过后端 1357 passed / line 92.83% / branch 80.81% 和前端全量门禁。
  `286ca25` 已是当前 `main` 祖先；F21 整体仍是部分完成。API21 手写
  `OPENAPI-31.json` 已由独立契约分支收口；真实 Chrome 已复验取消计数保持
  `(3,1,2)`、`JOB_CANCELLED` 展示与 retry child。收口批次代码提交 `7c048e8`
  的 [ci-full 41586388509](https://github.com/BiaogeAI002/whatapp/actions/runs/41586388509)
  通过后端 1358 passed / line 92.83% / branch 80.81% 与前端全量门禁；
  REV-047 技术复核通过，`7c048e8` 已入 `main`。
- **F11.01-A 独立切片**：`integration/f11-wave1` 已接通模板读取/诚实失败、
  Campaign draft、受众/逐人变量、最新 marketing consent 资格、validation
  Job、验证后收件人预览和无媒体内容预设。收件人预览只读当前 hash 未变且
  未过期的 validation 物化结果；内容预设支持版本编辑、归档及 Campaign
  固定 v1 快照，后续编辑/归档不改旧 Campaign。真实 Chrome/MySQL 已分别
  验证脱敏预览、缺失原因、tenant B 为空、固定快照和无发送控件。最终
  唯一库全后端 **1445 passed / 24:30**，line **92.79%** / branch
  **80.51%**，Admin 347、API Client 62、workspace 全量与迁移检查通过。完整
  F11.01/AC11.01 的 schedule/send/report/media/带媒体预设仍未完成；
  REV-050 独立复评通过并已入 `main`；组合 Chrome/MySQL 与最终主线门禁见[复审任务](../delivery/F11-WAVE1-GPT-REVIEW-TASK.md)。

详细依据：[任务清单](../delivery/TASKS.md)、[前后端接入矩阵](../delivery/FRONTEND-API-INTEGRATION-MATRIX.md)、[审核登记](../delivery/REVIEW-APPROVAL-REGISTER.md)、[首批补审](../delivery/REV-016-024-TECHNICAL-REVIEW.md)、[后批补审与机器结果](../delivery/REV-025-042-TECHNICAL-REVIEW.md)、[影响登记](../delivery/IMPACT-REGISTER.md)、[工作记录](../WORK-LOG.md)。文档进度与 PNG/SVG 图片分开维护；本次保留已有图片，不把旧图当作最新状态证据，也不以图片替换 Mermaid 源码。

## 历史图表与阶段记录（2026-10-16 起）

> 下方图表保留原有源码，反映早期阶段，可能含已过期状态；当前进度以上方 `main@cbeba4f` 总表为准。
>
> 更新日期：2026-10-16
>
> **绿色**表示已经有实际功能代码；**深灰**表示尚未开发或只有通用占位。
> 前端完成不代表后端已接入，两部分必须分开判断。

## 一、前端功能进度

```mermaid
flowchart TB
  FE["前端 Vue Admin"]

  subgraph FE_AUTH["账号与权限"]
    FE_LOGIN["登录页面<br/>租户登录 + MFA 状态"]
    FE_REGISTER["注册页面<br/>邀请注册表单"]
    FE_ORG["组织管理<br/>组织树 + 新增编辑 + 停用校验"]
    FE_MEMBER["成员管理<br/>邀请 + 编辑 + 角色分配"]
    FE_ROLE["角色权限<br/>权限树 + 保存保护"]
    FE_SECURITY["账号安全 / 会话管理"]
    FE_TENANT["租户 / 域名 / 支持访问"]
  end

  subgraph FE_CUSTOMER["客户与营销"]
    FE_IMPORT["联系人导入<br/>文件 → 映射 → 冲突 → 确认"]
    FE_CONTACT["联系人管理 / 标签"]
    FE_CONSENT["同意与退订"]
    FE_MESSAGE["消息工作台 / 网站客服"]
    FE_CAMPAIGN["营销活动 / 消息模板"]
  end

  subgraph FE_PAGE["页面与发布"]
    FE_MARKET["模板市场<br/>筛选 + 设备预览 + 语言预览 + 安装"]
    FE_PUBLISH["发布管理<br/>发布 + 停用 + 启用 + 回滚 + 分享占位"]
    FE_REVIEW["模板上传与审核"]
    FE_CONFIG["页面配置编辑器"]
    FE_PUBLIC["公开站点完整页面"]
  end

  subgraph FE_DATA["数据分析"]
    FE_ANALYTICS["分析概览<br/>PV + UV + 咨询 + 转化率"]
    FE_VISITS["访问明细<br/>同意过滤 + 脱敏网段"]
    FE_PIVOT["数据透视<br/>固定维度与指标"]
    FE_EXPORT["导出任务演示<br/>等待 → 运行 → 完成 / 取消"]
    FE_VISITOR["实时访客<br/>在线 + 邀请客服 + 终止会话"]
  end

  subgraph FE_SYSTEM["商业与系统"]
    FE_BILLING["套餐 / 订阅 / 账单"]
    FE_EGRESS["受控网络出口<br/>批准端点 + 固定健康目标<br/>DEC07 条件功能"]
    FE_SETTINGS["系统设置<br/>候选 + 验证 + 激活 + 回滚"]
    FE_FILE["文件 / 公告 / 字典<br/>隔离扫描 + 组织范围 + 历史快照"]
    FE_LOG_UI["日志 / 任务 / 隐私恢复<br/>只读脱敏 + 受限重试 + 审批"]
    FE_SHOP["沙箱商店<br/>虚构商品 + 金额快照<br/>倒计时 + 模拟终态"]
  end

  FE --> FE_LOGIN & FE_REGISTER & FE_ORG & FE_MEMBER & FE_ROLE
  FE --> FE_IMPORT & FE_MARKET & FE_PUBLISH
  FE --> FE_ANALYTICS & FE_VISITS & FE_PIVOT & FE_EXPORT
  FE --> FE_SECURITY & FE_TENANT & FE_CONTACT & FE_CONSENT & FE_MESSAGE & FE_CAMPAIGN
  FE --> FE_REVIEW & FE_CONFIG & FE_PUBLIC & FE_VISITOR
  FE --> FE_BILLING & FE_EGRESS & FE_SETTINGS & FE_FILE & FE_LOG_UI & FE_SHOP

  classDef root fill:#075e54,stroke:#25d366,color:#fff,stroke-width:3px;
  classDef done fill:#123c26,stroke:#25d366,color:#eafff1,stroke-width:2px;
  classDef todo fill:#202522,stroke:#4b5751,color:#9aa69f,stroke-width:1px;

  class FE root;
  class FE_LOGIN,FE_REGISTER,FE_ORG,FE_MEMBER,FE_ROLE,FE_IMPORT,FE_MARKET,FE_PUBLISH,FE_ANALYTICS,FE_VISITS,FE_PIVOT,FE_EXPORT,FE_VISITOR,FE_BILLING,FE_EGRESS,FE_SETTINGS,FE_FILE,FE_LOG_UI,FE_SHOP done;
  class FE_SECURITY,FE_TENANT,FE_CONTACT,FE_CONSENT,FE_MESSAGE,FE_CAMPAIGN,FE_REVIEW,FE_CONFIG,FE_PUBLIC todo;
```

### 前端绿色代码在哪里

| 前端功能 | 页面代码 | 功能状态代码 | 测试 |
|---|---|---|---|
| 登录与注册 | `features/auth/views/LoginView.vue`、`RegisterView.vue` | `packages/api-client/src/client.ts` | `LoginView.test.ts`、`RegisterView.test.ts` |
| 组织、成员、角色 | `OrganizationsView.vue`、`MembersView.vue`、`RolesView.vue` | `organizationDemo.ts` | `OrganizationDemo.test.ts` |
| 联系人导入 | `ContactImportView.vue` | `contactImportDemo.ts` | `ContactImportDemo.test.ts` |
| 模板市场、发布管理 | `TemplateMarketView.vue`、`PublicationsView.vue` | `pagePublishingDemo.ts` | `PagePublishingDemo.test.ts` |
| 分析概览、明细、透视 | `AnalyticsView.vue` | `analyticsDemo.ts` | `AnalyticsDemo.test.ts` |
| 实时访客 | `VisitorsView.vue` | `visitorDemo.ts` | `VisitorDemo.test.ts` |
| 套餐、订阅、用量、账单 | `PlansView.vue`、`SubscriptionView.vue`、`BillingView.vue` | `commerceDemo.ts` | `CommerceDemo.test.ts` |
| 受控网络出口 | `EgressView.vue` | `operationsDemo.ts` | `OperationsDemo.test.ts` |
| 品牌与系统设置 | `SettingsView.vue` | `operationsDemo.ts` | `OperationsDemo.test.ts` |
| 文件、公告、字典 | `FilesView.vue`、`AnnouncementsView.vue`、`DictionariesView.vue` | `contentAdminDemo.ts` | `ContentAdminDemo.test.ts` |
| 审计/运行/通知日志、任务、隐私恢复 | `AuditLogsView.vue`、`RuntimeLogsView.vue`、`NotificationLogsView.vue`、`JobsView.vue`、`PrivacyView.vue` | `runtimeAdminDemo.ts` | `RuntimeAdminDemo.test.ts` |
| 沙箱商品、订单与模拟付款 | `CommerceView.vue` | `shopDemo.ts` | `ShopDemo.test.ts` |

## 二、后端功能进度

```mermaid
flowchart TB
  BE["后端 FastAPI Service"]

  subgraph BE_IDENTITY["账号与身份 API · 已开发"]
    BE_LOGIN["登录 / MFA / 退出<br/>login() · mfa_verify() · logout()"]
    BE_SESSION["当前用户 / CSRF / 会话<br/>me() · csrf() · list_sessions()"]
    BE_PASSWORD["MFA 绑定 / 密码重置<br/>start_enrollment() · request_password_reset()"]
    BE_INVITE["成员邀请与接受<br/>post_member_invitation() · accept_invitation()"]
  end

  subgraph BE_PERMISSION["组织与权限 API · 已开发"]
    BE_TENANT["租户与域名<br/>get_tenants() · post_tenants() · verify_domain()"]
    BE_ORG["组织<br/>get/post/patch/disable organization"]
    BE_MEMBER["成员<br/>get_members() · patch_member()"]
    BE_ROLE["角色与权限<br/>get/post/patch role · get_permissions()"]
    BE_MENU["菜单与资源授权<br/>get_menus() · resource grants"]
    BE_SUPPORT["支持访问<br/>申请 · 批准 · 撤销"]
  end

  subgraph BE_LOG["日志基础设施 · 已开发"]
    BE_JSON["JSON 文件日志<br/>app.jsonl + error.jsonl"]
    BE_ROTATE["文件轮转<br/>_SecureRotatingFileHandler"]
    BE_PERMISSION_FILE["文件权限<br/>目录 0700 / 文件 0600"]
    BE_CLI["wa-logs 命令<br/>tail / errors / request / search / check"]
  end

  subgraph BE_BUSINESS["业务后端 · 尚未开发"]
    BE_CONNECTION["企业连接 / 消息 / 网站客服 API"]
    BE_CONTACT["联系人 / 导入 / 同意退订 API"]
    BE_CAMPAIGN["营销活动 / 消息模板 API"]
    BE_TEMPLATE["模板市场 / 审核 / 页面配置 API"]
    BE_PUBLICATION["发布 / 域名绑定 / 公开站点 API"]
    BE_ANALYTICS["分析采集 / 明细 / 透视 / 导出 API"]
    BE_VISITOR["实时访客 / 客服邀请 / 会话终止 API"]
    BE_COMMERCE["套餐 / 订阅 / 账单 API"]
    BE_FILE["文件 / 公告 / 字典 / 任务 API"]
  end

  BE --> BE_LOGIN & BE_SESSION & BE_PASSWORD & BE_INVITE
  BE --> BE_TENANT & BE_ORG & BE_MEMBER & BE_ROLE & BE_MENU & BE_SUPPORT
  BE --> BE_JSON & BE_ROTATE & BE_PERMISSION_FILE & BE_CLI
  BE --> BE_CONNECTION & BE_CONTACT & BE_CAMPAIGN & BE_TEMPLATE & BE_PUBLICATION
  BE --> BE_ANALYTICS & BE_VISITOR & BE_COMMERCE & BE_FILE

  classDef root fill:#075e54,stroke:#25d366,color:#fff,stroke-width:3px;
  classDef done fill:#123c26,stroke:#25d366,color:#eafff1,stroke-width:2px;
  classDef todo fill:#202522,stroke:#4b5751,color:#9aa69f,stroke-width:1px;

  class BE root;
  class BE_LOGIN,BE_SESSION,BE_PASSWORD,BE_INVITE,BE_TENANT,BE_ORG,BE_MEMBER,BE_ROLE,BE_MENU,BE_SUPPORT,BE_JSON,BE_ROTATE,BE_PERMISSION_FILE,BE_CLI done;
  class BE_CONNECTION,BE_CONTACT,BE_CAMPAIGN,BE_TEMPLATE,BE_PUBLICATION,BE_ANALYTICS,BE_VISITOR,BE_COMMERCE,BE_FILE todo;
```

### 后端绿色代码在哪里

| 后端功能 | 代码入口 |
|---|---|
| 登录、MFA、会话、密码重置 | `Service/app/modules/identity/api.py`、`services/authentication.py`、`services/sessions.py` |
| 平台管理员认证 | `platform_api.py`、`services/platform_auth.py` |
| 租户和域名 | `platform_tenants_api.py` |
| 组织、成员、邀请、角色、权限 | `identity/api.py`、`services/organizations.py`、`members.py`、`invitations.py`、`roles.py` |
| 支持访问 | `services/support_access.py` |
| 日志文件和轮转 | `Service/app/core/logging.py`、`config.py` |
| 日志查询命令 | `scripts/log_query.py`、本地命令 `wa-logs` |

## 三、前后端是否已经对接

```mermaid
flowchart LR
  subgraph FRONTEND[前端]
    F_AUTH["登录注册 ✅"]
    F_ORG["组织权限 ✅"]
    F_IMPORT["联系人导入 ✅"]
    F_PAGE["模板与发布 ✅"]
    F_ANALYTICS["分析中心 ✅"]
    F_LOG["日志、任务与隐私恢复 ✅"]
    F_VISITOR["实时访客 ✅"]
    F_COMMERCE["套餐、订阅与账单 ✅"]
    F_EGRESS["受控网络出口 ✅<br/>DEC07 条件功能"]
    F_SETTINGS["系统设置 ✅"]
    F_CONTENT["文件、公告、字典 ✅"]
    F_SHOP["沙箱商店 ✅<br/>DEC06 沙箱范围"]
  end

  subgraph BACKEND[后端]
    B_AUTH["认证 API ✅"]
    B_ORG["组织权限 API ✅"]
    B_IMPORT["联系人导入 API ❌"]
    B_PAGE["模板发布 API ❌"]
    B_ANALYTICS["分析 API ❌"]
    B_LOG["日志文件与 CLI ✅"]
    B_VISITOR["实时访客 API ❌"]
    B_COMMERCE["商业管理 API ❌"]
    B_EGRESS["受控出口 API ❌"]
    B_SETTINGS["系统设置 API ❌"]
    B_CONTENT["文件、公告、字典 API ❌"]
    B_RUNTIME["任务、通知核对与隐私 API ❌"]
    B_SHOP["沙箱商店 API22 ❌"]
  end

  F_AUTH -->|已对接| B_AUTH
  F_ORG -->|组织/成员已接入；租户/域名仍演示| B_ORG
  F_IMPORT -. 等待后端 .-> B_IMPORT
  F_PAGE -. 等待后端 .-> B_PAGE
  F_ANALYTICS -. 等待后端 .-> B_ANALYTICS
  F_LOG -. 页面仍是本地演示 .-> B_LOG
  F_LOG -. 等待 API21 .-> B_RUNTIME
  F_VISITOR -. 等待后端 .-> B_VISITOR
  F_COMMERCE -. 等待后端 .-> B_COMMERCE
  F_EGRESS -. DEC07 与 API18 待确认 .-> B_EGRESS
  F_SETTINGS -. 等待后端 .-> B_SETTINGS
  F_CONTENT -. 等待 API20 .-> B_CONTENT
  F_SHOP -. 等待 API22 .-> B_SHOP

  classDef done fill:#123c26,stroke:#25d366,color:#eafff1,stroke-width:2px;
  classDef todo fill:#202522,stroke:#4b5751,color:#9aa69f,stroke-width:1px;
  class F_AUTH,F_ORG,F_IMPORT,F_PAGE,F_ANALYTICS,F_VISITOR,F_COMMERCE,F_EGRESS,F_SETTINGS,F_CONTENT,F_LOG,F_SHOP,B_AUTH,B_ORG,B_LOG done;
  class B_IMPORT,B_PAGE,B_ANALYTICS,B_VISITOR,B_COMMERCE,B_EGRESS,B_SETTINGS,B_CONTENT,B_RUNTIME,B_SHOP todo;
```

## 当前一句话进度

- **前端**：既定 F15-F22 专项批次已经补齐到沙箱商店；商品、订单、运行管理和商业页面均有本地状态机与 API 接入位置。
- **后端**：账号身份、租户组织权限、日志文件与查询命令已经实现。
- **真正已前后端对接**：API01、API02、API03 全部已接入并完成前后端闭环，支持访问已正式转正为 connected。
- **JSON 契约**：单资源使用 `data + trace_id`，列表使用 `data + page + trace_id`，错误使用 `error + trace_id`；具体接入状态见 `docs/delivery/FRONTEND-API-INTEGRATION-MATRIX.md`。
- **当前 API 接入阶段**：统一 API Client、API01、API02、API03（含支持访问与 S 会话）已全量完成前后端对接并通过人工验收（MAN01–MAN09）。
- **F01–F03 冻结**：功能代码、API 契约和测试正式冻结收口；不再对其做非必要扩展变更。
- **浏览器验收交接**：另一台机器的验收步骤、请求检查点和预期错误见 `docs/delivery/API03-BROWSER-ACCEPTANCE-HANDOFF.md`。

## 2026-10-16 前端 API 接入阶段

- `@wa/api-client` 已按 JSON 契约补齐单资源、列表、错误封套、`trace_id`、`Retry-After`、CSRF、`If-Match` 和 `Idempotency-Key` 处理；写请求不自动重试。
- API01 已接入登录、MFA、当前会话、退出、CSRF、会话列表和会话撤销；受保护的账号/会话路由使用认证状态。
- API02 已接入组织、成员、租户和域名读取/写入；域名验证使用 202 Job 边界，平台 P 会话与租户 M 会话保持分离。
- API03 已接入角色创建/更新、角色/权限/菜单读取和资源授权创建/撤销；支持访问申请/审批、S 会话和只读范围适配器已准备，完整页面验收仍待完成。
- Dashboard 使用 `apiIntegrationRegistry.ts` 标记每个页面的 `connected`、`adapter-ready` 或 `demo-only` 状态，F04–F22 未被伪装为后端已接入。
- 当前 Admin 全量测试为 124/124；API Client 全量测试为 21/21。浏览器验收仍受环境缺少 `libglib-2.0.so.0` 限制，不能据此宣称浏览器验收通过。

## 2026-10-20 前端 API03 浏览器验收收口与 F01–F03 冻结

### 当前真实接入

- **API01**：租户 M 登录、MFA、当前会话、退出、CSRF、会话列表和撤销；平台 P 登录、MFA、平台会话、平台 CSRF 和退出。
- **API02**：组织、成员、邀请、平台租户、域名验证意图和 202 验证 Job。
- **API03**：角色、权限、菜单读取；角色创建/更新；资源授权创建/撤销。
- **API03 支持访问**：申请、审批、独立 S 会话（包含 `GET /api/v1/support-auth/me` 会话恢复）、只读范围适配器及 MAN08 权限边界校验均已完成浏览器人工验收（MAN01–MAN09），状态由 `adapter-ready` 正式更新为 `connected`。

### 当前未接入

- F04–F22 的真实业务 API 仍未接入，包括连接、消息、联系人、活动、模板发布、分析、访客、套餐、文件、API21 业务查询和 API22 服务端订单。
- F21/F22 的页面和本地状态机已完成，但不能视为后端业务闭环。
- WhatsApp 企业消息沙箱尚未实现；F22 是虚构商品支付沙箱，两者不是同一功能。

### 验证与边界

- Admin 全量测试：148/148；API Client：22/22。
- typecheck、lint、生产构建和 git diff --check main 通过；构建保留既有 >500 kB 主包警告。
- 浏览器人工验收记录见 `docs/delivery/API03-LOCAL-MANUAL-TEST.md`，MAN01–MAN09 全部通过。
- 支持访问和 S 会话状态已由 `adapter-ready` 正式更新为 `connected`。

### 下一步

1. F01–F03 正式冻结。
2. 推进 API04（功能目录/业务概览）：先由后端冻结 JSON/OpenAPI 契约并实现接口，再开始前端接入。
3. 在 API04 之前不继续扩展新的前端 Demo 页面，也不实现真实支付、履约、消息发送或企业 WhatsApp 连接。

## 2026-10-20 API04 最小切片落地

### 已接入

- **API04 契约**：新增 `GET /api/v1/dashboard` 与 `GET /api/v1/products`（M 会话 + `tenant.read` 门）。`/dashboard` 在 T10 指标数据源就绪前固定返回 `status=partial`、`metrics=null` 与三类 `SOURCE_NOT_READY` 明细，禁止零填补；`/products` 为固定容量目录，初版 4 个条目全部 `unverified` + `CAPABILITY_UNVERIFIED`（DEC04/DEC12 未核实，不假装支持）。
- **后端**：`Service/app/modules/workspace/`（DTO、目录表、路由）已落地并挂载；OpenAPI 锁工件双跑幂等，`docs/api/OPENAPI-31.json` 补录 2 条路径与 6 个 schema。
- **前端**：`/products` 页由本地演示切换为真实 API04 消费（`ProductsView.vue`），工作台首页显示 partial 数据源状态条（`DashboardView.vue`）；`apiIntegrationRegistry` 中 F04 转正为 `connected`。

### 边界

- F04.01 的真实 KPI/最近会话/排行数据源仍属 T10，依赖 T05/T07/T09 与 DEC05，未解除。
- 目录条目集（4 条）与 `reason_code` 枚举为已批准契约草案的初版实现，后续随对应 API 组接入逐项转正。

### 验证

- Service 集成测试：`tests/integration/workspace/test_workspace_api.py` 4/4 通过（401 门、403 门、partial 白名单、目录白名单）；契约锁测试 4/4 通过，导出双跑幂等。
- Admin 全量 152/152；API Client 全量 24/24；typecheck 通过。

## 2026-10-21 DEC04 批准与 T03 前置修订

### 决策

- **DEC04 已批准（用户，2026-10-21）**：内核 provider 首发路线。Evolution API 为首发 provider，WAHA 为备选适配器，Baileys 不直接引入；provider 适配层保留官方 Cloud API 后续接入位。
- 决策理由：提速与多租户 SaaS 形态——客户自有账号扫码即用，Evolution 每实例独立代理满足多租户风控隔离；接受非官方协议的账号封禁运营风险；具体版本、许可原文、事件合同与扫码收发链路须在 T03 契约冻结前实测核实。

### 文档同步

- `API-CONTRACT.md` §API05：onboarding 返回 `qr_code` data URL（原 `authorization_url`）；重复 POST 复用同一 pending intent 并刷新二维码；配对/恢复排除范围收窄为“面向他人账号”；内核事件合同按实测钉版。
- `CODE-FLOWS.md`/`STATES.md`/`FLOW-WALKTHROUGHS.md`/`EVENTS.md`/`ACCEPTANCE.md`：官方授权措辞改为 provider 内核接入；webhook 源改为已启用 provider；AC05.01 改为自有账号内核扫码接入真实证明。
- `FEATURE-INVENTORY.md`/`traceability.json`/`TASKS.md`：F05 disposition 改为 `kernel_first_provider_adapter_onboarding`；T03 解锁为“DEC04 已批，待契约实测钉版与任务计划”。

### 边界

- 已完成代码（T01/T02/API04）不含官方渠道假设，本次零代码修改。
- 领域模型不变：Evolution instance ↔ business_connections、url/apikey ↔ provider_configs、QR connect ↔ onboarding_intents、webhook ↔ connection_events。
- T04 及后续消息/营销文档中的“官方服务窗口/模板”语义待 T04 按内核实际能力复核，不在本次 T03 范围内改动。

### API05 冻结前审查

- 记录并关闭 6 个阻断项：二维码响应字段、部署级 provider 凭据、webhook 配置方法、耐久 Inbox、权限/菜单 seed、OAuth state/nonce 遗留。
- 补齐 202 Job worker、列表游标分页、webhook `X-WA-Webhook-Token` 与 apikey 脱敏、同一 connection 唯一 onboarding intent。
- 证据见 `docs/delivery/DEC04-READINESS-REVIEW.md`；API05 机器契约草案已写入 `OPENAPI-31.json`，随后按用户指示开始第 1 批数据地基。

### T03 第 1 批：连接域数据地基

- rev8 `a1f3c9d7e2b4` 已落地六张表：provider_configs、business_connections、onboarding_intents、connection_assignments、connection_events、connection_event_inbox。
- 同一连接一个待授权意图，二维码只保留代数/时间，不存明文；活跃 provider+号码由生成列唯一索引约束。
- 新增 `connections.read/create/update/revoke` 权限码与 `menu.connections`、`menu.provider-configs`。
- 验证：rev8 结构测试 2/2、身份角色与 API04 回归 38/38、Alembic downgrade→upgrade、`alembic check`、Ruff、mypy 均通过。

### T03 第 2 批：API05 路由骨架与客户端

- 12 条 API05 路径已注册到 FastAPI：provider-configs、connections、onboarding、assignments、check、revoke、archive、capabilities、events、provider webhook。
- M 路由复用现有 `_actor` 和 `_require_permission`；无会话 401、无权限 403，通过权限门后因业务尚未实现返回 501 `FEATURE_NOT_READY`。
- T03 收紧为 M-only；K API key 认证延期到 T05/F08，不再在 T03 OpenAPI 中宣称可用。
- OpenAPI 锁双跑幂等；@wa/api-client 新增 API05 类型与 13 个业务方法。
- 验证：Service 全量 504 passed、覆盖率 96%；API05 骨架 4/4、契约锁 4/4、API Client 25/25；Ruff、mypy、admin typecheck、锁工件双跑幂等通过。

### T03 第 3 批：Evolution 连接与前端接入

- Evolution v2.3.7 adapter 已实现：会话创建、webhook 配置、二维码读取、状态查询、撤销、webhook token 校验和事件脱敏。
- API05 provider-config 与 connection CRUD、onboarding 二维码复用、webhook 耐久 Inbox/去重、状态迁移、组织分配、check/revoke/archive、capabilities/events 和 worker 已落地。
- K 身份继续延期 T05；T03 全部 API 为 M-only。
- `ProviderConfigsView` 与 `ConnectionsView` 已消费真实 API，二维码直接显示 data URL；F05 保持 `adapter-ready`，真实浏览器扫码与 AC05 验收后再转 `connected`。
- Service 全量 514 passed（总覆盖率 94%）；连接域与 adapter 16/16；Admin 154/154；API Client 25/25；typecheck/lint/build 通过。
- 真实端口 smoke 发现并修复迟到 `connection.update=close` 将 `revoked` 回退为 `degraded` 的并发问题；新增终态不可回退回归，连接域现为 17/17。

### T03-A 运行时收口

- 新增 `infra/t03/compose.yml`，统一启动 API05 后端 `wa-api-t03-test` 和常驻 worker `wa-api-t03-worker-test`。
- 后端与 worker 同时连接 `infra_default` 和 `evolution-smoke-net`；`make t03-up` / `make t03-down` 可启停。
- 真实运行验证：provider 201、connection 201、onboarding 201 且二维码存在、revoke 202 后 worker 自动转 succeeded/revoked、archive 200；check 202 后 worker 自动 succeeded 并进入 verifying。

### T03-B 浏览器验收与 F05 转正

- 用户在 `/connections` 使用真实 WhatsApp 扫码，Evolution 实例 `wa-f254…` 进入 open，连接转 active，号码 `+8613377044921`。
- 页面完成能力查看（messaging=unverified）、组织 Support Team 分配、健康检查 Job、撤销和归档。
- worker 自动完成 connection_check 与 connection_revoke，最终状态 archived；事件包含 provider_open、admin_revoke、provider_logout、admin_archive。
- 浏览器验收期间修复 active 后重复 onboarding 仍返回 pending、二维码轮询不停的问题。
- F05 在注册表、矩阵和页面横幅中正式转 `connected`。

### T04-A 契约与计划

- API06 F06.01 冻结为 M-only：会话列表/详情/ensure、消息历史、归档/关注、分配和本人已读。
- `OPENAPI-31.json` 新增 6 条路径与 6 个 schema，当前总计 70 条路径；引用与 OpenAPI 解析通过。
- rev9 计划已落盘：contacts、contact_identities、conversations、conversation_assignments、conversation_reads、messages，包含入站 `messages.upsert` 归一化、并发 ensure、幂等去重和前端页面任务。
- 2026-10-22 设计修正：补充 contact_identities 承载 `@lid` 与 `@s.whatsapp.net`，新增 `last_message_seq`/`last_read_seq` 水位，并把入站文本归一化扩展到 `extendedTextMessage.text`。
- F06.02 发送/回执/F06.03 群组与历史能力明确延期，不在 T04-A 实施。

### T04-A 第 1 批：rev9 会话域数据地基

- rev9 `b2d4e6f8a1c3` 创建 contacts、contact_identities、conversations、conversation_assignments、conversation_reads、messages 六张租户表。
- contact_identities 同时承载 LID 与手机号身份；contacts.phone_e164 可为空。会话与成员读取使用 `last_message_seq`、`last_read_seq` 作为单调水位。
- 新增 `messages.read`、`conversations.create/update/assign` 权限与 `menu.conversations`。
- 验证：rev9 结构 2/2、Alembic upgrade→downgrade→upgrade 与 check 通过；Service 全量 518 passed、总覆盖率 94%；Ruff、mypy 通过。

### T04-A 第 2 批：会话与消息读取 API

- 八条 API06 路由已转为真实 M-only 实现，覆盖 ensure、列表/详情、归档/关注、分配、本人已读、消息分页与消息详情。
- ensure 收敛到 tenant+connection+contact 唯一会话并安全处理并发；PATCH/assign 使用 If-Match CAS，跨租户会话、消息和成员不可见。
- 成员已读以 seq 单调水位持久化，未读仅统计 `seq > last_read_seq` 的 inbound 消息；`unread`、归档和关注筛选均走服务端查询。
- 运行时 OpenAPI 与 TypeScript 类型已同步；API06 路由测试 10/10、会话域与契约锁 16/16、Service 全量 528 passed（94%）、API Client 25/25，Ruff/mypy/typecheck/lint 通过。

### T04-A 第 3 批：Evolution 入站归一化

- `messages.upsert` 已接入 Inbox 处理链，支持 `@lid`、`@s.whatsapp.net`、`conversation` 与 `extendedTextMessage.text`。
- 联系人身份跨连接并发按租户身份短锁收敛；消息按 connection 锁、外部消息唯一键和会话 seq 行锁幂等落库。
- 完整事件重放与新时间戳重放均保持单消息；群聊、fromMe 和非文本事件不创建会话/消息。
- 验证：入站测试 7/7、Service 全量 535 passed（总覆盖率 93%），Ruff、mypy 通过。

### T04-A 第 4 批：会话工作台前端接入

- API Client 已增加 API06 会话、消息、归档/关注、分配和已读方法；查询参数、CSRF 与 If-Match 均有传输测试。
- `/conversations` 已使用真实 API 渲染会话与消息，支持分页、筛选、关注/归档、成员分配和展示后本人已读。
- F06 状态最初为 `adapter-ready`；真实 Evolution 入站浏览器验收完成后已转 `connected`。
- 验证：API Client 27/27、Admin 159/159，两包 typecheck/lint 与 Admin build 通过；保留既有 UnoCSS 端口和主包体积 warning。

### T04-A 第 5 批：AC06.01 浏览器验收与 F06.01 转正

- 新 `acme-t04` 逻辑连接绑定当前 open Evolution 实例，webhook 指向 API06 验收 connection；真实 LID 与实时 MSISDN 入站文本均进入当前 webhook，生成身份、会话和 inbound 消息。
- 浏览器 `/conversations` 显示真实 LID 消息；页面展示后本人 read cursor=1。同租户第二成员独立从 unread=1 推进到 0，两名成员各有一条 read 记录。
- 精确重放 webhook 后仍为 1 条 Inbox、1 个会话、1 条消息；另一租户会话列表为空，会话/消息详情 404。
- 用户另一手机随后实时回复“收到消息”，live Evolution webhook 入库成功（trace `e82c25fa…`）；此前另有真实 LID 入库与精确重放覆盖。
- 当前 `m-t03` 角色原缺 `messages.read`，补齐后按请求动态重算权限；刷新页面即可读取新会话。
- F06.01 转 `connected`；F06.02 发送/回执与 F06.03 群组/历史全量保持 planned。

### T04-B F06.02A：M-only 文本回复

- 契约冻结 `GET /conversations/{id}/reply-bases` 与 `POST /conversations/{id}/messages`：仅 M、text、service、inbound_reply；请求闭集拒绝媒体/模板/营销/K/tenant/sender/provider 字段。
- rev10 `c3e5f7a9b2d4` 扩展 messages 发送意图，新增 message_policy_checks、delivery_attempts、message_receipts、quota_buckets、quota_reservations 和 `messages.send` 权限；hash 列使用 ascii_bin，outbound 意图字段与额度状态有数据库约束。
- 发送事务保存 client_message_id+intent_hash、加密收件人快照、声明依据、queued 状态与 1 单位额度预留；同 ID+hash 返回原消息，不同 hash 409。
- 独立 `message_worker` 重验 tenant/成员权限/连接/联系人/依据，写 policy check + attempt 后调用 Evolution sendText；accepted/明确拒绝/unknown 分别推进 consumed/released/reconciliation_required，unknown 不自动重发。
- `SEND_MESSAGE_UPDATE` 与 `MESSAGES_UPDATE` 回执按 external_message_id 关联并单调合并 accepted<delivered<read；早到回执先保存 message_id=null，发送响应后补匹配。
- `/conversations` 已加真实回复依据选择、文本编辑器、发送权限门和状态中文显示；API Client/OpenAPI 锁/TS 类型同步。
- 真实浏览器已发送文本并由 Evolution 返回外部 ID，单一消息、单一 attempt、幂等重放、worker 重启不重发与额度 consumed 均已核对；目标设备随后产生真实 `DELIVERY_ACK → READ`，扁平事件以 `keyId` 正确关联外部消息，页面显示“已读”，目标手机还回复“111”经实时 webhook 入站。F06.02A 转 connected。证据见 `docs/delivery/API06-F0602A-LOCAL-MANUAL-TEST.md`。

### T05-A F08.01A：API key 生命周期与 K 连接读取

- rev11 `d4f6a8b1c3e5` 新增 api_keys、idempotency_records、api_requests，seed `api_keys.read/create/rotate/revoke` 和 `menu.api-keys`；secret 只保存 SHA-256 hash，prefix 全局唯一。
- M 管理员可创建、列表、轮换和撤销严格限定连接范围的 key。创建与轮换要求持久 `Idempotency-Key`，轮换同时要求 `If-Match`；重放只返回元数据，不再暴露 secret。
- K 仅接受无 M/P/S Cookie 的 `X-API-Key`，只开放 `connections.read`；列表和详情在 SQL 分页前应用 `resource_scope.connection_ids`，管理/写信道及其他资源路由统一在鉴权前拒绝。
- `/api-keys` 页面接入 API key 生命周期，一次性 secret 只存在组件内存；F08.01A 转 connected。真实浏览器与 curl 已验证创建、歧义身份 401、范围读取 200、轮换旧 key 401/新 key 200、撤销 401。
- `api_requests` 只记录 key、租户、路由模板、方法、状态、耗时和 trace_id。用量聚合、额度管理、沙箱和 K 会话读取/发送继续延期。
- 复查加固以失败测试复现并发同键创建死锁、轮换版本冲突和 K 500 漏审计；修复后同键并发只收敛到一个 key/一次轮换，未处理 500 也写入 `api_requests`。
- 端点级无权限、缺 CSRF、操作者 scope 上限和轮换 `no-store` 负例补齐；真实浏览器与 curl 回归继续通过。
- 验证：Service 582 passed，line 94.20% / branch 82.72%；rev11 迁移往返、`alembic check`、Ruff、mypy 通过；API Client 29/29，Admin 166/166 且 typecheck/lint/build 通过。证据见 `docs/delivery/API08-T05A-LOCAL-MANUAL-TEST.md`。

### T05-B F08.02A：API 请求记录与观测指标

- rev12 增加 `api_requests` 的 actor/route 时间索引，seed `api_requests.read`、`api_usage.read` 和调用记录菜单。
- `GET /api-requests` 提供租户内倒序明细，支持时间/key/actor/route/method/status 筛选；默认24h、最长90天，cursor 绑定全部规范化筛选。
- `GET /api-usage` 按 actor/route 输出真实请求数、2xx/4xx/5xx/other、成功率、平均/最大耗时；空窗口返回0/null，不补假指标。
- `/api-requests` 页面接入真实明细、汇总、分组切换、cursor 和权限态；F08.02A 转 connected。计费口径、额度、ledger、导出、沙箱和 K 会话能力继续延期。
- 真实验收生成 200/404 两条 K 请求，明细 trace 与 K 响应一致，usage 为1成功/1客户端错误，secret未进入页面，临时key撤销后401。
- 验证：Service 590 passed，line 94.29% / branch 82.80%；rev12迁移往返、`alembic check`、Ruff、mypy通过；API Client 31/31，Admin 171/171且typecheck/lint/build通过。证据见 `docs/delivery/API08-T05B-LOCAL-MANUAL-TEST.md`。

### T05-C：K 会话与消息只读

- API key 支持 `messages.read`，可与 `connections.read` 单独或组合授予；旧 key 不自动升级 scope。
- K 只可 GET 会话列表、会话详情、会话消息历史和消息详情；连接范围在 SQL 分页与详情查询前生效。
- K 会话视图不返回成员未读和负责人 ID，手机号只返回 masked；K 的 `q` 仅匹配联系人显示名，完整/部分手机号和外部 JID 均不能作为枚举 oracle。
- K 未读筛选返回 403；reply-bases、mark-read、assign、ensure、发送和其他写接口继续 401。M 行为不变。
- API key 页面支持多 scope 选择。真实 messages-only key 通过浏览器验收，4 个新 route 自动进入调用记录。
- 验证：Service 598 passed，line 94.41% / branch 83.07%；Ruff/mypy、OpenAPI 双跑、迁移往返、API Client 31/31、Admin 171/171 及 typecheck/lint/build 通过。真实浏览器复验 K 以外部 JID 搜索返回 0 条。证据见 `docs/delivery/API08-T05C-LOCAL-MANUAL-TEST.md`，跨功能影响见 `docs/delivery/IMPACT-REGISTER.md`。

### T06-A1：话术库与草稿插入

- rev13 新增 quick_replies、读写权限和菜单；organization_id 为空表示租户公共，非空仅同组织可见。
- M-only CRUD 具备租户隔离、组织过滤、创建幂等、If-Match CAS 和软停用；详情跨范围统一404。
- `/quick-replies` 接入真实管理 API；`/conversations` 增加话术草稿选择，替换非空草稿需确认且不会发送消息。
- 真实浏览器完成 UI 创建、编辑、停用和草稿插入；消息数保持1→1，无外发副作用。F07.02 转 connected，F07.01/03与F09继续未完成。
- 验证：Service 609 passed，line 94.24% / branch 82.45%；迁移往返、Ruff/mypy、OpenAPI双跑、API Client 32/32、Admin 181/181及typecheck/lint/build通过。证据见 `docs/delivery/API07-T06A1-LOCAL-MANUAL-TEST.md`。

### T06-A1H：话术库加固

- cursor 绑定 tenant、可见组织、q、enabled、请求组织和锚点，筛选变化返回400；管理页支持加载更多，会话页支持服务端搜索。
- quick reply 请求失败不再阻断会话主流程，只显示局部警告。
- 真实浏览器验证首屏100条、加载更多后105条、旧 cursor 改筛选400、服务端搜索命中第101条。

### T06-A2F：关键词规则与本地扫描

- rev14 新增规则/不可变版本/租户 hit 序号/命中/成员 baseline/扫描范围六表，以及四个权限和两个菜单。
- M-only 规则 CRUD 支持创建幂等、If-Match CAS 和软停用；入站与外发文本在消息事务内按当前启用规则生成幂等命中。
- 成员新增基准独立，仅显式“从现在起看新增”推进；正文筛选受 `messages.read` 约束，literal `%`/`_` 不成为 SQL 通配符。
- `keyword_scan` Job 使用最长24小时连续分段、规则版本快照、当前 enabled 过滤、租约/generation、执行前权限重验和服务器时间成功水位；消息按 500 行 keyset 分批，独立 keyword worker 已加入 Compose。
- `/keyword-rules` 和 `/keyword-hits` 已接入真实 API、扫描状态和隐藏页暂停的自动刷新；F09 转 connected，F07.01 保持暂缓。
- 浏览器真实通过历史扫描、v1/v2 规则、显式 baseline、新消息新增、重复扫描去重和停用后拒绝新命中；发现并修复分钟级扫描窗口遗漏与 rev14 downgrade 索引问题。
- REV-015 独立 `gpt-6-sol` 四轮复查共发现并修复 6 项规则版本、gap-fill 和扫描容量问题；rev15 增加扫描游标索引，第四轮无可执行问题。最终验证：F09 31/31、Service 640 passed、line 94.36% / branch 82.76%，迁移往返、Ruff/mypy、API Client 33/33、Admin 190/190 和构建通过。

### 2026-10-25 REV-002/004/014 复查状态（由同日收口记录更新）

- REV-004 已通过：K cursor 绑定连接授权，K DTO 不再返回原始 JID、供应商消息 ID和媒体内部引用；正文只读与四个 GET 保持。
- REV-014 已修复并发/过期幂等、DELETE 重放和字面搜索；首次授予新权限仍缺产品 API 闭环，生产启用待权限 bootstrap 决策。
- REV-002 已修 usage-only 页面并明确尽力观测口径；全租户明细/UUID 可见性及保留清理仍待产品批准和 DEC05。
- 本轮不改变 T04/T05/T06 功能接入状态，不合并 `main`。

### F07.01-A 网站客服管理端

- rev18 新增网站客服会话、消息和成员独立 view 三表，以及读/写/转交权限和菜单。
- M-only API 实现 claim/transfer/wait/resolve/close、消息幂等、本人 read/hide；A 阶段 publication_id 可空且不开放公开访客入口。
- `/customer-service` 已由演示页替换为真实管理页，F07.01-A 注册表转 connected。
- 真实 Chrome 双客服验收：A 接手/已读/隐藏/回复/转交，B 独立未读仍为 1；B 完成等待/解决/关闭。
- 验证：web-support+contract tests 9 passed，API Client 34 passed，Admin 195 passed，typecheck/lint/build 通过；OpenAPI lock 哈希 `4c3a6b77…8164cd`。
- F07.01-B 公开访客入口/邀请与 publication 绑定、F07.03 翻译继续未完成。

### 2026-10-25 REV-002/014 与 DEC05 收口

- REV-014 采用受控部署 bootstrap：只对现有租户角色追加已存在权限，先完整校验后原子写入；实际变化递增成员 `authz_version` 并写 system actor 平台审计，重复执行保持幂等。
- REV-002 冻结权限分层：`api_requests.read` 可看租户内明细及内部 UUID/trace；仅 `api_usage.read` 时默认且只允许 route 聚合，不显示身份筛选；观测不承担完整审计或计费事实。
- DEC05 已批准分域保留、单区域显式选择、每日备份保留 30 天及 RPO/RTO 目标。rev16 与清理 CLI 已实现 `api_requests` 90 天物理清理；其他域只冻结策略，仍需逐域实现。
- REV-002、REV-014、REV-005 已转 passed；REV-005 百万行本地代表性容量证据见 `docs/delivery/REV005-API-REQUEST-CAPACITY-REVIEW.md`。已审核功能已合入并推送 `main`=`58ae02d`；OPS-001 仍等待生产部署地区、机器规格、慢查询采集、备份和恢复演练。

### 2026-10-28 F21.03-A 隐私请求复核与 pending Job 事务

- rev33 `c8d3e0f2a501` 新增 `privacy_requests`、decision shape CHECK、
  requester/decider/Job 复合外键、唯一 Job 关联和列表索引。
- 新增 `privacy.review` / `privacy.approve`；创建使用持久幂等键并始终
  pending/零 Job；不同审批人在 If-Match 下行锁批准并同事务创建一个
  pending `privacy_export/erase` Job；驳回保存原因且零 Job。
- Contact-only 范围、self-approval 403、stale 409、跨租户 404、
  reader/restricted 403 和 create/approve/reject 审计已实现。
- `/privacy`、API Client、OpenAPI 和生成类型同步。真实 Chrome 完成申请、
  他人批准、驳回、Job 展示和全部权限/租户边界验证，F21.03-A 转 connected。
- Service **970 passed**，line **93.03%** / branch **80.36%**；API Client
  **50 passed**、Admin **257 passed**、`pnpm check`、Ruff、mypy 160 文件、
  Alembic head/check 和 OpenAPI 双跑通过。
- F21.03 实际导出/擦除执行、worker、visitor/site identity、平台请求、
  缓存/对象/备份处理和恢复演练仍未完成；REV-032 独立复查 pending，不合并
  `main`。

### 2026-10-28 F21.03-B1 Contact 隐私导出执行

- rev34 `d9e4f1a2b603` 扩展 `export_jobs.dataset=privacy_contact` 并回填
  既有 approved export；批准导出同事务创建 privacy Job 和 ExportJob。
- 独立 privacy worker 生成 `contact-privacy-export-v1` JSON，包含 Contact、
  identities、同意、会话、文本和关键词命中；排除附件字节、其他租户、
  内部负责人/已读、秘密、审计和备份。
- 报告上限 1,000 会话、10,000 消息、10,000 命中、10 MiB；结果 File 24h
  到期并纳入 retention。通用 `/files` 隐藏隐私导出产物。
- requester/approver 可获取 60 秒同 M session ticket；其他 reviewer、
  新会话和跨租户拒绝。`/privacy`、API Client 和 OpenAPI 已同步状态/下载。
- 真实 Chrome 下载 2,692-byte JSON，2 条消息/1 个命中，其他租户 secret
  缺席。F21.03-B1 转 connected。
- 最终 Service 全量 992 passed，line 93.02% / branch 80.22%；OpenAPI
  双跑、API Client 51、Admin 259、Ruff、mypy、Alembic 和 Compose 通过。
- Contact erase、附件字节、visitor/site identity、平台请求、缓存/对象/
  备份处理和恢复演练仍未完成；独立复查 pending，不合并 `main`。

### 2026-10-28 F21.03-B2 Contact 隐私擦除执行

- rev35 新增 erase receipt/file task，冻结 preflight、File、database 和
  succeeded/failed 证据；succeeded receipt 存在时拒绝 downgrade。
- 独立 `privacy_erase_worker` 删除 identities、同意、会话、文本消息、消息
  子记录和关键词；Import 行与匹配 Inbox payload 脱敏；Contact 保留无 PII
  tombstone。
- privacy/contact/Import 派生 File 字节先删除并撤销 ticket；非主体 File、
  Inbox、审计、Job、额度和金额事实保留。
- `/privacy`、API Client 和 OpenAPI 接入只读 erase 状态/计数/远端副本提示，
  无 retry/cancel/download。
- 真实 Chrome + MySQL：2 Files 删除、主体 404、reason/Import/Inbox 脱敏、
  跨租户 404、非主体保留；F21.03-B2 转 connected。
- Service 完整 1012 passed，最终 coverage line 92.87% / branch 80.07%；
  API Client 52、Admin 260、OpenAPI 双跑、Ruff、mypy、Alembic 和 Compose
  通过。Provider/备份改写/visitor/site identity/恢复演练仍未完成，
  REV-034 技术复查已 passed 2026-11-01；原实现与修复已合并并推送（`c6389ac`）。

### 2026-11-03 F21.02 人工 unknown 消息补账

- rev42 新增不可变人工补账记录和 `messages.reconcile`；M-only 命令仅处理
  同租户 outbound text unknown 且存在 reconciliation_required 预留的消息。
- accepted/delivered/read consume、failed release；消息、额度、记录、审计和
  幂等同事务，K 不暴露资格字段，网页不开放通用修改/物理删除/批量补账。
- OpenAPI、生成 Client、Conversations UI 和真实 Chrome/MySQL 验收已完成。
  验收确认 version 1→2、消费 1、审计/记录/幂等各 1、跨租户零写入，
  provider 调用和重发控件均为 0。
- 最终 CI 隔离 MySQL 全量后端 1330 passed，line 92.89% / branch 80.94%；
  Client 57、ConversationsView 17、全 workspace build、Ruff/mypy/Alembic
  往返和 JSON/diff 门禁通过（run 41621249551）。
- F21.02 人工补账 connected；历史的 REV-048 pending / 未合并已被实际状态取代：窄范围复审 PASS，修复由 PR #12（`9ffd8ae`）合入 `main`。完整 AC21.02、provider 远端删除和备份回写仍未关闭。

### 2026-11-03 F21 Wave-2 累计集成

- `integration/f21-wave2` 合并 H1C、F21.01-E/F 与人工 unknown 补账，
  形成 rev40 → rev41 → rev42 单迁移 head；本节记录当时的集成分支验收。
- 独立审查首轮发现 3 Important / 2 Minor，均为组合后才暴露的问题：
  运行日志预算旧值优先、online members 缺少 authz_version、Platform Job
  runtime OpenAPI 缺命令头、对话框错误和手写路径计数；全部修复后复评
  0 Critical / 0 Important / 0 Minor。
- CI 全量后端 1408 passed / line 92.79% / branch 80.77%；Admin 318、
  API Client 59、frontend 2m52s、全 workspace lint/typecheck/test/build
  通过。代码 HEAD 为 run 41642739119，最终 docs HEAD 为 run 41648824369。
- 真实 Chrome/MySQL 组合验证 `/platform-jobs`、`/runtime-logs`、
  `/members` 和 `/conversations`；通用 Job create/physical delete 保持 405，
  人工补账保持零 provider 调用与 tenant-B 零写入。
- REV-049 独立复核通过；`dc2c0d6` 及两次验收 CI 对应提交均已入 `main`。

### T04-B F06.02B：M-only 入站图片与文档

- 可信 Evolution `imageMessage`/`documentMessage` 创建 `kind=media` 消息、caption 和一对一 `message_attachments`；重放不重复。
- `message_media_worker` 按同 tenant/connection 的精确 `external_message_id` 调用 Evolution 媒体读取；解码前限长，真实字节上限 10 MiB。
- JPEG/PNG/WebP/PDF/TXT/DOC(X)/XLS(X)/PPT(X) 需声明/探测 MIME 一致；字节进入私有 quarantine，ClamAV clean 后才 ready。
- `files.purpose=message_attachment` 只允许系统创建人，不在通用 `/files` 列表、详情、票据、删除中暴露；Contact 隐私擦除继续可清字节。
- M `MessageView.attachment` 返回安全元数据；`POST /messages/{id}/attachment-tickets` 返回 60 秒同会话票据，图片 inline、文档下载；K 无附件字段。
- 消息工作台新增附件状态、图片、文档、扫描拒绝和失败展示；不提供 provider URL、公开链接或重发按钮。
- GPT 两轮发现的问题已修复，最终窄范围复审批准 `3eaf08b` 进入后续合并审查且无剩余阻断项。最终全量 1345 passed。
- F06.02B 本地真实 MySQL/ClamAV 与 UI 实现完成，真实 Evolution/Chrome 外部 smoke 为 `not_run`，不标 connected；也不表示媒体外发/模板/营销/K 发送/群组完成。
- 真实浏览器已发送文本并由 Evolution 返回外部 ID，单一消息、单一 attempt、幂等重放、worker 重启不重发与额度 consumed 均已核对；目标设备随后产生真实 `DELIVERY_ACK → READ`，扁平事件以 `keyId` 正确关联外部消息，页面显示“已读”，目标手机还回复“111”经实时 webhook 入站。F06.02A 转 connected。证据见 `docs/delivery/API06-F0602A-LOCAL-MANUAL-TEST.md`。


### 2026-11-27 `clean_tables` 动态清库验收（`939ece3` → `main@2f2dc8f`）

`clean_tables` 动态清库换掉了所有 integration 用例的清库夹具，是当晚风险最高的改动。以下为已核对的验收声明，数字原样摘自已固定到可复核树的回执，未在本文件重跑。

| 项 | 树 | 结果 |
| --- | --- | --- |
| `privacy` + `conversations` | `e1ec368`（与落地树代码面 0 行差） | 284 passed / exit 0 / 368.88s，四行 `[clean_tables]` 全 `[]`，nodeid 集合双向差 0 |
| `retention` | `da7b21ce`（落地树） | 9 passed / exit 0 / 18.55s，四行全 `[]`，xml tests=9/failed=0/error=0/skipped=0 |
| `contracts` | 树 `f912f48`（`main@4c50e5b`；与现行 main 代码面 0 行差） | 103 passed / exit 0 / 19.72s，`tests=103 / failures=0 / errors=0 / skipped=0`，**只证未被连带打坏，不代表清表逻辑**；旧 102 作废、不能往上加（`5b367eb` 新增 `test_d10_message_error_code_contract.py` 贡献 3 条）；本目录不出「起始多出表」行、只出结束态两行属正常（不用根 `clean_tables` 夹具） |
| 失败轮次 hook | `939ece3` | 1 failed / 7 passed，四行照打（证明失败时收尾复查不被跳过） |
| 其余 integration 目录（25 个目录全集） | 多棵树：`307f45d` / `e1ec368` / `da7b21ce` / `f912f48`（每轮自建专库） | **25/25 目录已跑完，合计 1880 tests、全部 exit 0、四行 `[clean_tables]` 全 `[]`**（含本表前三行的数）；这是「代码面相同」的结论，不是同一棵树重跑，见口径 6 |

口径：

1. **「按已跑集合，main 无已知失败」不等于全绿**：25/25 个 integration 目录都有实测，但这些数来自**不同的树**（见口径 6）；外部 provider、远端 CI、双覆盖率仍是 `not_run`。
2. `[clean_tables]` 四行的判据：`起始多出表` / `结束态多出表` / `结束态缺失表` 任一非空，或出现 `结束态复查=SKIPPED`，即记「不可验收」——用例全绿也不行。
3. 同一主题多次运行，xml 文件名必须带树号：今晚 `/var/tmp/be-ct7k2-retT.xml` 被覆盖过一次，前一份在 `f79bae3` 上的结果因此只剩口述、不可复核。
4. **引用四行必须同时记该轮加载的夹具版本**：回执要写清 `Service/tests/conftest.py` 的 blob；它不等于 `9eede357…`（main 版）时，四行一律标「夹具非 main 版、**不可作验收证据**」。
5. **共享检出不跑 `-n`**：命令行里出现 `-n` / `--dist` 就不许在共享检出执行，`-n` 只在独立 worktree 里，建库/清库都放外部 runner；任何 `-n` 跑法结束后，库残留必须按**不假设前缀**的方式查——`SELECT schema_name FROM information_schema.schemata WHERE schema_name LIKE '%!_test' ESCAPE '!'`（显式指定转义符；或全枚举后按 `endswith('_test')` 过滤）结果必为空，非空即该轮不可验收——**不要用 `LIKE '%\_test'`**：`\_` 的转义依赖 `sql_mode` 未含 `NO_BACKSLASH_ESCAPES`，该模式一旦打开（会话级或全局）同一句就静默返回空，与本条要防的假空是同一形态；2026-11-27 本机实测：默认模式两种写法都返回 3 个库，`SET SESSION sql_mode=CONCAT(@@sql_mode,',NO_BACKSLASH_ESCAPES')` 后 `\_` 变 `[]`、`ESCAPE '!'` 仍返回 3 个；只查 `wa_xdist_%`、`wa_%test` 这类固定前缀**不算**，它只能证明「该前缀下没有」。2026-11-27 实测反例：一轮 `-n 2` 的库名是 `xvconv_1795783345_test` 及其 `_gw0_test` / `_gw1_test`，按 `wa_%test` 查返回 `[]`，实际三个库都在。2026-11-27 20:00–20:20 共享检出的 `conftest.py` 被反复改成未定稿的 xdist WIP（至少 `35bfd5b5` / `39ca058` / `3a39acc` 三种 blob），**那段时间在共享检出跑出的四行不作证据**。实测补充：能否跑 `-n` 取决于**那棵树自己的 `.venv`** 能否 `import xdist`，既不只看 `pyproject`，也不看别处的 `.venv`。**行为已变（`f9150f5` + `c6b6899` 之后）**：任何 `-n ≥ 1`（含 `-n 1`；`-n 0` 是进程内跑、`numprocesses=0`，不进该分支，四行照常）在 controller 侧不再打四行，而是打**一行** `[clean_tables] SKIPPED (xdist controller)`（判据 `Service/tests/conftest.py:130`，触发条件是 `numprocesses >= 1` 且 controller 侧 `_CLEAN_TABLES is None`；串行 `numprocesses is None` 不进该分支、不受影响）。因此**四行缺失不再等于「跑过且干净」**——见到这一行按「不可验收」记，不得把「没有四行」读成「没有残留」。
6. **25/25 是「代码面相同」的结论，不是在同一棵树上重跑**：各目录分别绑 `307f45d` / `e1ec368` / `da7b21ce` / `f912f48`；据 `4cd6019 → 现行 main` 在 `Service/app`、`migrations`、`contracts`、`packages`、`vue/admin/src` 上 **0 行差异**，推得这些结果对现行 main 的代码面成立。**要当正式验收，需挑一遍在同一棵树上重跑。** 两处如实记录：① `developer` 的 pytest 段完整（59 passed / exit 0），但脚本收尾的 DROP 被 SIGTERM 打断、`PYTEST_EXIT=` 那行缺失——**没有补写**，只在日志尾加 `[operator-note]` 记打断点并核实库已不存在（补写等于伪造证据）；② `platform_jobs` 前三次分别在约 11 / 28 / 58 条被杀，**中间态未计入任何计数**，第四次才跑成。

本条只落验收声明，不改变任何 DEC/T/AC 状态。
