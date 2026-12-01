# 数据模型与数据字典

控件补全修订：0.4.0-draft。第 9 节为新增实体及现有字段的确定补充；未涉及模型沿用，全部仍待批准。

版本：0.3.0-draft。逻辑模型候选，不是已有 SQL，不执行 migration；物理数据库由 DEC02 确认。枚举引用 [STATES](STATES.md)，API DTO 见 [API-CONTRACT](../api/API-CONTRACT.md)。本版修正审查矛盾，仍需产品和技术批准。

## 1. 类型与约束约定

- `Id`：UUID，不可变，API 为字符串；数据库可使用 UUID 原生或 BINARY(16)，在技术决策中统一，不混用字符串/自增公开 ID。
- `Time`：UTC 微秒精度时间；API RFC3339。`V(n)`：最多 n 字符 UTF-8；`Text(n)`：有界文本；`Int`：整数；`Bool`：布尔；`Json`：经 schema 验证 JSON；`Money`：BIGINT 最小货币单位+ISO 4217 currency，不用 float。
- `!` 必填非空；`?` 可空且默认 null；`=x` 默认值。未标默认的必填字段必须由业务填入，不靠空字符串。
- 所有可变实体公共列：`id:Id!`、`created_at:Time!`、`updated_at:Time!`、`version:Int!=1`。事件/流水只需 id、created_at 和事件时间，不提供通用 update/delete。
- 租户业务实体公共列：`tenant_id:Id! FK tenants.id`。全局表在表格标 G；业务表标 T。**tenant_id 不能由普通请求体指定**。
- 租户内引用采用 `(tenant_id, referenced_id)` 复合外键/唯一键，避免只校验全局 id 后串租户。公开 DTO 不返回 tenant_id、secret_ref、hash、内部主体或原始回调。
- JSON 仅用于可版本化配置/外部必要字段，不用一个 JSON 代替权限、关系、金额或消息状态。
- 类型引用采用 `SMxx.维度`：SM01.session/challenge、SM02.tenant/member、SM10.presence/analysis、SM11.reservation/key、SM12.job/file，不能将同组不同维度的枚举混用。正文明确说明适用维度的简写同义。
- P 的身份和全局作业进入 G 表，M/K/S/V 的租户业务进入 T 表。P 不具有“tenant=null 即可查询全部业务”的权限；支持身份 S 必须有具体 tenant 和 grant。所有多态 initiator 引用必须核对 type、id、租户、状态，不把 user_id、membership_id 和 key_id 混用。

## 2. 主要关系

```mermaid
erDiagram
  users ||--o{ memberships : joins
  tenants ||--o{ memberships : owns
  tenants ||--o{ organizations : scopes
  memberships }o--o{ roles : grants
  roles }o--o{ permissions : allows
  tenants ||--o{ business_connections : authorizes
  business_connections ||--o{ conversations : receives
  contacts ||--o{ conversations : participates
  contacts ||--o{ contact_identities : identifies
  contacts ||--o{ consent_events : records
  conversations ||--o{ messages : contains
  messages ||--o{ message_receipts : updates
  campaigns ||--o{ campaign_recipients : snapshots
  contacts ||--o{ campaign_recipients : targets
  page_templates ||--o{ page_template_versions : versions
  page_template_versions ||--o{ template_installs : installs
  template_installs ||--o{ page_configs : configures
  page_configs ||--o{ publications : publishes
  publications ||--o{ visitor_sessions : serves
  visitor_sessions ||--o{ visitor_conversations : consults
  tenants ||--o{ usage_ledger : accounts
```

## 3. 身份、租户和授权（F01-F04）

| 实体 / 作用域 | 领域字段（公共列另计） | 唯一 / 索引 / 删除策略 |
| --- | --- | --- |
| `tenants` G | code:V(32)!、name:V(80)!、description:V(500)?、status:SM02.tenant!、timezone:V(64)!、expires_at:Time? | code 唯一；status+expires_at；归档不级联删业务 |
| `users` G | email_normalized:V(254)!、password_hash:V(255)!、mfa_secret_ref:V(255)?、disabled:Bool=false | email 唯一；仅身份凭据，无隐式平台/租户权限；外部登录无密码账户规则须 DEC07 单独定稿 |
| `platform_memberships` G | user_id:Id!、display_name:V(80)!、status:active/disabled!、authz_version:Int=1 | user 唯一；不绑定租户，只有显式平台角色能调用 P 接口 |
| `platform_roles` G | code:V(80)!、name:V(80)!、enabled:Bool=true | code 唯一；部署初始化批准的平台权限集合 |
| `platform_role_permissions` G | role_id:Id!、permission_code:V(100)! | role+permission 唯一；不得授予 tenant.message.read 等租户正文权限 |
| `platform_member_roles` G | platform_membership_id:Id!、role_id:Id! | platform_member+role 唯一 |
| `platform_sessions` G | platform_membership_id:Id!、token_hash:V(255)!、status:SM01.session!、expires_at:Time!、last_seen_at:Time!、authz_version:Int! | 独立平台 Cookie/audience，M Cookie 不能换成 P；无 tenant_id |
| `memberships` T | user_id:Id!、login_name:V(80)!、organization_id:Id?、display_name:V(80)!、status:SM02.member!、authz_version:Int=1 | tenant+user 与 tenant+login_name 各自唯一；用户名或 email 登录都解析至同成员 |
| `organizations` T | parent_id:Id?、name:V(80)!、kind:department/agency!、enabled:Bool=true | tenant+parent+name 唯一策略处理 root null；服务层防环；被引用时停用 |
| `tenant_domains` T | host:V(253)!、verification_hash:V(255)?、verified_at:Time?、enabled:Bool=false | host 全局唯一；禁止通配绑定未验证域名 |
| `member_invitations` T | email:V(254)!、login_name:V(80)!、organization_id:Id?、role_ids:Json!、token_hash:V(255)!、expires_at:Time!、consumed_at:Time? | token_hash 唯一；角色均验证同租户；只在接受邀请事务内授予仍有效的角色 |
| `auth_sessions` T | user_id:Id!、membership_id:Id!、token_hash:V(255)!、status:SM01.session!、expires_at:Time!、last_seen_at:Time!、authz_version:Int!、access_mode:normal/restricted!、mfa_verified:Bool! | token_hash 唯一；tenant+membership+status；到期租户仅签 restricted 允许清单会话，不授予正常业务权；mfa_verified 为 step-up 标记（DEC11 ②）：切管理员上下文前必须为 1，服务层显式赋值、无 DB 默认 |
| `auth_challenges` G | user_id:Id!、audience:platform/tenant!、tenant_id:Id?、subject_id:Id!、challenge_hash:V(255)!、purpose:login/mfa_enrollment!、pending_secret_ref:V(255)?、status:SM01.challenge!、attempts:Int=0、expires_at:Time!、consumed_at:Time? | tenant 必须带同租户成员；platform 必须 tenant=null 且匹配平台成员；enrollment 待验证 secret 置于受控临时存储，确认后写 user.mfa_secret_ref，失败/到期销毁 |
| `auth_failure_counters` G | scope:V(16)!、identity_hash:V(64)!、failures:Int=0、locked_until:Time?、updated_at:Time! | scope+identity_hash 复合主键（sha256 口令不落库）；登录/密码重置按提交身份计数锁定，账号不存在同样计数；锁过期自动清零重开，成功认证清零；保留期挂 DEC05 |
| `password_reset_tokens` G | user_id:Id!、token_hash:V(255)!、expires_at:Time!、consumed_at:Time? | token_hash 唯一；原子消费；不查询他人账号状态 |
| `identity_links` G | user_id:Id!、provider:V(40)!、subject:V(255)! | provider+subject 唯一；条件 DEC07 |
| `roles` T | name:V(80)!、enabled:Bool=true | tenant+name 唯一；系统保留角色禁止普通删除 |
| `permissions` G | code:V(100)!、description:V(255)! | code 唯一；受部署版本控制 |
| `role_permissions` T | role_id:Id!、permission_code:V(100)! | tenant+role+permission 唯一 |
| `member_roles` T | membership_id:Id!、role_id:Id! | tenant+member+role 唯一 |
| `menus` G | code:V(80)!、parent_code:V(80)?、route_name:V(100)!、permission_code:V(100)?、sort:Int=0 | code/route_name 唯一；菜单不替代授权 |
| `resource_grants` T | subject_type:member/organization!、subject_id:Id!、resource_type:V(40)!、resource_id:Id!、actions:Json!、expires_at:Time? | 多态引用无原生 FK 时服务层必须校验类型/同租户；ix (tenant_id,subject_type,subject_id)/(tenant_id,resource_type,resource_id) 按主体/资源查行，expires 应用侧校验 |
| `support_access_grants` T | support_user_id:Id!、approved_by:Id!、reason:V(500)!、allowed_actions:Json!、resource_scope:Json!、expires_at:Time!、revoked_at:Time? | 申请者不可代批准；只读范围明确到资源，强制到期 |
| `support_access_requests` T | support_user_id:Id!、requested_actions:Json!、requested_resource_scope:Json!、reason:V(500)!、expires_at:Time!、decision:pending/approved/rejected!、decided_by:Id?、grant_id:Id? | 批准范围必须是申请子集；申请人与批准人不同 |
| `support_sessions` T | grant_id:Id!、platform_session_id:Id!、token_hash:V(255)!、expires_at:Time!、status:SM01.session! | 同时受 P 会话和 grant 有效性约束；不冒充成员、不允许发送/改密/授予权限 |

