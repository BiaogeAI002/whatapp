# 自有业务 API 契约

本次控件补全修订：0.4.0-draft。第 5 节明确替换所列旧 DTO/行为；未涉及部分保留。所有新增规则仍为待评审候选，不代表外部能力已经验证。

版本：0.3.0-draft。日期：2026-09-14（实现状态说明更新 2026-10-27）。本文仍包含大量 planned/conditional 契约，不能整体视为已实现或官方提供商文档。已验收子集以对应 T/API/AC 和验收记录为准；当前运行时快照在 `Service/contracts/openapi.lock.json`，文档 OpenAPI 在 `docs/api/OPENAPI-31.json`，生成客户端类型不得手工替代契约。完整 schema、错误/示例和 SDK 仍由 DOC04 与[审核与批准登记](../delivery/REVIEW-APPROVAL-REGISTER.md)控制。所有 API 组在追踪矩阵中对应 F/AC/T。

## 1. 全局合同

业务前缀 `/api/v1`。下表路径相对该前缀，Webhook 和 WebSocket 的独立路径见 EVENTS。HTTPS 必须；当前没有真实服务地址，不给出假运行 URL。

### 身份类型

- `M`：管理成员 HttpOnly 会话，绑定单个 tenant 和 membership；写请求必须 `X-CSRF-Token` 与 Origin 检查。
- `P`：platform_sessions 中的平台成员会话，以独立 platform Cookie/audience 和 platform_roles 鉴权，不绑定租户；可管理平台元数据，不能读取租户正文。平台写请求同样要求 CSRF/Origin。
- `S`：support_sessions 中的限时支持会话，由有效 P+指定 tenant 的批准 grant 换取；独立 support Cookie/audience，不冒充 M。只允许 grant 中明确列举的只读租户 GET/下载，不能发送、改密、授权或创建活动。
- `K`：`X-API-Key`，绑定单个 tenant、scopes、resource_scope。只允许明确标记 `M/K` 的业务操作，不可调用登录、权限或密钥管理。
- `V`：`Authorization: Bearer <visitor_token>`，绑定用途 `web_support`、visitor_session、tab_id 与到期。F07.01-B 只用不透明 Bearer，不设 Cookie；不能调用 M/K/P/S 接口。匿名访客身份不按 IP/指纹合并，站点绑定见 API07 F07.01-B 段。
- `O`：公开，只接受固定用途和已发布资源映射，有速率限制；不代表可以选择任意租户。

所有请求拒绝未定义字段；tenant/actor/sender 由服务端推导。不存在“用户传 tenant_id 就选择租户”的业务 DTO。管理员跨租户元数据操作使用 P 的明确 `/tenants/{tenant_id}` 路径，并校验权限。S 可访问的每个只读路由、资源过滤和脱敏等级必须显式注册，默认拒绝，没有“所有 GET 都能读”的规则。

S 的非业务写例外仅为创建受限 download/socket ticket、取得 CSRF token 与退出自身支持会话；均绑定原 grant，不扩大权限、不产生消息/数据修改。GET `/support-auth/csrf` S 返回同 support 会话的 token，S 上述 POST/DELETE 同样检查 CSRF/Origin。

### 成功与失败

S 当前会话恢复（F03.03/AC03.03，2026-10-19 维护修复）：GET `/support-auth/me`，仅接受 S Cookie，返回 200 `SingleEnvelope<SupportSessionView>` 与 `Cache-Control: no-store`；DTO 严格为 support_session_id、grant_id、tenant_code、allowed_actions、resource_scope、expires_at。每次重验 S/grant/原 P 会话；失效、M/P Cookie 或无 Cookie 返回 401 AUTH_REQUIRED。不接收用户指定的会话 ID，不返回 tenant_id、token、token_hash 或平台会话 ID。客户端刷新/新标签页以此恢复视图及退出 ID，不依赖 sessionStorage。

单资源：`{"data": <DTO>, "trace_id": "uuid"}`。列表：`{"data": [<DTO>], "page": {"limit": 20, "next_cursor": null}, "trace_id": "uuid"}`。202 作业返回 Job，其中 id 始终是 job_id，resource/result_resource 明确给出领域类型、ID 与读取 URL；tenant 作业 status_url 为 `/api/v1/jobs/{id}`，P 全局作业为 `/api/v1/platform-jobs/{id}`。消息 202 返回 Message，MFA/隐私受理等明确例外返回各自 DTO，不伪装成 Job。

创建 201+Location；异步 202；查询/更新 200；成功无响应体 204。错误统一：

```json
{
  "error": {
    "code": "STATE_CONFLICT",
    "message": "The resource state has changed.",
    "details": [{"field": "version", "reason": "stale"}]
  },
  "trace_id": "00000000-0000-4000-8000-000000000001"
}
```

message 可本地化，code 不可变；details 仅白名单字段/原因，不含正文、秘密、完整手机号或外部堆栈。

| HTTP | code | 重试/处理 |
| --- | --- | --- |
| 400 | `INVALID_REQUEST` | 不重试错误语法 |
| 401 | `AUTH_REQUIRED`、`SESSION_EXPIRED` | 重新认证；不换租户绕过 |
| 403 | `FORBIDDEN`、`TENANT_DISABLED`、`CONSENT_REQUIRED` | 修正授权/合法依据；不自动重试 |
| 403 | `BUSINESS_BASIS_REQUIRED`、`DOWNLOAD_SUBJECT_MISMATCH`、`ANALYTICS_CONSENT_REQUIRED` | 服务端拒绝不完整依据、错误下载身份或未同意统计，不降级绕过 |
| 404 | `RESOURCE_NOT_FOUND` | 私有资源越租户可统一 404 防枚举 |
| 409 | `STATE_CONFLICT`、`VERSION_CONFLICT`、`IDEMPOTENCY_CONFLICT`、`RESOURCE_IN_USE`、`FILE_STATE_CONFLICT`、`FILE_DELETE_IN_PROGRESS`、`PROVIDER_CAPABILITY_UNSUPPORTED`、`MEDIA_FILE_NOT_READY`、`CONSENT_MISSING`、`SERVICE_WINDOW_CLOSED` | 重查状态或修改命令，不覆盖新版本；`PROVIDER_CAPABILITY_UNSUPPORTED` 表示通道能力不满足（会话发送路径为 409，见下表注记） |
| 410 | `PUBLICATION_UNAVAILABLE`、`TOKEN_EXPIRED` | 公开发布/能力失效；不能回退他人默认页面 |
| 413 | `PAYLOAD_TOO_LARGE` | 减小/拆分输入 |
| 422 | `VALIDATION_FAILED`、`MEDIA_TYPE_UNSUPPORTED`、`MEDIA_TOO_LARGE`、`TEMPLATE_NOT_APPROVED`、`TEMPLATE_NOT_SENDABLE` | 修正字段或移除不支持功能 |
| 428 | `PRECONDITION_REQUIRED` | 缺少必需 If-Match，先读取当前版本 |
| 429 | `RATE_LIMITED`、`QUOTA_EXCEEDED` | Retry-After；不轮换身份绕过 |
| 500 | `INTERNAL` | 内部错误，响应带 `trace_id`；客户端按 5xx 失败策略退避重试或上报，不要当业务冲突改命令重发 |
| 502/503 | `PROVIDER_UNAVAILABLE`、`SERVICE_UNAVAILABLE` | 区分有无副作用，unknown 必须核对 |

**`PROVIDER_CAPABILITY_UNSUPPORTED` 的两种落点（2026-11-25 修正）**：会话消息发送路径是 **HTTP 409**（`send_media` 能力非 `supported` 时 fail-closed，`Service/app/modules/conversations/outbound.py`，契约用例 `tests/integration/contracts/test_t04c_media_send_contract.py` 断言 409）；模板同步/预检场景它是 **Job 内 `error_code`**（`message_templates/service.py`），不对应任何 HTTP 422。本表此前把它误列在 422 行，已移正。

**幂等回读失败的落点（2026-11-26 E5b 修正）**：`message_template.sync` 与 `keyword_rule.create` 遇到两类幂等内部状态不一致时返回 **HTTP 500 `INTERNAL`**，不再伪装成 409——① `Idempotency-Key` 命中的是存活记录、但该记录指向的资源已不存在（lookup 与 1062 唯一键回读两路同口径，message 为「幂等记录指向的资源不存在」）；② 删除过期记录后只重试一次、仍无可回放赢家（落全局「内部错误」）。两者都经统一错误信封，带 `trace_id`。客户端按 **5xx 失败策略**处理：退避重试或上报并附 `trace_id`，**不得当成业务冲突去修正命令后重发**。真实业务冲突仍留在 4xx：同一 key 与不同请求内容 409 `IDEMPOTENCY_CONFLICT`，模板同步把幂等键用于不同连接 409。过期幂等记录本身不报错：服务端删除后重走正常创建。

机读工件口径记账（P5 评审 7/10/15 族，2026-09-24）：① operationId 以锁定工件 `Service/contracts/openapi.lock.json`（FastAPI 自动生成名，如 `post_api_v1_auth_password_resets_post`）为客户端生成权威，本文件与 OPENAPI-31 手写 `Postauth_*` 风格仅为文档层标签——全库统一改名挂独立小改，改名须同批重生成 TS 类型；② 实现层 `AUTH_ERROR_RESPONSES` 共享响应集对每条 auth 路由统一多声明 404/409/503/429 等（logout/login/password-resets 同款既有家族口径），上表七码表是语义码清单而非逐路径可达码穷举——两层各司其职，勿按表反删实现声明；③ 锁定工件相对本文件与 OPENAPI-31 存在 format/enum 保真缺口（status 裸 string、id 无 format:uuid、时间无 date-time）——保真补齐随 ① 的改名小改一并做，当前以 DTO 运行时校验（StrictRequest/uuid 路径参数）为行为权威。④ 422 声明覆盖（2026-11-27 复核）：锁定工件 **205 个操作全部声明 422**；手写 `OPENAPI-31.json` 为 **203 个**，仅缺 `GET /dashboard`、`GET /products`——锁侧这两条同样无参数、无请求体，运行时不产生 422，属**显式白名单省略**（`Service/tests/integration/contracts/test_handwritten_422_parity.py` 把白名单钉死为这两个键，多一个即失败）。手写这 203 条中 **98 条**用 `$ref: "#/components/responses/Err422"`（含本批新增 12 条），**105 条**为等价 inline（其中 2 条 description 不同但 schema 同指 `ErrorBody`）；全局凡 `$ref` 形态的 422，目标必须是 `Err422`。

### 分页、写入与版本

列表 query：`limit:int=20 [1,100]`、`cursor:string? <=1024`、各组允许字段；`q` 最长 120；时间窗 from/to 必须 RFC3339，from<to，普通查询最多 90 天候选。分页稳定排序 `occurred_at,id` 或 `created_at,id`，游标绑定查询和租户；变更筛选后旧 cursor 拒绝。租户绑定的实现口径（2026-09-23 记账）：当前以"锚点行须仍属本租户、否则 400"完成绑定（安全等价已评审），无 HMAC 签名——签名是否补齐待后续裁决。

业务创建/发送/计划/发布/作业/沙箱订单需 `Idempotency-Key`（16-128 ASCII）。T 绑定 tenant+actor_type+actor_id+operation+key；P 绑定 platform_membership+operation+key，不能依赖尚未创建的租户。候选 24h；重复同内容先重验当前权限，再返回原安全资源引用，不重复计量。消息另有持久 client_message_id+intent_hash 唯一约束，跨 24h 也不得重复发。key 内容不同 409。secret 一次性展示例外见 API08。登录/MFA、心跳、resume/ticket、分析批次用各自单次 token/event_id 规则，不缓存或重放认证凭据。

可变业务对象更新/接手需 `If-Match: "<version>"`，GET 返回 ETag；省略 428、冲突 409。有效幂等重放先验请求 hash/当前授权，再返回原资源，不能用已过期 ETag 拦截已成功的同一命令。发布位置以 body.expected_slot_version 作独立 CAS 例外，不同时要求 Publication 的 ETag；privacy/heartbeat/read-cursor 等专用接口按各自版本规则。批量最多 100 ID，先整体权限校验；没有定义语义的批量命令不暴露。

## 2. 公共 DTO 类型

Id/Time/V(n)/Money 使用数据模型的同名定义。以下 DTO 只允许列出的对外字段，禁止把 ORM 对象整个序列化。

| DTO | 输出字段 |
| --- | --- |
| `Member` | id、display_name、organization_id?、status、role_ids[]、version |
| `Tenant` | id、code、name、status、timezone、expires_at?、version；仅 P 管理接口 |
| `SessionView` | member、tenant_code、permissions[]、menus[]、expires_at；无会话 secret |
| `PlatformSessionView` | platform_member_id、display_name、permissions[]、authz_version、expires_at；没有 tenant_code/membership_id，不回 secret |
| `SupportSessionView` | support_session_id、grant_id、tenant_code、allowed_actions[]、resource_scope、expires_at；不返回被支持成员身份凭据 |
| `Connection` | id、name、note?、phone_masked?、status(SM03)、organization_ids[]、capabilities map、last_checked_at?、last_error_code?、version |
| `Conversation` | id、connection_id、contact_id、display_name?、last_message_at?、unread_count、archived、starred、assignee_id?、version |
| `Message` | id、conversation_id、direction、kind、body?、caption?、file_id?、message_template_id?、template_version?、locale?、purpose?、client_message_id?、status?(SM04)、next_attempt_at?、occurred_at、error_code?；内容需 message.read，业务依据/收件人快照不直接回前端 |
| `Contact` | id、display_name?、phone_masked、tags[]、marketing_eligible、suppressed、version；完整号码仅 contacts.pii.read 特权详情 |
| `Job` | id、kind、status(SM12.job)、processed、succeeded、failed、resource:{type,id,url}、result_resource?:{type,id,url}、error_code?、created_at、status_url、version；无通用任意结果 JSON |
| `ImportView` | id、status(SM05)、file_id、file_hash、mapping、mapping_hash、default_region?、counts、preview_rows（脱敏）、validation_job_id、processing_job_id?、version；ready 响应提供确认所需全部 hash 与 ETag |
| `PublicationSlot` | domain_id、slug、current_publication_id?、version；不存在时 version=0/current=null，读取不创建行 |
| `ApiKeyView` | id、name、prefix、scopes[]、expires_at?、status(SM11)、version；不返 hash |
| `KeywordRule` | id、phrase、mode、enabled、rule_version、version |
| `Campaign` | id、name、connection_id、message_template_id、status(SM06)、scheduled_at?、config_hash、counts、version |
| `TemplateVersion` | id、template_id、name、semantic_version、category、cover_url?、locales[]、status(SM08)、version |
| `PageConfig` | id、install_id、name、content、locales[]、service_regions:{mode,countries[]}、brand、version；服务地区仅说明，无 script/secret |
| `Publication` | id、page_config_id、slug、status(SM09)、snapshot_hash、published_at?、public_url?、version |
| `PublicPage` | slug、brand、layout_id、content、locales[]、privacy_version、enabled_features[]；不返回内部 config/tenant/secret |
| `VisitorSession` | F07.01-B 最小列：id、tab_id（visitor_tabs 行）、visitor_token（只存 hash，创建/resume 轮换）、expires_at、privacy_version；No-store、无 Cookie。analysis_consent/consent_version/heartbeat 属 T10/F16，本切片不建列、不接收。 |
| `VisitorConversation` | id、status(SM07)、assignee_id?、last_message_at?、message_count、unread_count、last_message_seq、my_read_seq、visitor_presence、transport_status、version；未读按当前主体，公开端不返回成员资料 |
| `Metrics` | from、to、timezone、definitions_version、values、dimensions；无数据为 null，绝不伪造零 |
| `Plan` | id、code、name、enabled、plan_version、entitlements[]、version |
| `File` | id、purpose、filename、declared_mime、detected_mime?、size_bytes、sha256?、status(SM12.file)、scan_engine?、scan_checked_at?、error_code?、references:[{type:"contact_import"/"export",id,status}]、expires_at?、created_at、updated_at、version；无 storage_key、upload token/hash、绝对路径或对象 URL |
| `SettingView` | namespace、key、value?、secret_configured、version；秘密字段 value 不返回 |
| `DemoOrder` | id、items（名称/规格/数量/单价快照）、subtotal_minor、shipping_minor、amount_minor、currency、merchant_snapshot、delivery_snapshot（虚构收件人/脱敏电话/虚构地址）、purchase_notice_snapshot、status(SM13)、expires_at、version、sandbox=true；order_token 创建/同 V 恢复时返回，No-store |

复杂字段 `content/brand/counts/entitlements/dimensions` 必须在 DOC04 转为 schema，不能保持任意 object 直接开始开发。

补充字段白名单：Tenant.description?、Member.contact_phone_masked?、Plan.description?/sort；相应创建/PATCH 可设置适用的 description/sort。M 的成员联系资料 PATCH 可接 contact_phone（加密存储），但不能凭修改此字段获得手机号登录认证。公告 organization_ids 必须至少一个获权组织，空集合不能隐式表示全租户。

任何要求 If-Match 的资源，GET 详情和成功写入 DTO 均须包含该资源 version 并返回 ETag，包括 visitors、service-invitations、privacy-requests、settings head、demo-orders；不能以列表行时间戳代替版本。专用 CAS 字段（slot/consent）例外依各自定义。创建面例外（2026-09-23 P4 记账）：`POST /support-access-requests/{id}/approve` 的 201 只回 Location、不回 ETag——If-Match 校验的是被批准的申请行（申请 version 见创建 201 的 ETag 或列表 DTO 的 version 字段；申请无单资源 GET 详情面），响应 DTO `SupportAccessGrantView` 按定义无 version 字段（grant 撤销走 DELETE 软删、无 CAS 更新面），属记录在案的例外而非缺陷，勿当 bug 修。

## 3. 接口组

### API01 身份（F01）

| 方法 / 路径 | 身份 / 输入 | 成功输出 | 业务约束 |
| --- | --- | --- | --- |
| POST `/auth/login` | O：tenant_code:V(32)、username:V(254)、password:V(128)、remember:Bool=false、captcha:{id,answer} | 200 SessionView+Cookie，或 202 challenge_id/expires_at | 验证码规则见第5节；MFA 不跳过 |
| POST `/auth/mfa/verify` | O：challenge_id:Id、code:V(8) | 200 SessionView+Cookie | 单次挑战、限失败次数 |
| POST `/auth/mfa/step-up` | M+CSRF：code:V(8) | 204 | 验 TOTP 后只置当前会话 `mfa_verified=1`（不换发会话、不回 Cookie，不跨会话传播）；成功计数清零与会话置位同事务提交，若并发撤销使置位失败则不清零账号共享预算；无 MFA 绑定 → 403 FORBIDDEN 固定文案指路绑定；验证码错误 → 401 MFA_CODE_INVALID 并计数，同一账号 5 次/15 分钟后 → 429 RATE_LIMITED+Retry-After；会话已撤销 → 401 SESSION_REVOKED；MFA 凭据不可用（密钥环解不开 envelope）→ 503 SERVICE_UNAVAILABLE（不回落成验证码错误） |
| GET `/auth/me` | M | 200 SessionView | 返回当前有效授权，不用缓存旧角色 |
| POST `/auth/logout` | M+CSRF | 204 | 持久撤销当前会话 |
| POST `/auth/password-resets` | O：tenant_code、email | 202 固定 received=true；滥用 429 RATE_LIMITED+Retry-After | 不返回实际用户/通知结果；同 tenant\|email 恒计数 5 次/15 分钟锁定，命中与未命中对 429 同形（防枚举，记账 2） |
| POST `/auth/password-resets/confirm` | O：token:V(256)、new_password:V(128) | 204；未知令牌 404、已消费 409、过期 410 | 单次消费、吊销旧会话 |
| POST `/auth/switch-tenant` | M：tenant_code | 200 SessionView+新 Cookie | 必须已属于目标租户；**目标成员持管理员权限时需 MFA step-up**——目标有效权限 ∩ `ADMIN_PERMISSIONS` 非空且当前会话 `mfa_verified=0` → 403 FORBIDDEN 单一固定文案指路 `POST /auth/mfa/step-up`（restricted 降级路径同适用，非管理员目标不看该标记），通过后新会话继承该标记；切换后原会话与派生自 session_id 的旧 CSRF 同失效，客户端须重取 `/auth/csrf` 再发后续写请求 |
| GET `/auth/sessions` | M | 200 会话 id/status/expires_at/last_seen_at 列表 | 只本人或专用管理权；不回 token |
| DELETE `/auth/sessions/{session_id}` | M+CSRF | 204 | 本人/授权管理员撤销 |

SessionView 增加 access_mode:normal/restricted、authz_version。账号参数 username 在本租户匹配唯一 login_name 或 email；不跨租户搜索。租户到期/停用时，有权管理员认证成功可取得 restricted 会话，仅允许财务查看、正规解除接入、隐私请求等明确名单，不让通用 TENANT_DISABLED 把这些通道全部封死。

平台认证独立：POST `/platform-auth/login` O {email,password,captcha:{id,answer}} -> 202 {challenge_id,expires_at}，必须 MFA；POST `/platform-auth/mfa/verify` O {challenge_id,code} -> 200 PlatformSessionView+platform Cookie；GET `/platform-auth/me` P；POST `/platform-auth/logout` P+CSRF -> 204。其 challenge audience=platform，不能拿 tenant challenge 换 P。响应中的 `challenge_id`/`enrollment_challenge_id` 是短时一次性 bearer capability；G 表用独立 row id，`challenge_hash` 存 capability 的 ASCII_BIN SHA-256，服务按 hash 查找/原子消费，不以 capability 作为主键明文存储。

初始平台管理员由经授权运维一次性初始化批准的 user/platform_membership/platform_roles，并完成应用 MFA 绑定，不提供公开 bootstrap API。首次 tenant 管理员 MFA 绑定 POST `/auth/mfa/enrollments` 与 `/{enrollment_id}/confirm` 使用 login 返回的 5 分钟 `enrollment_challenge_id`（O challenge-bound 请求；必须校验 Origin、tenant audience、purpose、期限和状态），返回 201 {enrollment_id,otpauth_uri,expires_at}（URI 只展示一次、No-store）；同一 challenge 重复 start 返回 409，不再透露 URI，需重新登录取得新 challenge。确认后才允许普通登录。已绑定账户改绑另需 M+旧 MFA+密码再验证；T02-P1 尚不实现此分支，暂返回 STATE_CONFLICT。平台端 MFA 绑定使用独立 platform enrollment challenge，不能和 tenant challenge 互换。MFA 重置仅审计后的恢复流程，不能重置密码就关闭 MFA。CSRF token GET `/auth/csrf` M 或 `/platform-auth/csrf` P 获取，与对应 session 绑定；登录入口也校验允许 Origin。

首次尚无 MFA 时登录可返回 202 {enrollment_challenge_id,expires_at}，只允许匿名的 challenge-bound `POST /auth/mfa/enrollments` 与 `POST /auth/mfa/enrollments/{enrollment_id}/confirm` 完成首次绑定；这两个请求必须校验 Origin、挑战用途/audience/期限，challenge 是 5 分钟单次预认证能力且无 M session。已绑定 MFA 的变更必须验证旧 MFA 和当前密码；T02-P1 不提供该路径并返回 `STATE_CONFLICT`，后续计划实现时须要求 M+CSRF。丢失 MFA 使用审计后的运维恢复流程。`otpauth_uri` 仅本应用身份绑定，不涉及 WhatsApp 消费者登录。

OAuth/短信接口受 DEC07，尚未冻结 provider callback 细节，不假造真实可用接口。

### API02 租户组织成员（F02）

P：GET/POST `/tenants`，GET/PATCH `/tenants/{tenant_id}`。CreateTenant={code:V(32),name:V(80),timezone:V(64),plan_id:Id,admin_email:V(254),expires_at:Time?} -> 201 Tenant；**红字（2026-09-23 记账）**：admin_email/plan_id 当前接受但不持久化——DATA-MODEL-SPEC §3.1 tenants 无对应列，初始管理员开通与套餐绑定语义无权威口径，处置三选一（响应字段明示未持久化 / 契约红字标注 / rev6 加列落库）待用户裁决，本标注即现行声明。PATCH 仅 name/description/timezone/expires_at/status/plan_id，If-Match（六字段与 §2 补充白名单、OPENAPI PatchTenantRequest 三处同步，description 在列）。域名通过 POST `/tenants/{tenant_id}/domains` {host} -> 201 验证意图，不立即生效。

