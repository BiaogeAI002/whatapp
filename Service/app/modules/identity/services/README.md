# Service/app/modules/identity/services/

## 目录作用

身份领域的用例实现层：按 use case 拆分的事务模块，`common.py` 收敛共享错误类型、时钟与 MFA keyring 入口。对上只经 `service.py` facade 暴露；对下经 `app.db.session()` 与 `repository.py` 访问数据库。tenant/platform 两受众共用多数实现，以 `audience` 参数区分，不复制第二份守卫链。

## 文件列表与功能

| 文件 | 功能 |
| --- | --- |
| `__init__.py` | 包说明：facade 之下的聚焦用例模块 |
| `common.py` | `ServiceError(AppError)` 领域错误（经统一封套出网）、`LoginResult`（session/mfa/enrollment 三分支载荷）、`now()`/`iso()` UTC 无时区时钟与格式化、`keyring(settings)`（配置缺失 → 503 `SERVICE_UNAVAILABLE`）、`rowcount` 助手 |
| `authentication.py` | 私户口令认证与挑战：`create_challenge`（签发 5 分钟一次性挑战；配对不变量 tenant ⇔ tenant_id 非空、platform ⇔ NULL）、`pending_challenge` 统一守卫链（audience/purpose/状态/过期，语句数与拒绝语义各入口一致）、`login_tenant`（节流接线、哨兵等量查询防时序侧信道、管理员判定、失败计数、成功清零）、`verify_mfa`（TOTP → CAS 消费 → 同事务发会话）、`record_challenge_failure`（第 5 次失败置 locked 并清 pending_secret_ref）、`expire_challenge` |
| `enrollment.py` | 首次 MFA 绑定：`start_enrollment`（audience 参数化；把待绑 TOTP 密文以 `challenge-mfa` 上下文写入 `pending_secret_ref`，返回一次性 `otpauth_uri`）、`confirm_enrollment`（校验 pending 码 → 以 `user-mfa` 上下文改写 `users.mfa_secret_ref`（仅当为空）→ 原子消费挑战）；`_enrollment_active_user` 按受众核对成员仍 active，platform 查 PlatformMembership、tenant 查租户内 Membership |
| `sessions.py` | 会话生命周期：`issue_session`（24h；tenant suspended/expired 时标 restricted）、`read_session`（过期置 expired；主体/`authz_version` 失配即 None；`effective_session_mode` 变化落库；刷 `last_seen_at`）、`effective_session_mode`（archived → 拒绝；租户受限且管理员 → restricted；受限非管理员 → 拒绝；已 restricted 粘滞）、`logout`（→ revoked，非 active 抛 401 `SESSION_REVOKED`） |
| `rotation.py` | `rotate_mfa_secrets`：批量轮换非活动密钥信封（batch 1-1000，默认 100），先清理过期/失效挑战的 `pending_secret_ref`，坏信封（缺旧 key 或损坏）逐行跳过并计入 remaining；`rotate_mfa_secrets_cli` 打印五项计数，仍有剩余退出码 2 |
| `throttle.py` | 登录失败节流原语：`LOCK_THRESHOLD=5`、`LOCK_SECONDS=15*60` 收敛于此；`check`（已锁返回剩余秒数，锁已过期顺带清零返回 None）、`record_failure`（单条 UPSERT 原子 +1，第 5 次即置锁）、`reset`（成功认证清零）。身份哈希 `sha256(scope|identity)`，账号不存在同样计数 |
| `platform_auth.py` | 平台认证：`platform_login`（先节流 check，口令过后恒返挑战；失败 record_failure、成功 reset）、`verify_platform_mfa`（platform+login 守卫 → CAS 消费（限定 audience）→ 同事务 `_issue_platform_session`）、`platform_permissions`（platform 角色链 DISTINCT）、`platform_session_view`（过期/主体状态/`authz_version`/用户停用任一失配即 None）、`platform_logout` |
| `platform_admin.py` | `create_platform_admin`：入参校验（空口令/邮箱/显示名超 80 拒绝）、邮箱查重与唯一键 TOCTOU 兜底（拒绝文案固定不含参数，防 IntegrityError 泄漏 Argon2 哈希）、启用角色校验；user+membership+role 单事务落库，随后独立事务签发 platform enrollment 挑战——主体提交后失败不回滚主体，转 503 附恢复指引；返回能力 id，不经手 `otpauth_uri` |
| `tenant_permission_bootstrap.py` | REV-014 受控首次授权：锁定现有租户角色、完整校验权限字典后幂等追加；实际变化递增绑定成员 `authz_version`，以 system actor 写平台审计 |
| `support_access.py` | 支持访问申请/待办/批准/撤销：`create_request`（decision 显式 pending、未批准零支持身份）、`list_requests`（P 本人/M pending 双过滤+游标）、`approve_request`（L6 行锁短事务：自批按自然人 403→已决/版本 409→子集 422 details 逐码→INSERT grant+回写 decision 同事务）、`revoke_grant`（软删幂等 204、越租户 404）；**audit 同事务腿挂起**（audit_logs 表 T12 未建模，见 WORK-LOG P4 遗留） |
| `support_sessions.py` | S 会话签发/读视图/退出：`issue_support_session`（签发瞬间三重绑定全重验——grant 有效/P 会话有效/主体=被批准人本人，TTL=2h 不超 grant.expires_at）、`support_session_view`（读侧重验任一失效惰性置 expired）、`revoke_support_session`（单行 CAS 置 revoked、仅自身）；token 只存 sha256 |
| `support_registry.py` | S 只读路由注册表：`SUPPORT_ROUTE_REGISTRY` 为 allowed_action→(method,path,view,脱敏) 闭合映射，**默认拒绝**（未登记即 403）；当前登记 members.read/organizations.read 两条，download/socket ticket 票证本体 T12 拟建后追加 |