## 4. 企业连接、消息和联系人（F05/F06/F10）

| 实体 / 作用域 | 领域字段 | 唯一 / 索引 / 约束 |
| --- | --- | --- |
| `provider_configs` T | provider:V(40)!、name:V(80)!、secret_ref:V(255)?、capabilities:Json!、enabled:Bool=false | T03 的 Evolution 服务地址和 apikey 来自部署环境变量，不存明文；secret_ref 可记录 `env:EVOLUTION_API_KEY`；capability 键含 `send_media`/`send_template`/`remote_delete`，值为 supported/unsupported/unverified；`remote_delete` 缺键按 unverified（fail-closed） |
| `onboarding_intents` T | connection_id:Id!、provider_config_id:Id!、initiator_id:Id!、qr_generation:Int=0、last_qr_at:Time?、expires_at:Time!、consumed_at:Time? | 每个 tenant+connection 仅一条当前意图；重复 POST 复用该行并刷新二维码；不存二维码明文、provider session 或消费者配对信息 |
| `business_connections` T | provider_config_id:Id!、provider:V(40)!、external_business_id:V(255)?、external_number_id:V(255)?、name:V(80)!、note:V(500)?、phone_e164:V(16)?、status:SM03!、authorized_at:Time?、last_checked_at:Time?、last_error_code:V(80)? | 活跃 provider+external_number_id 全局唯一绑定，未授权 null 不当业务唯一；tenant+status 索引；F21.02-K 的远端回收状态**不落列**，由 `provider_configs.capabilities.remote_delete` 与该连接最近一条 `kind=connection_remote_delete` 的 `job_runs` 派生 |
| `connection_assignments` T | connection_id:Id!、organization_id:Id!、permissions:Json! | tenant+connection+org 唯一；不改变企业所有权 |
| `connection_events` T | connection_id:Id!、occurred_at:Time!、from_state:V(40)?、to_state:V(40)!、reason_code:V(80)! | tenant+connection+time；只增 |
| `connection_event_inbox` T | connection_id:Id!、provider_event:V(80)!、provider_event_at:Time!、dedupe_key:V(64)!、payload_hash:V(64)!、payload:Json!、status:pending/processing/processed/failed!、attempt:Int=0、last_error_code:V(80)?、processed_at:Time? | tenant+dedupe_key 唯一；先耐久落库再处理；payload 为立即脱敏后的内容，不含 apikey |
| `contacts` T | phone_e164:V(16)?、display_name:V(80)?、source:V(80)!、tags:Json!、suppressed:Bool=false、erased_at:Time? | rev19 起标签是联系人内的字符串数组，非独立 tag 表；tenant+phone 唯一；phone 可空，稳定身份由 contact_identities 承载 |
| `contact_identities` T | contact_id:Id!、identity_type:lid/msisdn!、external_id:V(255)!、first_seen_at:Time!、last_seen_at:Time! | tenant+identity_type+external_id 唯一；external_id 保存去掉 @lid/@s.whatsapp.net 后缀后的原始标识，@lid 与 @s.whatsapp.net 并存，不把 LID 反推为手机号 |
| `consent_events` T | contact_id:Id!、channel:V(32)!、purpose:service/marketing!、action:grant/withdraw!、source:V(100)!、evidence_ref:V(255)!、policy_version:V(40)!、occurred_at:Time! | rev19 索引 tenant+contact+purpose+occurred_at+id；只增；同一 purpose 按 `occurred_at DESC,id DESC` 取最终决定，marketing withdraw 使联系人屏蔽，较晚显式 grant 才可恢复 |
| `suppression_entries` T | contact_id:Id!、channel:V(32)!、reason:V(100)!、active:Bool=true | tenant+contact+channel 唯一；重导入不能覆盖 |
| `contact_imports` T | source_kind:manual/csv/xls/xlsx!、file_id:Id?、mapping:Json?、source_hash:V(64)!、config_hash:V(64)!、default_region:V(2)?、status:SM05!、counts:Json!、validation_job_id:Id?、processing_job_id:Id?、initiator_member_id:Id!、confirmed_by:Id? | manual 必须无 file/mapping；文件来源必须有同租户 ready File 和 mapping；source_hash 对 manual 为规范行快照、对文件为已扫描 SHA-256；config_hash 含 parser/mapping/default_region/冲突选择；修改 ready 输入回 validating 并刷新 hash/version |
| `conversations` T | connection_id:Id!、contact_id:Id!、external_chat_id:V(255)?、last_message_at:Time?、last_inbound_at:Time?、last_message_seq:BigInt=0、archived:Bool=false、starred:Bool=false | 私聊 tenant+connection+contact 唯一；外部 chat ID 非空时 tenant+connection+external_chat_id 唯一；首条外发前允许 null，不伪造外部 ID；群组需 DEC12 独立模型 |
| `conversation_assignments` T | conversation_id:Id!、membership_id:Id!、assigned_at:Time! | 一对话一个当前负责人；历史写审计 |
| `conversation_reads` T | conversation_id:Id!、membership_id:Id!、last_read_seq:BigInt=0 | tenant+conversation+member 唯一；读取不能标他人已读，last_read_seq 原子 max 更新且不回退 |
| `messages` T | conversation_id:Id!、connection_id:Id!、seq:BigInt!、direction:inbound/outbound!、kind:text/media/template!、body:Text(4096)?、caption:Text(1024)?、file_id:Id?、message_template_id:Id?、template_version:Int?、locale:V(16)?、variables:Json?、purpose:service/marketing?、initiator_type:member/api_key?、initiator_id:Id?、business_basis_type:inbound_reply/verified_request/marketing_consent?、business_basis_id:Id?、policy_version:V(40)?、recipient_snapshot_ciphertext:Text(2048)?、intent_hash:V(64)?、dispatch_generation:Int=0、next_attempt_at:Time?、status:SM04?、client_message_id:Id?、external_message_id:V(255)?、occurred_at:Time!、error_code:V(80)? | tenant+conversation+seq 唯一且会话内严格递增；tenant+connection+external_message_id 非空时唯一；outbound 必须保存 purpose/initiator/basis/policy/recipient/intent_hash/client_message_id；inbound 对应项 null。tenant+initiator_type+initiator_id+client_message_id 对 outbound 唯一；同 ID 不同 hash 为 409。服务端校验用途，不能信任客户端自称 service；snapshot 用于重放，不替代当前资格核验 |
| `message_attachments` T | message_id:Id!、media_type:image/document!、status:SM04.mediaReceive!、file_id:Id?、fetch_attempt:Int=0、scan_attempt:Int=0、next_retry_at:Time?、lease_until:Time?、lease_generation:Int=0、error_code:V(80)? | tenant+message 唯一；tenant+file 唯一；ready/rejected 必须有 file_id，failed 必须有 error_code；provider/connection/external ID 从同一租户 Message 读取，不重复存储。fetch/scan 各最多 5 次，generation 防止旧 worker 写回 |
| `message_policy_checks` T | message_id:Id!、attempt_number:Int!、checked_at:Time!、initiator_authz_version:Int!、policy_version:V(40)!、business_basis_id:Id!、consent_event_id:Id?、decision:allow/deny!、reason_code:V(80)! | 每次领取/重试重新检查当前权限、退订、连接和服务窗口并留记录；入队时的 allow 不能永久复用 |
| `service_requests` T | contact_id:Id!、connection_id:Id!、source:V(80)!、evidence_ref:V(255)!、verified_by:Id!、verified_at:Time!、expires_at:Time! | 与客户/连接绑定的已验证服务请求；不能让客户端任意构造依据或使过期服务窗口复活 |
| `message_content_snapshots` T | message_id:Id!、template_version:Int?、locale:V(16)?、rendered_content:Json!、content_hash:V(64)! | tenant+message 唯一且不可变，SendIntent 的内容快照；媒体引用仍走 file_references，外部审批状态执行时重验 |
| `message_receipts` T | connection_id:Id!、message_id:Id?、provider_event_id:V(255)!、external_message_id:V(255)!、correlation_ref:V(255)?、status:V(40)!、occurred_at:Time!、matched_at:Time? | connection+provider_event_id 去重；早到未匹配事件先保存，外部 ID/可信 correlation 匹配后绑定 message；不按手机号和时间猜匹配 |
| `delivery_attempts` T | message_id:Id!、attempt:Int!、dispatch_generation:Int!、outcome:accepted/rejected/unknown?、rejection_retryable:Bool=false、external_id:V(255)?、error_code:V(80)?、next_retry_at:Time?、started_at:Time!、finished_at:Time? | 发请求前保存 attempt 和 generation；outcome 仅调用尚未结束时 null；租约丢失且可能调用上游必须核对，不直接重发 |