M：GET `/organizations`（organizations.read 权限），POST `/organizations`（organizations.create 权限），PATCH `/organizations/{id}`、POST `/organizations/{id}/disable`（organizations.update 权限；disable 为 POST 停用动作，不带 If-Match——以行级 rowcount CAS 兜竞态，是 §1"可变对象更新需 If-Match"总则的路径级例外，2026-09-23 记账）；restricted 会话按 RESTRICTED_ALLOWED_PERMISSIONS 裁剪后缺码一律 403。输入 name,parent_id?,kind，输出 id/name/parent_id/kind/enabled/version。变更父节点必须防环/同租户。成员 GET `/members`（members.read 权限），POST `/members/invitations`（members.invite 权限，restricted 会话裁剪后 403）{email,login_name,organization_id?,role_ids[]} -> 202 Job，resource 指向 invitation：Job `resource.url` 指向 `GET /members/invitations/{id}`（脱敏详情），`status_url` 指向 `GET /jobs/{id}`；202 响应信封另携 `invitation_token` 明文——仅此一次展示，库存 sha256，任何读取面不再回显。GET `/members/invitations/{id}` M（members.invite 权限）-> 200 脱敏视图（email_masked 不回全址，不含令牌与 token_hash）。PATCH `/members/{id}`（members.update 权限；role_ids 变更受授权天花板——目标角色权限码并集须为调用者可授予集，越权 403 FORBIDDEN、details 逐码列出，member_roles 零写入；display_name/organization_id/status 变更不触发天花板） {display_name?,organization_id?,status?,role_ids?} -> Member。POST `/invitations/accept` O {invitation_token,login_name?,new_password?,current_password?}：新身份可设置密码（不设密 422 VALIDATION_FAILED）；已存在 user 必须携带 current_password 完成本人归属证明（缺失或错误 401 INVALID_CREDENTIALS），不能凭其他租户管理员发出的邀请覆盖全局密码（请求携 new_password 一律 422 VALIDATION_FAILED，归属证明通过也不写入）。原子消费邀请并绑定仍有效角色，201 Member；重放 409 STATE_CONFLICT，过期 410 TOKEN_EXPIRED，未知令牌 404。邀请有效期 TTL=7 天为工程默认值（实现常量 `_INVITATION_TTL`，2026-09-23 记账防环境漂移——契约未冻结该值，调整只改常量，读取面如实回显列值）。

M GET `/domains` -> 当前租户域名 id/host/verified_at/enabled/version；P GET `/tenants/{tenant_id}/domains` 同 DTO。P POST `/tenants/{tenant_id}/domains/{id}/verify` {} -> 202 JobView；Job 写入 global `platform_job_runs` 且 `status_url=/api/v1/platform-jobs/{id}`。同域同版本已有 pending/running/retrying Job 时返回同一 Job；域已验证返回 409 STATE_CONFLICT。普通 verify 与 H1C retry 共用 domain 行锁和活动 Job 检查，同域同版本最多一个活动 Job。独立 worker 在 DNS 前重验发起 membership/User 仍 active 且具备 `platform.tenant.update`，只查询精确 host 的 TXT，剥离 `wa-domain-verification=` 后与库存 token SHA-256 常量时间比较；成功才设置 verified_at/enabled 并递增 domain version。DNS 未传播/瞬时错误最多五次，耗尽落 `DNS_RETRY_EXHAUSTED`。M 不能自行设置 verified_at；任何验证入口都不探测用户 HTTP URL。

禁用角色/成员/租户后任务和 API 同步失权。删除已引用资源用 disable/removed/archived，不生成物理级联删除。

### API03 角色菜单支持访问（F03）

M：GET/POST `/roles`，GET/PATCH `/roles/{id}`，GET `/permissions`、`/menus`。角色输入 name、permission_codes[]、enabled?；输出 id/name/permission_codes/enabled/version；调用者不能授予自己无权授予的 scope。资源授权 POST `/resource-grants` {subject_type,subject_id,resource_type,resource_id,actions[],expires_at?} -> 201 脱敏授权；DELETE `/resource-grants/{id}` -> 204。

P 提交 POST `/tenants/{tenant_id}/support-access-requests` {reason,requested_actions[],requested_resource_scope,expires_at} -> 201 request；M 具有 support.approve 才能 POST `/support-access-requests/{id}/approve` {allowed_actions[],resource_scope,expires_at}+If-Match -> 201 限时 grant。申请者不能自批；未批准不创建支持身份。撤销 DELETE `/support-access-grants/{id}` -> 204。

P GET `/tenants/{tenant_id}/support-access-requests`；M GET `/support-access-requests`，查看各自有权待办。批准请求增加 resource_scope，必须是原申请范围的子集。P POST `/tenants/{tenant_id}/support-sessions` {grant_id} -> 201 SupportSessionView+support Cookie；每次请求重验 P 会话、grant 和资源范围，S 到期/退出 DELETE `/support-sessions/{id}` -> 204。直接用 P 请求租户消息仍拒绝。

S 只读注册表白名单：GET `/support/members` -> 200 SupportMemberView 列表，GET `/support/organizations` -> 200 SupportOrganizationView 列表（均身份 S，带 §1 列表分页 limit/cursor）。S 可访问的每个只读路由都在服务端注册表显式登记，默认拒绝：未登记动作 403 FORBIDDEN、未挂载路径 404、会话 allowed_actions 不含目标动作 403、只读路径上的写方法 405。输出是脱敏投影——SupportMemberView 取 §2 Member 白名单减 version（S 无写面、无 If-Match 场景），不含联系方式类扩展字段；SupportOrganizationView 取组织字段 id/name/parent_id/kind/enabled，同样无 version。列表按 grant.resource_scope 行级过滤：对象内 member_ids 点名优先，缺该键按 organization_ids 精确圈组织（不级联子树），键缺失或形状不可识别一律空列表，数组形状按本资源 id 收口——该 key 语义是当前实现口径，冻结待 DEC。

### API04 工作台与目录（F04）

GET `/dashboard` M（tenant.read），v1 不声明 from/to/timezone（随 T10 指标数据源一并冻结）-> 200 SingleEnvelope{data:DashboardView}。DashboardView={status:"ok"|"partial",metrics:DashboardMetrics|null,recent_conversations[],rankings[],errors[{source:"metrics"|"recent_conversations"|"rankings",code:"SOURCE_NOT_READY"|"SOURCE_FAILED"}]}；数据源未接入固定 status=partial 且禁止零填补。GET `/products` M（tenant.read）-> 200 SingleEnvelope{data:ProductCatalogItem[]}（固定容量目录不分页），item={code,name,availability:supported/unsupported/unverified,reason_code?}；无后台供应商连接的目录不显示“已启用”，未验证能力一律 unverified。失败数据源返回显式 partial/errors，不用零填补。

### API05 企业连接（F05）

GET `/provider-configs` M（connections.read）-> ListEnvelope{id,name,provider,enabled,secret_configured,capabilities}；POST `/provider-configs` M（connections.create）{name,provider:"evolution"} -> 201 脱敏配置。T03 的 Evolution base URL 与 apikey 来自部署环境变量 `EVOLUTION_BASE_URL`、`EVOLUTION_API_KEY`，tenant 请求/响应均不得携带；`secret_configured` 由部署配置派生。DELETE `/provider-configs/{id}` M（connections.update）仅无连接依赖时允许。GET `/connections` M（connections.read），query q/status/organization_id，limit/cursor -> ListEnvelope；POST `/connections` M（connections.create）{name,provider_config_id} -> 201 Connection(pending_authorization)；GET/PATCH `/connections/{id}` M-read，PATCH M（connections.update）仅 name/备注 + If-Match；POST `/connections/{id}/onboarding` M（connections.create）-> 首次 201、已存在有效 pending intent 时 200，返回 OnboardingIntentView={intent_id,connection_id,status:"pending_authorization",qr_code:"data:image/png;base64,..."|null,expires_at}。qr_code 为最新短时二维码，响应 `Cache-Control:no-store`；重复 POST 返回同一 intent 的最新二维码，不重复创建实例或意图。provider 实例名与 apikey 均只在服务端。

POST `/connections/{id}/assignments` M（connections.update）{organization_id,actions[]} -> 201 assignment；POST `/connections/{id}/check` M（connections.update）-> 202 Job；POST `/connections/{id}/revoke` M（connections.revoke）-> 202 Job，本地立即 disabled；POST `/connections/{id}/archive` M（connections.revoke）-> 200 Connection；GET `/connections/{id}/capabilities` M（connections.read）-> 能力 map；GET `/connections/{id}/events` M（connections.read），limit/cursor -> ListEnvelope<ConnectionEventView>。

T05-A 起，`GET /connections` 与 `GET /connections/{id}` 明确接受 M 或 K；OpenAPI 安全为 `[{M:[]},{K:[]}]`。K 使用 `X-API-Key` 且只以 key 的 `connections.read` scope 和 `resource_scope.connection_ids` 读取；范围过滤在 SQL 分页前执行。M/K 同时出现、K 调用连接写接口或其他未启用路由统一 401。其余 API05 仍为 M-only。

Webhook 入口 `POST /webhooks/provider/{connection_id}` 不使用 M 会话：Evolution 配置自定义 `X-WA-Webhook-Token`，服务端常量时间校验；正文中的 `apikey` 在落库前删除。事件以 `sha256(event|instance|date_time|message_id?)` 去重，先写 `connection_event_inbox` 再异步更新连接状态。

不提供面向他人账号的 consumer pair-code、qr-login、restore、credentials/export 等接口；企业自有账号经 provider 适配层完成扫码/配对 onboarding，会话凭据仅存 provider 侧。

### API06 对话消息（F06）

T04-A 冻结子集：本轮只开放 M 身份和 F06.01 的收消息/本地会话闭环；K 身份延期 T05，POST messages、reply-bases、发送 worker、回执和 unknown 核对延期 F06.02。群组、历史全量和外部资料继续按 DEC12 返回 unverified/unsupported。

联系人身份内部以 `contact_identities` 承载 Evolution 的 `@lid` 与 `@s.whatsapp.net`，`contacts.phone_e164` 仅在可确认手机号时填写且可为空；不把 LID 反推为手机号。已读游标持久化为 `conversation_reads.last_read_seq`，API 继续提交 `last_message_id`，服务端解析为对应 `messages.seq`。

GET `/conversations` M/K-read query connection_id/q/archived/starred/unread；GET `/conversations/{id}` -> Conversation；PATCH `/conversations/{id}` M {archived?,starred?} -> Conversation；POST `/conversations/{id}/assign` M {membership_id} + If-Match -> Conversation；POST `/conversations/{id}/read` M {last_message_id} -> 204（本人游标）。

T04-A 机读冻结：GET `/conversations` M（messages.read），query connection_id/q/archived/starred/unread/limit/cursor -> ListEnvelope<ConversationView>；POST `/conversations` M（conversations.create）{connection_id,contact_id}+Idempotency-Key -> 201 新会话/200 既存；GET `/conversations/{id}` M（messages.read）-> ConversationView；PATCH M（conversations.update）{archived?,starred?}+If-Match -> ConversationView；POST `/conversations/{id}/assign` M（conversations.assign）{membership_id}+If-Match -> ConversationView；POST `/conversations/{id}/read` M（messages.read）{last_message_id} -> 204；GET `/conversations/{id}/messages` M（messages.read）limit/cursor -> ListEnvelope<MessageView>；GET `/messages/{id}` M（messages.read）-> MessageView。ConversationView={id,connection_id,contact_id,contact_display_name,phone_masked,external_chat_id,last_message_at,last_inbound_at,unread_count,archived,starred,assigned_membership_id,version}；MessageView={id,conversation_id,connection_id,direction:inbound/outbound,kind:text/media/template,body?,caption?,file_id（必有键、值可为 null）,external_message_id?,message_template_id?,template_version?,locale?,occurred_at,status?,error_code?,version,reconciliation_required?}。`body?/caption?/external_message_id?/status?` 可缺省且值可为 null；`file_id` 必返键（media 之外也可能为 null）；`reconciliation_required` 只供 M 视图按服务器待对账预留派生，默认 false；`error_code?` 可缺省且值可为 null、最大长度 80、值域不闭集（保留 provider 透传码与既有业务码，不枚举固定错误码）；`error_code` 与 `reconciliation_required` 只供 M 视图，K `ApiMessageView` 不得暴露 `error_code` 或 `reconciliation_required`。跨租户/无权资源统一 404 或 403，不返回正文。

T04-B F06.02A 冻结子集：本轮只开放 M 身份、纯文本、purpose=`service`、business_basis.type=`inbound_reply` 的外发闭环；K/API key、媒体、模板、营销、群组、历史全量与通用 retry 继续延期。

F06.02B 入站媒体冻结子集：可信 Evolution 私聊 `imageMessage`/`documentMessage`
创建 `kind=media` 消息和一对一 `message_attachments`，状态为
`pending_fetch/fetching/retrying/scanning/ready/rejected/failed`。独立 worker
只按同 tenant+connection 的精确 `external_message_id` 调用
`POST /chat/getBase64FromMediaMessage/{instance}`；解码前和真实字节均受
`file_upload_max_bytes`（默认及上限 10 MiB）约束。字节进入私有隔离区后创建
`files(purpose=message_attachment, created_by=null)`，真实 MIME 必须属于
JPEG/PNG/WebP/PDF/TXT/DOC(X)/XLS(X)/PPT(X) 且与 provider 声明一致，ClamAV
clean 后才可读。精确消息关联只使用请求体 `message.key.id`；Evolution 媒体
响应不回显该 key，响应 `mediaType` 必须与 attachment 的 image/document 类型一致。

`MessageAttachmentView={status,media_type:image/document,filename?,mime?,size_bytes?,downloadable,error_code?}`。M `MessageView` 返回嵌套 attachment，K `ApiMessageView` 不返回附件、caption、file_id 或供应商 ID。`POST /messages/{id}/attachment-tickets` 要求 M、`messages.read` 和 CSRF，返回 60 秒、同 member/M auth session 的 `ticket_url/expires_at`；实际字节继续走 `/file-downloads/{ticket}`，每次读取重验 session、member、tenant、`messages.read`、附件和 File ready。JPEG/PNG/WebP 可 inline，文档使用 attachment disposition。消息附件不出现在通用 `/files` 列表/详情/票据/删除中，只能由 Contact 隐私擦除删除字节。

D11 媒体库（本人外发附件历史，只读）：M `GET /message-attachments`（完整路径 `/api/v1/message-attachments`，`servers` 已含 `/api/v1`）要求 M 会话 + `messages.send`，不要求 `files.read`。固定 `tenant_id=当前租户 AND created_by=当前成员 AND purpose=message_attachment AND status=ready`，再按发送端 MIME 白名单（`image/jpeg`/`image/png`/`image/webp`/`application/pdf`）与 `file_upload_max_bytes` 过滤；只列规范字节值，非规范存量不进入结果集，服务端不做归一。`limit` 取 1–100（默认 20），越界或非整数 422；`cursor` 为 `(created_at DESC, id DESC)` 键集游标，HMAC 签名并绑定租户、成员、列表版本与 MIME/大小过滤，只接受无填充 Base64URL（标准字母表 `+/`、补 `=`、多余字符、篡改或换租户/成员一律 400 `INVALID_REQUEST`），不要求锚点行仍可见。`MessageAttachmentLibraryView={id,filename,detected_mime,size_bytes,created_at}`（`additionalProperties:false`），不返回成员 ID、存储键、hash、扫描细节、引用关系或 URL；不提供下载、预览、删除或票据，不复用 `/files`。成功响应 `Cache-Control: private, no-store`。列表命中只表示文件符合筛选，不代表可发送；发送端仍实时校验会话、联系人、连接、能力、文件状态与额度。

T05-C K 只读冻结子集：API key 可声明 `messages.read`。K 使用 `X-API-Key` 且无 M Cookie 时，只可 GET `/conversations`、`/conversations/{id}`、`/conversations/{id}/messages`、`/messages/{id}`；所有会话/消息必须属于 `resource_scope.connection_ids`，范围过滤在 SQL 分页前执行，cursor 锚点也必须仍在授权连接范围内。K 会话 DTO 不返回成员专属 `unread_count`、`assigned_membership_id` 或原始 `external_chat_id`，只返回联系人展示名、脱敏手机号和必要会话元数据；K 消息 DTO 返回正文、方向、类型、时间、状态和版本，不返回 `caption`、`file_id`、`external_message_id` 等供应商/媒体内部字段。K 的 `q` 仅匹配联系人显示名，不搜索完整或部分手机号、外部 JID。K 请求未读筛选返回 403；reply-bases、mark-read、PATCH、assign、ensure、POST messages、API key/auth 和其他写接口统一 401。M 的原读取行为不变。

GET `/conversations/{id}/reply-bases` M（messages.read），query limit∈[1,50] 默认 20 -> SingleEnvelope<ReplyBasesView>。ReplyBasesView={conversation_id,connection_ready,allowed_purposes:["service"],bases:ReplyBasisView[],template_bases?}；ReplyBasisView={type:"inbound_reply",id,body_preview≤160,occurred_at}；`template_bases` 仅在本成员同时具备 `messages.read`+`messages.send`、连接/收件人就绪且 `send_template=supported` 时返回：inbound_reply 带 UTC 到期时间（同连接可信入站 + 可配置窗口，默认 24h；本地假设），marketing_consent 只给当前已生效 grant 的 type/id、`expires_at=null`（不绑连接、不虚构 TTL），不含证据文本/号码/来源。只返回同 tenant、同 conversation、direction=inbound、kind=text 且存在可信 external_message_id 的消息；按 seq 倒序；不返回凭据或业务证明全文。connection_ready 只表示发送前静态条件（active 连接、非空外部会话、未抑制联系人），不替代发送事务和 worker 的实时复核。

POST `/conversations/{id}/messages` M（messages.send）+CSRF+Idempotency-Key -> 202 SingleEnvelope<MessageView>，新消息 status=`queued`。请求为闭集 TextMessage={client_message_id:uuid,kind:"text",text:1..4096,purpose:"service",business_basis:{type:"inbound_reply",id:uuid}}，不接受媒体、模板、营销、tenant/sender/provider/recipient 字段。依据必须是同 tenant、同 conversation 的可信 inbound text；连接必须 active、联系人未抑制/擦除且 conversation.external_chat_id 非空。

发送事务以 tenant+initiator_type=`member`+initiator_id+client_message_id 唯一。同一 ID 与 intent_hash（规范化 client id、conversation、recipient、文本、purpose、basis）返回原消息且不重复预留额度；同一 ID 不同 hash 返回 409 STATE_CONFLICT。首次请求同事务锁定 quota_buckets 的 `messages` 周期桶、预留 1 单位、递增 conversation.last_message_seq 并写 queued Message；没有桶返回 409 QUOTA_NOT_CONFIGURED，额度不足返回 409 QUOTA_EXCEEDED。T05/T11 才提供配额管理 UI、套餐和账单。

独立 message worker 每次领取 queued 消息后重新校验 tenant、成员当前 messages.send、连接、联系人、同会话依据和 intent 字段，先写 message_policy_checks allow/deny 与 delivery_attempts（submitting 前 outcome=null），再调用 Evolution `POST /message/sendText/{instance}`。明确接受 -> accepted 并保存 external_message_id/attempt accepted/额度 consumed；明确 4xx 拒绝 -> failed 并释放预留；超时、网络异常、5xx 或成功响应缺 external ID -> unknown、额度 reservation 转 reconciliation_required，不自动重发。请求前权限撤销/依据或连接失效 -> cancelled 并释放尚未使用额度。

F06.02C 单条模板发送（已实现入队 + mock worker；真实 provider `send_template` `not_run`，能力保持 `unverified`）：`kind="template"` 七字段全必填；`purpose=service` 只配 `inbound_reply`、`marketing` 配 `marketing_consent`（F11.01-B 的 campaign 消息例外地用 `business_basis_type=campaign_dispatch` + `business_basis_id=campaign.id`，见 API11 F11.01-B 段）。入队顺序：会话 404 → 依据可见性 404 → 幂等重放 → 外部收件人/连接/联系人 409（含联系人已撤回/擦除硬拒绝 → 409 `STATE_CONFLICT`）→ `send_template` 能力 409 → 模板 404/跨连接 422 → `approval!=approved` 422 `TEMPLATE_NOT_APPROVED` → 受控 `send_v1` 声明缺失 422 `TEMPLATE_NOT_SENDABLE` → 类别/locale/变量 422 `VALIDATION_FAILED` → service 服务窗关闭 409 `SERVICE_WINDOW_CLOSED`（同 tenant+conversation+connection 的可信入站后 N 小时，默认 24h、服务端可配置；到期时间带 UTC 偏移；本地/mock 假设，非 provider 验证）→ marketing 资格缺失/无当前已生效 grant/引用非最新 → 409 `CONSENT_MISSING`（按联系人 + channel=whatsapp 取最新已生效事件，不绑连接、不虚构 TTL；引用的 grant 必须正是当前最新一条）→ 入队。模板消息本轮不创建 `QuotaReservation`、不读写 `quota_buckets`（DEC09 pending）；M `MessageView` 只新增 `message_template_id/template_version/locale`，不返回变量值，K/访客视图不变；`reply-bases` 的 `template_bases` 见该端点定义。worker 本地/mock 已实现：前置条件不满足 → `cancelled` + 具体错误码，模板自身问题 → `failed`，超时/5xx/无可信外部 ID/提交后租约丢失 → `unknown`，不重发、不降级。

F21.02-E 增加同一消息机件的恢复与对账语义，不改变上述 HTTP 契约。独立
`message_reconciliation_worker` 默认把超过 120 秒、attempt 未结束且
same-generation 仍为 `submitting` 的消息收敛为
`unknown/worker_lease_lost`；reservation 转 `reconciliation_required`，
bucket reserved 保持占用。可信 webhook 仅按同 tenant+connection 的精确
external message ID，或合法 UUID 且精确匹配 outbound `client_message_id`
的 correlation 绑定。accepted/delivered/read 把待对账预留结算为 consumed；
confirmed failed 结算为 released；delivered/read 后的迟到 failure 不回退、
不释放已消费额度。unknown 永不重新入队或自动重发。

F21.02-I 不增加 HTTP API 或权限，只为有非空 `external_message_id` 的 outbound
`unknown` 消息增加 provider 主动只读对账。Evolution v2.3.7 按精确
`POST /chat/findMessages/{instance}` `where.key.id` 查询；adapter 只返回外部
ID 和归一化 accepted/delivered/read/failed 状态，正文、remote JID、push name、
context 和原始响应不进入领域记录或日志。worker 使用既有
`messages.next_attempt_at` 做有界领取和退避，重新锁定同 tenant+connection
未知消息后应用最强正向证据；read > delivered > accepted，只有无正向证据的
纯 failed 才释放额度。空集合、未知 ID、超时、5xx、无效响应和 connection
不 active 保持 unknown/reconciliation_required。Evolution v2.3.7 `sendText`
没有客户端 correlation 字段，因此数据库从未保存 external ID 的消息禁止按
号码、正文、时间或 provider DB 内部行 ID 猜测，也不提供 retry/人工成功接口。

SEND_MESSAGE_UPDATE 与 MESSAGES_UPDATE 回执先进入耐久 receipt 记录，只按 tenant+connection+external_message_id 关联消息，不按号码或时间猜。状态映射 PENDING/SERVER_ACK→accepted、DELIVERY_ACK→delivered、READ/PLAYED→read、ERROR/FAILED→failed；accepted<delivered<read 单调合并，late failed 不覆盖已投递事实。早到未匹配回执 message_id=null，发送响应拿到 external ID 后再绑定。没有通用 retry 接口。