## 必要流程

```bash
cd Service
uv run pytest --no-cov tests/unit/identity        # 节流、守卫链、facade 纯规则
DATABASE_URL='mysql+pymysql://root:root@127.0.0.1:3306/wa_local_test' REQUIRE_MYSQL_TESTS=1 \
  uv run pytest -q --no-cov tests/integration/identity   # 含时序等量化 test_throttle_timing
uv run python scripts/rotate_mfa_secrets.py       # 轮换 CLI（经 service facade）
uv run python scripts/bootstrap_platform_admin.py --email ops@example.cn --display-name 运维
uv run ruff check app/modules/identity/services && uv run mypy app
```

## 开发指导规范

- 一个用例一个文件：新事务用例落 `services/<use_case>.py`，单文件超 300 行或含 3 个以上独立用例必须再拆；`common.py` 只放共享错误/时钟/keyring，不塞业务分支。
- 错误码引用分工：通用码从 `app.core.errors` 导入（如 `RATE_LIMITED`），业务码从 `app.modules.identity.security` 导入；`ServiceError` 必须给契约状态码（凭据 401、租户 403、挑战冲突 409、节流 429+Retry-After、keyring 不可用 503）。
- 条件 UPDATE/CAS 后必须核 `rowcount != 1` → rollback → 409，禁止乐观覆盖并发消费；提交边界在各用例自己的 `with db.session()` 内，不跨用例共享 session。
- tenant/platform 共用实现优先 `audience` 参数化，不复制粘贴第二份守卫链；platform 分支不读写 `tenant_id`（恒 NULL）。
- 失败路径与成功路径的查询数、耗时对齐（哨兵等量化）；改动登录查询顺序须重跑 `tests/integration/identity/test_throttle_timing.py`。

## 业务逻辑

- **tenant 登录**：节流 check → 租户/成员/用户解析（租户不存在跑 3 条哨兵空查询 + argon2 哑哈希校验，语句数与耗时对齐）→ 任一失败 `record_failure` 并统一回 401 `INVALID_CREDENTIALS`（不泄露账号存在性）→ 管理员发挑战（按是否已绑 MFA 分流 `login`/`mfa_enrollment`）、非管理员直接 `issue_session` → 成功 `reset` 清零计数。
- **platform 登录**：同节流（scope=platform，身份为提交邮箱）；口令过后必返挑战（已绑 `login`/未绑 `mfa_enrollment`），P 从不直接发会话；M Cookie 换不来 P 会话。
- **挑战守卫**：`pending_challenge` 要求 audience、purpose、pending 状态、未过期同时成立；过期顺带落 `expired`；`locked`/`consumed` 各自固定文案与 409；验证类入口与绑定入口共用该链，仅 label 文案不同。
- **MFA 错误计数**：`record_challenge_failure` 的条件更新只碰仍 pending 且未过期的行；`attempts` 达 5 即置 `locked` 并清 `pending_secret_ref`，随后抛 409 `CHALLENGE_LOCKED`。
- **restricted 推导**（`effective_session_mode`）：archived 拒绝；租户 suspended/expired 且持管理权限 → restricted；已 restricted 不因租户恢复自动升级（粘滞，需重新登录）；受限且非管理员 → 拒绝。
- **节流参数**：5 次 / 15 分钟是产品参数，唯一定义在 `throttle.py` 顶部常量；tenant 身份为 `tenant_code|username`（小写规范化），platform 为邮箱，不存在的账号同样计数。
- **信封轮换**：只轮换 `enc:v1:<非活动key>:%` 前缀行；AAD context 不变（`user-mfa`/`challenge-mfa`），解密失败行跳过并留在 remaining 供运维处置；批大小限定 1-1000。
