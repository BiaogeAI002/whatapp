# 数据模型物理规格（MySQL 8 / T02 域）

> **DOC03 交付件**。版本：0.3.0-draft。日期：2026-09-17。状态：T02-P1 已通过 2026-09-21 真实 MySQL CI；邀请 JSON/FK、unsigned counters、O2 root guard 与 MFA envelope collation 已由 migration rev3 对齐并完成 upgrade/downgrade/upgrade 验证。
>
> 依据：DEC01/DEC02/DEC03/DEC11 已批准（2026-09-17，见 `../product/DECISIONS.md` 批准记录）；逻辑模型 `DATA-MODEL.md`（§1-§3、§7、§8 补充）；状态枚举 `STATES.md`（SM01/SM02/SM12）。冲突时以本表登记偏差并回报，不静默覆盖逻辑模型。
>
> 范围：F01/F02/F03 全部、F19 基础（settings 族）、F21 基础（审计/通知/作业/Outbox）。**不含**：F04+ 连接/消息域（T03/T04）、额度桶 F17 表（bucket/reservation 随 T04 引入，见 TASKS §4）、F21 出口/导出/隐私请求（T12）、DEC13 控件表（captcha_challenges 等，待 DEC13 批准后作为增量迁移）。

## 1. 物理决定（本域统一，D01-D12）

| 编号 | 决定 | 说明与理由 |
| --- | --- | --- |
| D01 | `Id` 一律 `BINARY(16)`，应用生成 uuid4，API 出标准 UUID 字符串 | DATA-MODEL §1 允许"UUID 原生或 BINARY(16)，技术决策统一"；选 BINARY(16)：索引紧凑、无字符序歧义。不做顺序假设，排序靠业务时间列 |
| D02 | `Time` 一律 `DATETIME(6)` 存 UTC | API RFC3339；微秒对齐 `Time` 精度约定 |
| D03 | 文本列 `VARCHAR(n)` utf8mb4；`Text(n)`→`VARCHAR(n)`（n≤16383 直接用，更大留待 T04 媒体域单独决策） | 避免 TEXT 的默认值/前缀索引坑；本域无超长列 |
| D04 | collation：一般列 `utf8mb4_0900_ai_ci`；唯一文本列按语义设 ci；hash/token/hex 列 `ascii COLLATE ascii_bin`（大小写敏感）；枚举状态列按字节身份比较时用 `ascii_bin` + `BINARY` 精确 CHECK（已落地：`campaigns.status`，2026-11-25 C 组 G1） | email/code/slug/host 类用 ai_ci 保证"规范化后唯一"不被大小写绕过；token 类二进制语义比较；`ascii_bin` 为 PAD SPACE，单靠 collation 挡不住尾随空格，CHECK 必须按字节比较 |
| D05 | 枚举用 `VARCHAR(n)` + `CHECK (col IN (...))` 命名 `chk_<table>_<col>`；不用 MySQL 原生 ENUM | 枚举源是 STATUS.md 的可演进状态机（SMxx），CHECK 增删子状态=一次 ALTER，且 CHECK 自 8.0.16 起强制生效；需要字节精确匹配时，按 D04 对列值和枚举字面量做二进制比较（`CAST(... AS BINARY)`），只写普通 `IN` 挡不住尾随空格和大小写变体 |
| D06 | `Json` → `JSON` 类型；DB 层不验证内容，schema 由 DOC04 的 `additionalProperties:false` 约束在 API 层强制 | 与 DATA-MODEL §1"JSON 仅用于可版本化配置/外部必要字段"一致 |
| D07 | 租户业务表：主键 `(tenant_id, id)` 聚簇；一切租户内引用用复合 FK `(tenant_id, referenced_id)`；`tenant_id` 列永不出现在公开 DTO | 引用方 (tenant_id, x_id) 恰好是 PK 前缀，MySQL 的"FK 列左前缀需索引"天然满足，不重复建索引 |
| D08 | 全局表：主键 `(id)`；标记 G；无 `tenant_id` 列（auth_challenges 的 tenant_id 是可空业务关联而非租户作用域） | P/全局作业进 G，M/K/S/V 业务进 T——与 §1 规则一致 |
| D09 | `Money` → `BIGINT`（最小货币单位）+ `CHAR(3)` ISO4217 | 本域无金额表；约定先行给 T05/T11 |
| D10 | 乐观并发：可变实体的 `version:INT UNSIGNED` 参与业务 CAS（`UPDATE ... WHERE version=?` 后 `rowcount=0 → 409`）；行锁仅用于矩阵 §4 指定点 | 与 SPEC 通用规则"预期版本校验，冲突 STATE_CONFLICT/409"一致 |
| D11 | 命名：索引 `ix_<table>_<cols要缩写>`、唯一 `uq_<table>_<cols>`、外键 `fk_<table>_<col>`、检查 `chk_<table>_<col>`；总和 ≤64 字符 | MySQL 标识符 64 上限；Alembic 自动名过长，须显式命名 |
| D12 | 生成列技术（仅必要时）：`GENERATED ALWAYS AS (...) STORED` 用于"多行 NULL 但需要唯一"的表达（见 §2 O2/O5） | 不引第三方；生成列不暴露 API |