以下会话创建、媒体/模板、营销依据和 K 发送段落原为远期候选契约。**其中会话创建、文本发送与媒体发送已经落地并进入 runtime + 锁定工件（会话创建/文本发送为 T04-A/B，媒体外发为 T04-C；手写 OpenAPI 当前 **205 operations / 262 schemas**（手写件 `docs/api/OPENAPI-31.json` 计数；运行时锁 `Service/contracts/openapi.lock.json` 为 205 operations / 301 schemas），2026-11-26 D11 合入后以 `make check-contract-coverage` 实测），相关段落冻结为已实现口径**：`POST /conversations/{id}/messages` 按 `kind` 判别接受 `text`/`media`，媒体 `file_id` 必填、`caption` 可选、四码 `MEDIA_FILE_NOT_READY`/`MEDIA_TYPE_UNSUPPORTED`/`MEDIA_TOO_LARGE`/`PROVIDER_CAPABILITY_UNSUPPORTED`，出站媒体 `attachment` 恒 `null`。**F06.02C 模板发送已在本地/mock 实现（真实 provider `send_template` `not_run`，能力保持 `unverified`）；完整营销场景/`verified_request` 与 K 发送仍是候选；F06.02C 的 `marketing_consent` 本地已支持**，其余不属于已冻结运行时能力；K 只读且不能 ensure、reply-bases 或发送。

POST `/conversations` M/K-create {connection_id,contact_id} +幂等 -> 201 Conversation；若同 tenant+connection+contact 已存在则 200 原对话。先校验联系人来源、连接/联系人资源权限，创建仅本地空线程，不打开官方服务窗口、不自动发送。external_chat_id 允许 null，首次可信供应商事件再补齐。营销 worker 调用同一领域 ensure_conversation，不要求收件人先发过消息。

GET `/conversations/{id}/messages` M/K-read 游标 -> Message[]；POST 同路径 M/K-send +幂等 -> 202 Message。请求为以下三种之一，互斥且不接受 tenant、sender、provider URL：

- TextMessage={client_message_id:Id,kind:"text",text:V(4096),purpose:"service"}。
- MediaMessage={client_message_id:Id,kind:"media",file_id:Id,caption:V(1024)?,purpose:"service"}。
- TemplateMessage={client_message_id:Id,kind:"template",message_template_id:Id,locale:V(16),variables:map<string,string>,purpose:"service"或"marketing"}。

上述请求共同增加 business_basis:{type:"inbound_reply"或"verified_request"或"marketing_consent",id:Id}；F06.02C 本轮只接受 `inbound_reply`（配 service）与 `marketing_consent`（配 marketing），`verified_request` 后置。服务端核对依据属于同 tenant/contact/connection 且当前有效，并匹配 purpose、官方模板类别与服务窗口；不能仅凭客户端填写 purpose=service 绕过营销限制。营销必须有对应最新同意和审批模板。无 inbound 服务依据的首条消息只能使用官方允许的已审批模板和已验证请求/营销同意，不能发普通自由文本。

依据关联的具体规则：inbound_reply 引用同对话可信 inbound message；verified_request 引用同联系人/连接的 service_requests；marketing_consent 引用同 tenant/contact/channel/purpose 的 consent_events（租户内联系人同意不是单个连接外键，但发送连接必须有权使用该用途）。不得因为 consent 行没有 connection_id 而拒绝合法同意，也不得跨企业借用同意。

发送事务保存不可变 recipient/intent/content、purpose、initiator_type/id、business_basis、policy_version；客户端不得覆盖这些服务端确认值。worker 每次从持久 message 加载并重新查询当前成员/key、退订/同意/服务窗口，写 message_policy_checks；重启不能默认用途为 service。POST `/service-requests` M 专用权限 {contact_id,connection_id,evidence_ref,expires_at} -> 201 已审核依据，查核行为留审计；不能由未认证访客凭空创建 verified_request。

GET `/messages/{id}` -> Message（含 version），用于 unknown 核对；不提供不受约束的 retry 发送接口。迟到/乱序证据合并依 SM04；stale submitting 由独立 worker 收敛为 unknown，可信 external ID/UUID correlation 才可继续推进并结算额度。accepted/delivered/read 不回退。GET `/conversations/{id}/reply-bases` M/K-read -> 当前允许用途和最小依据 id/type/expiry，敏感证明内容不返回；没有有效依据则拒绝发送。

POST `/messages/{id}/reconciliation`：仅 M（`messages.reconcile`、MFA 会话、同 Origin、CSRF、精确 `If-Match`、16-128 ASCII `Idempotency-Key`）-> 200 `SingleEnvelope<MessageReconciliationResult>`，响应 `Cache-Control: private, no-store` 且 ETag 为补账后的消息版本。请求闭集 `{target_status,evidence_kind,evidence_ref,observed_at}`：target 仅 accepted/delivered/read/failed，evidence_kind 仅 provider_export/support_ticket，evidence_ref 为 1-255 位安全引用，observed_at 必须带时区且在消息发生时间前 5 分钟至服务器当前时间后 5 分钟窗口内。仅 `outbound`、`text`、`unknown` 且存在 `reconciliation_required` 消息额度预留的消息可执行；accepted/delivered/read 消费预留，failed 释放预留。消息、额度、不可变补账记录、审计与幂等记录同一事务；同一 key/hash 重放返回原结果，不同 hash 409。跨租户消息 404；缺 If-Match 428；陈旧版本/无待对账预留/已有补账记录 409；非法字段/窗口 422。该命令不调用 provider、不重发、不猜 external ID、不接收 URL/body/JID/手机号/原始 provider 证据，也不提供通用消息修改、物理删除或批量补账。

### API07 客服话术翻译（F07）

GET `/visitor-conversations` M，query status/assignee_id；GET `/visitor-conversations/{id}` -> VisitorConversation；POST `/visitor-conversations/{id}/claim` { } +If-Match，`/transfer` {membership_id}，`/resolve` {}，`/close` {} -> VisitorConversation。GET/POST `/visitor-conversations/{id}/messages` M，POST {client_message_id,text} -> 201 站内消息；不接受 channel 或目标企业连接替换为外部发送。

F07.01-A 管理端冻结子集：VisitorConversation={id,visitor_session_id,visitor_label,publication_id?,previous_conversation_id?,assignee_id?,status,last_message_seq,last_message_at?,unread_count,my_read_seq,hidden_before_seq,version}；status=open/assigned/waiting/resolved/closed。`visitor_session_id` 和 `publication_id` 在 A 只是内部 UUID，不声明公开域 FK，也不开放公开访客创建。claim 只接受 open；transfer/wait/resolve/close 只由当前负责人执行，transfer 目标必须是同租户 active 成员，closed 不允许回复、转交或重开。GET messages 仅返回该成员 `seq>hidden_before_seq` 的消息，按 seq 升序；POST 同负责人 client_message_id 同正文返回原消息且不新增 seq，异正文 409。POST `/visitor-conversations/{id}/read` M {message_id} 更新该成员 read_seq 到该消息 seq 的最大值，claim/transfer/close/hide/列表轮询均不代标已读。公开访客入口由 F07.01-B 最小闭环冻结（见本节末 F07.01-B 段），邀请、发布页绑定与完整站点能力仍属 T09，不因本子集获准。

GET/POST `/quick-replies`、PATCH `/quick-replies/{id}`、DELETE `/quick-replies/{id}` M；Create={title,category?,body,enabled?}；输出同字段+id/version。POST `/messages/{message_id}/translations` M（`translations.write`、CSRF）body `{source_channel:"whatsapp",target_locale}`（`source_channel` v1 唯一取值 `whatsapp`，`web_support` 待 T09 访客会话落定后再加，v1 收到即 422；`target_locale` 长度 2–16）-> 202 `SingleEnvelope<TranslationView>`；202 响应里的 `job_id` 就是 `GET /translations/{job_id}` 与 `POST /translations/{job_id}/confirm` 的路径 id——本资源以 job_id 作对外唯一句柄，`TranslationView` 不另设 `id`，本端点不返回 `JobView`，也不存在 `result_resource` 中转；供应商未启用或未配置 409 `TRANSLATION_PROVIDER_UNAVAILABLE`（不落半截任务、不回 500），跨租户或消息不存在 404，消息无可译正文 409 `STATE_CONFLICT`。同一自然键命中 `failed` 时原地重开：换新 `job_id`、状态回 `pending`、version+1 并新建 JobRun；命中 `pending/running/succeeded` 则返回原 `job_id`（202），不会把失败态当成功返回。GET `/translations/{job_id}` M（`translations.read`）-> `SingleEnvelope<TranslationView>`，`Cache-Control: private, no-store`：`TranslationView={job_id,message_id,source_channel,target_locale,translated_text?,provider?,status,error_code?,confirmed_at?,created_at,version}`（11 字段，**不含** `source_text`：原文不进读接口，避免用低一级权限读消息正文）；`status ∈ pending|running|succeeded|failed`（本记录状态，**不是** SM12.job 六态，两者不得混用；确认后状态仍为 `succeeded`，靠 `confirmed_at` 区分已确认），`translated_text` 仅在 succeeded 出现，永不自动外发、不回写 Message。POST `/translations/{job_id}/confirm` M（`translations.write`、CSRF）只接受 succeeded -> 置 `confirmed_at`/`confirmed_by` 并 version+1，已确认幂等返回原记录，其余 409；确认不触发发送。`translation_jobs` 引用 `messages(tenant_id,id)`，隐私擦除必须按 `message_ids` 一并删除该表行，否则擦除会撞外键。v1 幂等由自然键唯一约束 `(tenant_id,message_id,source_channel,target_locale)` 实现：并发双写只有一个赢家，两个请求返回同一 `job_id`，**不使用 `Idempotency-Key`**；confirm 也不需要该头，已确认幂等返回原记录。

T06-A1 F07.02 话术冻结子集：新增 M-only `GET /quick-replies`、`POST /quick-replies`、`GET/PATCH/DELETE /quick-replies/{id}`。`QuickReplyView={id,organization_id?,title,category?,body,enabled,version}`；`organization_id=null` 表示租户公共，非空表示仅同组织成员可见，创建后不可修改。读操作要求 `quick_replies.read`，创建/编辑/停用要求显式 `quick_replies.write`；创建使用 MFA 管理员语义之外的普通成员权限组合。POST 同时要求 CSRF 与 `Idempotency-Key`，PATCH/DELETE 同时要求 CSRF 与 `If-Match`；DELETE 只软停用并递增 version。列表 query 支持 `q/enabled/organization_id/limit/cursor`；cursor 为 opaque token，绑定 tenant、当前可见组织、q、enabled、请求组织与锚点，改变筛选、锚点越出当前范围或格式非法统一 400。跨组织或跨租户详情统一 404。话术只用于插入草稿，任何选择/读取动作不得自动调用消息发送接口。翻译按上一段的 DEC07-B 口径放行（mock-only、不对外、不接真实供应商）；真实供应商渠道仍 pending。

客服补充：POST `/visitor-conversations/{id}/wait` {}+If-Match -> waiting；POST `/visitor-conversations/{id}/read` M {message_id} 只推进当前成员已达消息的已读游标。POST `/visitor-conversations/{id}/hide-before` M {message_id} -> 204，只改变该成员的 visitor_conversation_views，不删消息/审计、不改变 read_seq；真正擦除走 API21 审批。V 发往 closed 对话返回 409（见 F07.01-B）；公开邀请接受/拒绝仍属 T09。

POST `/service-invitations` M {visitor_session_id} -> 201 {id,expires_at}；访客是否打开/接受由本人操作，不远程操控。

### API07 F07.01-B 公开访客咨询最小闭环（冻结）

只服务「匿名访客在商家网站发起咨询 -> 客服在既有 `visitor-conversations` 列表接手并回复 -> 访客读取回复」。不接真实 provider、不写内部 `messages`/`conversations`/`contacts`、不建配额、不发通知推送；客服侧不新增端点，沿用 F07.01-A 的列表、claim/transfer/wait/resolve/close 与成员消息/read/hide。

**开关、站点与租户**：`WEB_SUPPORT_PUBLIC_ENABLED` 默认 `false`。关闭时下列 `/public/*` 全部固定 404 `RESOURCE_NOT_FOUND`，不读写任何表；开启时必须配置 `WEB_SUPPORT_PUBLIC_TENANT_ID`（租户 UUID）与 `WEB_SUPPORT_PUBLIC_SITE_SLUG`（1–80），缺失或非法则应用启动失败。本片只保证开关存在与关闭时零暴露；真正对外开启需用户明示（DEC08-B），实现与运维不得自行打开。本切片不实现 publications/domains/Host 解析：请求体 `site_slug` 必须等于配置值，不等或开关关闭一律 404，不区分「无此站点」与「未开启」，且开关/站点判断先于 body 校验；`visitor_sessions.publication_id` 保持 NULL，发布页/多站点绑定仍属 T09。V 只对配置租户有效：token 所属 tenant 与当前配置不一致按无效 token 处理（401）。

**凭据**：V = 32 字节 CSPRNG 的 base64url（43 字符）不透明 token，只把 SHA-256 存 `visitor_tabs.token_hash`；`Authorization: Bearer <token>`，不设 Cookie、不进 URL。绝对 TTL `WEB_SUPPORT_PUBLIC_TOKEN_TTL_SECONDS` 默认 86400（300–2592000），无空闲滑动（心跳/在线属 F16，本切片不做）。所有 `/public/*` 响应 `Cache-Control: private, no-store`；不要求 CSRF/Origin（无 Cookie 凭据），不接受 M/K/P/S 会话。

1. `POST /public/visitor-sessions`（O）body 闭集 `{site_slug:V(80), tab_id:UUID, privacy_version:V(40)}` -> 201 `SingleEnvelope<VisitorSessionView>`；`VisitorSessionView={session_id, token, token_type:"Bearer", expires_at, privacy_version}`。每次调用新建 session+tab（不复用；客户端丢失 token 只能新建）。限流：同客户端地址 10 次/分钟、同站点 120 次/分钟（`WEB_SUPPORT_PUBLIC_ISSUE_PER_MINUTE_PER_IP`/`_PER_SITE`，地址取直连 peer，反代部署时退化为代理地址，需在网关另限），resume 每 session 10 次/分钟（`WEB_SUPPORT_PUBLIC_RESUME_PER_MINUTE`），消息每 session 30 次/分钟（`WEB_SUPPORT_PUBLIC_MESSAGE_PER_MINUTE`），read 每 session 60 次/分钟（`WEB_SUPPORT_PUBLIC_READ_PER_MINUTE`）；均为进程内固定窗口，仅防突发、不是安全边界（多实例各计），超出 429 `RATE_LIMITED`+`Retry-After`。
2. `POST /public/visitor-sessions/resume`（V，无 body）-> 200 同 `VisitorSessionView`；校验 token 未过期后重置该 tab 的 token_hash，旧 token 立即失效，只回新 token；不延长绝对上限。缺/无效/过期/已轮换一律 401 `AUTH_REQUIRED`，不区分原因。
3. `POST /public/inquiries`（V）body 闭集 `{client_message_id:UUID, text:1..4096 非空白}` -> 新建会话 201、复用/重放 200，`SingleEnvelope<VisitorInquiryView>`；`VisitorInquiryView={conversation:VisitorConversationView, message:VisitorMessageView}`。最新会话不存在或为 closed 时创建新会话（status=open、assignee_id=null、publication_id=null、previous_conversation_id=最近一条 closed 会话 id）；最新会话非 closed 时复用它。同一 `(visitor_session, client_message_id)` 重放返回原会话+原消息（200，不新增 seq）；同 key 异正文 409 `IDEMPOTENCY_CONFLICT`。创建/复用在 visitor_sessions 行锁内串行化，唯一约束兜底。
4. `GET /public/conversations/{id}/messages?after_seq=0&limit=50`（V）-> 200 `SingleEnvelope<VisitorTimelineView>`；`after_seq` 0..、`limit` 1..50 默认 50；`VisitorTimelineView={conversation:VisitorConversationView, messages:[VisitorMessageView], next_after_seq:int|null}`，按 seq 升序，`next_after_seq` 为最后一条 seq，无更多为 null。只返回本 V 所属 visitor_session 的会话，其余一律 404。
5. `POST /public/conversations/{id}/messages`（V）body 同第 3 条 -> 201 `SingleEnvelope<VisitorMessageView>`；重放同 key 同正文 200 原消息；同 key 异正文 409 `IDEMPOTENCY_CONFLICT`；会话 closed 409 `STATE_CONFLICT`（改走 `/public/inquiries` 新咨询）；跨 session 404。
6. `POST /public/conversations/{id}/read`（V）body 闭集 `{through_seq:int>=1}` -> 200 `SingleEnvelope<VisitorReadView>`；`VisitorReadView={read_seq:int}`。`through_seq` 必须在 1..`last_message_seq` 内；**大于当前游标时前进；小于等于当前游标时不改变并返回 200（幂等）；大于 `last_message_seq` 返回 422 `VALIDATION_FAILED`**；同一 session 的所有 tab 共用 `visitor_read_cursors` 游标；closed 会话仍可读、不改变状态。

公开 DTO 不含成员 id/名字、tenant、publication、assignee 或内部 message id：`VisitorConversationView={id, status, last_message_seq, last_message_at?, created_at}`（status 同 SM07）；`VisitorMessageView={seq, sender_type:"visitor"|"member", text, occurred_at}`，text 为原始正文、不翻译。

错误码：401 `AUTH_REQUIRED`（缺/无效/过期/已轮换 V）；404 `RESOURCE_NOT_FOUND`（开关关闭、`site_slug` 不匹配、会话不存在或不属于本 V）；409 `STATE_CONFLICT`（closed 发消息）/`IDEMPOTENCY_CONFLICT`（同 key 异正文）；422 `VALIDATION_FAILED`；429 `RATE_LIMITED`+`Retry-After`。不发 403：越权与不存在同形 404，错误文案不暴露会话/站点存在性。

访客消息对会话状态（与消息写入同事务，会话 version+1、`last_message_seq`/`last_message_at` 更新）：open->open；assigned->assigned；waiting->assigned（assignee 仍 active）否则 open；resolved->open 且清 assignee；closed 不收消息（409），新咨询经 `/public/inquiries` 建新会话并以 `previous_conversation_id` 关联。客服侧 claim/transfer/wait/resolve/close 语义不变；访客消息不自动改 assignee（除上述 waiting/resolved 规则）。

数据与边界：新增 `visitor_sessions`/`visitor_tabs`/`visitor_read_cursors`（见 DATA-MODEL）；`visitor_conversations` 增加 `(tenant_id, visitor_session_id)` -> `visitor_sessions` 复合外键；`visitor_messages.sender_id` 对访客取 `visitor_session_id`（所有 tab 共享身份）。消息 seq 在锁定会话行后由服务端分配。不建 Contact、不写 `quota_buckets`、不调 provider；翻译 `source_channel` 仍只有 `whatsapp`（`web_support` 待 T09 另开）。访客擦除/导出仍属 F21（`privacy_requests` 的 `visitor`/`site_identity` 继续 409），本切片不做自动保留期删除、不提供访客删除消息端点。

### API08 API key 与开发支持（F08）

GET/POST `/api-keys` M；Create={name:V(80),scopes:string[],resource_scope:{connection_ids:Id[]},expires_at:Time?} -> 201 {key:ApiKeyView,secret:string}，Cache-Control:no-store。prefix/name 可列表，secret/hash 不可再次读。

创建密钥的重复幂等请求返回同 key 元数据和 `secret:null, secret_available:false`，避免再次暴露；如果客户端未收到原 secret，只能明确撤销并重建，不能为了幂等长期存明文。POST `/api-keys/{id}/rotate` -> 新 key+一次 secret，必须明确旧 key 撤销时间；DELETE `/api-keys/{id}` -> 204 revoked。

GET `/api-requests`（from/to/key_id/actor_id/route/status_code）、`/api-usage`（from/to/actor_id/key_id/group_by:"actor"或"route"）M -> 脱敏记录/Metrics，actor 只可选当前授权范围。F08.03-A 冻结 `POST /api-tests` M {connection_id,scenario:"read_connection"} -> 202 Job；要求已完成 MFA 且同时具备 `api_keys.read`、`connections.read`，worker 领取前复验租户、成员、权限、连接状态和版本，只读取 provider 状态，不更新连接事实。`GET /developer/specification`、`/developer/demo` M（`api_keys.read`）返回版本控制内的评审工件，`private, no-store`、固定 SHA-256/ETag。`sandbox_send`、任意 recipient/url/header/body 继续延期，不因 A 切片开放。

T05-A/C 冻结子集：开放 API key 生命周期、K `connections.read` 和 K `messages.read` 只读。创建要求 `Idempotency-Key`，轮换同时要求 `If-Match` 与 `Idempotency-Key`；`DELETE /api-keys/{id}` 撤销 active key，重复删除保持 204。scopes 只允许 `connections.read`、`messages.read`，且必须是创建人当前有效权限子集；resource_scope.connection_ids 必须非空、去重且全部属于当前 tenant。key 格式为 `wak_<prefix>_<random-secret>`；只存 prefix 和 SHA-256 hash。

同一 Idempotency-Key+请求 hash 重放创建/轮换时返回已有 key 元数据、`secret:null`、`secret_available:false`，不再返回 secret；hash 不同 409。并发提交同一 key+hash 时只允许创建一个 key 或执行一次轮换，其中一个响应可携带 secret，其余响应只返回同一资源元数据。轮换立即替换 prefix/hash 并使旧 key 失效。管理权限 `api_keys.read/create/rotate/revoke` 属管理员语义，登录要求 MFA。`ApiKeyView` 永不返回 resource_scope、secret 或 hash。

K 认证对格式错误、未知、revoked、expired、tenant 非 active 统一 401；有效 key 缺 scope 为 403；resource_scope 外连接详情 404。每个有效 K 请求写一条 `api_requests`：api_key_id/actor_id、路由模板、method、status_code、duration_ms、trace_id；未处理异常按 500 记录，且不含 header、secret、query 或正文。`GET /api-requests` 聚合页面、usage、sandbox、配管理和 K 消息发送不在 T05-A。

F08.02A 只读观测子集：`GET /api-requests` M（api_requests.read），query from/to/key_id/actor_id/route/method/status_code/limit/cursor -> ListEnvelope<ApiRequestView>；`GET /api-usage` M（api_usage.read），query from/to/key_id/actor_id/group_by=actor|route/limit -> SingleEnvelope<ApiUsageView>。usage 默认 `group_by=route`；仅有 `api_usage.read` 时只允许 route 聚合，使用 key_id、actor_id 或 `group_by=actor` 还必须具备 `api_requests.read`，否则 403。默认窗口为最近 24 小时，from<to 且最长 90 天；时间统一按 UTC 半开区间 `[from,to)`。请求明细倒序 `(created_at,id)`，cursor 绑定全部规范化筛选，改变时间窗或筛选后旧 cursor 返回 400。

`api_requests.read` 可查看当前租户全部匹配 K 请求的完整内部 request/key/actor UUID 与 trace；当前不提供导出。该表只记录可信 K 身份建立后的尽力运行观测，不是完整安全审计或计费事实；有效 UUID `X-Request-ID` 只是调用方可提供的关联元数据。DEC05 将原始记录保留冻结为 90 天，清理严格删除边界之前的数据；查询窗口上限与物理保留期都不承诺跨窗口聚合。

ApiRequestView={id,api_key_id?,actor_id,route,method,status_code,duration_ms,trace_id,created_at}，route 只返回模板。ApiUsageView={from,to,group_by,totals,groups}；totals/group 均含 request_count、2xx success_count、4xx client_error_count、5xx server_error_count、1xx/3xx other_count、success_rate、average_duration_ms?、max_duration_ms?。无记录时计数为 0，成功率/耗时为 null，不补占位值。统计对象是已持久化的有效 K HTTP 请求，不包含未知 key、鉴权歧义请求或健康探针，也不等同计费用量；价格、套餐额度、ledger、账单、导出和沙箱继续延期。

### API09 关键字（F09）

GET/POST `/keyword-rules` M，Create={phrase:V(200),mode:"exact"或"contains",enabled:Bool} -> KeywordRule；POST 并要求 `Idempotency-Key`。PATCH `/keyword-rules/{id}` 接受 phrase/mode/enabled，并要求 `If-Match`；phrase/mode 变化递增 `rule_version` 并追加不可变 `keyword_rule_versions` 行，仅 enabled 变化不新增版本。DELETE -> 204 软停用，并要求 `If-Match`。列表支持 q/enabled/limit/cursor；详情返回 ETag。

GET `/keyword-monitor/summary` M 返回 `rule_count/enabled_count/hit_count/new_count/baseline_seq/latest_hit_seq/last_scan`。GET `/keyword-hits` M 支持 rule_id/conversation_id/only_new/chat_id_query/content_query/from_at/to_at/limit/cursor；`chat_id_query` 对内部 UUID 与外部 chat ID 做转义字面匹配，`content_query` 需要额外的 `messages.read` 权限。基础命中行只返回规则/消息/会话 ID、规则版本、hit_seq 与时间；正文预览只在调用者具有 `messages.read` 时返回最多 160 字符，不把正文复制进 hit 表。

