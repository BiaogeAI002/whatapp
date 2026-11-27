# 测试并行（xdist）前置勘测清单（2026-11-27）

**性质**：只读静态分析的汇总，本文件不是实现，也不代表任何测试已通过。
**基线**：`main@0666ae0`（2026-11-27）。文中每条断言都附可复现命令与当时的核实人。
**署名**：由测试QA2 汇总落盘；核心结论分别由 测试QA、后端BE、测试QA2 独立核实，逐条标明来源，未署名结论不得引用。

## 0. 结论摘要

1. **三个夹具的实现一行都不用改**（**仅在 xdist 范围内**）：`db_engine` / `migrated` / `clean_tables` 的唯一入口 `_url()` 是**调用时**读 `DATABASE_URL`，`Settings()` 也没有缓存。**限定**：xdist 不改它们；`clean_tables` 的清表名单另有一笔独立修复（`939ece3`，落地 `main@2f2dc8f`：静态 74 张名单改为按 `information_schema` 动态清 83 张），不在这句话里，也不因本节而免做。
2. 但**必须改写环境变量**，不能只在 `_url()` 里拼后缀：`Service/migrations/env.py:15` 会用 `Settings().database_url` 覆盖 conftest 传进去的 `sqlalchemy.url`；只在 `_url()` 里改会让 alembic 打到共享库，而 `db.session()` 仍绑 base 库——两个引擎指向两个不同的库，等于把要关的隐患做成常态。
3. 改动集中在 conftest 的四个新增点：`pytest_configure`（派生库名 + 建库 + 自检）、`pytest_unconfigure`（清理）、module 级 autouse 条件重置、守卫断言。约 10–15 行。
4. 不带 `-n` 时**行为必须逐字节不变**：`pytest_configure` 检测不到 `PYTEST_XDIST_WORKER` 就原样返回、不改任何环境。

## 1. 已核实的事实（绑 `main@0666ae0`）

| # | 断言 | 核实命令 / 位置 | 来源 |
|---|---|---|---|
| 1 | `Service/tests` 下现有 `def pytest_*` hook 为 **0** | `git grep -n 'def pytest_' main -- Service/tests` 无输出 | 测试QA |
| 2 | `_url()` 在**调用时**读 `os.environ["DATABASE_URL"]`，并强制库名以 `_test` 结尾 | `Service/tests/conftest.py:102-117` | 测试QA |
| 3 | `Settings` **没有缓存**（无 `lru_cache`、无模块级单例），每次 `Settings()` 重读环境 | `Service/app/core/config.py:15-16`；四处调用都是函数内实例化，`app/db.py:31` 在 `session()` 内 | 后端BE |
| 4 | `app/db.py` 的 `_engine`/`_session_factory` 是进程级惰性单例，**无 reset 入口** | `grep -n 'reset' Service/app/db.py` 无命中 | 后端BE |
| 5 | `migrations/env.py:15` 用 `Settings().database_url` 覆盖 `cfg` 的 `sqlalchemy.url` | `Service/migrations/env.py:12-15` 与 `Service/tests/conftest.py:133` | 测试QA2 |
| 6 | 换库用例与缓存 session **无交集** | 见第 2 节计数 | 测试QA2 独立复现 |

第 5 条是整份清单的关键：它决定了派生必须发生在**环境变量**上，而不是在 `_url()` 的返回值上。

**被否决的写法及理由**（写在这里，防止后来的人按旧版改）：只在 `_url()` 里拼 worker 后缀。后果是三处三个库——夹具连 worker 库、`db.session()` 连 base 库、Alembic 迁移按 `env.py:15` 的覆盖打到 **base 库**。这比不改更糟，因为它把要消除的缓存隐患固化成常态。

**`.env` 优先级的注记**：`Settings` 的 `SettingsConfigDict(env_file=".env", extra="ignore")` 中，**进程环境变量优先级高于 `.env` 文件**，所以 hook 里改 `DATABASE_URL` 不会被 `Service/.env` 盖掉；即便有人把 `DATABASE_URL` 写进 `.env`，`_url()` 与 `Settings()` 也都读同一份环境，不冲突。这条写在这里，是为了免得后来的人看到 `.env` 就怀疑方案不成立。

## 2. 计数口径（三个分母，不要混成一个数）

绑 `main@0666ae0`，`LC_ALL=C` 下用 `comm -12` 求交集：

```
git grep -l "DATABASE_URL" main -- Service/tests                                  → 45
git grep -l -E "CREATE DATABASE|create_database" main -- Service/tests            → 37
git grep -l "from app.db import session\|app\.db\.session\|db\.session()" main -- Service/tests → 37
两份前者与后者的交集                                                            → 0
```