F06.02A 的 rev10 物理约束进一步固定为：`messages` 增加 client_message_id、purpose、initiator_type/id、business_basis_type/id、policy_version、recipient_snapshot_ciphertext、intent_hash、dispatch_generation、next_attempt_at；inbound 行的外发字段必须为空，outbound 行的这些意图字段、status 与 recipient snapshot 必须非空。`(tenant_id,initiator_type,initiator_id,client_message_id)` 唯一；message_policy_checks 与 delivery_attempts 均按 tenant+message+attempt 唯一。quota_buckets 用 tenant+metric+period_start 唯一并以 `reserved + consumed <= limit` 防止超额，quota_reservations 用 tenant+metric+operation_id 唯一；unknown 只转 reconciliation_required，不直接释放。

F21.02-E 不增加字段、索引或表：stale recovery 在同一事务更新 messages、
delivery_attempts 与 quota_reservations；message_receipts.correlation_ref
只保存规范化的合法 UUID，并要求 exact external ID 或 exact UUID
client_message_id 才可绑定。reservation 从 reserved/
reconciliation_required 只可向 consumed/released 结算；bucket 计数按
reservation 的原 metric/period 行锁同步，晚到失败不得重复结算。

F21.02-I 同样不增加字段、索引或表。active reconciliation 复用
`messages.next_attempt_at` 作为下一次 provider 只读查询时间；候选条件绑定
tenant、active evolution connection、outbound unknown text 与非空
`external_message_id`。provider 查询结果只投影状态，不把正文、JID、联系人
字段或原始响应写入数据库。空结果与 provider 故障只消耗退避时间，不改变
Message、reservation 或 bucket；可信正向状态 consume，纯 confirmed failed
release。

F21.02-K 不新增表、列、索引或迁移：provider 远端删除能力挂在
`provider_configs.capabilities` 的 `remote_delete` 键（支持/不支持/未验证三态，缺键按
未验证 fail-closed）；每次实际尝试是 `job_runs` 的
`kind="connection_remote_delete"` 行（`resource_type="connection"`），复用既有租约与
`lease_generation`；连接视图的 `remote_delete.state` 由能力与最近一条该 kind Job 派生，
不复制外部实例标识。审计写 `audit_logs(action="connection.remote_delete",
resource_type="connection")`，`redacted_diff` 只含 `{outcome: reclaimed|unknown|rejected,
capability}`，不含 provider 标识、原始响应或连接密钥。

## 5. 客服、营销与开发接口（F07-F11）

| 实体 / 作用域 | 领域字段 | 约束 |
| --- | --- | --- |
| `visitor_conversations` T | visitor_session_id:Id!、publication_id:Id?、previous_conversation_id:Id?、assignee_id:Id?、status:SM07!、last_message_seq:Int=0、last_message_at:Time? | A 阶段 visitor_session/publication 无公开域 FK 且仅内部创建；F07.01-B 增加 `(tenant_id,visitor_session_id)` -> `visitor_sessions(tenant_id,id)` 复合 FK，`publication_id` 仍可空且无 FK；tenant+assignee+status；version CAS（每次消息写入也 +1）；closed 后新咨询关联 previous，不复活旧记录 |
| `visitor_conversation_views` T | conversation_id:Id!、membership_id:Id!、hidden_before_seq:Int=0、read_seq:Int=0 | tenant+conversation+member 唯一；hide 只过滤本人消息且不改变 read_seq；read 以真实 message_id 校验后原子 max，不信任任意客户端序号 |
| `visitor_messages` T | conversation_id:Id!、sender_type:visitor/member!、sender_id:Id!、client_message_id:Id!、seq:Int!、body:Text(4096)!、occurred_at:Time! | tenant+conversation+sender+client_message_id 唯一；tenant+conversation+seq 唯一；sender 身份服务端推导（访客取 visitor_session_id，所有 tab 共享）；F07.01-B 增加 `(tenant_id,sender_type,sender_id,client_message_id)` 普通索引供 inquiry 跨会话幂等查询 |
| `quick_replies` T | organization_id:Id?、title:V(80)!、category:V(40)?、body:Text(4096)!、enabled:Bool=true、created_by:Id!、version:Int=1 | organization_id 空为租户公共，非空只对同组织成员可见且创建后不可修改；修改/停用按 version CAS；引用只插入草稿，不直接发送 |
| `service_invitations` T | visitor_session_id:Id!、invited_by:Id!、expires_at:Time!、accepted_at:Time? | 访客主动选择，不远控弹窗或设备 |
| `translation_jobs` T | source_channel:whatsapp/web!、message_id:Id!、target_locale:V(16)!、status:SM12!、translated_text:Text(8192)?、error_code:V(80)? | 来源类型+ID 需授权；保留原文；供应商秘密不在行中 |
| `keyword_rules` T | phrase:V(200)!、mode:exact/contains!、enabled:Bool=true、rule_version:Int=1 | 修改词和模式递增版本；补扫固定版本 |
| `keyword_rule_versions` T | rule_id:Id!、rule_version:Int!、phrase:V(200)!、mode:exact/contains! | tenant+rule+version 唯一、不可变；命中/补扫追溯，停用仍检查当前 enabled |
| `keyword_hits` T | rule_id:Id!、rule_version:Int!、message_id:Id!、matched_at:Time! | tenant+rule+version+message 唯一；不复制整条正文到日志 |
| `api_keys` T | name:V(80)!、prefix:V(20)!、secret_hash:V(255)!、scopes:Json!、resource_scope:Json!、status:SM11!、expires_at:Time?、created_by:Id! | prefix 唯一；secret 仅创建响应一次展示 |
| `api_requests` T | api_key_id:Id?、actor_id:Id!、route:V(255)!、method:V(8)!、status_code:Int!、duration_ms:Int!、trace_id:Id! | tenant+time / route / retention(created_at,id)；route 用模板，排除敏感 path 参数 |
| `idempotency_records` T | actor_type:member/api_key/visitor_tab!、actor_id:Id!、operation:V(100)!、key:V(128)!、request_hash:V(64)!、resource_id:Id?、http_status:Int?、expires_at:Time! | tenant+actor_type+actor+operation+key 唯一；敏感响应仅保留安全引用；P 独立记录，短时 ticket 不走业务幂等 |
| `message_templates` T | connection_id:Id!、external_id:V(255)?、name:V(80)!、locale:V(16)!、template_version:Int=1、approval:unverified/pending/approved/rejected/disabled!、body_schema:Json! | 内容变化递增 template_version；已排队内容另存快照，不随此行变化；审批依上游 |
| `campaigns` T | connection_id:Id!、message_template_id:Id!、created_by:Id!、authorized_by:Id?、name:V(80)!、locale:V(16)!、content:Json!、audience:Json!、config_hash:V(64)!、validation_hash:V(64)?、validation_expires_at:Time?、scheduled_at:Time?、status:SM06! | schedule 时 authorized_by 固定为获权成员；worker 以其当前权限复核；每收件人通过同一消息服务创建 purpose=marketing 的持久意图 |
| `campaign_validations` T | campaign_id:Id!、job_id:Id!、campaign_version:Int!、config_hash:V(64)!、validation_token_hash:V(255)!、expires_at:Time!、eligible_count:Int!、suppressed_count:Int!、errors:Json! | campaign_version 是 validating 完成回 draft 后的版本；job.result_resource 指向结果；签名 token 可由固定结果生成，服务签名密钥不在该表；变化使 token 无效 |
| `campaign_recipients` T | campaign_id:Id!、contact_id:Id!、step:Int=1、message_id:Id?、eligibility:eligible/suppressed/pending!、reason_code:V(80)? | tenant+campaign+contact+step 唯一；不缓存同意为永久有效。F11.01-B：`message_id` 是该收件人唯一的 marketing Message，只能由派发以 `WHERE message_id IS NULL` 的 CAS 写一次，Message 行与写回同事务；执行状态不落列、由 `Message.status` 派生（STATES SM06）；`eligibility` 记录最近一次资格判定：验证期写入，F11.02-B 起派发前重验只允许 `eligible → suppressed` 单向降级（`reason_code` 取 `contact_suppressed`/`consent_missing`，`message_id` 保持 NULL，不新增列/迁移），`suppressed` 不回退 `eligible`。|

