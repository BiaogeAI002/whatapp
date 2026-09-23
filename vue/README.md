# vue/

## 目录作用

本目录收纳 WhatsApp 管理平台的三个 Vue 3 前端应用：`admin/` 是管理端（开发端口 5173，M/P 管理面）、`daili/` 是代理端（5174，代理面）、`moban/vuedemo/` 是公开 H5 模板演示（5175，访客面）。三端同栈（Vue 3 + TypeScript + Vite + NaiveUI + UnoCSS + Pinia），均以 pnpm workspace 成员依赖 `packages/` 三包。目录自身不是 npm 包，无 `package.json`，只作应用分组；应用内统一按 `src/app`（装配）与 `src/features/<domain>`（页面）分层。

## 文件列表与功能

| 文件/子目录 | 功能 |
| --- | --- |
| `admin/` | 管理端应用 `@wa/admin`，端口 5173，承载平台/租户管理界面 |
| `daili/` | 代理端应用 `@wa/daili`，端口 5174，承载代理商运营界面 |
| `moban/` | H5 模板类应用分组，自身无构建配置 |
| `moban/vuedemo/` | 公开模板演示应用 `@wa/vuedemo`，端口 5175 |

## 必要流程

在仓库根执行（pnpm 版本由根 `package.json` 的 `packageManager` 单源锁定为 10.29.2）：

```bash
pnpm install --frozen-lockfile
pnpm --filter @wa/admin dev        # http://127.0.0.1:5173
pnpm --filter @wa/daili dev        # http://127.0.0.1:5174
pnpm --filter @wa/vuedemo dev      # http://127.0.0.1:5175
pnpm -r run lint
pnpm -r run typecheck
pnpm -r run test
pnpm -r run build
```

后端 OpenAPI 锁工件变更后，须再生成客户端并确认无漂移（CI frontend job 同款步骤）：

```bash
pnpm --filter @wa/api-client run generate
git diff --exit-code packages/api-client/src/generated
```

## 开发指导规范

- pnpm 版本只由根 `package.json` 的 `packageManager` 字段驱动，子目录不另设包管理器版本。
- 页面与业务交互进各端 `src/features/<domain>`；`src/app/` 只放应用装配、路由与全局布局。
- 跨端通用组件沉淀到 `packages/ui/`，两端以上完全一致且无角色特例的领域逻辑进 `packages/features/`。
- 访问后端一律经 `@wa/api-client`，应用内禁止裸写 `fetch` 拼接口。
- `packages/api-client/src/generated/` 只能由 `generate` 再生成，禁止手工编辑。
- 三端保持 Vue 3 + TS + NaiveUI + UnoCSS + Pinia + vue-router 组合，样式优先用 UnoCSS 原子类。

## 业务逻辑

当前处于 T01 骨架阶段，三端只有登录占位与工作台占位，业务功能未实现；`src/` 与 `tests/` 内容三端完全相同，端别差异只体现在端口与 `.env` 标题。端口对应身份面：5173 管理面（M/P）、5174 代理面、5175 公开访客面；会话与权限由服务端裁决，前端只展示授权结果。接口字段以 `docs/api/API-CONTRACT.md` §2 公共 DTO 白名单为准，白名单外字段不得在前端臆造。