**但这三个数没有限定扩展名**。只算 Python 文件时：

- 引用 `DATABASE_URL`：**42 个 `.py`**（另 3 个 README 提及：`Service/tests/README.md`、`integration/README.md`、`unit/README.md`）
- 自建库：**35 个 `.py`**（另 2 个 README）
- 用缓存 session：**37 个 `.py`**（无 README）
- **交集 0，两种口径下都成立**（交集里全是 `.py`）

交接时写「42 个测试文件（另有 3 个 README 提及）/ 35 个自建库 / 37 个用缓存 session，交集 0」。

**交集的含义**：换库的那批全部自己 `create_engine` 并在 `finally` 里 `dispose`，没有一条走 `app.db.session()` 的进程级缓存。所以「缓存指向已删库」在当前用例集里是**结构性隐患、没有触发路径**；xdist 改变 module 在 worker 内的排列后，命中概率上升，因此仍要加条件重置与守卫断言，但不该为它单独开一笔产品代码改动。

## 3. 改动清单

**不动**（仅在 xdist 范围内）：`db_engine` / `migrated` / `clean_tables` 的实现；`_url()` 一行不改。**限定**：`clean_tables` 的清表名单另有一笔独立修复（`939ece3` → `main@2f2dc8f`，见 §0 第 1 条），本节不为它背书，也不因其存在而可以跳过。

**新增（全部在测试侧）**：

1. `pytest_configure`
   - `worker = os.environ.get("PYTEST_XDIST_WORKER")`；为空 → **立即返回，不改任何环境**（串行零变化的前提）。
   - 派生库名：`<base>_g<会话令牌>_w<worker>_test`。会话令牌每次运行随机生成（防两个会话撞库，`gw0..gwN` 是固定名）。**必须以 `_test` 结尾**，否则 `_url()` 的硬校验会 fail。
   - 用去掉 database 的 server 级连接执行建库（与现有迁移用例同一权限模型）。
   - **自检**：派生后断言 `Settings().database_url` 等于新值，不等就在配置阶段失败——防止将来有人更早触发缓存，把它变成某条用例的随机失败。
2. `pytest_unconfigure`：按全名清理本次派生的 worker 库。
3. module 级 autouse 条件重置（只碰测试）：进 fixture 时比对「`db._session_factory` 绑的 URL」与 `Settings().database_url`，一致则**什么都不做**（现有 37 个模块全部如此），不一致才清。
4. 守卫断言：复用同一个比对函数，把「缓存 URL ≠ 当前配置」变成显式失败。

**依赖**：`pytest-xdist` 需要进 dev 依赖；`addopts` 与 CI 命令的 `-n` 单独一笔，不与夹具改动混。

## 4. 三条硬约束

1. **串行不许变**：没有 `PYTEST_XDIST_WORKER` 时，`pytest_configure` 原样返回；proof 是串行 contracts 的**用例数与耗时**两项都不退化。
2. **派生名以 `_test` 结尾**：`Service/tests/conftest.py:116` 的 `endswith("_test")` 是硬校验。
3. **建库与清理成对，但硬杀会漏**：`pytest_unconfigure` 在被强杀时不会执行，一次硬杀会漏 **N 个**库（串行时只漏 1 个）。盘点不能用前缀猜，按 `_g<令牌>_w<worker>_test` 的令牌段识别；库计数以 `information_schema.PROCESSLIST` 的 DB 列判占用。

## 5. 验证方式（proof）

- 改前/改后各跑一次 `tests/integration/contracts`（`REQUIRE_MYSQL_TESTS=1`，专库唯一后缀，跑完 DROP）：**报 `passed` 数与总耗时两项**。条数相同而耗时明显上升，说明条件重置退化成每例重建，判不通过。
- 开 `-n 2` 时用 `/usr/bin/time -v` 取 `Maximum resident set size` 再决定 `-n`，不默认 `-n 4`。
- 出现「连不上库 / 库不存在」优先怀疑进程级缓存，而不是新写的夹具。

## 6. 未核实（not_run）

- 单个 integration worker 的内存峰值：**not_run**（未在 `-n` 下实测）。
- `-n 2` 下的实际耗时与稳定性：**not_run**。
- `app/db.py` 加 `reset_engine()` 的长期方案：未排期，需 QA + Arch 双签，不阻塞本清单。

## 7. 来源说明

本文件汇总了三方核实结果；`plan/xdist-preflight.md`（仓库外、私有底稿）不是本文件的依据来源，其中与本文冲突处以本文为准。文中每条断言都可按第 1 节的命令在 `0666ae0` 上复现。
