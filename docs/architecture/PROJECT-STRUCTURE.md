# 项目目录与依赖规则

版本：1.0。日期：2026-09-21。状态：T01/T02-P1 后的工程目录基线；新增领域必须遵守本文件。

## 1. 顶层目录

| 路径 | 职责 | 约束 |
| --- | --- | --- |
| `Service/` | FastAPI 模块化单体、迁移、后端测试 | 不再新增第二套后端根目录 |
| `vue/admin/` | 平台/管理端外壳与后续 P/M 管理界面 | 页面按 `features/<domain>` 组织 |
| `vue/daili/` | 代理端外壳 | 不复制后端权限规则 |
| `vue/moban/vuedemo/` | 公开模板演示外壳 | 真实公开站点能力仍按 T08/T09 实施 |
| `packages/api-client/` | OpenAPI 生成类型与传输客户端 | 生成文件只由 lock 工件产生 |
| `packages/features/` | 多前端真正共享的领域逻辑 | 不放应用路由、页面和角色特例 |
| `packages/ui/` | 无业务权限含义的共享 UI | 不直接调用 API |
| `infra/` | 本地开发基础设施 | 测试库必须使用 `_test` 后缀 |
| `docs/` | 产品、架构、契约、验收和计划 | 行为变化同步 traceability |
| `展示/`、根 README | 原始参考证据 | 只读，不作为可执行工程说明 |
| `tooling/` | 开发协作工具 | 不与产品运行时代码互相依赖 |

## 2. 后端领域结构

```text
Service/app/modules/<domain>/
  api.py
  schemas.py
  models.py
  repository.py              # 仅在有跨用例复用的数据访问时创建
  service.py                 # 稳定公开 facade
  services/
    common.py
    <use_case>.py
```

- `api.py` 只负责 HTTP、Cookie/Origin/CSRF 和响应封套，不写领域 SQL。
- `schemas.py` 只定义请求/响应 DTO。
- `models.py` 只定义 SQLAlchemy metadata 和数据库约束。
- `repository.py` 负责可复用且带租户约束的读取/视图组装。
- `services/*.py` 按用例拆分事务；不得跨领域直接查询其他领域私有表。
- `service.py` 只导出稳定公共接口，不承载新的业务实现。
- 单一实现文件超过 300 行或包含三个以上独立用例时必须拆分；facade 不超过 120 行。

当前 identity 分为 authentication、sessions、enrollment、rotation、throttle、platform_auth、platform_admin，公共异常/时钟/keyring 放在 common。

## 3. 后端测试结构

```text
Service/tests/
  conftest.py
  unit/
    core/
    contracts/
    identity/
    migrations/
  integration/
    contracts/
    identity/
```

- unit 不要求数据库，覆盖纯规则、fail-closed 分支和结构合同。
- integration/identity 必须使用真实 MySQL `_test` schema，覆盖迁移、事务、FK 和 HTTP 闭环。
- integration/contracts 覆盖应用工厂、health/version 和运行时 OpenAPI。
- 新领域的 unit/integration 测试与领域同名，不把所有测试继续堆回根目录。

## 4. 前端应用结构

```text
src/
  app/
    router/
    layout/
  features/
    <domain>/
      api/
      components/
      composables/
      views/
  App.vue
  main.ts
```

- `app/` 仅放应用装配、路由和全局布局。
- 页面与业务交互进入 `features/<domain>`。
- 只有两端以上完全一致且无角色特例的逻辑才移入 `packages/features`。
- generated API 类型不手改；应用通过 `packages/api-client` 访问后端。

## 5. 新领域准入检查

1. 已有批准的 F/WF/SM/API/AC/T 范围。
2. 领域目录和公开 service 接口写入实施计划。
3. 先失败测试，再写实现；数据库语义必须有 integration 测试。
4. OpenAPI、生成客户端、traceability 与行为同批更新。
5. Ruff、mypy、后端全套、前端 lint/typecheck/test/build 和独立 line/branch 80% 门禁通过后才标 done。