## 2. unique-null 语义核对（DOC03 必查项）

| 编号 | 表 | 语义要求 | 物理方案 |
| --- | --- | --- | --- |
| O1 | `identity_links` | provider+subject 全局唯一，列均非空 | 普通 `uq_identity_links_provider_subject (provider, subject)`；无需 NULL 技巧 |
| O2 | `organizations` | 同租户同父同名唯一；root 的 parent_id=NULL，且**每租户至多一个 root，与 root 名称无关** | `parent_key CHAR(32) AS (COALESCE(HEX(parent_id),'_root_')) STORED` + `uq_organizations_parent_name (tenant_id,parent_key,name)` 保证同父同名唯一；另以 `root_key TINYINT UNSIGNED AS (IF(parent_id IS NULL,1,NULL)) STORED` + `uq_organizations_single_root (tenant_id,root_key)` 强制单 root。只有 `parent_key/name` 唯一不能阻止不同名称的多个 root。 |
| O3 | `tenant_domains` | host 全局唯一且非空；未验证域名不受 verified_at 唯一约束 | `uq_tenant_domains_host (host)`；verification_hash/verified_at 多 NULL 可并存 |
| O4 | `member_invitations` | token_hash 全局唯一（非空列） | 普通唯一；消费靠原子 UPDATE（§4 L3） |
| O5 | `configuration_revisions` / `platform_configuration_revisions` | 同 (tenant,)namespace 至多一项 active | 生成列 `active_key TINYINT AS (IF(active,1,NULL)) STORED`；`uq_*_namespace_active (tenant_id, namespace, active_key)`——NULL 不参与唯一，多 inactive 并存、active 至多一 |
| O6 | `auth_challenges` | tenant 受众必须带同租户成员；platform 受众 tenant 必为 NULL | 值校验在服务层（跨表一致性 DB 不可表达）；DB 层 CHECK 只保 audience 枚举；单列 NULL 兼容两种受众 |
| O7 | `settings` / `platform_settings` | (tenant,)namespace+key 唯一，secret 与普通值互斥由服务层保证 | 普通复合唯一；`secret_ref` 多 NULL 不干扰 |
| O8 | `password_reset_tokens` | 同用户可有多个待用 token（重设未完成再请求不废旧）？——设计取"最新有效为准、旧 token 原子消费后互斥" | 服务层按 user_id 取 un-consumed 集合；DB 不设 user 唯一 |
| O9 | `resource_grants` | 无原生 FK 的多态引用 | 服务层强制同租户校验（§3 表注）；DB 不建 FK |
| O10 | `support_access_requests.grant_id` | 未批准前 NULL、批准后指向 grants | 多 NULL 合法；`fk_support_access_requests_grant` 可空外键 |
| O11 | `memberships.organization_id` | 可不属组织（NULL） | 可空 FK；tenant+login_name 与 tenant+user 唯一与 NULL 无关 |
| O12 | `menus` | `code`、`route_name` 各自全局唯一；parent NULL=根菜单 | 两个普通唯一；多 NULL parent 合法 |

## 3. 表规格（公共列 + 领域列）

**公共列**：可变实体 `id:BINARY(16)! / created_at / updated_at:DATETIME(6)! / version:INT UNSIGNED!=1`；事件/流水只 `id / created_at`（不加 updated_at/version）。T 表另加 `tenant_id:BINARY(16)!`，PK=(tenant_id,id)；G 表 PK=(id)。以下每表只列领域列，公共列按此补全。