POST `/keyword-view-baselines` M {} -> {baseline_seq,version}，仅该显式命令捕获调用者当前已提交最高 hit_seq。GET、筛选、开关、刷新和自动刷新均不推进成员基准；不同成员独立。

POST `/keyword-scans` M {mode:"range"|"gap_fill",from_at,to_at} -> 202 KeywordScan Job。时间窗必须 `to_at > from_at` 且最长 24 小时；`gap_fill` 由服务端以不晚于当前服务器时间的最近成功水位替换起点、以当前服务器时间封顶，积压超过 24 小时时每次推进一段并由后续请求续接，未来 range 水位不参与补扫。请求时固定当前启用规则的版本快照，worker 执行前重新核验发起成员、租户和 `keyword_scan.run` 权限，再按当前 enabled 跳过已停用规则。范围按 UTC 半开区间 `[from_at,to_at)`。同一租户、范围、模式和规则快照的在途扫描复用同一 Job。GET `/keyword-scans/{id}` M 返回租户内脱敏 Job 状态；失败保留已提交 hit、不推进成功水位。

关键词匹配覆盖正文非空的 text 消息，包括入站和外发。`exact` 对完整正文 casefold 后比较，`contains` 对 casefold 后字面子串匹配；同一规则版本和消息只产生一条 hit。命中写入和租户 `hit_seq` 递增同事务。自动刷新是查询行为，不创建扫描作业。

### API10 联系人与导入（F10）

F10-A 联系人与同意内核已实现，均为 M-only。GET `/contacts`（`contacts.read`）支持 `q`、`tag`、`limit`、`cursor`，返回 `ListEnvelope<ContactView>`；租户过滤和 cursor 筛选指纹先于分页。POST `/contacts`（`contacts.write`）+CSRF，请求为 `{phone:V(32),default_region:V(2)?,display_name:V(80)?,source:V(80),tags:V(40)[]}`；号码经成熟库规范化为 E.164，同 tenant+phone 重放返回既有联系人，创建返回 201、重放返回 200。号码格式有效不代表 WhatsApp 账号注册或活跃。

ContactView={id,phone?,phone_masked?,display_name?,tags[],source,suppressed,version}。默认只返回遮罩 `phone` 与 `phone_masked`；仅 `contacts.pii.read` 可在同一字段 `phone` 得到规范化完整号码。GET `/contacts/{id}`（`contacts.read`）与 PATCH `/contacts/{id}`（`contacts.write`）同租户绑定；PATCH 仅接受 `display_name`、`tags`，要求 If-Match+CSRF，跨租户/擦除联系人统一 404。

GET `/contacts/{id}/consents`（`contacts.read`）返回按 `occurred_at DESC,id DESC` 排序的追加式 `ListEnvelope<ConsentEventView>`；`limit` 默认 100、范围 1–100，`cursor` 为上一页末尾事件 UUID，必须仍属于当前租户和联系人，非法或跨联系人锚点返回 400。POST `/contacts/{id}/consents`（`contacts.consent`）+CSRF 接受 `{channel,purpose:service/marketing,action:grant/withdraw,source,evidence_ref,policy_version,occurred_at}`。事件时间晚于服务器时间 5 分钟返回 400；历史只追加，不提供修改或删除。`contacts.suppressed` 由该联系人 marketing purpose 的最新有效事件重新推导，较早乱序 grant 不覆盖较晚 withdraw。POST `/contacts/{id}/opt-out`（`contacts.consent`）+CSRF `{channel,reason}` -> 204，等价于追加营销 withdraw，不能删除历史。

F10.01-A 手工导入：POST `/contact-imports/manual` M（contacts.import）+CSRF+Idempotency-Key，`{rows:[{phone,display_name?,variables?}],default_region?}`，最多 1,000 行 -> 202 Job；Import 与 `contact_import_validate` Job 同事务创建。`variables` 键匹配 `[a-z][a-z0-9_]{0,31}`，保留键 phone/display_name/whatsapp_number 禁止，值最长 500，单行最多 20 项。GET `/contact-imports/{id}` -> ImportView+ETag，包含 source_kind、status、counts、source_hash、config_hash、validation/processing Job ID 与 version。GET `/contact-imports/{id}/rows` M 支持 disposition/limit/cursor，返回脱敏 ImportRowView；完整号码需 contacts.pii.read。

PATCH `/contact-imports/{id}/row-resolutions` M+CSRF+If-Match 只允许 ready 状态提交 `{choices:[{normalized_contact_ref,row_id}]}`，每个变量冲突组必须明确选择一行；保存后 incremented version、重算 config_hash、进入 validating 并创建新的 validation Job。POST `/contact-imports/{id}/confirm` M+CSRF+If-Match+Idempotency-Key `{source_hash,config_hash}` -> 202 `contact_import_apply` Job；旧版本/hash、未解决冲突或非 ready 状态 409。导入校验和确认均不得创建同意事件；确认复用既有联系人，不覆盖姓名、标签、source、同意、退订、suppression 或擦除状态。

F10.01-B 文件导入已实现：POST `/contact-imports` M（`contacts.import`+`files.read`）+CSRF+Idempotency-Key，`{file_id,mapping,default_region?}` -> 202 Job；File 必须同租户、`purpose=contact_import`、`status=ready`。`mapping` 使用 `{phone,display_name?,first_name?,last_name?,other?,custom?}`；phone 必填，物理列不可重复，每行变量键最多 20 个。GET `/contact-imports/files/{file_id}/columns` M（`contacts.import`+`files.read`）返回 `{file_id,columns[],suggested_mapping}`，返回列名且不创建导入；无法自动识别号码列时 `suggested_mapping=null`，成员必须手动选择，不猜测首列。列检查沿用有界解析校验。文件来源进入同一 row/validation/conflict/apply 内核；scanning/rejected/跨租户文件拒绝。CSV/XLS/XLSX 已通过真实 ClamAV 与 Chrome 验收，证据见 `docs/delivery/API10-F1001B-LOCAL-MANUAL-TEST.md`。

F10.01-C 错误清单导出：POST `/exports` M `contacts.import`+CSRF+Idempotency-Key {dataset:"import_errors",filters:{import_id},fields?} -> 202 Job(resource=export)；只允许 ready/processing/completed Import，fields 限 row_number/disposition/error_codes/phone_masked/display_name/variables 白名单，禁止 valid 行和完整号码。GET `/exports/{id}` M 返回 dataset/status/file_id?/expires_at/version。POST `/exports/{id}/download-tickets` M+CSRF -> 200 {ticket_url,expires_at}，票据最长 60 秒并绑定同一 member/M auth session。GET|HEAD `/file-downloads/{ticket}` 每次重验 Cookie 会话、member、tenant、`contacts.import`、导出/File 状态与到期，支持同一会话 Range 重试，禁止 302 或对象存储签名 URL。导出 File 为内部 purpose=export CSV，24 小时到期。联系人导出、公开订阅确认、营销发送、供应商号码注册检查仍不在本切片。

F10.03-A 授权联系人导出：POST `/exports` 增加 `dataset="contacts"`，要求当前 `contacts.read`+CSRF+Idempotency-Key；filters 仅允许可选 exact `tag/source` 与 Boolean `suppressed`，fields 限 contact_id/phone/phone_masked/display_name/tags/source/suppressed/version/created_at。默认 `include_full_phone=false`，phone/phone_masked 均为遮罩；仅当显式 true 且当前具备 `contacts.pii.read` 时 phone 为完整 E.164。已擦除联系人永不导出。稳定按 created_at,id 升序，最多 10,000 行/10 MiB，CSV 使用 UTF-8 BOM 和公式前缀防护。联系人 export 的 detail、ticket 和每次 GET/HEAD/Range 都重验 contacts.read；完整号码模式额外重验 contacts.pii.read。File 仍保留 24 小时、ticket 最长 60 秒且绑定同 member/M auth session。

API10/20 补审修正（REV-016–024）：同 tenant+phone 并发创建按唯一键回读既有联系人；contacts/import-rows 的非对象 JSON cursor 统一 400。显式文件列映射不依赖别名建议。XLSX 的物理行数最多 10,001（含表头），超过返回 `FILE_PARSE_BUDGET_EXCEEDED`；列数最多 50，避免空白占位消耗无限解析工作量。成员发起的导入 validation/apply、文件扫描/删除和导出在执行前重验租户 `active` 与当前成员权限，停用后以既有权限失效错误终结；系统到期保留继续使用独立 system 策略。GET `/exports/{id}` 的 status 包含 `cancelled`，该状态不可下载。保留清理的唯一 owner 判定包括所有 ExportJob 引用，不能先剔除未成功或未到期 owner。

### API11 消息模板和营销（F11）

GET `/message-templates` M query connection_id/approval/locale -> 审批模板 DTO；POST `/message-templates/sync` M {connection_id} -> 202 Job，不伪造上游已审批。

GET/POST `/campaigns` M，Create={name,connection_id,message_template_id,locale,variable_bindings,recipient_filter:{tags?:V(40)[],contact_ids?:Id[],import_id?:Id},content_preset_id?,content_preset_version?,scheduled_at?} -> 201 Campaign(draft)；`CampaignView` 对本地预设返回 `content_preset_snapshot={id,version,name,body,locale,variable_keys,media_file_id}?`（`media_file_id` 恒返键、值可为 null），该快照只读且不随后续预设编辑/归档变化。逐人变量/预设见第5节，旧全局 variables 输入拒绝。tags 为当前联系人标签字符串；PATCH 仅 draft 同字段+If-Match；`scheduled_at` 只在后续 schedule 子切片开放，F11.01-A 的 Create/PATCH 收到该字段返回 422；GET `/{id}` -> Campaign。

POST `/campaigns/{id}/validate` {} -> 202 Job，结果 {validation_token,config_hash,expires_at,eligible_count,suppressed_count,errors[]}；POST `/campaigns/{id}/schedule` {validation_token,scheduled_at} +If-Match -> 200 Campaign；POST `/campaigns/{id}/pause` {}、`/resume` {scheduled_at?}、`/cancel` {} +If-Match -> 200 Campaign。GET `/campaigns/{id}/recipients`、`/report` 的冻结形状见 API11 F11.03 段。调用返回成功不等于全部送达。

验证 Job 的 result_resource 指向 GET `/campaigns/{id}/validations/{validation_id}`，返回上述验证结果+campaign_version；schedule 必须匹配完成验证后的当前版本和 hash。时间到期复核时固定 authorized_by 的当前授权。无对话受众先 ensure_conversation，再创建对应 marketing Message；不另走直接供应商发送路径。

F11.01-A 实现子集只开放模板存储/读取、Campaign draft 和 validation：

- M `GET /message-templates` 要求 `message_templates.read`，按 `connection_id`、
  `approval`、`locale`、`limit`、`cursor` 过滤，返回同租户
  `MessageTemplateView={id,connection_id,name,locale,template_version,approval,body_schema,version}`。
- `approval` 只接受
  `unverified/pending/approved/rejected/disabled`；其他值返回 422。
- M `GET /message-templates/{id}` 同样要求 `message_templates.read`，只返回
  当前租户模板并带 `ETag={version}`；不存在或跨租户统一 404。
- M `POST /message-templates/sync` 要求 `message_templates.sync`、CSRF 和
  Idempotency-Key，创建 `message_template_sync` Job。provider
  `capabilities.templates != supported` 时 Job 明确 failed/
  `PROVIDER_CAPABILITY_UNSUPPORTED`，不得写 approved 模板。同一幂等请求
  重放返回原 Job；幂等键已用于不同连接时稳定返回 409，不能透出唯一键 500。
- M `GET/POST /campaigns`、`GET/PATCH /campaigns/{id}` 分别要求
  `campaigns.read`、`campaigns.edit`；创建和 PATCH 要求 CSRF，创建还要求
  Idempotency-Key，PATCH 要求精确 If-Match。只有 draft 可以 PATCH。
- 本子集 Create/PATCH 闭集为
  `{name,connection_id,message_template_id,locale,variable_bindings,recipient_filter}`；
  `recipient_filter` 至少提供一个**非空**选择器（`tags`、`contact_ids`、
  `import_id` 三者不能同时为空）；三类条件按 AND 收口，`tags` 内按 OR。
  `tags` 最多 20 个，每个 strip 后 1–40 字符，去重并排序后返回；
  `contact_ids` 最多 100 个，去重并排序。模板必须同租户、同连接且 approved。
- PATCH 至少提交一个可改字段；六个基础字段（`name`/`connection_id`/
  `message_template_id`/`locale`/`variable_bindings`/`recipient_filter`）不得
  显式 null；`content_preset_id` 与 `content_preset_version` 必须同进同退，
  可同时 null 清空。空对象返回 422。
- Campaign 状态集合为 SM06 八值（`draft/validating/scheduled/running/paused/
  completed/cancelled/failed`，数据库约束）；F11.01-A 只写 `draft` 和
  `validating`。
- `variable_bindings` 的键必须来自模板 `body_schema.variables`；值结构为
  `{source:"recipient.display_name"|"recipient.phone_masked"|"recipient.variables.<safe_key>",fallback?:V(500)}`。
- Marketing eligibility：`eligible_count` 只统计同时满足受众过滤、未擦除、
  未被显式 suppression、最新 WhatsApp marketing `ConsentEvent` 为 `grant`，
  且所有变量均可从 source 或 fallback 渲染的联系人。最新生效（`occurred_at<=now`）
  的 `withdraw` 计入 `suppressed_count`；`contacts.suppressed` 仍作为独立的显式
  suppression 闸参与判定（可能因未来事件提前为真，提前挡属保守方向），但不再
  用于判断最新 withdraw：最新生效事件一律按上句 `<=now` 口径取，未来 grant 不能
  把此前的 withdraw 洗白。没有 marketing
  `grant` 证据的联系人不计入 eligible，产生
  `{code:"CONSENT_MISSING",contact_id,variables:[]}`；缺变量继续产生
  `{code:"VARIABLE_MISSING",contact_id,variables:[<缺失的绑定键>...]}`。两种错误的
  结构统一为 `{code,contact_id,variables:string[]}`，`code` 仅这两个值；两种
  错误均阻止后续 schedule。
  最新同意的时点口径与 F11.02-B 的 `campaign_basis_decision()` 一致：
  `channel=whatsapp`、`purpose=marketing`、`occurred_at<=now`（含等号；`now` 为
  本次 validation 执行时点的单次取值）、按 `(occurred_at,id)` 倒序取最新一条必须
  `action=grant`；未来 `occurred_at` 的 grant 不计入，`withdraw@t0` +
  `grant@t1>now` 按最新生效事件（withdraw）计 suppressed，`occurred_at==now` 的
  grant 计入。本片只加该时点过滤，不改 eligible 其他条件；派发侧
  `campaign_basis_decision()` 与 API 形状不变。
- M `POST /campaigns/{id}/validate` 要求 `campaigns.edit`、CSRF、精确
  If-Match 和 Idempotency-Key，创建 `campaign_validate` Job；worker 固定当前
  campaign version/config hash，按联系人资格和逐人变量生成一次性 validation。
- M `GET /campaigns/{campaign_id}/validations/{validation_id}` 返回
  `CampaignValidationView={id,campaign_id,campaign_version,config_hash,validation_token,expires_at,eligible_count,suppressed_count,errors,campaign}`。
  token 是绑定 campaign/version/hash/expiry 的 HMAC，有效期 15 分钟，数据库
  只存 SHA-256；响应 `Cache-Control: private, no-store`。
- schedule、pause/resume/cancel、recipient/report 读取、发送、媒体和带媒体
  content preset 不在 F11.01-A；出现这些字段返回 422，挂载对应命令路径时
  必须等后续子切片冻结（媒体与带媒体预设由 2026-12-01 F11.01-C 段开放，
  本句只描述 F11.01-A 时点）。provider-independent 的收件人预览与无媒体本地
  预设由 2026-11-03 两份冻结计划继续推进，仍属于 F11.01/AC11.01。

F11.01-B 营销发送链路（2026-11-30 契约冻结；只冻形状与执行语义，实现未落，
锁条目随实现提交由 `make export-contract` 导出，不手改锁）：

- 既有 DTO 唯一增量：`CampaignView` 增加 `scheduled_at:datetime|null`（必返键、
  值可为 null，服务端以 UTC naive 存储）。它对本片之前已存在的全部
  CampaignView 响应生效，属纯增量；除此之外不改任何既有响应字段。
- 唯一新增端点 `POST /campaigns/{id}/schedule`：M 同时要求 `campaigns.edit`
  与 `messages.send`，需要 CSRF 和精确 `If-Match`（缺头 428
  `PRECONDITION_REQUIRED`、格式非法 400、版本不符 409 `VERSION_CONFLICT`）。
  请求体闭集 `{validation_token:str, scheduled_at:datetime}`；成功 200
  `SingleEnvelope<CampaignView>` 并回写新 `ETag`；不要求 Idempotency-Key
  （重放由 If-Match 推进版本后 409 裁决）。非 draft 返回 409
  `STATE_CONFLICT`；`validation_token` 与当前活动最新 succeeded validation
  不匹配、已过期、`campaign_version`/`config_hash` 已变、`errors` 非空或
  `eligible_count=0` 返回 409 `CAMPAIGN_NOT_READY`，且不做任何写入。成功后
  `status=scheduled`、`scheduled_at` 以命令为准、`authorized_by=当前成员`、
  `version+1`，并在 campaign 行锁内创建/复用该活动唯一的
  `campaign_dispatch` Job；Job 的 `next_retry_at` 必须显式赋值（未来时间=
  `scheduled_at`，立即=now），不写 NULL。
- `resume` 权限由 `campaigns.edit` 收紧为 `campaigns.edit + messages.send`
  （resume 允许后续创建消息；只有 `campaigns.edit` 的成员仍可 `pause`/
  `cancel` 停止发送）。resume 的路径、请求体、200 响应与状态迁移不变，并
  同样把 `authorized_by` 固定为执行者。resume 必须先复核租户 active、连接
  active、模板仍 approved 且 external_id/版本未变；任一不满足返回 409
  `STATE_CONFLICT` 且不改活动状态（否则恢复后队列会被 message worker 整批
  判 cancelled，等于丢收件人）。
- 执行：`job_runs.kind="campaign_dispatch"`、`resource_type="campaign"`、
  `resource_id=campaign.id`、`expected_resource_version`=schedule 时的
  `campaign.version`；一个活动只有一个 dispatch Job。领取条件为
  `(pending 或 retrying) 且 next_retry_at<=now`，或 `running 且租约过期`，按
  `created_at,id` 升序 `FOR UPDATE SKIP LOCKED`，且所属 `campaign.status` 必须
  是 `scheduled`/`running`（paused/cancelled/failed 的活动哪怕 Job 是
  `retrying`+`next_retry_at=null` 也不可领取）；领取时 `attempt+1`、
  `lease_generation+1`、租约 60s 并按约 1/3 租约续期；旧 generation 不得
  写 campaign 或 Job。每批 ≤200 收件人，批次开始时锁 campaign 行并校验
  `status=running`、`job.lease_generation`、`job.expected_resource_version ==
  campaign.version`、`job.cancel_requested_at is null` 后才物化。派发批次**不**
  改 `campaign.version`（ETag 在整段发送中保持稳定，pause/cancel 不会因批次
  推进而频繁 409）；只有会改活动状态的命令与完成/失败收口才 `version+1`，
  并在同一事务把 Job 的 `expected_resource_version` 跟到新值。批次内的
  瞬时故障让 Job -> retrying、`next_retry_at=now+min(2^attempt,60)s`；连续 5 次
  批次故障才 Job failed `CAMPAIGN_DISPATCH_FAILED` 并把活动置 failed。
  批次开始前的守卫失败**不**失败活动：租户停用、连接失效、模板失效、授权成员
  失去 `messages.send`、额度桶不可用时，活动置 `paused`、Job -> retrying 并记
  `CAMPAIGN_TENANT_INACTIVE`/`CAMPAIGN_CONNECTION_INACTIVE`/
  `CAMPAIGN_TEMPLATE_UNAVAILABLE`/`CAMPAIGN_SEND_PERMISSION_REVOKED`/
  `CAMPAIGN_QUOTA_NOT_CONFIGURED`；已物化消息保持 `queued`（paused 活动不出网），
  修复后由仍具 `messages.send` 的成员 `resume` 继续，不丢收件人。
- 收件人：不改写 `eligibility`，也不新增状态列。`eligible` 行的
  `message_id` 只能由派发用 `WHERE message_id IS NULL` 的 CAS 写一次；
  执行状态由对应 `Message.status` 派生（见 STATES SM06）。派发只物化
  `kind="template"`（F11.01-C 起，快照带媒体的活动物化 `kind="media"`，
  见该段）、`purpose="marketing"`、
  `business_basis_type="campaign_dispatch"`、`business_basis_id=campaign.id`
  的 Message，并复用 F06.02C 的加密变量快照、策略版本与门控构造；
  `initiator_id` 为 `authorized_by`，`client_message_id` 由
  tenant+campaign+contact+step 确定性生成，Message 行与 `message_id` 写回
  同一事务提交，重启重领按同一确定性键复用既有 Message，不重发。派发不
  调用 provider；真实发送仍由既有 message worker 完成。
- 同意复验只有一个权威点：message worker 出网前的
  `_template_claim_denial`。campaign basis 分支要求活动仍 `running`
  （`paused` 在领取查询里按活动状态直接排除以免空转；若在领取与出网判定
  之间才观察到 `paused`，保持 `queued`、不写终态也不写 policy check；
  `cancelled`/`failed` 记 `cancelled` +
  `campaign_cancelled`/`campaign_failed`），最新 WhatsApp marketing 同意
  事件必须是 `grant`（否则 `cancelled` + `consent_missing`），联系人擦除或
  抑制记 `contact_suppressed`；tenant、成员权限、连接、模板审批与 provider
  能力检查沿用既有规则。派发侧不重复实现一套同意判定。无外部会话的收件人
  允许以 `contacts.phone_e164` 作为 provider recipient（物化时写入
  `recipient_snapshot_ciphertext`）：campaign basis 不因
  `conversation.external_chat_id` 为空判 `recipient_missing`，也不把
  `external_chat_id` 改成电话号码。
- 额度：campaign 模板消息不创建 `QuotaReservation`、不读写
  `quota_buckets`（维持 F06.02C 口径；模板营销计费口径仍属 DEC09 未决）。
  SM06 的「额度仍有效」在本片只校验 `messages` 周期桶可用（已配置上限或
  已有桶），不可用时按上一条的守卫失败处理：活动置 paused、Job retrying、
  `error_code=CAMPAIGN_QUOTA_NOT_CONFIGURED`。
- pause/cancel 的生效点是下一次领取与下一次出网资格检查：running 只停
  新领取，已 `accepted/delivered/read` 的保留，`submitting` 可能完成，
  `queued/retry_wait` 在 pause 时只延后、在 cancel 时取消。cancel 对
  pending/retrying 或租约已过期的 running Job 直接把 Job 置 `cancelled`；
  对租约仍有效的 running Job 只写 Job 既有 `cancel_requested_at/by`（不增
  generation），由持锁 worker 在批次检查点把 Job 置 `cancelled`，不靠通用
  `/jobs/{id}/cancel`，避免 worker 死亡后 Job 永久卡在 running。
- `campaign_dispatch` 不加入 `RETRYABLE_INTERNAL_JOB_KINDS`：通用
  `/jobs/{id}/cancel`、`/jobs/{id}/retry` 不得取消/重试该 kind，取消只经
  campaign 的 cancel 命令。收件人报表与 `GET /campaigns/{id}/recipients`
  属于 F11.03，已在 API11 F11.03 段冻结，本片不实现读端点。

### API11 F11.03 活动报告（2026-12-01 冻结）

只读派生：不新增写入路径、不改 dispatch/worker、不新增表或列。计数与明细只从
`campaign_recipients.eligibility/reason_code/message_id`、`messages.status/error_code/occurred_at/updated_at`、
`job_runs.kind/status/attempt/error_code/created_at/updated_at` 现有列派生；`campaign_status`/`scheduled_at`
只读既有 Campaign 列。M-only，两个端点都要求既有 `campaigns.read`（不新增 permission），
响应 `Cache-Control: private, no-store`，不返回联系人姓名/号码/正文/变量，不调用 provider、不触发
发送/配额/通知；跨租户或未知 campaign 一律 404。

