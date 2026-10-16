# Service/app/modules/

## 目录作用

业务领域模块根目录：每个领域一个子包，按 `api.py`（HTTP）、`schemas.py`（DTO）、`models.py`（表定义）、`repository.py`（带租户约束的读）、`service.py`（稳定 facade）、`services/<use_case>.py`（事务用例）落位。当前只有 `identity`（身份与租户）一个领域落地；其余领域在获批前不建空壳。

## 文件列表与功能

| 文件 | 功能 |
| --- | --- |
| `__init__.py` | 包标记（空） |
| `identity/` | 身份与租户领域：M 面/P 面认证、会话、MFA 绑定、登录节流、G/T 身份表，见其 README |

## 必要流程

```bash
cd Service
uv run pytest --no-cov tests/unit/identity                 # 纯规则与结构合同，不连库
uv run pytest --no-cov tests/unit/identity/test_structure_contract.py   # 目录结构合同
DATABASE_URL='mysql+pymysql://root:root@127.0.0.1:3306/wa_local_test' REQUIRE_MYSQL_TESTS=1 \
  uv run pytest -q --no-cov tests/integration/identity     # 真实 MySQL 迁移/事务/HTTP 闭环
uv run ruff check app/modules && uv run mypy app
```

## 开发指导规范

- 新领域准入（PROJECT-STRUCTURE §5）：先有获批的 F/WF/SM/API/AC/T 范围 → 目录结构与公开 facade 写入实施计划 → 先失败测试再实现、数据库语义必须有 integration 测试 → OpenAPI/生成客户端/traceability 同批更新 → ruff、mypy、前后端全套与行/分支双 80% 门禁全绿后才标 done。
- `api.py` 只做 HTTP、Cookie/Origin/CSRF 与响应封套，不写领域 SQL；`models.py` 只做表定义与数据库约束；`repository.py` 只做带租户约束的复用读；用例事务进 `services/`。
- `service.py` 只导出稳定公共接口、不承载新实现、不超过 120 行；单一实现文件超过 300 行或含 3 个以上独立用例必须拆分。
- 不跨领域直接查询其他领域私有表；不凭用户传入的 `tenant_id` 构造上下文（ARCHITECTURE §2 模块合同）。
- 不为小模块强制建满全部空层，按需生长。

## 业务逻辑

- 模块合同（ARCHITECTURE §2）：identity/tenancy 负责身份、会话、租户状态，输入会话凭证、输出参与者上下文；越界项是“不凭用户传入 tenant_id 建上下文”。
- 三种会话边界彼此独立：M 绑定租户；P 依 platform 五表、不依赖任何租户存在；S 支持会话已有独立 Cookie、Origin/CSRF 守卫和注册表只读基础路由，完整前端接入与全部资源范围验收仍待后续。管理端与代理端共用业务模块，不复制权限规则。
- 状态迁移一律经领域服务校验“当前状态 + 事件 + 权限 + 预期版本”，未列出的命令迁移返回 `STATE_CONFLICT`/409（`docs/architecture/STATES.md` 通用规则）。
