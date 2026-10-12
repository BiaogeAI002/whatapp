# Service/

## 目录作用

WhatsApp 管理平台的 FastAPI 后端根目录（模块化单体）：应用源码、Alembic 数据库迁移、OpenAPI 锁定工件与后端测试全部收敛于此。仓库只承认这一套后端根，不再新增第二后端（`docs/architecture/PROJECT-STRUCTURE.md` §1）。依赖由 uv 锁定管理，本地全绿判定与 CI 对齐。

## 文件列表与功能

| 文件 | 功能 |
| --- | --- |
| `pyproject.toml` | 项目 `wa-service` 元数据与依赖（fastapi/sqlalchemy/alembic/pymysql/cryptography/argon2-cffi/pyotp/pydantic-settings）；pytest 覆盖率（行+分支）、ruff（行宽 100、排除 `migrations`）、mypy 配置 |
| `uv.lock` | 依赖锁定文件，`uv sync --locked` 按此安装 |
| `alembic.ini` | Alembic 配置，`script_location = migrations`；迁移库地址运行时由 `Settings.database_url` 注入 |
| `app/` | 应用包，见其 README |
| `contracts/openapi.lock.json` | 运行时 OpenAPI 导出的锁定工件，前端 TS 类型生成的唯一来源 |
| `migrations/` | Alembic `env.py`、模板与 `versions/`：`91fc1cc2c8c1` baseline → `8aac98ab750a` 身份基表 → `4f3a2c91d6e8` 契约对齐 → `9a5b6d3019aa` 登录失败计数表 → `e8c94ded1db7` 资源授权/作业 → `9aa6e72e7174` 支持访问 → `1d2c12068b6a` 会话 MFA 标记，共 7 个修订 |
| `scripts/` | `export_openapi.py` 契约重导出；`check_coverage.py`/`coverage_gate.py` 行与分支各 ≥80% 独立门禁；`rotate_mfa_secrets.py` MFA 信封轮换；`bootstrap_platform_admin.py` 平台管理员一次性初始化 |
| `tests/` | `unit/`（不连库）与 `integration/`（真实 MySQL `_test` 库）分层测试；`conftest.py` 提供会话级迁移、逐用例清库与合成数据工厂 |
| `.venv/`、`.coverage`、`.mypy_cache/`、`.pytest_cache/`、`.ruff_cache/` | 本地工具产物，非交付内容 |

## 必要流程

```bash
make up                # 仓库根：启动本地 MySQL 8.4（infra/compose.yml，root/root）
cd Service
uv sync --locked
uv run pytest          # 无 DATABASE_URL 时集成用例自动跳过，不算验证通过
uv run ruff check app tests scripts
uv run mypy app
# 集成测试与迁移：schema 必须以 _test 结尾，不满足直接 fail
DATABASE_URL='mysql+pymysql://root:root@127.0.0.1:3306/wa_local_test' REQUIRE_MYSQL_TESTS=1 uv run pytest -q --no-cov
DATABASE_URL='mysql+pymysql://root:root@127.0.0.1:3306/wa_local_test' uv run alembic upgrade head
uv run python scripts/export_openapi.py        # 路由/DTO 变更后重导出（或仓库根 make export-contract）
uv run python scripts/check_coverage.py coverage.json   # 行、分支各自 ≥80%
# 仓库根一键对齐 CI：make check
```

## 开发指导规范

- 后端只在此根下生长；新领域的目录结构、facade 与准入检查遵循 `docs/architecture/PROJECT-STRUCTURE.md` §2/§5。
- 依赖变更先改 `pyproject.toml` 再 `uv sync` 更新 `uv.lock`，不手改锁文件。
- 迁移版本只增不改已发布脚本；`migrations/env.py` 必须 import 新领域的 models 注册进 `Base.metadata`，否则 autogenerate 会误报删表。
- `contracts/openapi.lock.json` 只由 `scripts/export_openapi.py` 生成；契约变更后同批执行 `pnpm --filter @wa/api-client run generate`，并确认 `git diff --exit-code packages/api-client/src/generated` 无漂移。
- 集成测试只允许连接 `_test` 后缀 schema；CI 在独立步骤注入 `REQUIRE_MYSQL_TESTS=1`，本地跳过的集成用例不得当作已验证。

## 业务逻辑

- 当前承载 T01 骨架与 T02 身份：租户 M 面（`/api/v1/auth`）与平台 P 面（`/api/v1/platform-auth`）的登录、MFA 绑定、会话签发与登录失败节流，业务实现见 `app/modules/identity/README.md`。
- 覆盖门槛为行、分支各自 ≥80%（`scripts/coverage_gate.py` 独立判定，不接受合并均值）。
- 运行端口 127.0.0.1:8100、本地 MySQL 8.4 由仓库根 `Makefile` 与 `infra/compose.yml` 约定；生产启动缺 `secret_key`/`database_url`/MFA 密钥时 `Settings` 直接拒绝启动（见 `app/core/README.md`）。