### 3.1 G 身份与平台权限（F01/F03）

**tenants**（G，可变）
| 列 | 类型 | 约束/说明 |
| --- | --- | --- |
| code | VARCHAR(32) ! COLLATE ci | uq_tenants_code；创建后不可变 |
| name | VARCHAR(80) ! | |
| description | VARCHAR(500) ? | |
| status | VARCHAR(12) ! | chk active/suspended/expired/archived（SM02.tenant） |
| timezone | VARCHAR(64) ! | IANA 名，服务端校验 |
| expires_at | DATETIME(6) ? | 到期批处理索引 ix_tenants_status_expires |
| 删除策略 | 归档不级联删业务 | status=archived 后按保留批归档 |

**users**（G，可变）
| 列 | 类型 | 约束/说明 |
| --- | --- | --- |
| email_normalized | VARCHAR(254) ! ci | uq_users_email？——语义同 §3：`uq_users_email (email_normalized)`；仅身份凭据，无隐式平台/租户权限 |
| password_hash | VARCHAR(255) ascii_bin ! | 密码哈希（D04：哈希列统一大小写敏感，argon2 PHC 串纯 ASCII 零成本）；外部登录无密码账户由 DEC07 定稿（登记偏差） |
| mfa_secret_ref | VARCHAR(255) ascii_bin ? | `enc:v1:<key-id>:<nonce>:<ciphertext>` AES-256-GCM envelope；AAD 绑定 user_id；主密钥只由部署 Secret Store 注入，DB 不存明文或主密钥；ascii_bin 保留 Base64 大小写 |
| disabled | BOOL !=false | 禁用即失效全部会话（含跨租户 M） |
| 删除策略 | 不删凭据 | 禁用+保留；审计引用依赖 |

**platform_memberships**（G，可变）：user_uq? ——语义 §3：user 唯一
| 列 | 类型 | 约束/说明 |
| --- | --- | --- |
| user_id | BINARY(16) ! | uq_platform_memberships_user 全局唯一；FK users |
| display_name | VARCHAR(80) ! | |
| status | VARCHAR(12) ! | chk active/disabled；“停用撤销其 P 和 S 会话”（SM01） |
| authz_version | INT UNSIGNED !=1 | CAS |

**platform_roles**（G，可变，部署初始化种子）：code/name
| code | VARCHAR(80) ! | uq_code；部署初始化批准集合，不运行时开放自建 |
| name | VARCHAR(80) ! | |
| enabled | BOOL !=true | |

**platform_role_permissions**（G，只增删）：role_id FK platform_roles、permission_code VARCHAR(100) ! → `uq_role_permission (role_id, permission_code)`；CHECK 服务层禁授租户正文权限（tenant.message.read 类），DB 不表达。

**platform_member_roles**（G）：platform_membership_id FK、role_id FK → `uq_member_role`。

**platform_sessions**（G，事件/可变）：platform_membership_id FK !、token_hash VARCHAR(64) ASCII_BIN !（uq_token）、status（active/revoked/expired，chk）、expires_at !、last_seen_at !、authz_version !；独立 Cookie audience，M Cookie 不能换 P；无 tenant_id。

**auth_challenges**（G，事件/可变）：user_id FK users !、audience CHAR(8) chk platform/tenant、tenant_id BINARY(16)?（platform 受众必须 NULL；tenant 受众非空且成员校验服务层）、subject_id BINARY(16)!、challenge_hash V(64) ASCII_BIN !（API 一次性 capability 的 SHA-256；内部 row id 与 capability 分离）、purpose CHAR(16) chk login/mfa_enrollment、pending_secret_ref V(255) ascii_bin ?（同 users.mfa_secret_ref 的 AES-GCM envelope，AAD 绑定内部 `auth_challenges.id`，不是 API capability；过期/锁定/消费后清空；ascii_bin 保留 Base64 大小写）、status CHAR(12) chk pending/consumed/expired/locked（SM01.challenge）、attempts INT UNSIGNED !=0（≤5 服务层）、expires_at !、consumed_at ?；索引 ix_auth_challenges_user_status、ix_auth_challenges_expires。