T05-A rev11 物理约束：`api_keys.prefix` 全局唯一并存储完整 key 的 SHA-256 hash；`idempotency_records` 以 tenant+actor_type+actor+operation+key 唯一；`api_requests` 只保存成功完成 K 鉴权与资源范围检查后的请求模板路由、状态、耗时和 correlation trace，不保存请求 header/正文。未知、撤销、过期、缺 scope、资源范围非法、M/K 混用和禁止路由因没有可信 K 身份而不写本表；写入失败也不改变业务响应，因此它是尽力而为的运行观测，不是完整安全审计或计费事实。有效 UUID 格式的 `X-Request-ID` 可由调用方指定和复用，`trace_id` 只用于关联，不能当唯一可信事件 ID。key 只可 active/revoked/expired；revoked/expired 只能创建新 key，不能重新激活。T05-B rev12 增加 `api_requests` 的 tenant+actor+created_at 与 tenant+route+created_at 索引，并 seed `api_requests.read`、`api_usage.read` 和调用记录菜单；观测查询按 UTC 半开时间窗和模板 route 聚合，不写费用/ledger。DEC05 将原始记录保留冻结为 90 天；rev16 增加 `(created_at,id)` 清理索引，运维任务按该顺序分批并严格删除 `< cutoff`，边界行保留。该清理只覆盖 `api_requests`。

F09 rev14 物理约束：新增 `keyword_rules`、`keyword_rule_versions`、`keyword_hit_sequences`、`keyword_hits`、`keyword_view_baselines`、`keyword_scan_runs`。规则 phrase/mode 修改追加版本且 `keyword_rule_versions` 的 tenant+rule+version 唯一；`keyword_hits` 的 tenant+hit_seq 与 tenant+rule+version+message 各自唯一，hit 不保存正文；每个成员只有一条 `keyword_view_baselines`，普通读取不更新；扫描以 `job_runs.kind=keyword_scan` 租约领取，`keyword_scan_runs.job_id` 唯一并保存规则版本快照与成功水位。seed `keyword_rules.read/write`、`keyword_hits.read`、`keyword_scan.run` 和两个菜单。rev15 `a2f15d0e2f34` 为 `messages` 增加 `(tenant_id, occurred_at, id)` 游标索引，支撑扫描 worker 按时间和消息 ID 做 500 行 keyset 分批，不把整段 24 小时消息 ID 一次载入内存。

## 6. 模板与公开内容（F12-F16）

| 实体 / 作用域 | 领域字段 | 约束 |
| --- | --- | --- |
| `page_templates` G | slug:V(80)!、name:V(80)!、category:V(40)!、author:V(80)!、cover_asset_id:Id? | slug 唯一；cover 引用 catalog_assets，不直接公开租户私有文件 |
| `catalog_assets` G | storage_key:V(255)!、mime:V(100)!、size_bytes:Int!、sha256:V(64)?、status:SM12.file!、uploaded_by:Id!、purpose:template_package/cover/media! | 上传意图时 hash 可空，接收核对后补齐，ready 必须非空；P 专用 namespace；不读取租户 files |
| `page_template_versions` G | template_id:Id!、semantic_version:V(32)!、uploaded_by:Id!、manifest:Json!、content_hash:V(64)!、status:SM08!、reviewer_id:Id?、review_reason:V(500)? | template+semantic_version 唯一；uploaded_by != reviewer_id；已审内容不可更新 |
| `template_installs` T | template_version_id:Id!、installed_by:Id! | tenant+template_version 唯一 |
| `page_configs` T | install_id:Id!、name:V(80)!、content:Json!、locales:Json!、service_regions:Json!、brand:Json! | service_regions={mode:all/listed,countries:ISO2[]}，仅服务范围说明，不用于 IP 拦截；all 空列表、listed 非空。拒绝旧 regions/region_gate 未定义输入；不允许 script/secret |
| `publications` T | page_config_id:Id!、template_version_id:Id!、domain_id:Id!、slug:V(80)!、snapshot:Json!、snapshot_hash:V(64)!、status:SM09!、published_at:Time? | 不可变 snapshot；tenant+domain+slug 当前发布唯一由 publication_slots 保障 |
| `publication_slots` T | domain_id:Id!、slug:V(80)!、current_publication_id:Id? | tenant+domain+slug 唯一；CAS 更新指针和状态同事务 |
| `visitor_sessions` T | F07.01-B 最小列：publication_id:Id?（B 恒 NULL，T09 回填）、privacy_version:V(40)!、expires_at:Time! | tenant+id；不是分析标识；analysis_consent/consent_version/presence/last_seen_at/anonymous_id 属 T10/F16，本切片不建列、不接收；过期行不自动删除，鉴权查询按 expires_at 过滤 |
| `visitor_tabs` T | visitor_session_id:Id!、tab_id:Id!、token_hash:V(255)!、expires_at:Time!、revoked_at:Time? | tenant+session+tab 唯一；`(tenant_id,visitor_session_id)` -> `visitor_sessions` 复合 FK；token_hash 全局唯一索引；V token 只存 SHA-256，resume 轮换后旧值立即失效；不按 IP/指纹合并 |
| `analytics_identities` T | domain_id:Id!、token_hash:V(255)!、anonymous_id:Id!、created_policy_version:V(40)!、expires_at:Time!、revoked_at:Time? | 明确 granted 后才设置独立 analytics Cookie，候选 30 天；跨天可复用，禁止跨租户/域追踪；撤回立即吊销并断开历史识别关联 |
| `visitor_privacy_events` T | visitor_session_id:Id!、consent_version:Int!、action:grant/withdraw!、privacy_version:V(40)!、occurred_at:Time! | 只增；变更通知所有 tab，旧 consent_version 的延迟分析事件拒绝 |
| `visit_events` T | visitor_session_id:Id!、tab_id:Id!、anonymous_id:Id!、consent_version:Int!、event_id:Id!、page_view_id:Id!、type:page_view/engagement!、occurred_at:Time!、received_at:Time!、payload:Json! | granted 且 consent_version 当前才写；tenant+event_id 唯一，page_view 另对 tenant+session+page_view_id 去重；client 时间容忍偏差 5 分钟且 received_at 为统计基准；客服事件不混入本表 |
| `lead_events` T | visitor_session_id:Id?、contact_id:Id?、type:inquiry/opt_in/qualified!、source_event_id:Id!、occurred_at:Time! | source_event 唯一；qualified 需有权操作员 |
| `subscription_requests` T | visitor_session_id:Id!、phone_e164:V(16)!、purpose:marketing!、policy_version:V(40)!、verification_ref:V(255)?、verified_at:Time?、expires_at:Time! | verified_at 为空不得创建有效营销 grant；验证机制由 DOC04 冻结，不使用消费者设备关联 |
| `daily_metrics` T | day:date!、timezone:V(64)!、metric:V(40)!、dimension_hash:V(64)!、dimensions:Json!、value:Int! | tenant+day+timezone+metric+dimension_hash 唯一；跨日 UV 不直接相加 |
| `analytics_daily_visitors` T | day:date!、timezone:V(64)!、anonymous_id:Id!、dimension_hash:V(64)! | tenant+day+timezone+anonymous_id+dimension_hash 唯一；当前保留窗内跨日 UV 查 DISTINCT anonymous_id；过窗只留不可识别汇总，历史跨窗 UV 显示不可计算而不相加 |
| `content_items` T | publication_id:Id!、title:V(120)!、body:Text(20000)?、file_id:Id?、enabled:Bool=true | 条件内容管理，素材权限校验 |
| `site_identities` T | subject:Id!、display_name:V(80)!、status:active/disabled! | 条件 DEC08，认证方式另行规格；不是企业 WhatsApp 身份 |
| `content_reactions` T | content_item_id:Id!、site_identity_id:Id!、kind:like! | tenant+item+site_identity+kind 唯一 |
| `content_comments` T | content_item_id:Id!、site_identity_id:Id!、body:Text(2000)!、status:pending/visible/removed! | 条件；审核/举报/擦除须子规格完整后启用 |

