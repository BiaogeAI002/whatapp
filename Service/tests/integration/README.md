# Service/tests/integration/

## 目录作用

真实 MySQL 与 HTTP 闭环测试层，分两组：`contracts/` 守应用工厂、health/version 与 OpenAPI 锁工件；`identity/` 守迁移落表、复合约束、事务与 M/P 面认证 API。所有 DB 用例经 `Service/tests/conftest.py` 的 `_url()` 校验，只允许连接以 `_test` 结尾的专用 schema，并在会话开始时用真实 Alembic 迁移到 head。

## 文件列表与功能

| 文件 | 功能 |
| --- | --- |
| `contracts/test_app.py` | 应用工厂：404 走封套、request_id 注入/透传/非法值替换、AppError 转封套、自定义错误头透出 |
| `contracts/test_health.py` | `/health` 不依赖数据库：配置无 `database_url` 也返回 200 |
| `contracts/test_version.py` | `/version` 形状与取值（含 `api_version` 字段） |
| `contracts/test_openapi_lock.py` | 运行时 OpenAPI 必须等于 `Service/contracts/openapi.lock.json`，漂移即红灯 |
| `identity/test_db_infra.py` | `BINARY(16)` UUID 列在真实 MySQL 上的存取往返 |
| `identity/test_identity_models.py` | 身份模型列规格与 DATA-MODEL-SPEC 一致、复合租户主键与显式唯一约束生效 |
| `identity/test_auth_api.py` | M 面认证 API：登录、MFA 绑定/校验、会话撤销与旧凭据失效 |
| `identity/test_platform_admin.py` | 平台管理员 bootstrap：三表主体单事务落库、enrollment 挑战签发、冲突时零写入 |
| `identity/test_platform_auth_api.py` | P 面路由：独立 `wa_platform_session` Cookie、必 MFA、M Cookie 不被接受、CSRF/Origin 守卫、audience 隔离 |
| `identity/test_throttle_timing.py` | 时序侧信道等量化：租户不存在与密码错误两条 401 路径的 SQL 次数必须一致 |
| `identity/test_platform_acceptance.py` | 验收矩阵：AC01.01 平台管理员全闭环（bootstrap→enroll→login→verify→me→logout→旧凭据 401）与 AC01.02 挑战 audience 双向隔离 |
| `identity/test_support_tables.py` | rev6 support_access 三表：列规格、O10 可空 grant FK、复合外键/CHECK、长值真实插入冒烟 |
| `identity/test_audit_logs.py` | rev7 后 LOG02 审计表迁移、P4 审批同事务写入与回滚隔离 |
| `identity/test_support_access.py` | 申请/待办/批准/撤销：L6 行锁同事务回滚、自批自然人 403、子集 422 details、If-Match CAS、P/M 门与 audience |
| `identity/test_support_sessions.py` | S 换会话/退出：三重绑定签发重验、主体同一性、TTL≤grant、读侧惰性 expired、仅自身退出、三 Cookie 互斥 |
| `identity/test_support_registry.py` | S 只读注册表：显式登记默认拒绝（403/404 双层）、resource_scope 行级过滤、脱敏键集、跨页游标 |
| `identity/test_support_acceptance.py` | 验收矩阵：AC03.03 S 面全链路（申请→双子集批准→换会话→scope/脱敏只读→退出）+ 失效族 + 自批/越子集/借换 + M/P/S 3×3 矩阵 |
| `identity/test_password_reset.py` | 密码重置：O 面防枚举 202 canonical 同形、TTL 30 分钟、L3 消费 409/410/404 分型、改密吊销跨租户 M/P 全会话、O 面节流 5 次后 429 |
| `identity/test_switch_tenant.py` | 切换租户：资格五分支统一 403、archived 拒、换上下文撤旧发新、restricted 降级、受限源不绕过目标闸、守卫零写入 |
| `identity/test_session_admin.py` | 会话列表与撤销：四键白名单不回 token、本人/授权管理员撤销、越租户 404 防枚举、重复撤销 401、CSRF/Origin 零写入 |
| `identity/test_p5_acceptance.py` | 验收矩阵：AC01.01 password reset（跨租户 M+P 吊销、S 连带惰性 expired、L3 分型）+ switch 全分支 + sessions 撤销五态（含撤己当前后重复 DELETE 401 分型） |
| `identity/test_mfa_step_up.py` | MFA step-up（DEC11 ②）：rev7 列规格与 INSERT 显式 0/1 回读、登录两路径赋值、switch 管理员闸固定文案（restricted 同形）、step-up 验码/节流 429/无绑定 403/守卫与 DTO/撤销与 CAS 分型、只升当前会话行 |
| `identity/test_mfa_step_up_acceptance.py` | 验收矩阵：DEC11 ② 全链路（闸 403 → step-up → 切管理员继承标记）+ 非管理员目标/管理员直登旁路 + 429/无绑定拒绝面 + L5 同账号跨会话共享节流预算 |
| `integration/identity/support_fixtures.py` | support 面共享登录夹具（`p_login`/`m_login`，评审记账 13b 收敛三文件重复实现） |
| `files/test_rev21_migration.py` | F20.01-A rev21 `files` 列/FK/CHECK/索引、权限/菜单 seed 与 downgrade/upgrade/check |
| `files/test_upload_intents.py` | 一次 intent/PUT：权限、CSRF、幂等轮换、类型/大小、私有权限、token 重放/过期和跨租户 |
| `files/test_upload_complete_scan.py` | complete hash、file-scan 租约/generation、clean/感染/重试、权限撤销与安全 File 读取 |
| `files/test_file_handoff.py` | F10.01-B 只消费 ready 同租户 File，scanning/rejected/跨租户拒绝 |
| `files/test_file_references.py` | F20.02-A Contact Import/Export 白名单引用、purpose 过滤与敏感存储字段缺席 |
| `files/test_file_delete_api.py` | F20.02-A 删除 precondition、状态/引用阻断、幂等重放、跨租户和失败 Job 重建 |
| `files/test_file_delete_worker.py` | file_delete 租约/generation、权限/版本/引用复验、存储错误与真实字节删除 |
| `files/test_file_retention.py` | F20.02-B1 到期成功 Export 选择、dry-run、批次排序、活动 Job 排除与 owner/Import 保护 |
| `files/test_file_retention_worker.py` | 系统 retention Job 的到期/所有权/Import/版本复验和真实字节删除 |
| `files/test_rev25_file_retention_migration.py` | rev25 文件保留索引升级、降级和 metadata 零漂移 |
| `files/test_private_file_downloads.py` | DEC16 purpose-aware File tickets、URL 字节/Range、权限/session/tenant/active-delete checks |
| `announcements/test_announcements_api.py` | F20.03-A 公告幂等草稿、组织范围、cursor、发布/编辑/停用 CAS 和租户隔离 |
| `announcements/test_rev26_announcements_migration.py` | rev26 公告/audience schema、权限菜单 seed 和 downgrade/upgrade/check |
| `dictionaries/test_dictionaries_api.py` | F20.03-B 固定类别、code 归一化、幂等创建、PATCH CAS、cursor 和租户隔离 |
| `dictionaries/test_rev27_dictionaries_migration.py` | rev27 字典 schema、唯一索引、权限菜单 seed 和 downgrade/upgrade/check |