**password_reset_tokens**（G，事件）：user_id FK !、token_hash V(64) ASCII_BIN !（uq_token）、expires_at !、consumed_at ?；原子消费 §4 L3。

**identity_links**（G，事件）：user_id FK !、provider VARCHAR(40) !、subject VARCHAR(255) ! → uq_provider_subject（O1）；条件 DEC07。

**permissions**（G，部署种子）：code VARCHAR(100) !（uq）、description VARCHAR(255) !；受部署版本控制。

**menus**（G，种子）：code VARCHAR(80) !（uq）、parent_code VARCHAR(80)?（parent null=根）、route_name VARCHAR(100) !（uq）、permission_code VARCHAR(100)?、sort INT !=0；菜单不替代授权。

### 3.2 T 身份/组织/授权（F01/F02/F03）

**memberships**（T，可变）：user_id FK users（跨表 T→G 单列 FK，不带 tenant 前缀）、login_name VARCHAR(80) !、organization_id BINARY(16)?（FK 复合 (tenant_id,organization_id)→organizations）、display_name VARCHAR(80) !、status CHAR(12) chk invited/active/disabled/removed、authz_version INT UNSIGNED !=1、contact_phone_ciphertext VARCHAR(512)?（§8 补充：仅联系展示，非登录凭据）。
约束：uq_tenant_user (tenant_id,user_id)、uq_tenant_login (tenant_id,login_name)；ix_tenant_status；FK 复合同租户。

**organizations**（T，可变）：parent_id BINARY(16)?（复合 FK；root=NULL）、parent_key/root_key（O2 生成列）、name VARCHAR(80) !、kind CHAR(10) chk department/agency、enabled BOOL !=true。
约束：`uq_organizations_parent_name` 保证同父同名唯一；`uq_organizations_single_root` 保证每租户最多一个 root（与名称无关）；ix_tenant_kind；服务层防环+被引用停用。

**tenant_domains**（T，可变）：host VARCHAR(253) !（uq 全局，O3；ci）、verification_hash VARCHAR(64) ASCII_BIN ?、verified_at DATETIME(6)?、enabled BOOL !=false；禁通配。

**member_invitations**（T，事件）：email VARCHAR(254) !、login_name VARCHAR(80) !、organization_id BINARY(16)?（复合 FK）、role_ids JSON !、token_hash V(64) ASCII_BIN !（uq）、expires_at !、consumed_at ?；服务层验证角色同租户；接受事务内授予仍有效角色。

**auth_sessions**（T，事件/可变）：user_id FK、membership_id（复合 FK (tenant_id,membership_id)）、token_hash V(64) ASCII_BIN !（uq）、status CHAR(12) chk active/revoked/expired、expires_at !、last_seen_at !、authz_version INT !、access_mode CHAR(10) chk normal/restricted、mfa_verified BOOL !（无默认值，服务层显式赋值；DEC11 ② MFA step-up 标记，切管理员上下文前须为 1）。
约束：ix_tenant_membership_status；restricted 仅悬挂/过期租户允许清单（SM01）。

**roles**（T，可变）：name VARCHAR(80) ! → uq_tenant_name；enabled BOOL !=true；系统保留角色禁普通删除（服务层）。

**role_permissions**（T）：role_id（复合 FK）、permission_code VARCHAR(100) ! → uq_tenant_role_permission (tenant_id,role_id,permission_code)。

**member_roles**（T）：membership_id（复合 FK）、role_id（复合 FK）→ uq_tenant_member_role。

**resource_grants**（T，可变）：subject_type CHAR(16) chk member/organization、subject_id !、resource_type VARCHAR(40) !、resource_id !、actions JSON !、expires_at DATETIME(6)?；无原生 FK（O9）；实际落库两索引 ix (tenant_id,subject_type,subject_id)、ix (tenant_id,resource_type,resource_id)——按主体/资源查行后由应用侧校验 expires。

**support_access_grants**（T，可变）：support_user_id FK、approved_by FK、reason VARCHAR(500) !、allowed_actions JSON !、resource_scope JSON !、expires_at !、revoked_at ?；申请者不可代批准；只读范围到资源。

**support_access_requests**（T，可变）：support_user_id FK、requested_actions JSON !、requested_resource_scope JSON !、reason VARCHAR(500) !、expires_at !、decision CHAR(10) chk pending/approved/rejected、decided_by FK?、grant_id（O10 可空 FK）。