## 7. 用量、资源与运行（F17-F22）

| 实体 / 作用域 | 领域字段 | 约束 |
| --- | --- | --- |
| `plans` G | code:V(40)!、name:V(80)!、description:V(500)?、sort:Int=0、enabled:Bool=true、plan_version:Int=1 | code+plan_version 唯一；不回写旧订阅权益 |
| `plan_entitlements` G | plan_id:Id!、feature:V(80)!、limit:Int? | plan+feature 唯一；null 表示无数量上限而非授权全部动作 |
| `tenant_subscriptions` T | plan_id:Id!、starts_at:Time!、ends_at:Time!、status:active/expired/cancelled! | 当前有效订阅不能重叠；权益快照保留 |
| `quota_reservations` T | metric:V(40)!、units:Int!、operation_id:Id!、period_start:Time!、status:SM11!、expires_at:Time! | tenant+metric+operation 唯一；units>0；并发锁额度桶 |
| `quota_buckets` T | metric:V(40)!、period_start:Time!、limit:Int!、reserved:Int=0、consumed:Int=0 | tenant+metric+period 唯一；reserved/consumed 非负；原子 compare/update |
| `message_reconciliation_records` T | message_id:Id!、actor_membership_id:Id!、target_status:accepted/delivered/read/failed!、evidence_kind:provider_export/support_ticket!、evidence_ref:V(255)!、observed_at:Time!、request_hash:V(64)! | rev42；tenant+message 唯一；正常业务只追加；message/actor 使用 tenant 复合 FK；不保存正文、联系方式或 provider 原始载荷。Contact 隐私擦除是明确例外：删除 messages 前先删除同 tenant+message 的本表行并保留 PII-free 租户审计 |
| `usage_ledger` T | event_id:Id!、metric:V(40)!、units:Int!、price_version_id:Id!、amount_minor:Money!、currency:V(3)!、adjusts_entry_id:Id?、occurred_at:Time! | tenant+event_id 唯一；只增；负调整必须有被调整引用/理由 |
| `price_versions` G | metric:V(40)!、currency:V(3)!、unit_price_minor:Money!、effective_at:Time! | 定价按 DEC09；不覆盖历史 |
| `billing_statements` T | period_start:Time!、period_end:Time!、currency:V(3)!、amount_minor:Money!、ledger_digest:V(64)! | tenant+period+currency+版本；估算/实际来源区分 |
| `egress_profiles` T | name:V(80)!、kind:direct/http/socks5!、endpoint_ref:V(255)!、secret_ref:V(255)?、enabled:Bool=false | 条件受控网络允许清单；不任意传 URL |
| `egress_checks` T | egress_profile_id:Id!、target_id:V(80)!、result:healthy/unhealthy!、duration_ms:Int!、error_code:V(80)? | target_id 指向预批准目标 |
| `egress_usage` T | egress_profile_id:Id!、connection_id:Id?、success:Bool!、occurred_at:Time! | 受控使用记录，无绕过风控策略 |
| `settings` T | namespace:V(40)!、key:V(80)!、value:Json?、secret_ref:V(255)? | tenant+namespace+key 唯一；平台配置独立全局存储，不能 null tenant 全权；F19.01-A 只物化 branding 六文本 key |
| `setting_versions` T | setting_id:Id!、setting_version:Int!、redacted_diff:Json!、changed_by:Id! | 不把 secret 原值记入差异 |
| `configuration_heads` T | namespace:V(40)!、active_revision:Int! | tenant+namespace 唯一；公共 version 为 namespace CAS，不混用单 key version；F19.01-A active_revision 复合 FK 指向 revision |
| `configuration_revisions` T | namespace:V(40)!、revision:Int!、base_version:Int!、values:Json!、validation:pending/passed/failed!、validation_errors:Json!、origin:initial/candidate/defaults/rollback!、active:Bool=false、created_by:Id?、validated_at:Time?、validation_job_id:Id? | tenant+namespace+revision 唯一；同 tenant/namespace 一项 active；候选内容不可原地改；initial 无 created_by 且 passed/active；失败必须有字段错误；validation Job 同租户唯一 |
| `platform_settings` G | namespace:V(40)!、key:V(80)!、value:Json?、secret_ref:V(255)? | namespace+key 唯一；P 专用接口；候选/版本/审计遵守配置相同规则，不借 null tenant 提权 |
| `platform_configuration_heads` G | namespace:V(40)!、active_revision:Int! | namespace 唯一，G version CAS |
| `platform_configuration_revisions` G | namespace:V(40)!、revision:Int!、base_version:Int!、values:Json!、secret_refs:Json!、validation:pending/passed/failed!、active:Bool=false | namespace+revision 唯一；platform_settings 仅物化现用快照，激活时同事务更新 |
| `files` T | purpose:contact_import/export/message_attachment!、storage_key:V(255)!、filename:V(255)!、declared_mime:V(100)!、detected_mime:V(100)?、size_bytes:BigInt!、sha256:V(64)?、status:SM12.file!、upload_token_hash:V(255)?、upload_expires_at:Time?、uploaded_at:Time?、scan_engine:V(80)?、scan_checked_at:Time?、error_code:V(80)?、created_by:Id? | contact_import 走 intent/PUT/scan，created_by 必填且 upload_expires_at 非空；export 是内部可信生成 ready File，created_by 必填、upload token/expiry 为空；message_attachment 由 provider worker 生成，created_by 必须为空、upload token/expiry 为空；ready 必须有服务端复核 sha；storage_key 唯一、租户前缀且永不公开，消息附件不进入通用 File API |
| `files` retention | rev25 增加 `(purpose,status,expires_at,id)` 索引 | F20.02-B1 系统扫描只处理到期成功的 Export File；索引不改变 upload token、租户或文件状态语义 |
| `download_tickets` T | file_id:Id!、ticket_hash:V(255)!、subject_type:member!、subject_id:Id!、auth_session_id:Id!、expires_at:Time!、revoked_at:Time? | rev23 仅开放 M member；60 秒票据不是 bearer 权限，网关逐请求校验同 member/session/当前权限；允许同会话 Range 重试，禁止 302 到对象存储签名链接 |
| `file_references` T | file_id:Id!、resource_type:V(40)!、resource_id:Id! | 多态类型与同租户校验；被引用删除受限 |
| `announcements` T | title:V(120)!、body:Text(20000)!、published:Bool=false、expires_at:Time?、created_by:Id! | 正文只按纯文本展示；`created_by` 绑定同租户成员；`(tenant_id,published,expires_at,created_at,id)` 支撑状态/到期列表 |
| `announcement_audiences` T | announcement_id:Id!、organization_id:Id! | tenant+announcement+organization 唯一；空范围不代表全租户，创建必须至少一授权组织 |
| `dictionaries` T | category:V(40)!、code:V(80)!、label:V(120)!、enabled:Bool=true | tenant+category+code 唯一；category/code 不可变；索引 `(tenant_id,category,enabled,created_at,id)` 支撑管理列表；停用只影响后续选择，业务消费者保存自己的历史标签快照 |
| `webhook_inbox` T | provider:V(40)!、connection_id:Id!、external_event_id:V(255)!、payload:Json!、received_at:Time!、processed_at:Time? | provider+connection+event 唯一；验证成功才写；敏感必要载荷加密短留 |
| `outbox_events` T | event_id:Id!、type:V(80)!、resource_id:Id!、payload:Json!、dispatched_at:Time? | event_id 唯一；只装必要 ID/DTO，不含 secret |
| `job_runs` T | kind:V(80)!、resource_type:V(40)!、resource_id:Id!、initiator_type:member/api_key/system!、initiator_id:Id!、expected_resource_version:Int!、result_resource_type:V(40)?、result_resource_id:Id?、processed:Int=0、succeeded:Int=0、failed:Int=0、status:SM12.job!、attempt:Int!、lease_until:Time?、retry_of_job_id:Id?、cancel_requested_at:Time?、cancel_requested_by:Id?、lease_generation:Int=0、next_retry_at:Time?、error_code:V(80)? | `retry_of_job_id` 复合 FK `(tenant_id,retry_of_job_id) -> job_runs(tenant_id,id)`，并有 `UNIQUE (tenant_id,retry_of_job_id)`；每个源 Job 至多一个直接重试 child，child 可继续形成谱系且源行保持不可变；`cancel_requested_by` 复合 FK `(tenant_id,cancel_requested_by) -> memberships(tenant_id,id)`，两列同事务写入并仅用于白名单本地 running Job 的 worker 取消检查；T 作业不能由无 tenant 的 P 裸身份执行；system 标识必须是批准的服务身份；计数总量和结果资源可查询；attempt 无 DB 默认、调用点显式赋值（意图行 0/完成行 1）；列表索引 `(tenant_id,created_at,id)`、`(tenant_id,status,created_at,id)`、`(tenant_id,kind,created_at,id)`；F11.01-B 的 `kind=campaign_dispatch` 一个活动一行，由 schedule 在 campaign 行锁内创建或复用（不另加唯一键，`campaign_validate` 仍可一活动多行）|
| `platform_job_runs` G | kind:V(80)!、resource_type:V(40)!、resource_id:Id!、initiator_type:platform_member/system!、initiator_id:Id!、expected_resource_version:Int!、result_resource_type:V(40)?、result_resource_id:Id?、processed:Int=0、succeeded:Int=0、failed:Int=0、status:SM12.job!、attempt:Int!、lease_until:Time?、retry_of_job_id:Id?、cancel_requested_at:Time?、cancel_requested_by:Id?、lease_generation:Int=0、next_retry_at:Time?、error_code:V(80)? | `retry_of_job_id` 唯一自引用；`cancel_requested_at/by` 同空同有；全局模板审核/文件扫描等入本表，P 专用查询；不允许扫描任意租户数据；F21.02-J 的 `kind=ops_restore` 复用本行既有列（不新增列/表），`resource_id=UUIDv5(目标库名)`，证据为 `<ops_restore_evidence_dir>/<job_id>.json` 文件（`OpsRestoreEvidenceView`），控制库与目标库均 `_test`，生产恢复归 OPS-001 |
| `platform_outbox_events` G | event_id:Id!、type:V(80)!、resource_id:Id!、payload:Json!、dispatched_at:Time? | 全局业务事务专用，不假造租户 id |
| `platform_idempotency_records` G | platform_membership_id:Id!、operation:V(100)!、key:V(128)!、request_hash:V(64)!、resource_id:Id?、http_status:Int?、expires_at:Time! | 平台创建租户等操作唯一键与 T 的记录隔离 |
| `socket_tickets` T | subject_type:member/support/visitor_tab!、subject_id:Id!、token_hash:V(255)!、audience:manage/visitor!、expires_at:Time!、consumed_at:Time? | 单次 60 秒；握手校验父会话/grant/tab，禁止任意 tenant 订阅 |
| `audit_logs` T | actor_id:Id!、actor_type:member/api_key/system!、action:V(100)!、resource_type:V(40)!、resource_id:Id?、result:success/failure!、trace_id:Id!、redacted_diff:Json? | 只增、`audit.read` 独立权限；索引 `(tenant_id,action,created_at,id)` 支撑动作过滤；安全拒绝待独立写入策略冻结 |
| `platform_audit_logs` G | actor_id:Id?、action:V(100)!、target_tenant_id:Id?、resource_id:Id?、result:V(20)!、trace_id:Id!、redacted_metadata:Json! | 记录平台操作/认证拒绝；不含业务正文；P 专用只读；rev36 `(action,created_at,id)` 支撑认证失败过滤 |