1. `GET /campaigns/{id}/report`（`campaigns.read`）-> 200 `SingleEnvelope<CampaignReportView>`；只读，无
   ETag/If-Match。
2. `GET /campaigns/{id}/recipients`（`campaigns.read`）query `status?`/`limit∈[1,100]`（默认 50）/`cursor`
   -> 200 `ListEnvelope<CampaignRecipientReportView>`；列表信封沿用全局 `{data, page:{limit,next_cursor}, trace_id}`
   （分页对象是 `page`，没有 `meta`）。`status` 取值即下方明细 `status` 枚举；按 `(contact_id,step)` 升序，
   cursor 为 opaque、绑定 tenant+campaign+status+锚点 `(contact_id,step)`，非法/跨筛选/跨租户 400。

`CampaignReportView={campaign_id,campaign_status,scheduled_at?,completed,counts,timeline,timeline_truncated}`；
`campaign_status` 同 SM06 八值，`completed = campaign_status=="completed"`，`scheduled_at` 为 naive UTC 或 null。
`CampaignReportCounts={selected,eligible,suppressed,pending,queued,submitting,retry_wait,accepted,delivered,delivered_total,read,failed,unknown,cancelled}`，全部 int≥0。
`CampaignReportTimelineEventView={job_id,kind:"campaign_validate"|"campaign_dispatch",status:SM12.job,attempt,created_at,updated_at,error_code?}`；
按 `created_at,id` 升序，最多 50 条，截断时 `timeline_truncated=true`；只读 job_runs，不重建历史、不把时间线当计数账本。
`CampaignRecipientReportView={contact_id,step,eligibility,status,reason_code?,message_id?,occurred_at?,status_updated_at?}`；
`eligibility ∈ eligible|suppressed|pending`；`status ∈ pending|suppressed|queued|submitting|retry_wait|accepted|delivered|read|failed|unknown|cancelled`；
`status` 派生规则：eligibility=pending -> pending；suppressed -> suppressed；eligible 且 `message_id IS NULL` 或关联
message.status=queued -> queued；否则取关联 message.status。派发保证 campaign 消息落 `queued` 并只会进入上述九个值；
历史行若 message.status 为空或非九值，按 `unknown` 计（保留 `message_id` 供对账，不静默丢行）。`reason_code` = 关联
message.error_code 优先，否则 campaign_recipients.reason_code；`occurred_at`/`status_updated_at` 取 message.occurred_at/
updated_at，无 message 为 null。不返回消息正文、模板变量、完整号码、provider/JID。

数量口径（写死）：
- `selected = eligible + suppressed + pending` = campaign_recipients 行数；`eligible` 是唯一进入发送的集合。
- 九个投递桶 `queued,submitting,retry_wait,accepted,delivered,read,failed,unknown,cancelled` 互斥，
  `eligible = 九桶之和`；`selected = pending + suppressed + 九桶之和`，分桶计数之和必须等于总数（selected）。
- `accepted` 只表示 provider 已受理，不等于 delivered；`read` 是 delivered 之后的独立终态，`delivered` 不含 read，
  `delivered_total = delivered + read` 是派生聚合、不是桶。
- `failed` 只收 message.status=failed；`unknown` 单列、禁止并入 failed；`cancelled` 单列（含 campaign_cancelled/
  campaign_failed/consent_missing/contact_suppressed 等 worker 取消）。
- `completed` 只表示 campaign.status=completed（处理完成），不表示全部 delivered；completed 时 failed/unknown/
  cancelled/read 均可非零。
- 回执迟到只改 messages.status，报告每次读取按同一派生规则重算，不缓存、不落快照；时间线与明细只用于观测与
  对账，不反向改活动或消息状态。错误码：400 非法/失效 cursor，401/403/404/422/429 沿用全局封套。

### API11 F11.03-B 活动报告导出（2026-12-01 冻结）

复用 F10.01-C/F20.01-B 导出管线，不新增端点、不新增权限码、不改 F11.03 读端点：
`POST /exports` 的 `CreateExportRequest` 联合新增 `dataset="campaign_report"`；202 Job、`GET /exports/{id}`、
`POST /exports/{id}/download-tickets`、`/file-downloads/{ticket}`、24 小时到期与取消/失败不可下载全部沿用。
本段只定数据集、字段白名单、授权组合、上限与时点。

1. 创建：`POST /exports` M `campaigns.read`+`contacts.read`+CSRF+Idempotency-Key，body
   `{dataset:"campaign_report",filters:{campaign_id:UUID,status?:枚举},fields?:白名单[]}`。
   `filters.campaign_id` 必填；`status` 缺省不过滤，取值同下文明细枚举，非法 422。`fields` 缺省为全部
   7 个，含白名单外值 422。`include_full_phone` 不接受：该数据集 `extra="forbid"`，出现即 422。
   跨租户或未知 campaign 404；不写 `campaign_recipients`/`messages`/`campaigns`，不调 provider、不占额度。
2. 字段白名单（固定顺序，CSV 表头即字段名，可子集不可扩列）：
   `contact_display_name, phone_masked, step, status, reason_code, occurred_at, message_id`。
   不导出消息正文/caption、模板变量、`contact_id`、完整号码、provider/JID/原始响应、policy 或审计字段、
   存储 key。`contact_display_name` 取 `contacts.display_name` 原值（可空，不额外截断；擦除联系人为空）；
   `phone_masked` 一律 `mask_phone(contacts.phone_e164)`（擦除联系人为空）。**不提供完整号码模式**，
   不要求 `contacts.pii.read`：需要完整号码走既有 `dataset=contacts`（`contacts.read`+`contacts.pii.read`），
   本片不复刻该模式。
3. 行集与派生：与 `GET /campaigns/{id}/report`、`/recipients` 同一状态派生（eligibility=pending/suppressed；
   否则 `message_id` 为空、message 缺失或 `status=queued` -> `queued`；其余八个 `message.status` 直取；
   未知 -> `unknown`）、同一 `reason_code`（`message.error_code` 优先，否则 `campaign_recipients.reason_code`）、
   同一 `occurred_at`（`message.occurred_at`，无则空）。不过滤 eligibility：`suppressed` 行必须导出并带
   `reason_code=contact_suppressed`、`message_id` 空；`pending` 行同样导出并带 `reason_code=consent_missing`、
   `message_id` 空（该映射由 validation 写入，不存在 `suppressed`+`consent_missing` 的组合）；按
   `(contact_id,step)` 升序确定性输出。已擦除联系人的行不丢：`contact_display_name`/`phone_masked` 为空单元格。
4. 上限（写死，拒绝不截断）：单次最多 **10,000 行**、编码后最多 **10 MiB**。创建时按当前派生行数
   （含 `status` 过滤）预检，超行数直接 422 `EXPORT_ROW_LIMIT`、不建 Job；生成时再查一次，超行数则
   Job `failed`（`error_code=EXPORT_GENERATION_FAILED`）且不留文件；字节超限只能在生成时判定，同样
   Job `failed`。CSV 复用 `encode_csv`（BOM、公式前缀防护）；0 行活动导出表头文件，不报错。
5. 时点与一致性：`POST /exports` 只登记，不冻结数据；worker 生成时点按当前状态逐行派生，并**单条 SELECT**
   读完整行集（同一文件内部一致，不做跨请求缓存或事务快照）。请求后发生的回执/取消/状态变化体现在文件里，
   已生成文件不再变；`status` 过滤也在生成时点求值，因此可与创建时预检计数不同（合法，不因此改上限判定）。
6. 生命周期：202 `JobView`（`kind=export_generate`、`resource=export`）；生成前撤权 -> `EXPORT_PERMISSION_REVOKED`，
   生成前取消 -> `EXPORT_CANCELLED` 且无文件；成功 -> `GET /exports/{id}` 返回 `file_id`，`POST /exports/{id}/download-tickets`
   签发 60 秒 same-session 票据，签发与每次 `/file-downloads/{ticket}` 都按 `required_export_permissions("campaign_report")`
   重验 `campaigns.read`+`contacts.read`；24 小时到期 410，`cancelled`/`failed` 无文件（ticket 404）。文件为内部
   `purpose=export` CSV，不公开、不返回对象存储地址、日志只记路由模板。
7. 机器条目：**不新增 operation**，但 `CreateExportRequest` oneOf/discriminator 与
   `CampaignReportExportFilters`/`CampaignReportExportRequest` 两个 component 变化，属 schema-only 漂移；
   实现同批执行 `make export-contract`、`pnpm --filter @wa/api-client run generate`，手写件
   `OPENAPI-31.json` 同步 oneOf 与两个 schema，并把 `info.description` 总数行改为
   `183 路径 / 221 操作 / 292 schemas`。`check-contract-artifacts` 应 PASS 且为
   `221/221/221/218/183/183/183/292`（operation/paths/422 常量不变）。
8. 表结构：`export_jobs.dataset` 的 `chk_export_jobs_dataset` 增加 `campaign_report`（新迁移，
   `down_revision` 为开工时 head）；其余列/索引/表零变更。downgrade 在存在 `dataset='campaign_report'` 行时
   **拒绝并报错**（不静默删行、不遗留无主 File），与 `privacy_contact` 的降级保护同风格。

### API11 F11.01-C 活动媒体（2026-12-01 冻结）

只复用既有能力、不新增端点与上传路径：媒体来自 F20 私有文件（`purpose=message_attachment`、
`status=ready`），外发复用 F06.02 的 `sendMedia` 路径；不新增表/列/迁移。发送消息的 `kind` 仍只用既有
`text/media/template` 三态：本片新增路径使用 `media`，非媒体活动仍用 `template`，不由本片产生 `text`，
不新增第四种 `kind`，也不在 Campaign 上新增 `kind` 字段；媒体与否由活动快照的 `media_file_id` 派生。
SM06/SM12 与 Message 状态机不变；派发领取、租约、generation、取消语义不改。

1. 内容预设（唯一写入口）：`POST /content-presets` 与 `PATCH /content-presets/{id}` 增加可选
   `media_file_id:UUID|null`（PATCH 省略=不变、`null`=清除、UUID=设置；If-Match/CSRF 与既有字段规则不变）。
   `ContentPresetView` 增加 `media_file_id:UUID|null`（恒返键）。除 `media_file_id` 外，file/upload/URL/
   filename/mime/size 等字段仍 422。写时校验：同租户、`purpose=message_attachment`、`status=ready`、
   MIME 在 F06.02 白名单、`size_bytes<=file_upload_max_bytes`；不存在/跨租户 404 `RESOURCE_NOT_FOUND`
   （同形，不泄漏存在性）、未就绪 409 `MEDIA_FILE_NOT_READY`、用途不符 422 `VALIDATION_FAILED`、
   类型/大小 422 `MEDIA_TYPE_UNSUPPORTED`/`MEDIA_TOO_LARGE`。带媒体时 `body` 收紧为 1–1024
   （媒体 caption 上限；`{{key}}` 占位符规则不变），无媒体仍 1–4096。预设不绑连接，写时不校验能力。
   `content_presets.media_file_id` 是软引用（不新增 FK）：文件后续删除/擦除不改写预设与快照；
   发送时重新校验，失败按下方 fail-closed 处理。
2. 活动快照：`CampaignView.content_preset_snapshot` 增加 `media_file_id:UUID|null`（恒返键；旧快照/无媒体
   预设为 null），快照仍不可变。Campaign create/patch 字段不变，`media_file_id` 不是 campaign 请求字段；
   选中带媒体预设时，预设 `variable_keys` 必须是活动已审批模板声明变量的子集（否则 422
   `VALIDATION_FAILED`），因为 caption 用同一份逐人变量快照渲染；`variable_bindings` 与模板变量
   “完全一致”的既有规则不变。config_hash/canonical payload 不变（仍只含预设 id+version）。
3. 发送内容：快照有媒体时，派发物化 `kind="media"`、`purpose="marketing"`、
   `business_basis_type="campaign_dispatch"`、`business_basis_id=campaign.id` 的 Message：
   `file_id`=快照媒体、`caption`=预设正文按 `{{key}}` 用该收件人变量快照渲染、
   `message_template_id`/`template_version`/`locale`/`variables_json` 为 null；`initiator_type/id`、
   `policy_version`、确定性 `client_message_id`、`WHERE message_id IS NULL` CAS、≤200 批次与状态取值
   与 F11.01-B 完全相同。非媒体活动维持 `kind="template"`，行为不变。approved 模板仍是活动的
   连接/审批锚点（create/validate/resume 守卫不变），但媒体消息不发送模板正文；本片不提供
   「模板+媒体头」形态（当前 provider 集成不支持）。
4. 能力与文件闸（fail-closed、不降级）：schedule 时若快照有媒体且连接 `send_media != supported`
   （`unverified`/`unsupported` 同）返回 409 `PROVIDER_CAPABILITY_UNSUPPORTED` 且零写入；不落
   scheduled、不建/改 Job。派发批次开始守卫除 F11.01-B 五项外，媒体活动再校验能力与文件
   （存在/用途/ready/MIME/大小）：能力不满足 → 活动 `paused`、Job `retrying`、
   `CAMPAIGN_MEDIA_UNSUPPORTED`；文件不可用 → `CAMPAIGN_MEDIA_UNAVAILABLE`；本批零物化，
   已物化消息保持 `queued`，修复后可 resume，不判 failed。message worker 出网前用与 F11.01-B
   campaign 相同的活动/同意/联系人/号码门（不满足时 cancelled + `campaign_cancelled`/
   `campaign_failed`/`consent_missing`/`contact_suppressed`/`recipient_missing`/
   `business_basis_invalid`），再校验 `send_media` 与文件：能力不满足 → `failed` +
   `provider_capability_unsupported`；文件缺失/未就绪 → `failed` + `media_file_unavailable`；
   **任何情况都不得降级为 text/template，也不得在未外发时标 `accepted`**。provider 结果仍是
   accepted/delivered/read/failed/unknown（明确 4xx=failed，超时/5xx/无 ID=unknown，不重发）。
5. 禁止条款：所有 DTO 不得返回手机号完整值、媒体 URL/下载票据/存储键/hash/provider `mediaKey`/
   JID/文件字节；媒体只能按 tenant+`file_id` 从私有存储读取，跨租户/不存在一律 404 且不泄漏存在性；
   绝不按 URL 拉取或写入；不信任客户端 filename/mime/size（以扫描后的 `detected_mime`/
   `size_bytes` 为准）。`MessageView` 不新增字段（媒体消息只用既有 `kind/caption/file_id`）；
   报告/收件人/时间线 DTO 不变。
6. 机器条目：本片不新增 operation，只改 `ContentPresetCreateRequest`/`ContentPresetPatchRequest`/
   `ContentPresetView`/`CampaignContentPresetSnapshotView` 四个既有 schema；实现提交用
   `make export-contract` 同批导出锁与 `schema.d.ts`，手写件同步，operations/paths/422 计数不变
   （仍 220/220/218）。错误码沿用全局封套：400/401/403/404/409/422/429；新增的只有
   `CAMPAIGN_MEDIA_UNSUPPORTED`/`CAMPAIGN_MEDIA_UNAVAILABLE` 两个 Job/活动守卫原因码。

### API11 F11.02-B 派发前逐收件人重验退订/同意（2026-12-01 冻结）

补 F11.01-B 的缺口：派发此前只有批次级守卫，收件人一旦在验证期算成 `eligible`，
退订发生在验证之后或 resume 之后仍会被物化成 `queued` Message（只能等 message worker
出网前判 `cancelled`）。本片要求**每次派发、每个收件人物化 Message 之前**重验，
不通过者不物化。本段取代 F11.01-B 中「同意复验只有一个权威点」「不改写
`eligibility`」两句：message worker 仍是出网前最终闸，但派发侧增加同一判定的前置
复验；`eligibility` 允许由 `eligible` 单向降级为 `suppressed`。

- 零 API/锁/DTO 变更：不新增 operation、schema、query 参数或状态值；`GET /campaigns/{id}/recipients`
  的 `status=suppressed` 与 `GET /campaigns/{id}/report` 的 `suppressed` 计数直接覆盖本片
  结果（F11.03 派生规则不变）。锁/手写件/`schema.d.ts` 与四件计数不动
  （实现后仍 `221/221/221/218/183/183/183/290`），无表/列/迁移/权限变更。
- 唯一判定（与 message worker 的 campaign basis 复验共用同一实现，不得在派发里另写一套）：
  对当前事务内已锁定的收件人取 Contact——① `contact` 缺失、`contact.erased_at` 非空或
  `contact.suppressed` 为真 → 跳过，`reason_code=contact_suppressed`；② 否则取该联系人
  `channel=whatsapp`、`purpose=marketing`、`occurred_at<=now` 按 `(occurred_at,id)` 倒序的
  最新一条 `consent_events`，不存在或 `action!="grant"` → 跳过，`reason_code=consent_missing`。
  实现应把 outbound 现有多处内联查询收敛为共享函数，worker 行为不得变化；电话/会话存在性
  不在本片（`recipient_missing` 仍由 worker 判）。
- 跳过落点（终态，不新增列）：同一事务内把该行 `eligibility: eligible → suppressed`、
  `reason_code`=上述闭集之一、`version+1`、`updated_at=now`，`message_id` 保持 NULL；
  更新条件带 `eligibility='eligible' AND message_id IS NULL`，`rowcount` 必须为 1 才计入
  跳过。**不创建 Message、不写 policy check、不调 provider、不占额度**；降级单向，
  `suppressed` 不回退 `eligible`，再次派发/resume 不会重选或重发。
- 时机与成本：每次 `_materialize_batch` 领取收件人后逐个重验（含 resume 后的首个批次），
  不改批次大小/租约/Job 语义；批 ≤200，每收件人最多一次 Contact 主键取 + 一次既有索引
  `ix_consent_events_contact_purpose_time` 查询；允许按批一次 IN 查询的等价实现。
- 收口与计数：`remaining` 仍按 `eligibility='eligible' AND message_id IS NULL` 计数，
  跳过后不再计入，活动可在其余行物化、消息终结后正常 `completed`。不新增 sent/skipped 列：
  sent 由 Message 派生，skipped 由 `eligibility='suppressed' AND message_id IS NULL` 派生，
  计入报告 `suppressed` 桶；`selected=pending+suppressed+九桶` 与 `eligible=九桶` 不变。
- 时序边界（诚实）：派发复验是单事务时点判定；撤回 commit 若落在重验之后、worker 出网
  判定之前，由 message worker 既有 campaign 闸拦成 `cancelled` +
  `contact_suppressed`/`consent_missing`，不产生外发。
- pause/cancel 属既有能力，本片不改也不重复验：pause 在命令内把活动置 `paused`、Job
  park 成 `retrying`+`next_retry_at=null` 并 `generation+1`，下一次领取被活动状态/park
  排除；cancel 对 running Job 只写 `cancel_requested`，已 `accepted/delivered/read` 保留，
  `queued` 由 worker 判 `campaign_cancelled`。
- 范围：本片不关闭 AC11.01/AC11.02 的其他子项，不改 F11.03 报表形状，不改
  `campaign_recipients` 表结构；真实 provider 仍 `not_run`。

### API12 模板目录（F12）

GET `/page-templates` M，query q/category/device/locale -> TemplateVersion[]；POST `/page-templates/upload-intents` P {filename,mime,size_bytes,purpose:"template_package"或"cover"或"media"} -> 201 {catalog_asset_id,upload_url,expires_at}；POST `/page-templates/uploads` P {catalog_asset_id,sha256} -> 202 Job。P 使用独立 catalog_assets namespace，不借 API20 读取任意租户私有文件。POST `/page-template-versions/{id}/submit` P {} -> reviewing；POST `/page-template-versions/{id}/review` P {decision:"approved"或"rejected",reason} -> TemplateVersion；上传者不能自批，策略在 DOC04 固定。

POST `/template-installs` M {template_version_id} -> 201 {id,template_version_id,installed_at}；GET `/template-installs` M -> 列表；GET `/page-template-versions/{id}/preview` M -> {preview_url,expires_at}，无外部副作用。撤回 POST `/page-template-versions/{id}/withdraw` P {reason} -> 202 Job 并立即阻止新安装。

### API13 我的配置与发布（F13）

GET/POST `/page-configs` M，Create={install_id,name,content,locales,service_regions,brand} -> 201 PageConfig；GET/PATCH `/page-configs/{id}` M+If-Match -> PageConfig；DELETE 仅未被引用配置，否则409。service_regions 与配置预览见第5节，拒绝旧 regions/region_gate 参数。

GET `/publication-slots` M query domain_id:Id,slug:V(80) -> 200 PublicationSlot；不存在返回 version=0/current_publication_id=null，无写副作用。POST `/publications` M {page_config_id,expected_config_version,domain_id,slug,expected_slot_version} +幂等 -> 201 {publication:Publication,slot:PublicationSlot}。初次仅 expected_slot_version=0 可创建 slot version=1，后续按数据库 CAS 递增；配置版本变化也 409。

GET `/publications`/`/{id}` -> Publication；POST `/publications/{id}/disable` {expected_slot_version} -> 200 {publication,slot}；POST `/publications/{id}/enable` {expected_slot_version} 同输出且必须当前指针仍指向该记录；POST `/publications/{id}/rollback` {target_publication_id,expected_slot_version} -> 201 新 {publication,slot}。所有操作先重查目标域名/模板审核/租户/配置权限，不以旧快照永久绕过。GET `/publications/{id}/share` -> {url,qr_image_url}，只分享公开页面。

### API14 公开页面、订阅和网站消息（F14）

本节的公开页面、分析同意 Cookie、订阅/撤回、信息流互动与完整站点能力仍 pending（T09/T10），未因 F07.01-B 获准。旧稿的 `slug/publication/Host` 解析、HttpOnly resume Cookie、30 分钟空闲合并与 `analysis_consent` 形状作废，不得作为实现依据：

- `GET /public/pages/{slug}` O（Host+slug -> PublicPage，未发布 410）仍 pending；
- 公开访客会话与咨询的**唯一冻结形状**是 API07 F07.01-B 段（Bearer V、无 Cookie、配置站点、6 条端点），本节不再重复定义；
- `POST /public/subscriptions`、`POST /public/unsubscribe`、`POST /public/privacy`（分析同意）仍 pending，不因 F07.01-B 实现。

### API15 分析与导出（F15）

GET `/analytics/overview`、`/analytics/visits`、`/analytics/conversions` M，query from/to/timezone/publication_id?/connection_id?/dimension? -> Metrics 或脱敏明细列表；GET `/analytics/pivot` M query row_dimension,column_dimension,metric,from,to -> 有界矩阵，维度和指标固定允许清单。

POST `/exports` M {dataset:"visits"或"campaigns"或"usage",filters,fields[]} -> 202 Job(resource.type=export)；GET `/exports/{id}` -> {id,status,file_id?,expires_at?}，成功后通过 API20 创建身份绑定下载票据，不返回对象存储签名 URL。DELETE `/analytics/visits/{id}` M -> 202 合规删除作业，不删除法定保留审计；批量清理需明确日期范围和影响确认。

POST `/public/visit-events` V {consent_version:Int,events:[{event_id:Id,page_view_id:Id,type:"page_view"或"engagement",occurred_at:Time,path:V(512),metrics?}]}，每批 1-20 项 -> 202 {accepted_event_ids[],duplicate_event_ids[]}（不是 Job）。page_view 在每次文档加载/SPA 页面变更生成新的 page_view_id，重试沿用 event_id；同页重试不新计 PV，刷新是真新 PV。path 仅当前公开站路径，不带 query/fragment/输入内容；metrics 仅 engagement 允许 visible_ms:Int>=0、max_scroll_percent:0..100、click_count/scroll_count/touch_count:Int>=0，均为累计计数，按 page_view_id 取 max 合并，不累加重传。

服务端从 V/resume/analytics Cookie 推导身份，校验 granted 和最新 consent_version；未同意 403，旧版本 409，过期/终止会话 401/410；不允许客户端传 anonymous_id/tenant_id。accepted 只在事件耐久提交后返回，数据库不可用返回 503。日期基准为 received_at，客户端时钟允许偏差 5 分钟，越界拒绝。UV 在保留窗按 anonymous_id DISTINCT，多标签共用同意身份；超出可计算窗口标示 unavailable，而不是相加日 UV。