**support_sessions**（T，事件/可变）：grant_id（复合 FK）、platform_session_id FK platform_sessions（G→单列 FK）、token_hash V(64) ASCII_BIN !（uq）、status CHAR(12) chk active/revoked/expired、expires_at !；不冒充成员、禁发送/改密/授权限（服务层）。

### 3.3 F10.01 联系人导入

**contact_imports**（T）：source_kind VARCHAR(12) chk manual/csv/xls/xlsx、file_id BINARY(16)?、mapping JSON?、source_hash/config_hash VARCHAR(64) ascii_bin !、default_region VARCHAR(2)?、status VARCHAR(12) chk SM05、counts JSON !、validation_job_id/processing_job_id BINARY(16)?、initiator_member_id !、confirmed_by?；tenant+file_id 复合 FK files、tenant+member/job/confirmed_by 复合 FK；manual 要求 file/mapping 均空，csv/xls/xlsx 要求二者均非空；ix (tenant_id,status,created_at) 与 (tenant_id,file_id)。

**contact_import_rows**（T）：import_id !、row_number INT UNSIGNED !、normalized_contact_ref VARCHAR(64)?、phone_ciphertext VARCHAR(512)?、display_name VARCHAR(80)?、variables JSON !、disposition chk valid/error/duplicate/conflict、selected BOOL !、error_codes JSON !、contact_id?；tenant+import+row_number 唯一；有效号码使用 AES-GCM 快照，非法原文不落库。

### 3.4 F19 基础：配置族（T+G 五表）

**settings**（T，可变）：namespace VARCHAR(40) !、key VARCHAR(80) !、value JSON?、secret_ref VARCHAR(255)? → uq_tenant_namespace_key；只物化已激活版本；(tenant,namespace) CAS 由 heads 管（§4 L4）；无 namespace head 的读取按"合法默认快照（秘密空、服务禁用）"，不以不存在配置返回全权（§8）。

**setting_versions**（T，事件）：setting_id（复合 FK）、setting_version INT !、redacted_diff JSON !、changed_by BINARY(16)? → uq (tenant_id,setting_id,setting_version)；diff 不含 secret 原值。

**configuration_heads**（T，CAS 行）：namespace VARCHAR(40) !、active_revision INT UNSIGNED !=0 → uq_tenant_namespace。

**configuration_revisions**（T，事件/可变）：namespace VARCHAR(40) !、revision INT UNSIGNED !、base_version INT UNSIGNED !、values JSON !、secret_refs JSON !、validation CHAR(10) chk pending/passed/failed、validation_errors JSON !、origin CHAR(12) chk initial/candidate/defaults/rollback、active BOOL !=false、created_by BINARY(16)?、validated_at DATETIME(6)?、validation_job_id BINARY(16)? → uq (tenant_id,namespace,revision)；uq_namespace_active 生成列（O5）；FK (tenant_id,created_by)→memberships、FK (tenant_id,validation_job_id)→job_runs；validation Job 同 tenant 唯一；initial=created_by NULL+passed+active，非 initial created_by 非空；failed 错误非空，pending/passed 错误为空；active 仅 passed；激活同事务更新 head+物化 settings。

**platform_settings/platform_configuration_heads/platform_configuration_revisions**（G）：同构，作用域去 tenant；uq 相应调整为 (namespace,key)/(namespace)/(namespace,revision)/(namespace,active_key)；platform_settings 仅物化现用快照，不借 null tenant 提权。

### 3.5 F20.01-A/B 私有文件与下载票据

**files**（T）：purpose VARCHAR(32) chk contact_import/export/message_attachment、storage_key VARCHAR(255) ascii_bin uq、filename VARCHAR(255)、declared_mime VARCHAR(100)、detected_mime VARCHAR(100)?、size_bytes BIGINT、sha256 VARCHAR(64) ascii_bin?、status CHAR(20) chk SM12.file、upload_token_hash VARCHAR(255) ascii_bin? uq、upload_expires_at DATETIME(6)?、uploaded_at DATETIME(6)?、expires_at DATETIME(6)?、scan_engine VARCHAR(80)?、scan_checked_at DATETIME(6)?、error_code VARCHAR(80)?、created_by BINARY(16)?；tenant+created_by 复合 FK、tenant FK；contact_import/export 的 created_by 必填，message_attachment 必须为空；pending_upload 仅 contact_import 且 upload_token_hash 非空、sha/expiry 按 source shape 约束；export/message_attachment 为非 pending 内部 File 且 upload token/expiry 为空；ix (tenant_id,status,created_at)；rev25 增加 ix (purpose,status,expires_at,id) 供到期 Export File 有界扫描；storage key/token/path 永不进 DTO。