rev39 落库 `platform_job_runs` 的上述冻结字段，并增加
`(created_at,id)`、`(status,created_at,id)`、`(kind,created_at,id)` 三个只读
索引。H1A 不增加 retry/cancel 列；F21.02-H1C-A 让新的域名验证入口直接使用
该表，不再创建租户 `job_runs` 占位行。H1C-A 不增加表或列：
`expected_resource_version` 绑定待验证 domain version，lease、generation、
attempt、next_retry_at 支撑有界 DNS worker，resource/result resource 均指向
domain UUID。`platform_member` 的 initiator 为平台成员 UUID，`system` 为批准的
服务身份 UUID，二者均不对外返回。

F21.02 人工补账的 rev42 `message_reconciliation_records` 是 unknown 消息的
不可变人工证据。记录、消息状态、quota 结算、租户审计和 `idempotency_records`
必须同一事务提交；`messages.reconcile` 仅面向 MFA-managed M 会话。一个消息
只能有一条人工补账记录，正向目标 consume、failed release。正向补账后，
可信 provider 证据仍可按 SM04 单调推进；但人工 `failed` 是终态，迟到的
accepted/delivered/read 精确回执只持久化为审计事实，不得翻转消息或重新
消费已释放额度。不得把人工记录当成可修改的 provider 回执；Contact 隐私
擦除可按上表的明确生命周期例外删除目标消息的补账记录。

