# Service/app/

## 目录作用

FastAPI 应用包：应用工厂、数据库会话基建，以及按层划分的 `core/`（横切设施）、`contracts/`（全局契约）、`modules/`（业务领域）。`integrations/` 与 `workers/` 当前只有占位 `__init__.py`，属拟建目录（上游适配与后台任务尚未实现）。所有 HTTP 路由经 `create_app` 统一装配，并挂上统一异常封套与 request_id 追溯中间件。

## 文件列表与功能

| 文件 | 功能 |
| --- | --- |
| `__init__.py` | 包标记（空） |
| `main.py` | 应用工厂 `create_app`：装配 Settings、JSON 日志、异常封套 handler、`X-Request-ID` 中间件（合法 UUID 复用入参、否则新生成；响应回写同名头；请求结束回滚 contextvar）、非生产 CORS 放开；挂载 contracts 路由与 identity 的 M/P 两组路由（同在 `/api/v1` 前缀） |
| `db.py` | SQLAlchemy `Base` 声明基类（Alembic 以 `Base.metadata` 生成迁移）、`make_engine`（`pool_pre_ping` 抗 MySQL 断连）、`make_session_factory`（`expire_on_commit=False`、`autoflush=False`，提交后仍可读对象用于序列化）、惰性单例 `session()`（缺 `DATABASE_URL` 即抛 RuntimeError） |
| `core/` | 横切设施，见其 README |
| `contracts/` | 全局契约 DTO 与 health/version 路由，见其 README |
| `modules/` | 业务领域模块，见其 README |
| `integrations/` | 拟建：外部上游（WAHA/Evolution/Baileys 等）适配层，当前仅空 `__init__.py`，获批前不填实现 |
| `workers/` | 拟建：后台任务与作业执行，当前仅空 `__init__.py`，获批前不填实现 |

## 必要流程

```bash
cd Service
uv run uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8100   # 或仓库根 make dev-backend
uv run pytest --no-cov tests/integration/contracts    # 应用工厂、health/version、锁工件一致性
uv run ruff check app && uv run mypy app
# db.session() 与集成测试的前置：真实 MySQL 迁移到 head
DATABASE_URL='mysql+pymysql://root:root@127.0.0.1:3306/wa_local_test' uv run alembic upgrade head
DATABASE_URL='mysql+pymysql://root:root@127.0.0.1:3306/wa_local_test' REQUIRE_MYSQL_TESTS=1 \
  uv run pytest -q --no-cov tests/integration/identity
```

## 开发指导规范

- 分层落位（PROJECT-STRUCTURE §2）：HTTP/Cookie/Origin/CSRF 在 `modules/<domain>/api.py`，DTO 在 `schemas.py`，表定义在 `models.py`，带租户约束的读在 `repository.py`，事务用例在 `services/<use_case>.py`，`service.py` 只做稳定 facade。
- 新业务路由不得写进 `contracts/routes.py`；新领域模块须在 `main.py` 显式 `include_router` 并同步重导出契约。
- `db.session()` 每次返回新会话；提交与回滚边界由各用例自行持有 `with` 块，`db.py` 不隐藏事务策略。
- `integrations/`、`workers/` 在对应范围获批前不写实现（硬性工作边界：未批准不实现产品代码）。

## 业务逻辑

- 每个请求分配 `trace_id`（与响应头 `X-Request-ID`、日志 `request_id` 字段同源），客户端出示 trace_id 即可在日志定位同一请求。
- 一切错误（含未捕获异常）都经 `core/errors.py` 转成 `{error:{code,message,details}, trace_id}` 封套；未捕获异常对外只回 `INTERNAL`，堆栈只进服务端日志。
- 生产环境才给会话 Cookie 打 `secure`；CORS 全开仅限非生产环境，生产由部署网关决定。
- M 面与 P 面同挂 `/api/v1`，但 Cookie（`wa_session` / `wa_platform_session`）与 challenge audience 各自独立、互不识别（见 `modules/identity/README.md`）。