**message_attachments**（T，F06.02B）：message_id !、media_type chk image/document、status chk pending_fetch/fetching/retrying/scanning/ready/rejected/failed、file_id?、fetch_attempt/scan_attempt INT UNSIGNED 0..5、next_retry_at?、lease_until?、lease_generation、error_code?；tenant+message 与 tenant+file 唯一，ready/rejected 必须有 File，failed 必须有稳定 error_code；tenant+message/file/tenant 复合 FK；worker 按唯一 Message 的 connection/external message ID 读取 provider，旧 generation 只清理自己的私有对象。该表不开放通用 API；其 File 不进入 `/files` 列表/详情/ticket/delete，只由消息附件 ticket 读取并由隐私擦除内部删除。

**download_tickets**（T）：file_id !、ticket_hash VARCHAR(255) ascii_bin ! uq、subject_type chk member、subject_id !、auth_session_id !、expires_at !、revoked_at?；tenant+file/subject/auth_session 复合 FK；ix (tenant_id,file_id,expires_at) 与 (tenant_id,auth_session_id,expires_at)。URL 能力必须同时匹配当前 M member/session 和当前领域权限。

**export_jobs**（T，可变）：job_id !、dataset chk import_errors/contacts、requested_by !、filters JSON !、fields JSON !、file_id?、expires_at !；tenant+job 唯一；tenant+job/requested_by/file 复合 FK；ix (tenant_id,created_at,id)。import_errors 导出 Import 非 valid 行；contacts 导出固定字段并排除擦除联系人，最多 10,000 行/10 MiB；File 和 Job result 同事务完成。

### 3.6 F21 基础：审计/通知/作业/Outbox

**audit_logs**（T，只增）：actor_id BINARY(16) !、actor_type VARCHAR(16) chk member/api_key/system、action VARCHAR(100) !、resource_type VARCHAR(40) !、resource_id BINARY(16)?、result CHAR(8) chk success/failure、trace_id VARCHAR(64) !、redacted_diff JSON?；ix (tenant_id, created_at, id)、ix (tenant_id, actor_id, created_at, id)、ix (tenant_id, resource_type, resource_id, created_at, id)、ix (tenant_id, action, created_at, id)；读取要求独立 `audit.read`，只返回白名单字段和脱敏差异；安全拒绝写入策略继续独立冻结。

**platform_audit_logs**（G，只增）：actor_id BINARY(16)?、action VARCHAR(100) !、target_tenant_id BINARY(16)?、resource_id?、result VARCHAR(20) !、trace_id !、redacted_metadata JSON !；P 专用只读；无业务正文。rev36 增加 `(action,created_at,id)` 索引，认证失败查询按 action 过滤后沿用稳定倒序 cursor。

**notification_deliveries**（T，可变）：kind chk member_invitation/password_reset、channel chk email、recipient_masked、payload_ciphertext?、payload_expires_at、status pending/processing/retrying/accepted/failed/unknown、attempt_count、next_attempt_at?、lease_until?、lease_generation、provider_id?、last_error_code?、retryable；tenant+id 主键；claim 和 payload expiry 索引。短时载荷加密，过期清除。

**notification_attempts**（T，只增）：tenant_id、id、notification_id、attempt_no、outcome accepted/failed/unknown、provider_id?、error_code?、trace_id、created_at；复合 FK 指向 delivery；tenant+notification+attempt_no 唯一；不存正文、令牌或原始响应。