rev40 为 Platform Job 命令增加 `retry_of_job_id`、`cancel_requested_at`、
`cancel_requested_by`、唯一 child 谱系、成员撤销/取消引用以及成对 NULL
CheckConstraint。新增 global `platform_idempotency_records`：以
`(platform_membership_id,operation,key)` 唯一，request hash 使用
`ascii_bin`，有效期 24 小时；字段集见本文件同名行。H1C 不创建 tenant
幂等记录或平台 Job 物理删除 API。
| `notification_deliveries` T | kind:member_invitation/password_reset!、channel:email!、recipient_masked、payload_ciphertext?、payload_expires_at、status:SM14.notification!、attempt_count、lease/generation、retryable、provider_id?、last_error_code? | rev37；可变当前状态，payload 仅短时加密保存，过期清除；unknown 永不重发 |
| `notification_attempts` T | notification_id:Id!、attempt_no:Int!、outcome:accepted/failed/unknown!、provider_id?、error_code?、trace_id! | rev37；只追加；tenant+notification+attempt_no 唯一；不存正文、令牌或原始 provider 响应 |
| `notification` permission/menu | `notifications.read`、`notifications.retry`、`menu.notification-logs` | rev38；两项均属管理员 MFA 权限；retry 另需 CSRF/If-Match/Idempotency-Key |
| `export_jobs` T | job_id:Id!、dataset:import_errors|contacts|privacy_contact|campaign_report!、requested_by:Id!、filters:Json!、fields:Json!、file_id:Id?、expires_at:Time! | job 唯一；固定数据集/列/过滤白名单；执行与下载按 dataset 重验授权；contacts 导出最多 10,000 行并排除擦除联系人；campaign_report 最多 10,000 行/10 MiB、只输出脱敏号码并要求 campaigns.read+contacts.read，行派生与 F11.03 报告同一表达式；privacy_contact 只由 approved privacy_export Job 生成，限 requester/approver 下载 |
| `privacy_requests` T | subject_type:contact/visitor/site_identity!、subject_id:Id!、action:export/erase!、reason:V(500)!、decision:pending/approved/rejected!、requested_by:Id!、job_id:Id?、decided_by:Id?、decided_at:Time?、decision_reason:V(500)? | 创建 pending 不生成执行作业；另一审批人批准时同事务创建唯一 pending privacy Job；驳回记录原因且不建 Job；F21.03-A 只开放现有 Contact 主体 |
| `export_jobs` privacy downgrade | rev34 降级 | `dataset=privacy_contact` 且 `file_id` 非空时拒绝 downgrade；先通过受控流程清理私有字节和 File 元数据，禁止迁移遗留不可追踪 PII |
| `export_jobs` campaign_report dataset | F11.03-B 迁移 | 升级仅扩展 `chk_export_jobs_dataset` 增加 `campaign_report`，不改列/索引；downgrade 在存在 `dataset='campaign_report'` 行时拒绝并报错（不静默删行、不遗留无主 File） |
| `privacy_erase_receipts` T | request_id:Id!、job_id:Id!、contact_id:Id!、phase:preflight/files/database/succeeded/failed!、counts:Json!、files_total:Int>=0、files_deleted:Int>=0、evidence_sha256:V(64)?、completed_at:Time?、error_code:V(80)? | rev35；tenant+request 与 tenant+job 唯一；succeeded 才要求 completed_at/evidence，failed 必须带 error_code；保持无正文/号码/identity/payload/storage key；有 succeeded receipt 时拒绝 downgrade |
| `privacy_erase_files` T | receipt_id:Id!、file_id:Id!、reason:privacy_export/contact_export/import_source/import_errors_export/message_attachment!、status:pending/deleted/failed!、attempt:Int>=0、error_code:V(80)? | rev35；tenant+receipt+file 唯一；failed 必须带 error_code；只记录 File UUID 和阶段，不保存路径或内容 |
| `demo_products` T | name:V(120)!、merchant_name:V(120)!、price_minor:Money!、currency:V(3)!、specification:V(120)!、description:Text(2000)!、purchase_notice:Text(2000)!、shipping_minor:Money=0、delivery_area_label:V(120)!、file_id:Id?、enabled:Bool=false | 本版每商品一固定规格，不增库存/SKU 系统；候选统一订单运费取所选商品运费最大值；所有信息是沙箱配置 |
| `demo_delivery_profiles` T | receiver_label:V(80)!、phone_masked:V(32)!、fictional_address:V(255)!、enabled:Bool=true | 由审核后的沙箱种子配置提供；公开不接收自由输入的真实地址/手机号 |
| `demo_orders` T | visitor_session_id:Id!、order_token_hash:V(255)!、subtotal_minor:Money!、shipping_minor:Money!、amount_minor:Money!、currency:V(3)!、merchant_snapshot:V(120)!、delivery_snapshot:Json!、purchase_notice_snapshot:Text(4000)!、status:SM13!、expires_at:Time! | amount=subtotal+shipping；delivery_snapshot 仅已配置虚构收件人/脱敏电话/虚构地址，不接收真实收货个人信息；order token 绑定 V 会话，丢失可由同 V 恢复 |
| `demo_order_items` T | order_id:Id!、product_id:Id!、quantity:Int!、unit_price_minor:Money!、name_snapshot:V(120)!、specification_snapshot:V(120)! | quantity 1-99；价格/规格/购买须知不可因商品后改价变化；不跨商户币种混单 |
| `demo_payment_events` T | order_id:Id!、event_id:Id!、outcome:success/failure!、occurred_at:Time! | tenant+event 唯一；只有受控模拟来源 |

F20.02-B2A 复用上述 `files` 与 `download_tickets` 表，不新增列：下载策略从 File purpose 和 owning ExportJob 动态推导，避免把权限快照固化进 ticket。

F21.01-H 运行日志是**文件而非表**，不写入 `audit_logs`/`platform_audit_logs`，也不与审计查询混用：`<log_dir>/app-<instance_id>.jsonl`、`<log_dir>/error-<instance_id>.jsonl`，数字轮转为 `.1..log_backup_count`；`instance_id` 是进程启动时生成的不可反查 UUIDv4（不是 hostname/pid/容器名或其拼接），文件名与记录内 `instance_id` 必须一致，否则读取端丢弃该行。写入侧每实例每流上限 `log_max_bytes × (log_backup_count + 1)`（默认 10 MiB × 6 = 60 MiB，两流 120 MiB/实例）；读取侧内存上界为单行 4096 B、单文件 20 MiB、全局 20000 行 / 8 MiB、最多 32 个实例（按 mtime 倒序），超限只截断。无跨实例自动清理；旧格式 `app.jsonl`/`error.jsonl` 留盘但不写不读，清理由 OPS 负责。运行日志仅用于诊断，不是审计或合规证据。

F17.02-A 配额只读快照不新增表、列、索引或迁移（唯一迁移是 `usage.read` 权限种子）：
`GET /quota` 只读当前租户、`metric=messages`、`period_start()` 对应的一行 `quota_buckets`
（`limit/reserved/consumed`），无桶时按 `Settings.message_quota_limit` 判断 `configured`；
不从 `quota_reservations` 重算，不建桶、不 reserve/commit/release，不写任何表。
`reserved` 是本周期的在途占用（含 `reconciliation_required`），`remaining=limit-reserved-consumed`；
本片不返回金额/币种/账单/provider 字段，不关闭 AC17.01/02/03。

## 8. 数据生命周期与迁移

DEC05 默认保留：M/P 终态会话与认证挑战 30 天，支持申请/grant/session 终态 90 天，审计 365 天，关键词 hit/scan 90 天，规则版本至少 365 天且不早于引用数据；业务消息/会话不按时间自动删除。上述是产品默认值，法定期限和客户合同仍按部署环境核验。rev17 `c4f7a9b1d2e3` 增加各终态时间索引；`scripts/purge_dec05_retention.py` 已按域实现有界清理。身份清理不会删除仍被支持会话引用的平台会话；支持域按 session→request→grant 删除且 pending 申请永久排除；关键词先删 hit，再删除 365 天前且不被当前规则或 hit 引用的版本，最后删除终态扫描。审计清理只能通过该运维入口执行。隐私删除覆盖联系人、正文、媒体、缓存、导出和备份到期策略，保留必要不可识别的业务流水，不改写金额事实。

优先归档/停用而不是随意 hard delete。迁移按身份/连接消息/营销/页面访客/账单资源分组，每组包含 up、兼容回滚方案和测试数据；父子外键、租户复合约束、unique null 语义和锁顺序必须用实际数据库验证。

冻结前仍需 DOC03：选择物理类型、每表完整 DDL、约束/索引、加密和擦除策略、迁移演练。当前字典覆盖领域字段，不冒充已经执行或通过测试的数据库。

补充现有实体字段：memberships.contact_phone_ciphertext:V(512)?（仅联系展示，不作已验证登录凭据）；egress_profiles.provider_label:V(80)!、country_code:V(2)?、note:V(500)?（来自批准出口元数据）。settings/platform_settings 只物化已激活版本，候选不改变它们；创建租户时初始化 namespace head/合法默认快照（秘密为空、服务禁用），不以不存在配置返回全权默认。

## 9. 控件行为所需的数据补充（0.4）