### API16 实时访客（F16）

POST `/public/heartbeat` V {client_event_id:Id,visible:Bool} -> 204；只更新已绑定 tab 的 last_seen，session 汇总取所有有效 tab 最大值，heartbeat 不计 PV/UV。GET `/visitors/online` M query status/publication_id/q -> {id,presence,last_seen_at,device_type?,country?,publication_id,tab_count}[]；GET `/visitors/{id}` M -> 允许字段详情，未知为 null；POST `/visitors/{id}/terminate` M {reason}+If-Match -> 204，撤销 resume、所有 V 和 socket tickets。客户端不提供任意 IP/指纹；设备/国家信息按同意和服务器粗粒度策略读取，不同意分析的客服视图不展示分析画像。

### API17 套餐、额度和账单（F17）

P：GET/POST `/plans`、GET/PATCH `/plans/{id}`；Create={code,name,entitlements:[{feature,limit?}]} -> Plan；发布变更生成新 plan_version。M：GET `/subscription`、`/quota`、`/usage-ledger`、`/billing-statements`、`/billing-statements/{id}`；结果仅当前租户和允许字段，金额整数+币种。

P：POST `/tenants/{tenant_id}/subscription-changes` {plan_id,starts_at,ends_at} -> 201 订阅变更；不提供 M/K 直接写 usage_ledger 或把 consumed 清零接口。配额预留为领域内部事务而非可被客户任意调用的公开 API。

### API17 F17.02-A 配额只读快照（2026-12-01 冻结）

在 DEC09-A1 只读豁免内，把 API17 planned 的 M `GET /quota`（单数）先落地为只读快照；
API17 的 plans/subscription/usage-ledger/billing 仍 planned。本片不新增任何写端点、
不做 P 面、不接计费/支付/供应商、不读 provider，也不关闭 AC17.01/02/03。

- 端点：M `GET /quota`，`M_SESSION` + 权限 `usage.read`，无路径参数、无查询参数、无 cursor、
  无写方法。响应 `SingleEnvelope<QuotaView>`，`Cache-Control: private, no-store`，不发 ETag。
  401 未登录 / 403 缺权限按既有会话语义；租户只来自会话，跨租户不可表达。
- 权限：新增租户权限 `usage.read`（描述「M 读取本租户配额快照」），一次权限种子迁移；
  **只加权限行，不改 `quota_buckets`/`quota_reservations` 表结构、不建菜单、不给任何角色
  自动授权**，授予走既有角色接口或 REV-014 运维 bootstrap；该权限列为管理员读权限
  （与 `jobs.read`/`audit.read` 同类），但本 GET 不额外要求 MFA。
- 数据源：只读当前租户、`metric="messages"`、`period_start=period_start()` 的那一行
  `quota_buckets`。计数只取桶的 `limit/reserved/consumed`；**不得**用 `quota_reservations`
  重新求和替代桶计数器，不得 reserve/commit/release，不得建桶或写任何表，不调用 provider。
- 周期：以 `Service/app/modules/quotas/service.py` 的 `period_start()`（自然月 UTC 月初）为准；
  禁止 SQL `NOW()`、禁止硬编码月份、禁止跨月聚合；`QuotaView.period_start` 以 RFC3339 UTC
  带 `Z` 返回该月初时刻。
- 字段（`QuotaView`，一行一条）：
  - `metric`：`"messages"`（闭集，当前唯一值）。
  - `period_start`：自然月 UTC 月初，`YYYY-MM-DDTHH:MM:SS.ffffffZ`。
  - `configured`：布尔；表示本周期是否存在可用额度上限（桶或配置任一存在）。
  - `limit`：整数或 null；`configured=false` 时为 null。
  - `reserved`：整数 ≥0，直接取桶 `reserved`，含 `reconciliation_required` 的在途占用。
  - `consumed`：整数 ≥0，直接取桶 `consumed`。
  - `remaining`：整数或 null，严格等于 `limit - reserved - consumed`。
- 语义（写死，不许换算法）：
  - 有桶：`configured=true`、`limit=bucket.limit`、`reserved/consumed` 取桶值；
    桶是本周期权威快照，之后 `MESSAGE_QUOTA_LIMIT` 变化也不回写本周期桶。
  - 无桶但 `Settings.message_quota_limit` 非空：`configured=true`、`limit=该配置`、
    `reserved=0`、`consumed=0`、`remaining=limit`。**不得**返回 `limit:null` 冒充未配置
    （桶是发送时惰性创建；首条发送前就是「有配置无桶」）。
  - 无桶且配置为空（None）：`configured=false`、`limit=null`、`reserved=0`、`consumed=0`、
    `remaining=null`。
  - `remaining` 必须严格 `limit - reserved - consumed`，不做 `max(0, ...)`、不改用
    `limit - consumed`；若库里出现违反 `reserved+consumed<=limit` 的漂移，暴露负数而不是
    静默夹到 0。
  - `reserved` 与 `consumed` 不重复计数同一预留；`reconciliation_required` 仍算在途
    （按 SM11，未结算前不得当已释放），读面不自行把 unknown 释放。
  - 不返回金额、币种、账单、provider/连接标识、tenant_id、reservation 明细、手机号或任何
    正文；本片不产生计费字段，不对外承诺“可用额度=可发送量”。
- 机器条目（实现期导出，不手改锁）：新增 1 个 operation（`GET /api/v1/quota`）、1 个 path、
  1 个 schema `QuotaView`。该端点无请求参数、无请求体，运行时产生不了 422；但应用级
  `responses={422: ...}` 封套会让锁给每个 operation 都写 422，手写件按 422 白名单
  （`_422_NOT_POSSIBLE`）不声明——与同为无参数纯读的 `/dashboard`、`/products` 同一处理，
  不是漏声明。实现后 `check-contract-artifacts` 应为 `221/221/221/218/183/183/183/290`；
  须同步 `test_handwritten_422_parity.py` 的 `lock_ops` 与 `lock_422` 封存常量均 220→221、
  白名单精确集合加入 `("GET", "/quota")`，以及手写件 `info.description` 的
  `182 路径 / 220 操作 / 289 schemas` → `183 / 221 / 290`。
- 范围与证据边界：本片只证明「只读快照与桶计数器一致」，不关闭 AC17.01/02/03；AC17.02 的
  100 并发预留仍归 F11.02 既有原语证据，不能用展示面冒充。
- UI 面（F17.02-A 前端呈现，不改接口）：唯一落点为管理端工作台概览
  （`vue/admin/src/app/layout/DashboardView.vue`，路由 `/`）的「本月消息配额（只读）」区块，
  不新开路由、不做 P 面；只调用既有 `GET /api/v1/quota`，允许在
  `packages/api-client/src/client.ts` 加薄封装，不改锁、手写件与 `schema.d.ts`。
- UI 只读与展示：`remaining` 直接绑定响应值、前端不得重算；`configured=false` 显示「未配置」
  而不是 0/无限；加载中/失败重试/403 无权限提示与失败后清空旧值按 AC17.05。
- UI 依赖与边界：只用仓库既有 Element Plus 组件，零新增依赖、不引图表库、不新增请求；区块内
  不提供预留/结算等写操作，也不得把订阅演示页的本地额度数据当作真实配额展示。
- 排期抽屉提示（AC17.06，不改接口）：`CampaignView.vue` 的「排期发送」抽屉打开时清空旧值并调用
  一次既有 `GET /api/v1/quota`（不页面加载时拉、不轮询），显示服务端 `remaining`/`limit`；
  `configured=false` 显示「未配置」，前端不得用 `limit-consumed` 重算。
- 超额提示：预计人数取与当前活动同 `campaign_id` 的预检 `eligible_count`（验证期快照，派发前还会按
  F11.02-B 重验，只作上界）；`eligible_count > remaining` 时给含两数的只读警示，**不阻断排期**、
  不加后端校验。失败或无 `usage.read` 显示「额度信息暂不可用」，不显示 0、不沿用旧值、不阻断。
- 本 UI 只读、不新增请求；锁/手写件/`schema.d.ts` 与 `221/221/221/218/183/183/183/290` 不变。

### API18 受控网络出口（F18，条件）

M 专用安全权限：GET/POST `/egress-profiles`、PATCH `/egress-profiles/{id}`；Create={name,kind,approved_endpoint_id,secret_input?} -> id/name/kind/enabled/version，无明文凭据；POST `/egress-profiles/{id}/check` {approved_target_id} -> 202 Job；GET `/egress-usage` query profile_id/from/to -> 脱敏记录/Metrics。不接受任意 proxy URL/测试 URL/自动轮换规避策略。

### API19 系统配置（F19）

GET `/settings/{namespace}` M -> {active_revision,version,entries:SettingView[]}；PUT `/settings/{namespace}/{key}` M {value?或secret_input?} +If-Match namespace version -> 201 {candidate_version,base_version,validation:"pending"}，只建不可变候选，不立刻改变现用值。GET `/settings/{namespace}/revisions/{candidate_version}` -> 脱敏候选/测试状态；POST `/settings/{namespace}/validate` {candidate_version} -> 202 Job；POST `/settings/{namespace}/activate` {candidate_version}+If-Match 当前 namespace version -> 200 {active_revision,version,entries}，候选 passed 且 base_version 未冲突才激活；POST `/settings/{namespace}/rollback` {target_version}+If-Match -> 新候选版本，秘密有效性重测后才激活。P 平台默认走 `/platform-settings/...` 相同命令，但使用独立全局 revision/head/job 存储。

namespace 只允许 branding/security/messaging/translation/email/sms/storage。登录/OAuth、短信供应商字段依 DEC07（其余渠道），邮件供应商字段依已批 DEC07-A，DOC04 需按 namespace 明确 schema，拒绝任意 JSON 写入。

本轮明确 branding 的候选 key 白名单：system_name、description、logo_file_id、favicon_file_id、footer_text、footer_link、copyright、filing_number；Logo/Favicon 引用须已扫描/获授权发布，footer_link 仅允许 http(s) 且禁止 javascript/data 协议。服务端不因展示链接发起任意网络请求。恢复默认 POST `/settings/branding/defaults` M {}+If-Match -> 新 candidate_version，仍经校验/激活。

F19.01-A tenant text branding 冻结子范围：

- 只开放 `namespace=branding`，key 只允许 `system_name`、`description`、
  `footer_text`、`footer_link`、`copyright`、`filing_number`。
- 现有 per-key 候选、验证 Job、revision 详情、activate、rollback 和 branding
  defaults 路径保持；不新增整 namespace PUT，也不提供同步验证端点。
- 新增 `GET /settings/{namespace}/revisions` M（`settings.read`），query
  `limit=20 [1,100]`、`cursor?`，按 `created_at DESC,id DESC` 返回
  `ListEnvelope<SettingRevisionSummaryView>`；cursor 绑定 tenant+namespace+
  查询，摘要不返回完整 values。
- candidate/defaults/rollback 创建及 validate 必须带 `Idempotency-Key`；重复
  validate 返回同一 `validation_job_id` Job；同一 key 绑定不同候选或请求时
  返回 409 `IDEMPOTENCY_CONFLICT`。
- `settings.write` 属于管理员 MFA 权限；`settings.read` 只读。GET
  `/settings/{namespace}` 零写入，不因首次访问自愈配置；每次
  `settings.write` 请求都复验当前会话 MFA，角色后授不能绕过 step-up。
- `footer_link` 只允许绝对 http/https URL，拒绝凭据、fragment-only、危险协议
  以及 TAB/CR/LF/DEL 等全部控制字符。
- `settings_validate` Job 的 succeeded 表示验证已执行；revision 的
  `validation=failed` 表示业务校验失败。
- Logo/Favicon、secret、provider、其他 namespace 和 Platform Settings 继续
  pending，不在 F19.01-A 开放。

`SettingRevisionSummaryView={candidate_version,base_version,validation,origin,
active,error_count,created_at}`。具体 values 通过 revision 详情读取。

### API20 文件、公告、字典（F20）

F20.01-A 冻结私有联系人文件核心：POST `/files/upload-intents` M `files.write`+CSRF+Idempotency-Key `{filename,mime,size_bytes,purpose:"contact_import"}`，仅允许 `text/csv`、`application/vnd.ms-excel`、XLSX MIME 且不超过 10 MiB -> 201 `{file_id,upload_url,expires_at,version}`。`upload_url` 是 15 分钟、单对象、单次写入的 `/api/v1/file-uploads/{256-bit-token}`；服务端只存 token SHA-256，明文不接受客户端 storage key。响应丢失后的同内容幂等重试复用 File 并轮换尚未消费的 capability；已消费 token 重放 404 `UPLOAD_TOKEN_INVALID`，过期 410 `UPLOAD_TOKEN_EXPIRED`。

PUT `/file-uploads/{token}` 仍要求同一 M 会话、`files.write`、CSRF 和 File 创建人；要求 Content-Length，流式限长、计算 SHA-256、以字节探测 CSV/XLS/XLSX，全部通过后原子移入私有隔离区并返回 204。声明类型不符返回 `FILE_TYPE_NOT_ALLOWED`，超限返回 `FILE_TOO_LARGE`；失败不留下 `.part` 或半对象。

POST `/files/{id}/complete` M+CSRF `{sha256}` -> 202 `file_scan` Job(resource=file)。服务端重读隔离对象核对大小/hash 后创建 Job；重复 complete 返回现 Job，客户端 hash 不符 409 `FILE_HASH_MISMATCH`。独立 worker 使用租约 generation，扫描前后均重验成员与 `files.write`；clean 才进入 ready，感染进入 rejected/`FILE_INFECTED` 并尽力删除隔离字节，扫描器不可用按 3 次上限 retrying→failed，永不降级放行。

GET `/files`/`/{id}` M `files.read` 返回租户内 File DTO，列表使用 cursor，可按 `contact_import`/`export` purpose 与文件状态过滤；other tenant 统一 404 或空列表。DTO 的 `references` 只返回受保护引用的白名单类型、ID 和状态：Contact Import 使用 Import 状态，Export 使用对应 `export_generate` Job 状态；不返回 filters、行内容或存储定位。F10.01-B 只通过内部 handoff 获取同租户、`purpose=contact_import`、`status=ready`、允许格式且 hash 完整的 `{file_id,sha256,status}`；scanning/rejected/跨租户均拒绝。

F20.01-B 下载票据服务 F10.01-C 与 F10.03-A 的 export File：POST `/exports/{id}/download-tickets` 创建 60 秒、same-session 的 `/api/v1/file-downloads/{ticket}`；URL 不是 bearer 权限，网关逐请求核对 ticket SHA-256、M 会话、member、tenant、export dataset 当前所需权限、export/File ready 与到期。import_errors 要求 contacts.import；contacts 要求 contacts.read，完整号码模式额外要求 contacts.pii.read；campaign_report 要求 campaigns.read+contacts.read（无完整号码模式）。缺失或跨租户 404，跨会话/撤权 403 `DOWNLOAD_SUBJECT_MISMATCH`，过期 410。响应 `Cache-Control: private,no-store`、`X-Content-Type-Options:nosniff`，支持单段 Range/HEAD；日志只记录 `/file-downloads/{ticket}` 路由模板。S 支持身份下载和公开下载仍未开放。

F20.02-B2A 任意 File private ticket：POST `/files/{id}/download-tickets` M `files.read`+CSRF -> 200 `{ticket_url,expires_at}`。Contact Import 原始文件在签发和每次 GET/HEAD/Range 都要求当前 `files.read`、`contacts.import`、`contacts.pii.read`；upload token 到期不影响已上传 ready 源文件。Export File 必须恰好有一个 owning ExportJob、`export_generate` succeeded，并按 dataset 重验 `contacts.import` 或 `contacts.read`/PII。File 非 ready、活动 file_delete、缺失 storage 返回 409；Export 到期或 ticket 到期 410；缺失/跨租户 404；跨 member/session 或当前权限失效 403 `DOWNLOAD_SUBJECT_MISMATCH`。ticket 最长 60 秒、数据库只存 SHA-256，URL 仍是身份绑定能力而非 bearer；无公开分享、S/P/K 下载、对象存储 302 或任意 storage path。

F20.02-A 安全删除：DELETE `/files/{id}` M `files.write`+CSRF+`If-Match`+`Idempotency-Key` -> 202 `file_delete` Job(resource=file)。只有 `ready`/`rejected`/`failed` File 可提交；仍在 `pending_upload`/`quarantined`/`scanning`/`retrying` 返回 409 `FILE_STATE_CONFLICT`。被 `contact_imports.file_id` 或 `export_jobs.file_id` 引用时返回 409 `RESOURCE_IN_USE`，details 只含白名单引用；已有活动 `file_delete` Job 时，Contact Import 创建返回 409 `FILE_DELETE_IN_PROGRESS`。Contact Import 在读取和最终落库时都检查活动删除 Job，并在落库事务内锁定 File、重验解析时的版本/hash/MIME。同一幂等键与同 File/version 返回同一 Job，改变意图 409；已删除 File 返回最新成功删除 Job。worker 在 File 锁内重验租户、当前权限、版本、状态与引用，删除私有字节后再次按租约 generation 锁定并置为 `deleted`；File 行保留审计，不开放物理行删除、公开 URL 或通用引用。

F20.02-B1 到期保留：仅 `purpose=export`、`status=ready`、File 与 owning ExportJob 均已到期、对应 `export_generate` JobRun 为 succeeded 的 File 可进入系统 `file_delete`。系统 initiator 固定为 `system`，`initiator_id` 保存原 Export requester 供追溯；Contact Import、未到期 File、missing/non-succeeded owner 和额外引用均不得删除。内部调度以 `(purpose,status,expires_at,id)` 索引有界扫描，创建或复用活动 Job；不得开放任意 system delete HTTP 入口。worker 在字节删除前后复核 File version、到期时间、Export 所有权和 Job generation。成功后 File 变 `deleted`、私有字节移除，File/Export/Job 元数据保留；下载继续按到期规则拒绝。该清理不包含隐私擦除、批量删除任意文件或备份删除。

F20.03-A 公告发布核心：M-only `GET /announcements`、GET `/announcements/organizations`、GET `/announcements/{id}`、POST `/announcements`、PATCH `/announcements/{id}`、DELETE `/announcements/{id}`。Create `{title,body,organization_ids,expires_at?}` 要求 `announcements.write`、CSRF 和持久 Idempotency-Key，始终创建 `published=false`；title 1–120、body 1–20,000，正文只按安全纯文本展示，不接受 HTML 执行。`organization_ids` 必须非空、去重、同租户且全部 enabled，空范围不代表全租户。PATCH/DELETE 要求精确 `If-Match`；PATCH 可替换组织集合、编辑正文/到期并发布，发布时 `expires_at` 必须晚于服务端当前时间；DELETE 只停用并保留历史。读取要求 `announcements.read`，按 `(created_at,id)` cursor 排序，q 只做标题/正文字面子串匹配；跨租户/未知 404，缺失权限 403，陈旧版本 409。本切片不包含平台全局公告、富 HTML、附件、公开端投递、通知、字典或公告分析。

公开页面只公开经批准发布的静态资产，不能使用上述私有 ticket 绕过发布审核。上传 URL 是受限单对象写能力，与下载身份校验不是同一协议。

F20.03-B 字典值管理冻结为 M-only `GET /dictionaries`、`GET /dictionaries/{id}`、`POST /dictionaries`、`PATCH /dictionaries/{id}`。Category 固定为 `contact_source/service_region/customer_tier`；其中 `service_region` 只是地区显示标签注册表，不替代 F13 `service_regions` 的 ISO2 约束或访问控制。Create={category,code,label,enabled=true}，要求 `dictionaries.write`+CSRF+持久 Idempotency-Key；code trim 后转小写并匹配 `^[a-z0-9][a-z0-9_-]{1,79}$`，category/code 创建后不可修改；label 1–120。PATCH 只接受 label/enabled，要求 `dictionaries.write`+CSRF+精确 If-Match。读取要求 `dictionaries.read`，列表以 `(created_at,id)` cursor 排序并绑定 q/category/enabled；跨租户/未知 404，重复 code 409。无 DELETE；停用只影响后续选择，不提供通用引用表、伪造 reference_count 或历史 API。平台全局字典不在本切片。

### API21 审计、作业与运行（F21）

F21.01-A 租户审计只读查询：M `GET /audit-logs` 要求 `audit.read`，按当前会话租户收口，按 `(created_at,id)` 倒序 cursor 分页。可选过滤 `actor`（actor UUID 精确匹配）、`action`（最多 100 字符精确匹配）、`from`、`to`、`result=success|failure`；`limit` 默认 20、范围 1–100。`from/to` 必须是带时区的 RFC3339 时间，统一转换为 UTC，反序返回 422。DTO 仅返回 `id/created_at/actor_type/actor_id/action/resource_type/resource_id/result/trace_id/redacted_diff`。跨租户无数据，缺少权限或无会话分别 403/401；无修改、删除、清空、导出、平台审计、通知日志、运行日志和 Job 命令。读取响应 `Cache-Control: private, no-store`。

F21.01-C 认证失败审计：租户/P 密码失败写 `auth.login_failed`，MFA 失败写 `auth.mfa_failed`，连续失败锁定后的拒绝写 `auth.rate_limited`。事件写到独立 `platform_audit_logs`，固定 `actor_type=system`、`actor_id=null`；仅当租户已解析时填写 `target_tenant_id`。`redacted_metadata` 只含 `realm=tenant|platform`、`stage=password|mfa`、`reason`，不接收或保存用户名、邮箱、电话、密码、TOTP、Cookie、CSRF 或身份哈希。失败计数/challenge attempts 与审计同一事务，审计失败整体回滚且不改变既有外部错误码与文案。P `GET /platform-audit-logs` 要求 `platform.audit.read`，支持 `action`、`target_tenant_id`、带时区的 `from/to`、`result`、`limit` 和绑定筛选的 cursor；M/S/K 不可访问。DTO 仅返回 `id/created_at/actor_type/actor_id/action/target_tenant_id/resource_type/resource_id/result/trace_id/redacted_metadata`，响应 `Cache-Control: private, no-store`，读侧再次过滤敏感键。只读，不提供删除、清空、导出或登录重试。

F21.01-D 通知记录与受控重试：首发仅 email。邀请和密码重置与短时加密通知载荷同事务入队；M `GET /notification-logs` 要求 `notifications.read`，支持 kind/channel/status/from/to/limit/cursor，`GET /notification-logs/{id}` 返回脱敏状态和不可变 attempts。DTO 不返回目标全址、邮件正文、邀请/重置令牌、加密载荷、SMTP secret 或供应商原始响应。`POST /notification-logs/{id}/retry` 要求 `notifications.retry`、MFA、CSRF、If-Match 和 24 小时 Idempotency-Key，仅允许 `failed + retryable=true` 且载荷未过期；accepted 与 unknown 永久禁止通用重试。SMTP accepted 只代表供应商受理，不代表收件人已阅读。读取和重试响应 `Cache-Control: private, no-store`。

F21.01-E 运行日志只读：P `GET /platform-runtime-logs` 要求 `platform.runtime_logs.read`，仅读当前进程 `log_dir` 的 `app.jsonl`、`error.jsonl` 和数字轮转文件。可选 `level=info|warning|error`、`component`、`event`、`request_id`，`limit` 默认 50、范围 1–200；无 cursor、无 mutation。DTO 仅返回 `occurred_at/level/event/component/request_id/summary/metadata`，不返回原始消息、请求方法/路径/query、异常栈、文件绝对路径、token、Cookie 或秘密。本切片是单进程文件源；多实例聚合、长期保留、告警和删除不包含。本切片的单进程文件布局由 F21.01-H 取代：自 F21.01-H 起改为逐实例文件名，旧 `app.jsonl`/`error.jsonl` 不再读写。

