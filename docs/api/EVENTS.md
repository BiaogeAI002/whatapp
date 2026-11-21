# 实时、Webhook 与异步事件契约

版本：0.3.0-draft。自有业务事件，不代表当前服务存在。状态枚举见 [STATES](../architecture/STATES.md)。

## 1. 事件包

内部持久事件必填：event_id:UUID、schema_version=1、scope:platform/tenant、event_type:string、resource_id:UUID、resource_version:integer、occurred_at:RFC3339、trace_id:UUID、data:白名单对象。tenant scope 必须 tenant_id，platform scope 禁止伪造 tenant_id，使用 platform_outbox_events。data 不含密码/配对码/长期 key/secret_ref/未过滤 provider payload。

对管理客户端推送删除内部 tenant 路由字段，按权限最小化 data；公开访客只允许自己会话事件，不包含成员隐私、企业资源或统计后台数据。

```json
{
  "event_id": "00000000-0000-4000-8000-000000000101",
  "schema_version": 1,
  "scope": "tenant",
  "event_type": "message.status_changed",
  "resource_id": "00000000-0000-4000-8000-000000000102",
  "resource_version": 3,
  "occurred_at": "2026-09-14T10:00:00Z",
  "trace_id": "00000000-0000-4000-8000-000000000103",
  "data": {"status": "delivered", "conversation_id": "00000000-0000-4000-8000-000000000104"}
}
```

示例全为虚构 ID，不指向截图账户。schema_version 破坏性变化需新版本，不能重用旧 event_type 偷换字段。

## 2. 事件目录

| event_type | 产生者 / 接收者 | data 必填 | 约束 |
| --- | --- | --- | --- |
| `auth.revoked` | identity -> 管理 socket/worker | session_id、reason_code | 只投递本人/授权安全端；旧会话失效 |
| `permissions.changed` | permissions -> 授权缓存/用户端 | membership_id、authz_version | 后续动作重验，不传整租户权限表 |
| `connection.status_changed` | connections -> 获授权管理端 | connection_id、status(SM03) | 不含 secret/完整外部响应 |
| `conversation.updated` | messaging -> 对话订阅者 | conversation_id、changed_fields[] | 消费者重查授权 DTO |
| `message.created` | messaging -> 对话订阅者 | message_id、conversation_id | 默认只 ID，正文需 messages.read 获取 |
| `message.status_changed` | receipt worker -> 对话订阅者 | message_id、conversation_id、status(SM04) | resource_version 不回退，事件可重复 |
| `campaign.progress` | campaign worker -> 活动管理者 | campaign_id、counts | counts 区分 accepted/delivered/unknown |
| `keyword.hit` | keyword worker -> 规则管理者 | hit_id、rule_id、message_id | 消息权限不因能看规则自动放开 |
| `publication.changed` | publications -> CDN/公开入口 | publication_id、status(SM09)、snapshot_hash | 不推送私有配置到访客 |
| `visitor.presence_changed` | visitors -> 授权管理端 | visitor_session_id、presence(SM10)、last_seen_at | 不广播到其他访客 |
| `visitor.privacy_changed` | visitors -> 关联 session 的所有 tab | analysis_consent(SM10.analysis)、consent_version | 撤回立即停采；旧版本延迟事件拒绝；不暴露 anonymous_id |
| `visitor.message_created` | 客服 -> 对应访客/客服 | conversation_id、message_id | 访客 token 与对话严格匹配 |
| `service.invited` | 客服 -> 单个访客 | invitation_id、expires_at | 用户自主接受；不可远控 |
| `job.updated` | workers -> 任务发起者/管理者 | job_id、status(SM12)、processed、failed | terminal 也能 REST 查询 |
| `quota.changed` | usage -> 授权管理员 | metric、remaining、period_end | 不包含他人账单/密钥 |
| `demo_order.updated` | 沙箱 -> 单个订单持有者 | order_id、status(SM13)、sandbox=true | order token 绑定；生产禁用模拟执行 |

