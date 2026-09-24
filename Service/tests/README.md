# Service/tests/

## 目录作用

后端 pytest 测试根目录（`Service/pyproject.toml` 的 `testpaths = ["tests"]`）。`conftest.py` 提供真实 MySQL 会话引擎、会话级 Alembic 迁移、逐用例清库与合成数据工厂；`unit/` 承担无库规则与结构合同，`integration/` 承担真实 MySQL 事务/FK 与 HTTP 闭环。本目录是 `make check-db` 与 CI backend job 的共同判定对象，同时锁定错误封套、OpenAPI 锁工件与身份安全原语。

## 文件列表与功能

| 文件 | 功能 |
| --- | --- |
| `conftest.py` | 共享夹具：`_url` 强制 `*_test` schema、`db_engine`/`migrated`/`clean_tables`、`make_tenant`/`make_user`/`make_organization`/`make_membership`/`make_support_request`/`make_support_grant` 合成工厂、`mfa_test_settings`/`mfa_keyring`、`client` 应用测试客户端、`fresh_tables` 自管表基类 |
| `unit/` | 无数据库测试层（core / contracts / identity / migrations 四组），详见 `unit/README.md` |
| `integration/` | 真实 MySQL 与 HTTP 闭环（contracts / identity 两组），详见 `integration/README.md` |

## 必要流程

```bash
# 无库快跑：依赖 MySQL 的用例自动 skip（未起库时的最低口径）
cd Service && uv run pytest -q --no-cov tests/unit

# 全量 + 真实 MySQL（schema 必须以 _test 结尾）
DATABASE_URL=mysql+pymysql://root:root@127.0.0.1:3306/wa_local_test REQUIRE_MYSQL_TESTS=1 \
  uv run pytest -q --cov-report=json:coverage.json
uv run python scripts/check_coverage.py coverage.json   # line/branch 各 ≥80 独立判定
uv run ruff check app tests scripts && uv run mypy app

# 仓库根一键：schema 断言 + 迁移 up/down/up + pytest + 覆盖率 + 静态检查
export DATABASE_URL=mysql+pymysql://root:root@127.0.0.1:3306/wa_local_test && make check-db
```

先 `make up` 起 MySQL（见 `infra/README.md`），并创建专用测试 schema：
`docker compose -f infra/compose.yml exec mysql mysql -uroot -proot -e "CREATE DATABASE IF NOT EXISTS wa_local_test"`。

## 开发指导规范

- `DATABASE_URL` 必须指向 `*_test` 后缀 schema；指向开发库（如 `wa_skeleton`）会被 `_url()` 与 `make check-db` 双重判失败，而不是跳过。
- `REQUIRE_MYSQL_TESTS=1` 时缺少 `DATABASE_URL` 直接 fail（CI 独立集成步骤的语义）；未设置时 DB 用例 skip，本地可无库跑 unit。
- CI 测试步骤不注入业务环境变量：业务 env 会经 pydantic-settings 泄漏进测试进程，破坏用例隔离。
- 工厂收到未知列名当场 `TypeError`：拼错列名不得被静默丢弃，否则用例会在下游以费解方式失败甚至反向通过。
- 新领域测试进 `unit/<domain>/` 与 `integration/<domain>/`，与领域同名，不继续堆回根目录。
- 数据库语义必须有 integration 用例；先写失败测试再补实现（新领域准入，见 `docs/architecture/PROJECT-STRUCTURE.md` §5）。

## 业务逻辑

- `migrated` 夹具会话级跑一次 `alembic upgrade head`，并断言 `auth_sessions`/`permissions` 已落表：用迁移验证模型，不用 `create_all`。
- `clean_tables` 在每个用例开始前于 `SET FOREIGN_KEY_CHECKS=0` 下 TRUNCATE 25 张业务表（与迁移 head 一致，含种子表）；TRUNCATE 属 DDL 隐式提交，外层事务不提供回滚，残留数据由下一个用例开头清掉。
- 种子数据（23 权限 / 1 平台角色 / 5 角色权限 / 4 菜单）清库时一并删除，需要种子的用例经工厂或 SQL 自行重建。
- 覆盖率门禁 line 与 branch 分别 ≥80%，由 `scripts/check_coverage.py` 独立判定，任一不足即失败。
- `mfa_test_settings` 注入一次性测试密钥 `test-v1`，生产加密密钥不进入测试进程。
