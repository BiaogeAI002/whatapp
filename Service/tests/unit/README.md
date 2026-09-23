# Service/tests/unit/

## 目录作用

无数据库的快速测试层，覆盖纯规则、fail-closed 分支、错误封套契约与源码结构合同。用例不连 MySQL，可在未起库环境全绿（`--no-cov` 快跑），与 `integration/` 按领域同名分层，避免把所有测试堆回 `Service/tests/` 根目录。目录按领域分四组：`core/`、`contracts/`、`identity/`、`migrations/`。

## 文件列表与功能

| 文件 | 功能 |
| --- | --- |
| `core/test_config.py` | Settings 校验：生产缺签名密钥/数据库 URL/活动 MFA 密钥即拒、开发密钥环境隔离、未知 env 拒绝、MFA 轮换脚本入口存在 |
| `core/test_core_branches.py` | 无外部服务的 fail-closed 分支：非法密钥构造拒、UUID BINARY 转换、DB 会话工厂缓存与缺 URL 失败、生产不装开发 CORS |
| `core/test_coverage_gate.py` | line 与 branch 覆盖率门槛独立判定：任一不足单独致红，不能互相挽救 |
| `core/test_request_id.py` | request_id 上下文往返、JSON formatter 注入、日志配置幂等 |
| `contracts/test_envelope_shape.py` | 错误体 `{"error":{...},"trace_id"}` 形状，且 `trace_id` 等于 `X-Request-ID` 头 |
| `contracts/test_envelope_consistency.py` | 异常处理器与 ErrorEnvelope schema 对齐、语义码集合锁定、不回显秘密字段 |
| `contracts/test_schemas.py` | 契约 DTO 默认值与枚举：Envelope/Page/VersionInfo/HealthStatus/幂等头/enrollment 能力二选一 |
| `identity/test_identity_api_unit.py` | M 面传输守卫与响应分支（CSRF/Origin/错误映射），不连库 |
| `identity/test_identity_security.py` | 安全原语：密码哈希可逆校验、TOTP 六码、令牌哈希、CSRF 会话绑定 |
| `identity/test_identity_service_unit.py` | 身份服务事务不变量（挑战消费/失败计数原子判定），以会话桩免连库 |
| `identity/test_platform_service.py` | 平台认证服务：P 恒返登录挑战（必 MFA）、audience 不可互换 |
| `identity/test_mfa_secrets.py` | MFA 信封：库内只存密文、AES-GCM 可解、密钥 ID 轮换与 AAD 绑定 |
| `identity/test_structure_contract.py` | 源根与领域文件骨架稳定：改目录结构先过此合同 |
| `migrations/test_migration_guards.py` | 迁移预检：在 MySQL 隐式提交 DDL 前拦截有损变更（unsigned 溢出、明文 MFA、JSON/FK 预检），桩住 `op` 不连库 |

## 必要流程

```bash
# 无库快跑全部 unit
cd Service && uv run pytest -q --no-cov tests/unit

# 单文件/单用例快速验证
uv run pytest -q --no-cov tests/unit/core/test_coverage_gate.py
uv run pytest -q --no-cov tests/unit/migrations/test_migration_guards.py -k overflow

# 计入覆盖率门禁的全量口径（需 *_test MySQL，unit 一并被执行）
DATABASE_URL=mysql+pymysql://root:root@127.0.0.1:3306/wa_local_test REQUIRE_MYSQL_TESTS=1 \
  uv run pytest -q --cov-report=json:coverage.json
uv run python scripts/check_coverage.py coverage.json

uv run ruff check tests
```

## 开发指导规范

- unit 不要求 `DATABASE_URL`；任何依赖数据库语义（事务、FK、隔离级别）的断言必须放 `integration/`，不得在 unit 里伪造一个"像真的"数据库。
- 桩（stub session、桩 `op`）只替外部边界，不改写被测规则本身——否则测的是桩的行为。
- `test_structure_contract` 锁定 `Service/` 源根与领域文件骨架：调整目录前先改该测试与 `docs/architecture/PROJECT-STRUCTURE.md`，两者同批落地。
- 新领域建 `unit/<domain>/`，与 `integration/<domain>/` 同名；测试命名描述行为（在什么条件下发生什么），不复述实现。
- 覆盖率统计口径由 `pyproject.toml` 的 `--cov=app --cov-branch` 决定，unit 单跑可加 `--no-cov` 提速，但提交前须过完整门禁。

## 业务逻辑

- `test_coverage_gate` 证明 line 与 branch 两道门槛独立：branch 70% 时即便 line 95% 也必须失败——历史上 backend job 曾只挂 branch，此用例防门禁被合并口径绕过。
- `test_migration_guards` 加载真实迁移文件并桩住 `op`：rev3 升级前须拦下负计数、非法 JSON、跨租户组织、明文 MFA；降级前须拦下超出有符号 INT 上限的计数——因为 MySQL DDL 隐式提交，失败若发生在第一条 DDL 之后就无法回滚。
- envelope 系列锁定对外错误契约：语义码集合、`trace_id` 与请求头一致、校验失败不回显原始输入中的秘密。
- config 系列锁定 fail-closed：生产环境缺签名密钥、缺数据库 URL、缺活动 MFA 加密密钥都在启动期拒绝，不留默认弱值。
- `test_mfa_secrets` 覆盖密钥轮换语义：轮换期间旧 key 仍可解密，密文带版本化 key ID，AAD 绑定主体防止密文挪用。