## 必要流程

```bash
# 1) 起库并建专用 schema（根目录）
make up
docker compose -f infra/compose.yml exec mysql mysql -uroot -proot \
  -e "CREATE DATABASE IF NOT EXISTS wa_local_test"

# 2) 只跑 integration（schema 必须 *_test）
cd Service
DATABASE_URL=mysql+pymysql://root:root@127.0.0.1:3306/wa_local_test REQUIRE_MYSQL_TESTS=1 \
  uv run pytest -q tests/integration

# 3) 全量 + 覆盖率门禁（与 CI backend job 同口径）
DATABASE_URL=mysql+pymysql://root:root@127.0.0.1:3306/wa_local_test REQUIRE_MYSQL_TESTS=1 \
  uv run pytest -q --cov-report=json:coverage.json
uv run python scripts/check_coverage.py coverage.json

# 4) 契约变更后先重导出锁工件，再让 test_openapi_lock 复核
make export-contract   # 仓库根；或 cd Service && uv run python scripts/export_openapi.py
```

## 开发指导规范

- 连接目标 schema 必须以 `_test` 结尾；指向开发库 `wa_skeleton` 会 fail，而不是 skip——防止测试清库误删开发数据。
- `REQUIRE_MYSQL_TESTS=1` 表示"本环境必须有 MySQL"：缺 `DATABASE_URL` 即 fail（CI 用它强制执行）；本地不设该变量时 DB 用例 skip。
- CI 测试步骤不注入业务环境变量，避免业务配置经 pydantic-settings 泄漏进测试进程。
- 新领域建 `integration/<domain>/`，与 `unit/<domain>/` 同名；数据库语义（事务、FK、隔离）只能在这里验证。
- 改动 API 契约时同批执行：`make export-contract` → `pnpm --filter @wa/api-client run generate` → 确认 `git diff --exit-code packages/api-client/src/generated` 无漂移。
- 用例内只使用工厂或 SQL 构造的合成数据，不写入任何真实租户/联系人信息。

## 业务逻辑

- 会话级 `migrated` 跑 `alembic upgrade head` 并断言落表：集成测试验证的是迁移产物，不是 ORM 自建表。
- `clean_tables` 每用例前 TRUNCATE 27 张表（含种子）：审计表只清测试数据，不提供查询 API；种子（23 权限 / 1 平台角色 / 5 角色权限 / 4 菜单）会被清掉，需要种子的用例自行重建；清库在用例开始前发生，因 TRUNCATE 隐式提交、外层事务不回滚。
- `test_openapi_lock` 是前后端契约的闸门：后端改契约未重导锁工件、或前端未从锁工件重新生成，都在这里变红。
- `test_health` 保证健康检查在数据库故障时仍可应答，探针不因 DB 抖动误判进程死亡。
- `test_throttle_timing` 抹平"租户不存在/密码错误"的查询数差异，防止登录接口泄露账号或租户是否存在。
- `test_platform_acceptance` 落实首 P 经运维批准、公开接口不可自提升：bootstrap 只有 CLI 入口，验收在空租户库（tenants=0）上执行。

## 2026-10-12 测试时间卫生

身份测试统一通过 `identity/totp_helpers.py` 的安全区助手取 TOTP；错误码使用满足 DTO 长度但不含数字的 `INVALID_TOTP`，不再假定 `000000` 永远错误。到期时间以用例开始时固定的未来 UTC 值构造。step-up 回归同时断言成功提交清零与 CAS 失败保留共享计数。
