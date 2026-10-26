# Service/app/modules/identity/

## 目录作用

身份与租户领域（API01）：租户 M 面与平台 P 面的登录/MFA/会话、MFA 密钥信封、登录失败节流、平台管理员 bootstrap、支持访问 S 面（申请/审批/换会话/注册表只读），以及平台域(G) + 租户域(T) 共 27 张身份表。对应 ARCHITECTURE 模块合同的 identity/tenancy。HTTP 出口在 `api.py`/`platform_api.py`/`platform_tenants_api.py`/`support_api.py`，业务实现收敛在 `services/`，对外经 `service.py` facade 暴露。

## 文件列表与功能

| 文件 | 功能 |
| --- | --- |
| `__init__.py` | 包标记（空） |
| `api.py` | M 面 `/auth` 路由：`POST /login`（200 会话或 202 挑战）、`POST /mfa/verify`、`GET /me`、`GET /csrf`、`POST /logout`（204）、`POST /mfa/enrollments`（201）与 `/…/confirm`（204）；`wa_session` Cookie、`same_origin`/`check_csrf` 守卫（P 面复用不复制）、`AUTH_ERROR_RESPONSES` 含 429 `Retry-After` 头声明；提交 captcha 即 400（DEC13 未批准） |
| `platform_api.py` | P 面 `/platform-auth` 路由：login 恒 202 挑战、`mfa/verify` 200、`me`/`csrf`/`logout`/`mfa/enrollments`+`confirm`；独立 `wa_platform_session` Cookie，M Cookie 在此不被识别；enrollment 走 `audience="platform"` |
| `platform_tenants_api.py` | P 面 `/tenants` 路由：租户 CRUD/域名验证意图 + 支持申请发起/自查与换 S 会话（`platform.support.request` 门），与 `platform_api` 同用 `p_actor`/`wa_platform_session` |
| `support_api.py` | S 面路由：`GET /support-auth/csrf`、`DELETE /support-sessions/{id}`（退出自身）、注册表只读分发 `GET /support/members`/`/support/organizations`；独立 `wa_support_session` Cookie，M/P Cookie 不被识别 |
| `schemas.py` | 领域 DTO：`LoginRequest`/`PlatformLoginRequest`、`MfaVerifyRequest`（challenge 为 5 分钟单次能力、非行 ID）、`EnrollmentStartRequest`（两个挑战 id 恰居其一，模型级校验）、`SessionView`/`PlatformSessionView`（契约 §2 字段白名单）、`ChallengeView`、`EnrollmentView`、`CsrfView`；`StrictRequest` 全字段 `extra="forbid"` |
| `models.py` | 27 张表：G 域 `users`、`platform_*`(5)、`auth_challenges`、`auth_failure_counters`、`password_reset_tokens`、`permissions`、`menus`；T 域 `tenants`、`memberships`、`organizations`、`tenant_domains`、`member_invitations`、`auth_sessions`、`roles`、`role_permissions`、`member_roles`、`resource_grants`、`job_runs`、`support_access_requests`、`support_access_grants`、`support_sessions`、`audit_logs`、`platform_audit_logs`。`AuthChallenge` 带 audience/purpose/status CHECK；`AuthFailureCounter` 复合主键 (scope, identity_hash)；`TenantIDMixin` 使 `tenant_id` 进复合主键（D07） |
| `repository.py` | `permissions()`：角色→权限 DISTINCT 读（JOIN 已启用角色）；`session_view()`：组装会话视图，restricted 时权限与允许清单求交，菜单过滤（无权限码菜单恒显，带权限码按当前权限过滤），输出 `access_mode`/`authz_version` |
| `audit.py` | LOG02 追加式租户/平台审计写入器：固定动作/资源注册、敏感字段拒绝、trace_id、session 内 add+flush，不负责查询/清理 |
| `security.py` | 安全原语：Argon2id 口令（脏哈希按认证失败处理）、TOTP（`valid_window=0` 零漂移）、会话/挑战 token 只存 sha256、CSRF=`HMAC(session_id)` 截 32 hex；登记身份业务错误码、`ADMIN_PERMISSIONS`（10 项管理权限）、`RESTRICTED_ALLOWED_PERMISSIONS`（`tenant.read`/`domains.read`） |
| `mfa_secrets.py` | `SecretKeyring`：版本化 AES-GCM 信封 `enc:v1:<key_id>:<nonce>:<ct>`，AAD 绑定 `user-mfa:{id}` / `challenge-mfa:{id}`；encrypt/decrypt/rotate/key_id，密文超 255 字节拒绝（列宽） |
| `service.py` | 稳定 facade：仅 re-export `services/*` 的 login/mfa/enrollment/session/logout/rotation/effective_session_mode，不承载实现 |
| `services/` | 用例实现，见其 README |

## 必要流程

