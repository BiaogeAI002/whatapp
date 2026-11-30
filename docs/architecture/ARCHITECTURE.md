# 架构与代码边界

版本：0.3.0-draft。统一平台候选，依赖 DEC01/DEC02/DEC03。T01 工程骨架与 T02-P1 tenant-M 身份基础已验收；T02 P2-P5 和其他路径仍为拟建。

## 1. 候选结构

```mermaid
flowchart LR
  Admin[管理端] --> API[业务 API]
  Agent[代理端] --> API
  Public[公开 H5 / PC] --> PublicAPI[受限公开 API]
  API --> Domain[权限上下文与领域服务]
  PublicAPI --> Domain
  Domain --> DB[(业务数据库 / Inbox / Outbox)]
  DB --> Worker[异步任务]
  Worker --> Provider[正规企业提供商]
  Provider --> Webhook[验签 / 持久化]
  Webhook --> DB
  DB --> Realtime[鉴权实时通知]
  Realtime --> Admin
  Realtime --> Agent
  Realtime --> Public
```

建议模块化单体而非立即拆微服务。管理/代理共用业务模块，不复制权限和消息规则；公开 API 与管理 API 分 origin、Cookie 和权限域。Redis 用于队列/缓存/在线状态，不作为消息或账单唯一事实库。

## 2. 模块合同

| 模块 | 负责 | 输入 / 输出 | 禁止越界 |
| --- | --- | --- | --- |
| identity / tenancy | 身份、会话、租户状态 | 会话凭证 -> `ActorContext` | 不凭用户传入 tenant_id 建上下文 |
| authorization | 动作、权益、组织、资源交集 | ActorContext+action+resource -> allow/deny | 不让 UI 决定权限 |
| connections | 企业接入、分配、能力和状态 | 已验证授权结果 -> 企业连接 | 不处理消费者设备绑定 |
| messaging | 对话、消息、回执、发送意图 | SendRequest -> Message+Outbox | 不在 HTTP 事务内等待长时外部发送 |
| contacts / campaigns | 联系人合法依据、受众、计划、额度 | 导入/活动 -> 作业/发送意图 | 不直接绕过 messaging 调上游 |
| customer_service | 网站咨询、客服分配、话术/翻译 | 访客消息/操作 -> 站内对话 | 不把网站聊天当 WhatsApp 发送 |
| templates / publications | 审核/版本/安装/配置/发布 | 合法包+配置 -> 不可变快照 | 不执行任意上传脚本 |
| visitors / analytics | 同意范围内心跳、事件和聚合 | 有效公开会话事件 -> 指标 | 不读取表单、密码、验证码 |
| usage | 配额预留/释放/使用账单 | 计量事件 -> 不可变流水 | 不在客户端扣次数，不重算旧价格 |
| settings / files / operations | 安全配置、资源、任务、审计、恢复 | 经权限验证的命令 -> 版本/状态 | 不回显 secret，不任意执行管理命令 |
| provider adapter | 外部请求和事件规范化 | 最小已授权配置 -> 规范化结果 | 不选择 tenant、不自行改权限或计费 |

## 3. 跨层对象

`ActorContext` 是有判别字段的联合类型：scope=platform 时 actor_type=platform_member/system、platform_membership_id（人类必填）、authz_version、request_id，无 tenant_id；scope=tenant 时 actor_type=member/api_key/support/visitor_tab/system、tenant_id、subject_id、authz_version、resource_scope、request_id，并按类型补 membership_id/api_key_id/support_session_id/visitor_tab_id。各类身份只能通过对应会话、key、grant 或服务身份构造，不以 null tenant 代表全权。

平台身份依 platform_memberships/platform_roles/platform_sessions，不依赖任何租户存在；首次 P 初始化必须经运维批准，公开接口不可自提升。S 从 P+tenant grant 派生独立只读支持会话，不冒充 M；M/S 不能调用 P API。统一使用 authz_version，不再混用 role_version。

`ProviderResult`：outcome（accepted/rejected/unknown）、external_message_id（可空）、error_code（可空）、retry_after_seconds（可空）。外部网络超时不是 rejected。