## 3. WebSocket

管理路径 `/ws/manage`；公开路径 `/ws/visitor`。API21 的 POST `/socket-tickets`（M/S）与 POST `/public/socket-tickets`（V）创建 socket_tickets；管理 Cookie 或一次 ticket 认证，公开仅一次 ticket，禁止长期 key 放 query。ticket 60 秒单次，绑定父会话/grant/tab 和 audience；父会话撤销也让尚未使用 ticket 失效。P 的平台任务使用 REST 查询，不借 manage 订阅任意租户。

命令候选：subscribe {resource_type,resource_id,last_event_id?}、unsubscribe {resource_type,resource_id}、ping {client_time}；只允许事件目录对应类型，禁止订阅任意 tenant channel。订阅和每次状态变更都校验当前授权版本，撤销会话后断开。

服务器发 acknowledged {subscription_id}、event、pong、resync_required {reason}、error {code,trace_id}。限制单帧 64 KiB、每连接 50 个订阅候选，超限拒绝；消息发送走 REST 持久链路，不在 socket 内另建绕过授权的发送通道。

持久消费采用至少一次处理，在线 socket 是可丢失的提示通道，不宣称“至少一次必达”。last_event_id 在有界重放窗口内可补拉，过期发 resync_required，客户端通过 REST 重建。客户端按 event_id 去重，状态快照可忽略较小 resource_version，但消息新增、不同命中 ID 不能仅因 conversation version 较小就丢弃；服务端重放仍过滤当前权限。

## 4. Provider Webhook

路径候选 `/webhooks/provider/{connection_id}`，与 `/api/v1` 业务路径分开。DEC04 内核首发：事件源为已启用 provider（Evolution 首发、WAHA 备选）的 webhook；验签使用 provider 配置的 apikey/签名方案，事件结构必须按实测版本在 T03 契约冻结时钉住，不在本轮编造。

处理顺序：大小/速率限制 -> 原始 body 验签 -> 检查可信来源与目标企业连接 -> 提取提供商事件唯一键 -> 耐久 Inbox -> 返回 provider 要求的成功应答 -> 异步规范化 -> 业务事务/Outbox。

数据库不可写不得先返回成功。合法重复回调安全确认但不再处理；错误签名拒绝并审计脱敏元数据；未知连接不信任 body tenant_id。规范化失败保留受保护事件进入失败队列，不能丢弃后伪造成功消息。

## 5. Worker 与调度

job payload 仅 scope/job_id/tenant_id（tenant scope）/resource_type/resource_id/initiator_type/initiator_id/expected_resource_version/trace_id；名称与 JobContext、job_runs 对齐。平台任务读取 platform_job_runs，租户任务读取 job_runs；不能因 user_id 相同就把 P 当 M。发送任务以 message_id 重建持久 SendIntent，并重新检查 purpose/basis/当前主体权限/同意/窗口，逐次记录 message_policy_checks。

F21.02-G 的 connection check/revoke worker 在 provider 调用前先提交 Job
claim：`running`、`attempt+1`、`lease_until=now+60s`、
`lease_generation+1`，并重新核对原发起成员和当前权限。provider 调用不占用
数据库事务；结果只允许由相同 generation 提交。check 最多尝试五次并可安全
重试暂态读失败。revoke 除明确 2xx 或 4xx 外，网络/5xx/无效响应以及过期
running 均落 `failed/EXTERNAL_RESULT_UNKNOWN`，后续 worker 不得再次调用
logout。该契约不增加新事件、接口或平台 Job。

明确暂态失败：最多 5 次候选，指数退避和上游 Retry-After；外部明确未接受才从 submitting -> retry_wait -> queued，unknown 不自动 retry。作业租约建议 60 秒且长作业续租；失去租约禁止旧 generation 新发请求，但已经取得的可信结果仍交由状态合并器记录，不能丢弃证据后再次发送。