F21.01-H 多实例运行日志：继续使用 P `GET /platform-runtime-logs`（`platform.runtime_logs.read`、P 会话、响应 `Cache-Control: private, no-store`），不新增 operation、不新增写端点、不改 `limit` 与错误语义。日志改为逐实例文件：`log_dir/app-<instance_id>.jsonl` 与 `log_dir/error-<instance_id>.jsonl`，数字轮转为 `.1..log_backup_count`；`instance_id` 是进程启动时由 logging bootstrap 生成的不可反查 UUIDv4，进程内恒定，**不是** hostname、pid、容器名或它们的拼接，请求头/query/body 没有任何注入点。每条记录由 formatter 写入同一 `instance_id`；读取端要求文件名中的 UUID 与记录内 `instance_id` 逐字相同，任一缺失、非法或不一致整行丢弃（“可核验来源”不降级为“文件名有值就收”），文件名即该实例的登记载体，进程首次写入时创建。旧 `app.jsonl`/`error.jsonl` 不再写入也不再读取：升级后旧格式日志不再出现在接口里，但文件留盘且不自动删除，由 OPS 处置。响应 DTO 在既有 `occurred_at/level/event/component/request_id/summary/metadata` 上增加恒返键 `instance_id`（小写连字符 UUID）与 `stream`（`app|error`）；**不新增 query 参数**，客户端不能传实例名，也不支持按实例过滤。DTO 仍不返回原始消息、请求方法/路径/query、异常栈、文件绝对路径或文件名、pid、hostname、容器名、tenant/联系人/号码、token/Cookie 或秘密；`metadata` 继续只出既有白名单键。容量与读取侧内存上界写死（均为扫描/内存上界，不是磁盘保留承诺）：单行 ≤4096 B、单文件 ≤20 MiB（超过整文件跳过）、读取侧为**全局**上界（不按实例配额）——全局最多 20000 行 / 8 MiB、最多枚举 32 个实例（按实例最新文件 mtime 倒序）；跨实例合并后按 `occurred_at` 倒序返回，超限只截断（保留较新条目）不报错，信封仍为 `SingleEnvelope[list[RuntimeLogView]]`。写入侧每实例每流占用 `log_max_bytes × (log_backup_count + 1)`（默认 10 MiB × 6 = 60 MiB，两流 120 MiB/实例），无跨实例自动清理，保留与清盘归 OPS。能力边界：只能看到与本进程共享同一 `log_dir` 的实例，跨主机未共享卷的实例不可见；`log_output` 不含 `file` 时返回空列表。运行日志是诊断用途，不是审计，不得当合规证据，也不得与 `audit_logs`/`platform_audit_logs` 混写或接入审计查询。

F21.02-A 租户 Job 只读列表：M `GET /jobs` 要求 `jobs.read`，按当前会话租户收口。可选过滤 `status`、`kind`（最多 80 字符，精确匹配）、`from`、`to`；分页为 `limit` 默认 20、范围 1–100 和绑定 tenant/filter 的 cursor。排序固定 `(created_at DESC,id DESC)`。时间必须带时区并转换为 UTC，边界包含，反序返回 422。响应复用 Job DTO，不返回 tenant_id、initiator、租约、payload 或 secret。M `GET /jobs/{id}` 继续作为当前租户会话可读的领域 `status_url`，本切片不增加 `jobs.read` 门槛，以保持邀请、导出、文件和连接流程的 202 轮询兼容。本切片无 POST/PATCH/DELETE、cancel、retry、clear 或任意状态推进。列表响应 `Cache-Control: private, no-store`。

F21.02-B 待领取 Job 取消：M `POST /jobs/{id}/cancel` 要求 `jobs.cancel`、CSRF 和精确 `If-Match`。服务端在 tenant-bound 行锁内只允许 `status=pending` 且 `lease_until IS NULL` 的 Job 迁移到 `cancelled`，version +1；running/retrying 返回 409 `STATE_CONFLICT`，陈旧版本返回 409 `VERSION_CONFLICT`，未知/跨租户 404。取消不改写领域资源、计数、result_resource、error_code 或调用者，不撤回任何既有外部副作用。本切片不提供 retry；取消 running/retrying 需要后续 cancel-requested 协议和 worker 检查。

F21.02-C 安全内部 Job 重试：M `POST /jobs/{id}/retry` 要求 `jobs.retry`、CSRF、源 Job 精确 `If-Match` 和持久 `Idempotency-Key`，不接受请求体。只允许 failed、无租约、无 `next_retry_at` 的 `file_scan`、`contact_import_validate`、`contact_import_apply`、`export_generate`、`keyword_scan`。服务端不重开源 Job，而是创建 `retry_of_job_id` 指向源 Job 的新 pending Job；源 Job 的 status/version/counters/result/error/initiator 保持不变。原 member 发起人必须仍 active 且保有对应业务权限；任一资源、指针、权限、到期或唯一性条件不满足时 409 并零写入。相同 Idempotency-Key 与相同 source id/version 在 24 小时幂等窗口内返回同一子 Job（200），不同请求 409；不同 key 或窗口过期后重复创建 409。成功首次创建返回 202、子 Job ETag 和 `Cache-Control: private, no-store`。本切片不调用外部写副作用，不包含 connection_check/revoke、file_delete、domain_verification、通知、平台 Job、running/retrying cancel 或 unknown 外部结果重放。

F21.02-D 本地 running/retrying Job 取消：继续使用 M `POST /jobs/{id}/cancel`、`jobs.cancel`、CSRF 和精确 `If-Match`。`pending + lease_until IS NULL` 与白名单内 `retrying` 立即迁移到 `cancelled` 并返回 200；白名单恰好为 `file_scan`、`contact_import_validate`、`contact_import_apply`、`export_generate`、`keyword_scan`。白名单内 `running` 首次请求在 tenant-bound 行锁内写入 `cancel_requested_at/cancel_requested_by`、version +1 并返回 202，字段只表示已接受停止请求，不代表副作用已撤回；同一当前版本重复请求幂等返回当前 Job。worker 在不可逆提交前检查该状态并完成领域清理，先提交的完成保持 succeeded，随后取消返回 409；取消请求先提交则 worker 不再推进业务并最终落 cancelled。请求后 worker 死亡时，过期租约只能被领取用于完成取消，不能重跑业务。Job DTO 只增加 `cancel_requested_at`；请求成员 ID 与租约继续不对外。外部写、connection_check/revoke、file_delete、domain_verification、通知和平台 Job 即使处于 running/retrying 仍返回 409。

F21.02-G 外部连接 Job 恢复：`connection_check` 与
`connection_revoke` 的 worker 领取使用 60 秒 `lease_until` 和单调
`lease_generation`；旧 generation 不得提交结果。领取和外部 I/O 前重新核对
原发起成员仍为 active，check 仍具备 `connections.update`，revoke 仍具备
`connections.revoke`。check 是只读操作，HTTP 408/429、5xx、网络错误和
无效响应可重试，最多五次，耗尽后 Job 为
`failed/PROVIDER_RETRY_EXHAUSTED`；明确 4xx 为
`failed/PROVIDER_REJECTED`。Evolution `open/active` 统一映射为 active，
`connecting/close` 映射为待验证或降级状态。revoke 在提交时已把连接置为 `disabled`，除明确
4xx `PROVIDER_REJECTED` 和 2xx 成功外，网络断开、超时、408/429、5xx、无效
响应或 running worker 死亡均落 `failed/EXTERNAL_RESULT_UNKNOWN`，不得自动
再次调用 provider logout。check 版本陈旧时落
`failed/CONNECTION_VERSION_CHANGED` 且零外部调用；发起人权限失效时落
`failed/INITIATOR_PERMISSION_REVOKED`。连接状态因后台结果实际变化时递增
connection version。两者继续拒绝 `jobs.cancel` 与 `jobs.retry`，不新增外部
重试/取消 HTTP 端点。

F21.02-H1A Platform Job 只读基础：新增 P-only
`GET /platform-jobs` 与 `GET /platform-jobs/{id}`，要求
`platform.jobs.read`。列表支持 `status`、`kind`、`from`、`to`、`limit`、
`cursor`，固定按 `(created_at DESC,id DESC)`；cursor 绑定状态、类型和时间
筛选。DTO 仅返回
`id/kind/status/processed/succeeded/failed/resource/result_resource/error_code/created_at/status_url/version/retry_of_job_id/cancel_requested_at/has_retry_child`，
不返回 tenant、发起人、租约、payload 或秘密。资源 URL 只有存在真实
P-readable 路由时才返回，否则为 null。平台 Job 与租户 `/jobs` 物理隔离。
本切片不挂载平台 Job 创建、cancel、retry 或 delete；完整契约中的命令端点
仍归后续 H1B/H1C。

F21.02-H1C Platform Job 取消：P `POST /platform-jobs/{id}/cancel` 要求
`platform.jobs.cancel`、P 会话、CSRF/Origin 和精确 `If-Match`，请求体为空。
首版只允许 `kind=domain_verification`。pending/retrying 立即转 cancelled，
当前版本重放返回同一 200；running 首版只写 `cancel_requested_at/by` 并返回
202，当前版本重放返回同一 202。succeeded、failed、系统取消且无取消请求标记
的 cancelled，以及其他所有终态请求返回 409。`cancel_requested_by` 不进入
DTO；取消不伪造业务处理结果，processed/succeeded/failed 保持原值并写
`error_code=JOB_CANCELLED`。审计写 `platform.job.cancel` 或
`platform.job.cancel_request` 与 `platform_job` 资源；能解析 domain 时
`target_tenant_id` 必须填写。通用 Platform Job POST create 和 DELETE 物理删除
仍不开放。

F21.02-H1C Platform Job retry：P `POST /platform-jobs/{id}/retry` 要求
`platform.jobs.retry`、P 会话、CSRF/Origin、精确 `If-Match` 和持久
`Idempotency-Key`，不接受请求体。只允许 failed、无租约/`next_retry_at`、
`error_code=DNS_RETRY_EXHAUSTED` 的 `domain_verification`；其他错误码和
unknown 全部 409。原发起人必须是 active `platform_member`、其全局 User 未
禁用且当前仍有 `platform.tenant.update`；tenant/domain 仍 active、domain
version 等于源 expected version，且同域同版本没有其他活动 Job。成功创建唯一
pending child，`retry_of_job_id` 指向源 Job，
source 不可变，child 继承源发起人/domain/version、attempt=0。首次 202；
24 小时内同 actor+key+request hash 返回同一 child 200，同 key 不同 hash 或
不同 key 再派生均 409。列表/详情用 `has_retry_child` 明确表示当前源 Job
是否已有直接 child，状态筛选不影响该布尔值；页面不得仅凭当前页是否包含
child 推断重试资格。审计写 `platform.job.retry` 与 `platform_job` 资源。

F21.02-J 运维恢复 Job 与证据链（2026-12-01 冻结；T12/AC21.03 收口）：

本片把既有本地恢复闭环登记成可审计的平台 Job 并固定机器可读证据；**不新增对外写端点**，
平台 Job 的通用 create/cancel/retry/delete 继续不开放。触发只走运维 CLI
（`Service/scripts/backup_restore.py restore` 增加 `--record-job`/`--control-url`），
P 面只在既有 `GET /platform-jobs/{id}` 上做只读扩展。

- Job：写 `platform_job_runs`，`kind="ops_restore"`、`initiator_type="system"`、
  `initiator_id=00000000-0000-0000-0000-000000000000`（无常驻成员的运维主体）、
  `resource_type="ops_restore_target"`、`resource_id=UUIDv5(实现固定命名空间, 目标库名)`、
  `expected_resource_version=1`、`attempt=1`、`lease_generation=1`。`--control-url`
  （默认 `DATABASE_URL`）与 `--target-url` 都必须匹配既有 `_ensure_test_database` 的
  `_test` 规则；控制库不是 `_test` 直接拒绝且零写入。Job 在导入前以 `running` +
  `lease_until=started+30min` 写入，成功/失败后用同一行写终态并清租约；本 kind 不使用
  `cancelled`、不开放 P cancel/retry。
- 状态：沿用 SM12.job（`running/succeeded/failed`），不新增状态；`processed`=冻结校验项数、
  `succeeded`=通过项数、`failed`=未通过项数，成功必须 `failed=0 AND succeeded=processed`。
  `error_code` 闭集：`OPS_RESTORE_TARGET_NOT_TEST`、`OPS_RESTORE_WORKERS_RUNNING`、
  `OPS_RESTORE_TARGET_EXISTS`、`OPS_RESTORE_PRIVATE_DIR_NOT_EMPTY`、
  `OPS_RESTORE_ARCHIVE_INVALID`、`OPS_RESTORE_HASH_MISMATCH`、
  `OPS_RESTORE_COUNTS_MISMATCH`、`OPS_RESTORE_STATE_MISMATCH`、
  `OPS_RESTORE_REVISION_MISMATCH`、`OPS_RESTORE_IMPORT_FAILED`、
  `OPS_RESTORE_LEASE_EXPIRED`。
- 证据：每次恢复写一份 JSON 到 `<ops_restore_evidence_dir>/<job_id>.json`（新配置
  `OPS_RESTORE_EVIDENCE_DIR`，默认 `runtime/ops-restore-evidence`；原子替换，终态证据不可
  覆盖）。结构 `OpsRestoreEvidenceView`（不新增表/列/迁移）：`format_version=1`、
  `job_id`、`verdict:"succeeded"|"failed"|null`（running 时为 null）、`started_at`/`finished_at`、
  `source:{database,migration_revision}`、`target:{database,migration_revision}`、
  `control_database`、`archive:{sha256,size_bytes}`、`database_dump:{sha256,size_bytes}`、
  `files:{count,manifest_sha256}`、`table_counts:{表名:行数}`、`external_state_match`、
  `worker_stop:{confirmed,confirmed_at}`、`checks:[{name,ok}]`、`failure_point:string|null`。
  `checks` 固定清单：`target_is_test`、`control_is_test`、`workers_stopped`、
  `target_absent`、`private_dir_empty`、`archive_hash`、`dump_hash`、`file_manifest`、
  `table_counts`、`external_state`、`migration_revision`。证据不含 passphrase、连接串、
  凭据、文件绝对路径或日志原文。
- 只读扩展：`GET /platform-jobs/{id}` 的 `PlatformJobView` 增加恒返键
  `evidence:OpsRestoreEvidenceView|null`。只对 `kind="ops_restore"` 读取证据文件；文件缺失、
  超过 1 MiB、`job_id` 不匹配或 JSON/schema 非法一律返回 `null`（不 500、不泄漏路径）。
  `GET /platform-jobs` 列表不读取证据文件、`evidence` 恒为 null；详情才对 `kind="ops_restore"` 解析，其余 kind 亦为 null。操作集合不变。
- 成功判据（一句话）：该 Job `status=succeeded`、证据 `verdict=succeeded` 且所有
  `checks[].ok=true`、`processed=succeeded=len(checks)`、`failed=0`，并且独立复核命令
  `backup_restore.py restore-verify --job-id <id>` 对已恢复目标重算逐表行数、迁移头、
  私有文件 hash 与外部状态后 exit 0；日志里出现 success 字样不构成成功。
- 失败与幂等：目标库必须不存在（存在即 `OPS_RESTORE_TARGET_EXISTS`，导入前拒绝、零写入）；
  私有目录必须为空；`--workers-stopped` 是操作者声明并原样进证据，缺失即
  `OPS_RESTORE_WORKERS_RUNNING`；导入/校验失败按既有实现 DROP 新建目标库，Job `failed` +
  证据 `failure_point`。软中断/被杀：保持 `running` 到租约过期，`restore-verify --job-id`
  先把过期 running 收束为 `failed`+`OPS_RESTORE_LEASE_EXPIRED`、证据
  `failure_point="lease_expired"`，再按失败复核退出；不自动重试、不把部分恢复标成功。
  部分目标库留给显式清理，绝不作为下一次恢复的目标复用。重复恢复=新 CLI 调用+新目标库；
  同目标库永远拒绝，不做自动重试。
- 范围外：生产 RPO/RTO、对象存储、跨区域与生产库恢复仍归 OPS-001；本片只允许 `_test`
  控制库与 `_test` 目标库，生产恢复未获授权。

F21.02-K provider 远端删除（2026-12-01 冻结；T12 最后一条后端项）：

在既有连接撤销链路上补“远端资源回收”事实，**不新增对外写端点**，也不新增 operation。
触发只复用 M `POST /connections/{id}/revoke`（请求/响应形状不变，仍返回 202 与既有
`connection_revoke` Job）；内部新增租户 `job_runs.kind="connection_remote_delete"`，复用
connection worker 的 60 秒 `lease_until`、单调 `lease_generation` 与发起人/版本复核。
不开放 `jobs.cancel` / `jobs.retry`（两者对本 kind 返回 409 STATE_CONFLICT）。

- 顺序：revoke 请求先在事务内把连接置 `disabled` 并入队 `connection_revoke`（现状）。
  **只有** `connection_revoke` 得到 provider 明确 logout 成功（2xx）并在同一事务把连接
  置 `revoked` 后，才在同一事务内入队 `connection_remote_delete`：`resource_type="connection"`、
  `resource_id=连接`、`initiator_type="member"`、`initiator_id=原 revoke 发起人`、
  `expected_resource_version=置 revoked 后的 connection.version`、`attempt=0`。删除永远
  发生在 `revoked` 之后，不允许反向顺序；删除结果不改变 `connection.status`、不复活
  `active`、不回退 `revoked`。
- 能力优先 fail-closed：`provider_configs.capabilities` 新增键 `remote_delete`，取值
  `supported/unsupported/unverified`；读侧缺键按 `unverified`（与 `send_media` 同口径，
  不回写 DB），`GET /connections/{id}/capabilities` 返回该键。入队时与执行时各检查一次：
  `remote_delete != "supported"` 时**拒绝发起**（不入队、零 provider 调用），连接视图标
  `unsupported`（`capability` 字段区分 `unsupported`/`unverified`）；执行时能力被降级则
  Job `failed/PROVIDER_CAPABILITY_UNSUPPORTED`，零外部调用。
- 执行守卫（连接行锁 + Job 行锁 + generation 一致，任一不满足即零外部调用）：连接存在
  （否则 `CONNECTION_NOT_FOUND`）、`connection.status=="revoked"`（否则
  `CONNECTION_NOT_REVOKED`）、`connection.version==expected_resource_version`（否则
  `CONNECTION_VERSION_CHANGED`）、发起成员仍 active 且保有 `connections.revoke`（否则
  `INITIATOR_PERMISSION_REVOKED`）。
- 结果判定：只有 adapter 返回 provider **明确确认删除成功**（2xx 且响应显式声明成功）才
  `succeeded`；这是唯一可以写 `reclaimed`、唯一审计 `result=success` 的情况。任何无法证明
  成功的结果——超时、网络断开、408/429、5xx、无效或空响应、2xx 但无明确成功语义——一律
  `failed/EXTERNAL_RESULT_UNKNOWN`，回收状态 `unknown`；明确 4xx（408/429 除外）为
  `failed/PROVIDER_REJECTED`，回收状态 `rejected`。**“已撤权”不等于“已回收”。**
  Job 状态不新增 `unknown`：Job 用 `failed` 表示“这次尝试没有得到成功”，回收状态用
  `unknown` 表示“结果不可验证”，两者是两个维度；不得把 `unknown` 写成 `succeeded`，
  也不得把 `failed` 直接当成“确定未删除”。
- 不自动重试、不降级：本 kind 不进入 `retrying`；过期 running 或 worker 死亡一律收束为
  `failed/EXTERNAL_RESULT_UNKNOWN`、回收状态 `unknown`，绝不再调一次 provider delete。
  本片不提供 retry/cancel/人工改判端点，也不接受把人工口述写成 `reclaimed`。
- `error_code` 闭集（本 kind）：`EXTERNAL_RESULT_UNKNOWN`、`PROVIDER_REJECTED`、
  `PROVIDER_CAPABILITY_UNSUPPORTED`、`INITIATOR_PERMISSION_REVOKED`、
  `CONNECTION_VERSION_CHANGED`、`CONNECTION_NOT_REVOKED`、`CONNECTION_NOT_FOUND`。
- DTO：`ConnectionView` 增加恒返键 `remote_delete: RemoteDeleteView`（新增 schema，
  无新增 operation）：`state: not_requested|unsupported|pending|reclaimed|unknown|rejected`、
  `capability: supported|unsupported|unverified`、`job_id:UUID|null`、
  `attempted_at:datetime|null`、`finished_at:datetime|null`、`error_code`（上述闭集或 null）。
  状态由“能力 + 该连接最近一条 `connection_remote_delete` Job”派生，**不新增列/表/迁移**：
  能力非 `supported` → `unsupported`；无 Job 且能力 `supported` → `not_requested`；
  Job `pending/running` → `pending`；`succeeded` → `reclaimed`；
  `failed + EXTERNAL_RESULT_UNKNOWN` → `unknown`；
  `failed + PROVIDER_CAPABILITY_UNSUPPORTED` → `unsupported`；`failed` 其余码 → `rejected`。
  `rejected` 包括 provider 明确 4xx 与执行前守卫失败（权限/版本/状态不满足，未调用 provider）；
  `unknown` 才表示“已调用但结果不可验证”。`attempted_at` 取该 Job 的 `created_at`（入队时间），
  `finished_at` 仅在 Job 终态时取终态时间，未终态为 null。
  DTO 不返回 `external_business_id`/`external_number_id`、instance 名、JID、mediaKey、
  连接密钥、provider 原始响应或任何会话标识。
- 审计：每次**实际调用** provider 删除的终态写租户审计
  `action="connection.remote_delete"`、`resource_type="connection"`、`resource_id=连接`、
  actor=原 revoke 发起成员；`result=success` 仅 `reclaimed`，`unknown`/`rejected` 为
  `failure`；`redacted_diff` 只含 `{outcome: reclaimed|unknown|rejected, capability}`，
  不含 provider 标识或响应。实现需把 `connection.remote_delete` 加入审计动作白名单、
  把 `connection` 加入审计资源类型白名单。审计与 Job 终态同一事务；前置守卫失败（未调用 provider）只留
  Job failed + `error_code`，不写“删除尝试”审计。
- 范围外：真实 provider 联调仍 `not_run`；本片只保证“形状与状态机正确 + 能力不支持时
  拒绝 + 只有明确确认才 reclaimed”，不声明任何连接“已回收”。`unknown` 的收口：
  M 侧 `connections.read` 在连接详情看 `remote_delete.state/job_id/error_code`，
  `audit.read` 看租户审计，`jobs.read` 看 Job；P 侧本片不新增读取通道。运维在 provider
  控制台**带外**核实后按 OPS 手工删除，
  确认结果不回写系统、不改判 `reclaimed`；需要系统内重试/改判时另立切片并先报。

GET `/notification-logs`、`/online-members` M -> 授权元数据。运维网络使用不带业务前缀的
`GET /health` -> 进程存活状态，不依赖数据库；`GET /version` -> 当前 API 版本。
两者不公开内部依赖地址；独立的 live/ready 探针仍属后续部署配置。

F21.01-F 在线成员：M `GET /online-members` 要求 `members.read`，只按当前会话
租户收口。只统计 `status=active`、`expires_at>now`、`last_seen_at>=now-5min`、
成员 active 且 User 未停用的会话，按 membership 去重；`limit` 默认 100、
范围 1-200，按 `last_seen_at DESC,id ASC` 稳定排序，不提供 cursor。DTO 只返回
`id/display_name/last_seen_at/session_count`；不返回 token、session id、user_id、
邮箱/登录名/电话/IP 或 authz_version。响应 `Cache-Control: private, no-store`。

P GET `/platform-jobs`、`/platform-jobs/{id}`，P POST `/platform-jobs/{id}/cancel`、`/retry`，规则同 Job 但仅 G 资源。`GET /platform-audit-logs` 已由 F21.01-C 单独冻结。M/S 不可访问；P 不能把这组端点作为任意 tenant job 读取入口。

POST `/socket-tickets` M/S {audience:"manage"} -> 201 {ticket,expires_at}；POST `/public/socket-tickets` V {audience:"visitor"} 同输出，绑定父会话及资源范围，60 秒单次使用。握手和后续订阅依 EVENTS，不能创建任意 tenant ticket。

备份/恢复由受控运行手册和专用运维身份执行，不暴露网页任意 shell/数据库导入端点。F21.03-A 隐私请求使用 `privacy.review` 创建、tenant-review 列表和读取；原始申请人可读取自己的请求。POST `/privacy-requests` {subject_type,subject_id,action:"export"或"erase",reason}，要求 CSRF 和持久 Idempotency-Key，首次返回 201、同意图重放返回 200，始终为 pending 且不创建 Job。F21.03-A 只开放已有模型的 `subject_type=contact`；`visitor/site_identity` 写入表枚举但接口返回 409，等待 T09。GET 列表/详情和创建成功响应返回 version/ETag。POST `/privacy-requests/{id}/approve` 和 `/{id}/reject` 要求 `privacy.approve`、CSRF 和精确 If-Match；申请人不能审批自己的请求。批准在请求行锁内同事务创建唯一 pending `privacy_export`/`privacy_erase` Job 并写入 `job_id/decided_by/decided_at`，返回 202 `{request,job}`；驳回写 reason 且不创建 Job，返回 200。重复决定 409、陈旧版本 409、跨租户 404。