`JobContext`：scope（platform/tenant）、job_id、tenant_id（仅 tenant）、initiator_type、initiator_id、resource_type、resource_id、attempt、lease_until、lease_generation、expected_resource_version、trace_id。处理前核对数据库最新状态，不仅信任队列 payload。全局模板/平台事务使用 platform_job_runs/platform_outbox_events，不伪造系统租户。

`SendIntent` 持久于 outbound messages：purpose、initiator_type/id、business_basis_type/id、policy_version、recipient_snapshot_ciphertext、content/template_version/locale、intent_hash。worker 只凭 message_id 重建意图后复核当前身份、退订和官方窗口；业务主体权限与后台执行服务身份分别校验，不自动换管理员发送。

这些是拟建领域 DTO，编程语言由 DEC02 决定；字段含义不能随语言变化。

## 4. 代码组织基线

Python 路线固定使用：`Service/app/core/`、`Service/app/modules/<domain>/`、`Service/app/integrations/`、`Service/app/workers/`；前端 `vue/admin/`、`vue/daili/`、`vue/moban/vuedemo/`；共享 `packages/api-client/`、`packages/features/`、`packages/ui/`。

每领域按需要建立 `api.py`（HTTP）、`schemas.py`（DTO）、`models.py`（表定义）、`repository.py`（带租户查询）和 `services/<use_case>.py`（规则/事务）；`service.py` 只作为稳定 facade。不强制为小模块创建全部空层。完整目录职责、拆分阈值、测试分层和前端约定见 [PROJECT-STRUCTURE](PROJECT-STRUCTURE.md)。

详细调用链见 [CODE-FLOWS](CODE-FLOWS.md)。实体定义见 [DATA-MODEL](DATA-MODEL.md)，状态以 [STATES](STATES.md) 为准。

## 5. 一致性与可运维性

请求完成数据库事务才返回已创建/已排队。业务变更与 Outbox 同事务；入站事件验签后先持久化 Inbox，再应答成功。下游消费者至少一次，使用幂等/唯一键去重。外部结果不确定时进入核对，不宣称端到端 exactly-once。

配置秘密使用受控 secret store 引用；配置读取 API 永不返秘密，API key 创建/MFA 绑定只有明确一次展示例外。媒体/导出使用 download_tickets + 鉴权流式网关：必须同 M/S 会话，重验当前权限且不重定向到对象存储 bearer URL；公开发布素材另经审核。

本地私聊键为 tenant+connection+contact，首条发送前 external_chat_id 可为空；官方事件补齐可信外部 ID。首次消息和营销 worker 共用 ensure_conversation + message policy，建空线程不打开官方服务窗口。

访客以短期必要 resume Cookie 复用本站 session，各 tab 有独立 V；分析身份使用仅同意后才设置的独立 Cookie。tab 心跳汇总在线，PV 通过耐久 page_view 统计，UV 只在同意及可计算保留窗内去重；不使用设备指纹填补跨 tab 限制。F07.01-B 最小闭环按 API07 只发 Bearer V、不设 Cookie；Cookie 复用、心跳与分析身份属 T09/T10。

对管理 API、worker、socket、统计和文件访问使用同一授权库；停用/角色变化发失效事件。审计写入与高风险业务变更在同一事务或可靠 Outbox 中，失败不得静默丢失。

## 6. 上线门槛

独立产品仓库、锁定依赖、真实供应商能力验证、四环境配置隔离、迁移回滚、TLS（含反代 scheme 透传约定：uvicorn `--proxy-headers` + trusted hosts，否则 Origin 校验会 fail-closed 拒绝全部写请求）、私有 DB/Redis、备份/恢复、用量对账、供应商故障演练；会话 Cookie 上线时切换 `__Host-` 前缀（锁定 path/domain，防子域注入）。当前仅设计，不创建这些服务；可用性、RPO/RTO、保留期先经 DEC05 确认。

## 7. 决策记录（ADR）

边界类决定用 ADR 记录，不改变已冻结契约与运行时；实现仍按批准范围与验收证据单独推进。见 [ADR：OpenAPI 声明与 TypeScript 客户端的表达边界](ADR-OPENAPI-TYPESCRIPT-EXPRESSIVENESS.md)：本批不收窄客户端类型、不改线上 DTO；出现明确调用方需求时优先局部运行时校验，必要时辅以窄类型。