**job_runs**（T，事件）：kind VARCHAR(80) !、resource_type VARCHAR(40) !、resource_id !、initiator_type CHAR(12) chk member/api_key/system、initiator_id !、expected_resource_version INT UNSIGNED !、result_resource_type VARCHAR(40)?、result_resource_id?、processed/succeeded/failed INT UNSIGNED !=0、status CHAR(12) chk（SM12.job）、attempt INT UNSIGNED !（无 DB 默认、无 server_default：语义=已尝试次数，由调用点显式赋值——pending 意图行=0、同步完成行=1，裸 SQL 插入必须显式给值；ORM default=1 仅客户端兜底）、lease_until DATETIME(6)?、retry_of_job_id UUID?、cancel_requested_at DATETIME(6)?、cancel_requested_by UUID?、lease_generation INT UNSIGNED !=0、next_retry_at?、error_code VARCHAR(80)?；system 必须是批准的服务身份；FK (tenant_id,retry_of_job_id) → job_runs(tenant_id,id)，UNIQUE (tenant_id,retry_of_job_id)，每个源 Job 至多一个直接重试 child，child 可继续形成谱系且源行保持不可变；FK (tenant_id,cancel_requested_by) → memberships(tenant_id,id)，两列同事务写入，仅用于白名单本地 running Job 的持久取消请求；租约查询 ix (tenant_id,status,next_retry_at)；只读列表 ix (tenant_id,created_at,id)/(tenant_id,status,created_at,id)/(tenant_id,kind,created_at,id)；租约 CAS §4 L5。

**platform_job_runs**（G）：同构去 tenant，initiator_type chk platform_member/system。

**privacy_requests**（T，可变）：subject_type chk contact/visitor/site_identity、subject_id UUID !、action chk export/erase、reason VARCHAR(500) !、decision chk pending/approved/rejected、requested_by UUID !、job_id UUID?、decided_by UUID?、decided_at DATETIME(6)?、decision_reason VARCHAR(500)?；requested_by/decided_by 使用 tenant+memberships 复合 FK，job_id 使用 tenant+job_runs 复合 FK 且有 UNIQUE (tenant_id,job_id)。CHECK 约束 decision shape：pending 无决定字段；approved 必须有 decided/job 且无原因；rejected 必须有 decided/reason 且无 job。列表索引 `(tenant_id,created_at,id)` 与 `(tenant_id,decision,created_at,id)`。

**outbox_events**（T，只增）：event_id !、type VARCHAR(80) !、resource_id !、payload JSON !、dispatched_at DATETIME(6)? → uq_event_id；只装必要 ID/DTO。

**platform_outbox_events**（G）：同构；不假造租户 id。

## 4. 锁与并发矩阵（DOC03 必查项）

| 编号 | 触点 | 机制 | 具体语义 |
| --- | --- | --- | --- |
| L1 | memberships.status/authz_version 变更（停用/移除传播） | 乐观 CAS | `UPDATE memberships SET authz_version=authz_version+1, ... WHERE id=? AND authz_version=?`；rowcount=0 → 409 STATE_CONFLICT。停用事务内连带吊销其 auth_sessions（L2） |
| L2 | auth_sessions 吊销/过期 | 状态行锁+CAS 双保险 | `UPDATE ... WHERE id=? AND status IN ('active')`（按状态迁移）；expire 批任务按 (tenant_id,status,expires_at) 扫描逐行迁移，不整表锁 |
| L3 | 一次性令牌消费（password_reset_tokens / member_invitations / auth_challenges） | 原子 UPDATE | `UPDATE ... SET consumed_at=utc(6) WHERE token_hash=? AND consumed_at IS NULL`；rowcount 判定成功，防重放无显式锁 |
| L4 | configuration_heads version/active_revision | 头行锁+CAS | 先 `SELECT ... FOR UPDATE` 锁定 tenant+namespace head，要求请求 If-Match=head.version、候选 base_version=head.version 且 passed；先撤销旧 active，再切 active revision、替换 settings 并递增 head.version，全部同事务 |
| L5 | job_runs 租约（lease_until/lease_generation） | 选择性悲观 | 领取：`SELECT ... FOR UPDATE` 或单条 CAS UPDATE `SET lease_until=?, lease_generation=lease_generation+1 WHERE id=? AND (lease_until IS NULL OR lease_until<utc)`；重试不覆盖结果行（SM12） |
| L6 | support_access 审批 | 短事务行锁 | request 行 `FOR UPDATE`→校验子集→创建 grant+改 decision+记 audit 同事务；申请人与批准人不同（服务层） |
| L7 | platform_role_permissions / permissions 种子 | 部署初始化只读 | 运行时不开放角色/权限自建（DEC11），无并发写路径 |
| L8 | privacy_requests 批准/驳回 | 短事务行锁 + 精确 CAS | request 行 `FOR UPDATE`→复核 tenant/status/version/self-approval；批准创建唯一 pending privacy Job、改 decision 和写 audit 同事务，驳回原因与 decision 同事务；rowcount/version 不符 409 |