回执早于 HTTP 结果时，先入 Inbox/message_receipts。F21.02-E 只接受同
tenant+connection 的精确 external message ID，或合法 UUID 且精确匹配
outbound client_message_id 的 correlation；禁止靠号码/正文/时间猜测。可信
回执允许 submitting -> delivered/read/failed，并封口当前 attempt。暂无法
匹配时 message_id=null。stale submitting 超过 120 秒由独立
message_reconciliation_worker 收为 unknown/worker_lease_lost，reservation
转 reconciliation_required 且 bucket reserved 保持。之后
accepted/delivered/read 结算 consumed，confirmed failed 结算 released；晚到
failure 不能覆盖已 delivered/read，也不重复释放额度。unknown 永不回到正常
派发队列。

任务类别：message_delivery、provider_sync、contact_import、campaign_dispatch、keyword_scan、translation、template_validation、analytics_aggregate、data_export、file_scan、privacy_export、privacy_erase、notification、billing_aggregate、egress_check、demo_payment。`campaign_dispatch` 在 Campaign pause 时进入 retrying/`CAMPAIGN_PAUSED`；resume 保留同一 Job，同时刷新 generation 和 Campaign expected version、清除暂停错误并重新排队。每个 worker-owned Campaign 变更都锁定 Campaign+Job，比较 generation 与 expected/current version，再同事务递增 Campaign.version 并刷新 expected_resource_version；陈旧 generation/version 不得写。Campaign cancel 走 `/campaigns/{id}/cancel`，不进入通用 `/jobs/{id}/cancel`，终结不得留下陈旧 fence。`privacy_export` 与 `privacy_erase` 使用独立 worker 和资源配额；erase 的 File 阶段失败可重试同一 receipt，数据库最终擦除与幂等审计在同一事务完成，不能因文件已删而提前宣布成功。

F21.01-B 的租户权限审计事件固定为 `role.create`、`role.update`、
`member.roles_changed`、`member.status_changed`。HTTP 路由传入当前 M actor；
审计 INSERT 与角色/成员权限、`authz_version`、member_roles 在同一事务。
邀请接受事务首次绑定角色时也写 `member.roles_changed`，actor 为接受后的成员；
审计失败必须回滚邀请消费、用户、成员和角色绑定。
redacted diff 只含 role name/permission_codes/enabled 或 member role UUID/status
的 before/after，不记录身份凭据、请求正文或联系方式。审计写失败时业务变更
回滚，不能出现已撤销权限但无审计记录的结果。

F21.01-C 的认证拒绝事件固定为 `auth.login_failed`、`auth.mfa_failed`、
`auth.rate_limited`，写入平台审计并把 actor 固定为不可归因的 `system`。
`target_tenant_id` 只在租户已经解析时写入；未知租户、未知平台主体与 MFA
challenge 失效不得通过元数据反推原始 identity。元数据只含 `realm`、`stage`、
`reason`。密码失败计数或 challenge attempts 与审计同一事务；审计 INSERT
失败时整个拒绝路径回滚，不能留下计数已增加但无审计的事件。P 查询使用独立
`platform.audit.read`，M/S/K audience 均不可读取。

F21.01-D 通知投递事件由邀请和密码重置事务创建工作项，worker 只追加
`accepted/failed/unknown` attempt。accepted 是供应商受理，不是最终送达；
unknown 可能已外发，自动任务和通用 retry 均禁止再次调用供应商。失败计数
有上限，人工 retry 只作用于明确失败且仍可用的加密载荷。载荷过期后清除，
保留无身份通知状态和稳定错误码。

## 6. 重复、乱序、恢复验收

同 event_id 重放 10 次，消息/命中/使用流水不增加；read 后到 delivered 不回退；重新连接后能通过 REST 找到已提交但未通知的数据；权限撤销后历史重放也不可读取；恢复备份后先核对外部发送/额度，不把所有作业重新发送。

详细场景映射 AC06、AC08、AC09、AC11、AC16、AC17、AC21。当前均未执行实现测试。
