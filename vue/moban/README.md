# vue/moban/

## 目录作用

`vue/moban/` 是 H5 模板类前端的分组目录，收纳面向公开访客侧的模板应用；当前其下仅有 `vuedemo/`（`@wa/vuedemo`，开发端口 5175）。目录自身不是 npm 包，无 `package.json` 与构建配置，只作 workspace 分组（根 `pnpm-workspace.yaml` 以 `vue/**` 收录成员）。管理端 `vue/admin/` 与代理端 `vue/daili/` 不在本组。

## 文件列表与功能

| 文件/子目录 | 功能 |
| --- | --- |
| `vuedemo/` | 公开 H5 模板演示应用 `@wa/vuedemo`，端口 5175，细节见 `vue/moban/vuedemo/README.md` |

## 必要流程

在仓库根执行（pnpm 版本由根 `packageManager` 单源锁定）：

```bash
pnpm install --frozen-lockfile
pnpm --filter @wa/vuedemo dev       # http://127.0.0.1:5175
pnpm -r run lint
pnpm -r run typecheck
pnpm -r run test
pnpm -r run build
```

后端 OpenAPI 锁工件变更后必须再生成并核对无漂移：

```bash
pnpm --filter @wa/api-client run generate
git diff --exit-code packages/api-client/src/generated
```

## 开发指导规范

- 模板应用服务公开访客面，不承载管理端或代理端的权限界面；管理能力进 `vue/admin/`，代理能力进 `vue/daili/`。
- 新增模板应用放本目录，包名用 `@wa/` 前缀，成员由根 `pnpm-workspace.yaml` 的 `vue/**` 匹配覆盖。
- 共享组件、领域逻辑与后端传输分别进 `packages/ui/`、`packages/features/`、`packages/api-client/`，模板内不复制实现。
- `packages/api-client/src/generated/` 禁止手改，只能经 `generate` 再生成。
- 与另两端保持同一技术栈：Vue 3 + TS + NaiveUI + UnoCSS + Pinia；pnpm 版本只由根 `packageManager` 驱动。

## 业务逻辑

分组目录本身没有业务逻辑；其下 `vuedemo/` 目前只是骨架外壳（登录占位 + 工作台占位），真实公开站点能力尚未实施。公开面走受限公开 API 与访客/公开身份，接口字段以 `docs/api/API-CONTRACT.md` §2 公共 DTO 白名单为准，模板内不得臆造字段或提前实现未批准能力。