```bash
cd Service
uv run pytest --no-cov tests/unit/identity
DATABASE_URL='mysql+pymysql://root:root@127.0.0.1:3306/wa_local_test' REQUIRE_MYSQL_TESTS=1 \
  uv run pytest -q --no-cov tests/integration/identity
# 改路由或 DTO 后（仓库根）：make export-contract
uv run python scripts/rotate_mfa_secrets.py          # MFA 信封轮换批次；退出码 2=仍有剩余
uv run python scripts/bootstrap_platform_admin.py --email ops@example.cn --display-name 运维
uv run ruff check app/modules/identity && uv run mypy app
```

## 开发指导规范

- `api.py`/`platform_api.py` 只做 HTTP、Cookie、Origin/CSRF、封套与状态码编排，领域事务一律调 `service.py` facade；`same_origin`/`check_csrf` 从 `api.py` 复用，P 面不复制实现。
- 通用错误码（`AUTH_REQUIRED`/`FORBIDDEN`/`RATE_LIMITED` 等）单源于 `app.core.errors`；身份业务码（`INVALID_CREDENTIALS`、`CHALLENGE_*`、`TENANT_DISABLED`…）只登记在 `security.py`，新增须同步 API-CONTRACT 错误表。
- TOTP 密文只经 `mfa_secrets.SecretKeyring` 信封读写，禁止绕过 keyring 直读 `mfa_secret_ref`/`pending_secret_ref`；`otpauth_uri` 只在 enrollments 201 响应一次展示并带 `Cache-Control: no-store`。
- 响应 DTO 永不回 secret、口令、token 明文；`PlatformSessionView` 严格按契约 §2 白名单；内部字段 `_session_id` 出网前 pop 掉。
- `service.py` 只做 re-export（facade ≤120 行）；新用例进 `services/<use_case>.py`，单文件超 300 行或含 3 个独立用例必须拆分。
- 表结构变更必须新增 Alembic 迁移，并同批同步 `models.py`、`DATA-MODEL-SPEC` 与 `tests/conftest.py` 的 `_TABLES` 清单（27 表）。

## 业务逻辑

- **MFA 强制**：持 `ADMIN_PERMISSIONS` 任一权限的成员即管理员，登录必返 202 挑战（已绑 MFA → `login` 挑战；未绑 → `mfa_enrollment` 挑战，只许走绑定流程）；非管理员 tenant 成员口令正确即发会话；P 面任何成员登录恒 202 挑战，从不直接发会话（SM01：P 始终需要 MFA）。
- **挑战（SM01.challenge）**：`pending/consumed/expired/locked` 四态；5 分钟过期、5 次失败即 locked；capability 只存 sha256，消费走条件 UPDATE（rowcount≠1 → 409 `CHALLENGE_CONSUMED`）；`audience`+`purpose` 双守卫使 tenant/platform 挑战不可互换（AC01.02）。
- **登录节流**：`auth_failure_counters` 按 scope + `sha256(所提交身份)` 计数，账号不存在同样计数（防存在性探测）；连续失败 5 次锁 15 分钟（429 `RATE_LIMITED` + `Retry-After`），认证成功立即清零，锁过期自动清零重开。
- **租户状态（SM02）**：`archived` 一律 403 `TENANT_DISABLED`；`suspended/expired` 非管理员 403，管理员可得 `restricted` 会话，权限裁剪到 `{tenant.read, domains.read}`（仅租户元数据/域名查看，发送发布权限不在此列）；每次 `read_session` 重算 `effective_session_mode` 并落库迁移。
- **会话（SM01.session）**：`active/revoked/expired`；`authz_version` 失配、成员非 active、用户 disabled 即失效；过期读取时置 `expired`；`logout` 置 `revoked` 且需 Origin+CSRF 双校验；Cookie HttpOnly + SameSite=Lax（生产加 secure），时长 24h（DEC11 冻结前候选）。
- **MFA 绑定**：`EnrollmentStartRequest` 两个挑战 id 恰居其一；已绑定改绑走 `challenge_id` 分支恒 409 `STATE_CONFLICT`（再验证流程未实现）；重复 start 因 `pending_secret_ref` 已写而 409、不再泄露 URI；confirm 校验 TOTP 后把密文以 `user-mfa` 上下文写入 `users.mfa_secret_ref`（仅当为空）并原子消费挑战。
- **平台管理员 bootstrap**：无公开 API，仅运维 CLI（`scripts/bootstrap_platform_admin.py`）；user + platform_membership + platform_member_role 单事务落库后独立签发 platform enrollment 挑战，主体提交后挑战失败不回滚主体，转 503 附恢复指引。
- **租户角色首次授权**：无公开 API，仅受控部署 CLI（`scripts/bootstrap_tenant_role_permissions.py`）；仅对现有租户/角色追加已注册权限，未知权限零部分写入；权限变化递增绑定成员 `authz_version` 并写 system actor 平台审计，重放不重复失效会话。