F21.03-B1 Contact 隐私导出执行：批准 `action=export` 时同事务创建
`ExportJob(dataset="privacy_contact")`。独立 privacy worker 领取
`kind="privacy_export"` Job，重新核对 approved 请求、Job、ExportJob、
Contact、approver 当前有效权限和 lease generation，生成 UTF-8 JSON
`contact-privacy-export-v1`。报告只含 Contact 资料、identities、同意记录、
会话、文本消息及关键词命中；不含附件字节、其他联系人/租户、成员负责人/
已读游标、秘密、审计或备份。上限为 1,000 会话、10,000 文本消息、
10,000 关键词命中和 10 MiB，超限 failed，不截断。结果复用私有
`purpose=export` File 和 24 小时到期。

rev34 的 downgrade 在存在已生成 `privacy_contact` File 时失败并要求先清理
私有字节；迁移不得只删除 ExportJob 元数据而留下无法追踪的完整 PII 文件。

F21.03-B2 Contact 隐私擦除冻结：approved `privacy_erase` 由独立 worker 执行。
receipt phase 为 `preflight -> files -> database -> succeeded`；可恢复的存储
或租约问题内部 retrying，权限撤销、活动 Import/导出、未知外发、File 超限
或不可恢复存储错误为 failed。succeeded 表示当前企业平台本地域完成：
Contact 仅保留无 PII tombstone，identities/同意/会话/文本消息/消息子记录/
关键词命中已删除，Import 行 PII 和匹配 Inbox payload 已脱敏，隐私/联系人/
Import 派生 File 字节已删除。金额、额度、审计和 Job 事实保留。备份按
DEC05 30 天保留淘汰，供应商/WhatsApp 远端副本不在删除承诺内。

GET `/privacy-requests/{id}/erase` M `privacy.review` 返回 request_id、Job
status、无 PII counts、files_deleted、completed_at、error_code 和固定
remote-copy notice。仅支持 Contact action=erase；其他 action 409、跨租户
404、无权限 403。不提供 erase retry、cancel、clear 或下载。
rev35 新增 tenant-bound `privacy_erase_receipts` 与 `privacy_erase_files`；
存在 succeeded receipt 时迁移拒绝 downgrade。

GET `/privacy-requests/{id}/export` 要求 `privacy.review`，返回 request_id、
Job status、file 元数据和 `download_available`。POST
`/privacy-requests/{id}/download-tickets` 还要求 CSRF，并只允许原 requester
或 approver 获取 60 秒 tenant/member/M auth session 绑定 ticket；其他
reviewer 403。ticket 每次 GET/HEAD/Range 继续重验主体、权限、File、
owner Job 和到期。隐私 export File 不出现在通用 `/files` 列表/详情。
F21.03-B1 不执行 erase、缓存/对象存储/备份处理或恢复演练。

撤回可选分析同意是访客本人即时动作，不等待上述管理员批准；API15 对单条访问明细的授权删除可以直接创建清理 Job，涉及整主体跨模块 erase 才走 privacy_requests 审批。两者不能混用导致撤回继续追踪。

### API22 沙箱商店（F22，条件）

M 沙箱：GET/POST `/demo-products`、PATCH `/demo-products/{id}`；Create={name,merchant_name,price_minor:integer>0,currency,specification,description,purchase_notice,shipping_minor:integer>=0,delivery_area_label,file_id?}。O GET `/public/demo-products`/`/{id}` -> 这些公开商品字段及 id/version，不能复用截图真实品牌/个人资料。

GET `/public/demo-delivery-profiles` V -> {id,receiver_label,phone_masked,fictional_address}[]，仅系统配置的虚构资料；V POST `/public/demo-orders` {items:[{product_id,expected_product_version,quantity:1..99}],delivery_profile_id} +幂等 -> 201 DemoOrder+order_token。服务端验证同商户同币种、固定规格、价格版本；subtotal=SUM(unit_price*quantity)，shipping=所选商品 shipping_minor 最大值，amount=subtotal+shipping；不接客户端金额/真实地址。若价格版本变化返回 409 并要求重新确认，不静默变价。

POST `/public/demo-orders/{id}/access-token` V {} -> 200 {order_token,expires_at}，仅原 visitor_session 且订单仍在保留期可刷新，旧 token 吊销；GET 订单不因刷新浏览器延长 expires_at。V 丢失无法证明原会话时拒绝恢复，不凭订单号/手机号恢复访问。

V+order_token：GET `/public/demo-orders/{id}`，POST `/public/demo-orders/{id}/pay` {method:"simulated_success"或"simulated_failure"}，`/cancel` {} -> DemoOrder。只能在明确部署为沙箱的环境启用模拟方式；production 禁用 pay 模拟命令。可信模拟事件走内部作业，不提供无验证的公开“已付”回调。

pay/cancel 必须 If-Match 当前订单 ETag 和业务幂等键；订单查询返回 version，token 轮换不延长订单 expires_at。V 仍有效但未提供/提供错误 order_token 返回 403，不能只拿订单 ID 查看快照。

## 4. 契约冻结门槛

本版已明确主要业务命令、DTO 白名单、权限/状态/错误/幂等规则。以下不能靠 AI 猜测补成实现：官方企业授权回调与签名合同、公开订阅号码归属验证、第三方身份/短信/翻译字段、模板 manifest/content、指标 dimensions、套餐权益/价格 schema、条件互动接口。

DOC04 必须将选定发布范围的每个方法、路径、query、header、body、response、enum、错误和示例全部转为 OpenAPI 3.1/schema，并跑 lint、引用解析、正负示例验证；API06 的文本/媒体/模板必须 oneOf，未定义属性拒绝。只有对应子系统契约冻结后才允许生成 SDK 和开发，不将此处列出的待决条件藏进“后续完善”。

## 5. 控件级补全合同（0.4）

本节对应 [控件行为与验收](../quality/CONTROL-ACCEPTANCE.md) 的 BC 编号。BC 行是可复用行为，具体图片中的控件实例由该文档来源映射登记；不以一个“支持搜索”覆盖所有搜索字段。

### API01 图形验证码：BC010-BC012

原 login 的可选 captcha_token 替换为 captcha:{id:Id,answer:V(6)}，登录提交必填。POST `/auth/captchas` O {audience:"tenant"或"platform",replace_id?:Id} -> 201 {id,image_base64,mime:"image/png",expires_at,answer_length:6}，设置绑定浏览器的短时 HttpOnly preauth Cookie，No-store。这是本应用图形挑战，不是短信码/MFA/WhatsApp 登录码。

验证码为成熟库生成的六位无歧义字母数字，服务端规范化为大写，HMAC 存答案，TTL=120 秒；绑定 audience/preauth Cookie，不需要先确认用户名存在。refresh 使用 replace_id 原子失效旧 challenge，新图取得成功才替换 UI；网络失败保留原图及有效期，不能自动清空账号/密码。每 preauth 每分钟最多 10 次签发，入口网络速率限制防大量生成，429 返回 Retry-After。

登录原子消费该 challenge，正确/错误均只能尝试一次；不匹配浏览器、audience 或答案返回 422 CAPTCHA_INVALID，过期返回 410 CAPTCHA_EXPIRED，已消费返回 409 CAPTCHA_USED，缺字段 422 VALIDATION_FAILED。凭据错误仍为统一 AUTH_FAILED，不泄露账号存在性。客户端每次失败申请新图、只清验证码答案；成功进入 MFA 则无需重复消耗该验证码。并发双击只有一次可进入认证，验证码绝不关闭或替代 MFA。

### API10/API11 收件人变量：BC030-BC034

导入 mapping 替换为 {phone:column_name,display_name?:column_name,first_name?:column_name,last_name?:column_name,other?:column_name,custom?:map<variable_key,column_name>}。每行变量键最多 20 个，键使用 `[a-z][a-z0-9_]{0,31}` 且禁止系统保留键，值为最多 500 字符的普通文本。`whatsapp_number` 只能来自已规范化的收件人号码；截图 `First Name/Last Name/Other/WhatsApp Number` 显示标签分别对应这些确定键，不运行表达式、HTML 或脚本。

ImportView 增加 variable_keys、valid_row_count、variable_conflicts[]；确认产生 contact_import_rows 行级变量记录，contact_id 只关联合法联系人。相同号码重复且变量相同折叠；变量不同返回 DUPLICATE_VARIABLE_CONFLICT，用户须 PATCH `/contact-imports/{id}/row-resolutions` {choices:[{normalized_contact_ref,keep_row_id}]}+If-Match 后重新验证，再确认，不能静默取第一/末行。该操作仅 ready 状态的当前 import/行，修改后原 hash/version 无效。缺列/多列/非法值在行预览显示明确原因。

GET `/contact-imports/template` M query format=xlsx|csv -> 安全文件内容，固定表头及虚构示例，无真实名单；获取模板不新建联系人。手工粘贴 POST `/contact-imports/manual` M {rows:[{phone,display_name?,variables?}],default_region?} -> 202 验证 Job，最多 1000 行；逗号/分号/换行的纯号码输入由 UI 使用明确分隔格式解析，号码规范化仍由后端成熟库执行。手工记录和文件都走同一去重/预览/确认流程，不新增“免验证发送”入口。

Campaign 创建以 `variable_bindings` 替换原全局 variables。形如 {"customer_name":{"source":"recipient","key":"first_name","fallback":"客户"},"campaign_label":{"source":"literal","value":"已订阅活动"}}；每个变量仅一个 source（recipient/literal），不能同时提供两类值。recipient 取指定 import_id 行快照，或 source="contact" 的明确 display_name 字段；系统 whatsapp_number 只服务器提供。可显式 fallback，未设置且值缺失为 VARIABLE_MISSING。不能将统一字符串误用作不同客户姓名。**F11.01-A 的现行实现不是下面的 recipient/literal 形态**：`source` 只接受 `recipient.display_name`、`recipient.phone_masked`、`recipient.variables.<safe_key>`（safe_key 为 `[a-z][a-z0-9_]{0,31}`），见 API11；recipient/literal 形态尚未实现。

recipient_filter 增加 import_id?，只允许 completed 且属于当前租户的 import。纯 contact_ids/tag 受众没有未声明的导入变量；依赖不存在的 first_name 时必须 fallback 或校验失败。POST `/campaigns/{id}/validate` 为每个 eligible 收件人渲染变量，记录 unresolved_count/errors/recipient_snapshot_hash；有未解决变量则禁止 schedule（409 CAMPAIGN_NOT_READY）。GET `/campaigns/{id}/recipient-previews` M 要求当前 `campaigns.read`、`contacts.read`、`messages.read`，query contact_id?、cursor、limit∈[1,100]；只读取当前未过期且 hash 未失效的 validation 物化行，按 contact UUID 升序返回
Campaign validation 的受众最多 10,000 个去重联系人；服务以接触主键的有界查询判定，超限 Job 失败为 `CAMPAIGN_AUDIENCE_LIMIT_EXCEEDED`，在物化 `campaign_recipients` 前停止。
`CampaignRecipientPreviewView={contact_id,display_name,phone_masked,eligibility,reason_code,variables,missing_variables,snapshot_hash}`。不返回完整号码、密文、source row、provider/JID 或正文模板载荷；未知 contact/campaign 为 404，无当前 validation 或过期 409，错误 cursor 400。响应 `private, no-store`，读取不得调用 provider、schedule、send、quota 或任何 mutation。

validate 绑定内容/模板版本、受众和每行变量快照的总 hash；修改绑定/行选择/受众必须使旧验证失效。schedule 固定该快照，执行后导入或联系人编辑不改变已计划内容；执行时同意/权限/审批状态仍重新验证。隐私擦除优先于快照，受影响未发送任务取消而不是恢复已删除变量。

### API11 本地内容预设：BC035-BC037

截图“另存为模板”定义为租户本地 `content-presets`，不等于页面模板，也不等于已获得上游批准的 message_templates。GET/POST `/content-presets` M（campaigns.edit）query q/enabled；Create={name:V(80),body:V(4096),locale:V(16),variable_keys:string[],media_file_id?:Id|null} -> 201 {id,name,body,locale,variable_keys,media_file_id,version,enabled:true,provider_approved:false}。名称在租户内唯一，冲突 409 NAME_CONFLICT；空内容/未知或未声明占位符 422；variable_keys 最多 20 个唯一安全键，与正文占位符集合一致，键顺序不构成额外语义。媒体字段 `media_file_id` 自 F11.01-C（2026-12-01 冻结，见该段）起可写可读；除此之外 file/upload/URL/filename/mime/size 等字段仍 422。

GET/PATCH `/content-presets/{id}` M（PATCH If-Match）；DELETE `/{id}` -> 204 archived，旧活动引用快照不变。GET 列表支持搜索、分页；选择一项只是把该固定版本复制进当前内容编辑草稿，不自动发送、不覆盖已有未保存内容（需确认“替换”）。另存不修改活动状态。活动实际发送仍必须选择 approved message_template，并用其 schema 绑定变量；本地预设不匹配时标 TEMPLATE_NOT_APPROVED/422，不能把本地文本包装成已批准模板。

本地预设编辑原地递增公共 `version`，不删除旧内容；Campaign 选择时把当时
的 id/version/name/body/locale/variable_keys 复制进自身 content snapshot，
之后预设编辑或归档不得修改该 Campaign。Campaign create/patch 的
`content_preset_id` 与 `content_preset_version` 必须同时提供或同时省略，
版本不匹配 409、归档后新选 422；跨租户 404。两者进入 Campaign
config/audience hash。

### API07 网站客服已读：BC020-BC023

VisitorConversation 增加 message_count、unread_count、last_message_seq、my_read_seq、visitor_presence、transport_status（后者由本站连接层推导，不等同访客在线）。visitor_messages 加服务器会话内严格递增 seq；同 client_message_id 重放不得增加 seq/count。

F07.01-A read_seq 按 membership 独立持久化；unread_count 为当前用户可读且 sender=visitor 且 seq>my_read_seq 的未删除消息数。未打开、后台隐藏标签和列表轮询不标已读。GET `/visitor-conversations` 在 A 只支持 status/assignee_id/limit/cursor；q/presence/unread_only 的高级筛选属 B 候选。

POST `/visitor-conversations/{id}/read` M {message_id} -> 200 VisitorConversation；message_id 必须属于同一租户和会话，服务器读取其 seq 并原子 max 更新，不接受客户端任意 through_seq，旧游标/重复请求不回退。UI 在消息成功呈现后由明确操作提交该消息 ID，不在发送请求前盲目清零；同时到达的新消息仍未读。

V POST `/public/conversations/{id}/read` {through_seq} 同规则，只更新该 visitor_session 的独立游标，计入 sender=member 的未读；不同 tab 共用访客游标。回拨语义：`through_seq` 大于当前游标时前进；小于等于当前游标时不改变并返回 200（幂等）；大于 `last_message_seq` 返回 422。成员 A 已读不改变成员 B；转交不自动清新负责人的未读。hide-before 仅显示隐藏，不改变任何 read_seq；清空输入仅清编辑框。删除消息从计数中排除但已读游标不回退，关对话不等于已读。

### API09 关键词新增与扫描摘要：BC040-BC045

GET `/keyword-monitor/summary` M -> {rule_count,enabled_count,hit_count,new_count,baseline_seq,latest_hit_seq,last_scan:{job_id,status,started_at,finished_at?,error_code?}?}。hit_count 是当前权限及筛选下总命中数，列表另返 page_count；上次扫描仅指用户可见的手动/补扫任务，不等于 Webhook 最近入库时间。无任务 last_scan=null，显示“尚未扫描”；失败也展示时间与原因，不能冒充成功。

keyword_hits 增加租户内单调 hit_seq；创建 hit 与推进 hit sequence 在同一事务锁租户计数器，保证基准捕获之前已提交序号构成前缀。首次 GET summary 读取已存在的 member baseline（不存在视为 0），绝不推进已看。POST `/keyword-view-baselines` M {} -> {baseline_seq,version} 捕获当前已提交最高 hit_seq，明确命令在 UI 名为“从现在起看新增”；只看新增开关仅设置 only_new=true，不写 baseline。重置一般筛选不改变 baseline，刷新也不改变；账号/租户不同基准独立。

GET `/keyword-hits` 增加 only_new:Bool=false、chat_id_query:V(120)?、content_query:V(120)?。only_new 匹配 hit_seq>baseline；chat_id_query 对授权资源的内部 UUID 文本或已授权外部 chat ID 做转义字面子串匹配，`%`/`_` 不作 SQL 通配符；content_query 需 message.read，分别过滤而非共用含义不明的 q。其他 rule_id/from/to 与上述条件 AND，相同过滤用于列表/计数。

POST `/keyword-scans` 增加 mode="range"|"gap_fill"，必须有明确 from/to；立即扫描取 UI 默认最近 24h。补扫仅采用不晚于当前服务器时间的最近成功 completed watermark，忽略未来 range 水位，并以当前服务器时间作为终点上限；积压超过 24h 时服务端生成连续的至多 24h 窗口，调用方重复请求直至追平。首次没有可用水位时使用调用方明确的有限起点。水印只在任务成功更新且不超过保留期；同范围/规则版本在途复用同 Job。自动扫描控件本期明确改称“自动刷新命中”，10/30/60 秒选项，只 GET；页面不可见时暂停，失败保留旧数据和过期提示，不无限创建 Job。

### API13 地区和配置预览：BC050-BC055

旧 regions 字段替换为 service_regions:{mode:"all"|"listed",countries:string[]}。它仅说明商家声明的服务地区，**不做 IP 拦截、不自动切模板、不限制客服/浏览**。all 必须空 countries；listed 必须非空且为去重的 ISO 3166-1 alpha-2 代码。列表显示“全部”或明确国家列表；未知访客地区不影响访问。配置表头改为“服务地区（说明）”，避免让操作者误以为已开启安全限制。真实地区路由/访问限制若需要，须另立 DEC，当前服务端拒绝 region_gate 等未知字段。

POST `/page-configs/{id}/previews` M（page_config.read）{expected_config_version,device:"mobile"|"desktop",locale} +幂等 -> 201 {preview_id,preview_url,config_version,template_version_id,snapshot_hash,expires_at}。只预览已保存配置：有未保存编辑时 UI 提供“保存后预览/取消”，取消不保存也不请求；不能默默展示原始模板。服务端固定配置/模板快照（含 service_regions/brand/media），不改变发布 slot；版本冲突 409，语言不在配置 locales 则 422。

preview_url 的随机 token 只读、10 分钟有效，支持扫码手机预览；它是明确的可分享预览能力，仅返回获准公开的内容快照，不含后台数据/真实访客数据/secret。持有人可在期限内查看该公开内容，不能声称链接转发即鉴权失败；敏感私有内容不得进入该快照。预览不采正式分析、不建立真实咨询/订单/发送，按钮只本地模拟且显著预览标记。DELETE `/page-previews/{id}` M 撤销；有效权限/模板状态/配置停用在读取时重验，expired/revoked -> 410。编辑之后旧预览保持快照，重新预览才生成新版本。

模板市场的 `/page-template-versions/{id}/preview` 仍只展示平台示例内容；与此配置预览区分，验收必须分别测试。截图的“复制链接/二维码”预览方式不得复用管理 Cookie，也不应因为手机没登录后台而不可用。

### API01/API19/API20 品牌素材：BC060-BC063

文件普通业务白名单不变；purpose="brand_asset" 时额外允许 png/jpeg/webp/svg/ico，最多 2 MiB，解码后不超过 4096×4096。SVG 禁 script/事件属性/foreignObject/外部URL/DTD/entity，使用成熟安全解析器与无网络隔离栅格化进程转 PNG；ICO 用成熟解码器选择最大合法帧再转 PNG。所有输出去元数据、扫描，再生成 32/64/256 尺寸派生资源；不直接同源提供原 SVG/ICO。

upload-intents -> complete -> scan/convert Job -> File {status,derived_file_id?,conversion_error?}；brand_asset 原文件仅隔离输入，候选配置必须引用 ready 的派生 PNG。恶意/损坏/超限返回 ASSET_REJECTED/422，转换服务故障 Job.failed，原品牌不改变；不得因服务不可用退回直接执行 SVG。公共 Favicon 使用 image/png 链接，明确是对截图 ico 推荐的安全格式转换，非原格式原样存储。

“打开/复制 Logo/Favicon”只对当前已激活品牌派生资源可用，未设置按钮禁用；打开不提交配置，复制只写剪贴板且失败提示，不能显示未成功的复制。未激活新上传只在候选预览显示，保存/激活继续遵守配置版本规则。

### API15/API16 IP 与来源：BC070-BC076

保留截图 IP 查询目的但将不受控模糊 IP 改为**网段过滤**。仅在访客 granted 且 tenant 已批准此类最小分析数据时，从可信 ingress socket/批准反代链解析源地址，立即遮罩 IPv4 /24、IPv6 /48 后仅保存 network_prefix；不保存完整访客 IP、不信任 body 的 IP，也不把网段当身份去重键。获取不到则 null。界面显示如 203.0.113.0/24，不能显示为完整真实地址。

GET `/analytics/visits`、`/visitors/online` 增加 ip_network、referrer_origin、device_type、browser_family、publication_id、from/to；IP 查询需要 analytics.network.read，DTO 无权时 network_prefix 隐去。ip_network 只接受上述精确 /24 或 /48 CIDR，标准 IP 库解析，裸 IP/任意通配符 422 并提示输入网段；所有筛选 AND、游标绑定，改变条件清选择并重置 cursor。

初次 granted 的 page_view 允许 referrer_url:V(2048)?；后端用 URL 标准解析器，仅保留 http(s) origin（scheme+host+port），丢弃 userinfo/path/query/fragment；不请求该 URL。document.referrer 为空、非 http(s) 或浏览器不提供时 source_kind="direct_or_unknown"、referrer_origin=null，不能捏造“直接访问”归因。origin 属声明性客户端数据，只用于统计，不用作身份/授权。禁止客户端借 referrer body 覆盖可信网络字段。

GET 访客详情增加 started_at、last_seen_at、page_view_count、current_path（仅路径）、source_kind、referrer_origin?、device_type?、browser_family?、network_prefix?，均按同意/权限脱敏；“原始数据”是此白名单 DTO 和聚合 engagement，并非原 Webhook/body。拒绝/撤回分析时不保存/清除来源、网段、画像字段，必要客服仍可用；默认最多保留 30 天且 DEC05 可缩短。

导出只允许当前用户有权读取的同一过滤字段集合；IP筛选失权时 403 而非忽略条件导出全表。网络画像不同于服务地区说明，两者不能混用。访客统计不按此网段合并 UV/用户。

## 2026-11-01 技术补审：既有执行边界澄清

本批不新增路由或 DTO，以下约束在异步执行和重复请求中继续适用：

- 公告 PATCH/publish 省略 audience 时也须重验原组织仍同租户、非空且 enabled，不能沿用已停用组织发布。
- Privacy cursor 必须是规定对象结构；数组/标量 JSON 为 400。前端支持既有 next_cursor 继续加载。
- Contact 隐私导出最终发布、擦除文件阶段须保持有效租户、审批成员当前权限和当前 Job 租约/generation；排队不永久授予执行资格。
- 通知 retry 有效幂等重放返回原结果，过期记录可清理复用；通知行锁后重读幂等事实，冲突事务的状态/审计一起回滚。
- 邀请/重置通知的实际发送和新一次手动 retry 均须对应未消费、未过期的一次性 capability；新重试遇无效载荷/失效 capability 返回 409。
- SMTP 开始提交后断连、processing 租约遗失或提交后租约丢失均为 unknown，禁止自动重发；发送前租约失效或租户不可用不调用 provider。
- 全部连接 Job 在 provider I/O 前重验租户；revoke unknown 继续禁止自动重放。

实际验证与外部证据限制见[技术补审报告](../delivery/REV-025-042-TECHNICAL-REVIEW.md)。