非矩阵点默认全部按 D10 乐观 CAS 处理；任何 `SELECT...FOR UPDATE` 必须注释业务理由（行锁顺序：先 T 后 G、按 id 升序，防死锁）。

## 5. 擦除与保留（候选，DEC05 未批准不得当法定期限）

| 对象 | 策略 |
| --- | --- |
| password_reset_tokens / auth_challenges / member_invitations | 过期标记 + 每日 purge job 物理删（已 consumed/expired 超 7 天） |
| auth_sessions / platform_sessions / support_sessions | 过期不删，状态 expired；归档批按 180 天窗口 |
| tenants | archived 不级联删业务；恢复需迁移规格而非改状态 |
| users | 禁用不删凭据；身份审计链依赖其 id |
| memberships | removed 保留历史 actor 记录（SM02） |
| audit_logs / platform_audit_logs | 只增，保留 365 天（DEC05） |
| notification_logs | 不存正文秘密；按 job 保留窗清理 |
| job_runs / outbox_events | 终态保留至结果资源不再被引用；outbox dispatched 后按窗口清理 |
| settings/versions/revisions | 历史 revisions 不物理删；secret_refs 随秘密轮换清空引用 |
| 擦除作业总入口 | 一律经 privacy_requests（T12 域）；本域仅保证可识别字段位点可定位 |

## 6. 迁移与种子（基于 Alembic）

- 基线：T01 空基线 `91fc1cc2c8c1`；本域为 **revision 2**，`down_revision=91fc1cc2c8c1`。
- 顺序：G 表先建（tenants/users/platform_* / permissions / menus），再 T 表（复合 FK 依赖 tenants）；同 revision 内按依赖拓扑。
- 约束命名：全显式（§1 D11）；CHECK 声明在列级分条写，便于增量 ALTER。
- 字节精确 CHECK 的迁移运行与 DDL 失败处置见[迁移运行说明](../delivery/MIGRATION-RUNBOOK.md)：先停写，失败先对照 revision 与 `SHOW CREATE TABLE`，勿盲重跑。
- 种子：permissions、platform_roles、platform_role_permissions、menus 由 **data migration** 插入并带版本（`alembic downgrade` 回滚删除种子行）；首 P 的创建是运维初始化命令（DEC11 运维初始化 P），**不进迁移**。
- 演练（须实测才称通过）：up 全跑 → 幂等复核（同类迁移可重放不脏）→ 应用层 smoke → down 回滚 → 再 up；父子 FK、unique-null 生成列（O2/O5）、锁点 L1/L3/L4 各自在真实 MySQL 8.4 上用手工 SQL 验证语义。
- 测试数据：CI 的 wa_skeleton 库用合成租户/成员；不写入任何 66 图对应真实信息。

## 7. 登记偏差与未决

| 项 | 内容 |
| --- | --- |
| users 外部登录无密码账户规则 | 依 DEC07 单独定稿（DATA-MODEL §3 原文） |
| identity_links | 条件 DEC07；表已按候选建，启用前不写数据 |
| 保留期限 | 全部候选（§5），受 DEC05 |
| DEC13 控件表（captcha_challenges 等） | 不随本 revision；批准后为增量 revision 3 |
| F17 额度桶（quota_buckets/quota_reservations） | 随 T04 引入（TASKS §4 已载），本规格不含 |
| 群组/历史全量模型 | DEC12 unverified，本域无涉 |

**自审/实施差异记录（2026-09-20）**：rev2 曾只用 `(tenant_id,parent_key,name)`，实际允许不同名称的多个 root，不满足 O2 语义；rev3 新增 `root_key` 唯一守卫并在 DDL 前预检重复 root。rev3 同时预检邀请 JSON、同租户组织引用、负数 counters 和旧明文 MFA 值。以上 SQL 与迁移尚待真实 MySQL 8.4 执行验证，未标记 pass。