| 实体 / 作用域 | 字段 | 约束与生命周期 |
| --- | --- | --- |
| `captcha_challenges` G | preauth_hash:V(255)!、audience:tenant/platform!、answer_hmac:V(255)!、status:pending/consumed/expired/replaced!、expires_at:Time! | 无需已知账号/租户；六字符标准化答案使用服务密钥 HMAC，120 秒单次消费；refresh 失效旧 challenge；签发限流；不存明文答案/图像到日志 |
| `contact_import_rows` T | import_id:Id!、row_number:Int!、normalized_contact_ref:V(64)?、phone_ciphertext:V(512)?、display_name:V(80)?、variables:Json!、contact_id:Id?、disposition:valid/error/duplicate/conflict!、error_codes:Json!、selected:Bool=true | tenant+import+row_number 唯一；有效 E.164 以 AES-GCM 保存，非法原文不落库/不回显；同号码不同变量必须明确行选择；确认后变量不可编辑，后续重导入新记录；含个人数据、保留与擦除同联系人 |
| `content_presets` T | name:V(80)!、body:Text(4096)!、locale:V(16)!、variable_keys:Json!、media_file_id:Id?、version:Int=1!、enabled:Bool=true、archived_at:Time?、created_by:Id! | tenant+规范化 name 唯一；本地内容，不存/不声称 provider approved；改内容递增 version；Campaign 选择时独立保存固定快照，归档不改旧活动。F11.01-C（2026-12-01）起 API 可写/可读 media_file_id：同一 tenant 内指向 `files.purpose=message_attachment`、`status=ready` 的文件，是软引用（不新增 FK），文件删除/擦除不改写预设与 Campaign 快照，发送前重验并 fail-closed；Campaign 快照固定当时的 media_file_id（恒返键，可为 null），不新增表/列/迁移 |
| `visitor_read_cursors` T | conversation_id:Id!、visitor_session_id:Id!、read_seq:Int=0 | tenant+conversation+session 唯一；只读到合法 seq（through_seq 越界 422），访客所有 tab 共用、只增不减；F07.01-B 增加 (tenant_id,conversation_id)/(tenant_id,visitor_session_id) 复合 FK；不改成员视图 |
| `keyword_hit_sequences` T | latest_committed_seq:Int=0 | tenant 唯一；创建 hit 时锁此行、增加序号、hit 同事务提交，使捕获基准不会遗漏之后才提交的较小 seq |
| `keyword_view_baselines` T | membership_id:Id!、baseline_seq:Int=0 | tenant+member 唯一；仅显式“从现在起看新增”原子更新，GET/刷新/开关不变；减少权限后的查询仍过滤当前授权 |
| `keyword_scan_runs` T | job_id:Id!、requested_by:Id!、mode:range/gap_fill!、from_at:Time!、to_at:Time!、rule_versions:Json!、started_at:Time?、finished_at:Time?、last_success_watermark:Time? | job 唯一；水印按相同规则范围/主体授权键保存，只成功完整扫描推进；失败不跳过待补消息 |
| `page_previews` T | page_config_id:Id!、config_version:Int!、template_version_id:Id!、snapshot:Json!、snapshot_hash:V(64)!、token_hash:V(255)!、requested_by:Id!、device:mobile/desktop!、locale:V(16)!、expires_at:Time!、revoked_at:Time? | 10 分钟、不可变快照；只允许可公开内容，随机 token 是可分享只读能力，不绑定管理 Cookie；禁止真实 API 副作用；权限撤销/模板撤回时读取拒绝 |
| `brand_asset_conversions` T | source_file_id:Id!、derived_file_id:Id?、job_id:Id!、source_format:V(8)!、output_format:png!、status:pending/running/succeeded/failed!、error_code:V(80)? | no-network 隔离转换，原 SVG/ICO 只隔离输入，不能当 ready 品牌资源；派生 PNG 扫描后才能引用；失败保留旧品牌 |

现有字段增补（与表主体合并理解，不生成平行模型）：

- contact_imports.mapping 的 custom/first_name/last_name/other 列映射及 duplicate resolution 一起参与 mapping_hash；parser_version 固定；raw 行值仅存 contact_import_rows，不因 variable 名猜写 contacts 身份字段。
- campaigns.variable_bindings:Json!、source_import_id:Id?、content_preset_id:Id?、content_preset_version:Int?；替代 Create 的全局 variables，content/audience hash 覆盖绑定与来源行。campaign_recipients.variable_snapshot:Json!、source_row_id:Id?、rendered_hash:V(64)!；预检固定逐人结果，schedule 后不再从可变联系人记录渲染。message_content_snapshots 保存实际最终内容。
- F11.03 报告为只读派生：不新增表/列；counts 与明细按同一规则从 `campaign_recipients.eligibility/message_id/reason_code`、`messages.status/error_code/occurred_at/updated_at`、`job_runs` 现有列计算；`selected=eligible+suppressed+pending`，`eligible=queued+submitting+retry_wait+accepted+delivered+read+failed+unknown+cancelled`（九个互斥投递桶），时间线只读 job_runs，不新建事件表、不改 dispatch/worker。F11.02-B 的派发跳过行（`eligibility=suppressed`、`message_id IS NULL`）按 `suppressed` 计入，`selected` 不变。
- visitor_conversations.last_message_seq:Int=0；visitor_messages.seq:Int! 对 tenant+conversation 唯一，消息提交事务锁会话递增。未读为未擦除、对方发送且 seq 大于当前读取者游标的消息数；隐藏不是擦除也不是已读。read 的“已展示”校验依服务器给该主体签发的最大 delivered_seq（短时会话内状态），不信任任意客户端序号。

F07.01-A 的 rev18 `d5a8b0c2e4f6` 已物理落地三表。A 阶段 `publication_id` 可空且 visitor_session_id 不建公开域 FK，B/T09 再创建访客会话、公开咨询/邀请并回填收紧。assignee 与 previous conversation 使用 tenant 复合 FK；每条 member 消息在锁定 conversation 后分配下一 seq，同 sender+client_message_id 重放返回原消息。每个成员独立 view 的 read/hide 游标不因 claim、transfer、close、列表轮询或另一成员操作而改变。

F07.01-B 新增 `visitor_sessions`、`visitor_tabs`、`visitor_read_cursors` 三表，并给 `visitor_conversations.visitor_session_id` 加 `(tenant_id, visitor_session_id)` 复合 FK（迁移须先补 session 行再收紧，A 阶段遗留无 FK）。`visitor_messages.sender_id` 对访客取 `visitor_session_id`；消息 seq 在锁定 conversation 行后分配；inquiry 创建/复用在锁定 `visitor_sessions` 行后按 `(tenant_id, sender_type, sender_id, client_message_id)` 查重，同 key 异正文 409。访客 read 游标与成员 view 独立，只增不减；过期 session/tab 行不自动删除，鉴权按 `expires_at` 过滤。
- keyword_hits.hit_seq:Int! 对 tenant+hit_seq 唯一；keyword_scan_runs 的 last_success_watermark 不与普通 Job 创建时间混用。
- files.purpose:V(32)! 在 rev21 只允许 contact_import；后续 brand_asset 仍只允许固定输入格式/大小/尺寸，配置引用必须是派生文件而非源文件。平台品牌转换采用 G 对应 catalog_asset_conversion 记录，不通过伪造 tenant 使用 T 文件。
- visit_events.network_prefix:V(64)?、referrer_origin:V(255)?、source_kind:external/same_origin/direct_or_unknown?、device_type:V(20)?、browser_family:V(40)?、current_path:V(512)?；字段仅 granted 且该数据类别启用时写入。UA 用成熟解析器变粗粒度值，不存完整指纹；IP 从可信网络层解析后丢主机位，仅 /24 或 /48；原 referrer URL 丢 path/query/userinfo。没有同意/撤回时清这些字段/派生画像，必要服务记录分离，绝不回填未同意时期数据。
- visitor_sessions 中不新增整套分析画像副本；访客详情从其有权可读的最新合规 visit_events 推导，开始时间用 created_at，当前页用最新 page_view，缺数据为 null。不以“未知”替代真实零消息数。

所有新 JSON 在 DOC04 转成有 additionalProperties:false 和大小约束的 schema。变量模板使用成熟模板解析器的受限占位符模式，无表达式执行；号码/IP/URL/图片都使用标准库，不用临时正则代替协议解析。
