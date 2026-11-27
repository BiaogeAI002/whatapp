# vue/admin/

## 目录作用

`vue/admin/` 是 WhatsApp 管理平台的管理端应用（包名 `@wa/admin`），面向平台与租户管理成员，开发端口 5173。技术栈为 Vue 3 + TypeScript + Vite + NaiveUI + UnoCSS + Pinia + vue-router，页面按 `features/<domain>` 组织。通过 workspace 依赖使用 `@wa/ui`、`@wa/features`、`@wa/api-client`，自身不复制共享逻辑。

## 文件列表与功能

| 文件/子目录 | 功能 |
| --- | --- |
| `package.json` | 包名 `@wa/admin`；脚本 dev/build/preview/test/typecheck/lint；依赖三共享包与 naive-ui/pinia/vue/vue-router |
| `vite.config.ts` | 启用 vue 与 UnoCSS 插件，`@` 别名指向 `src/`，端口 5173，`/health`、`/version` 代理到 127.0.0.1:8100 |
| `tsconfig.json` | strict 全开、bundler 模块解析、`@/*` 映射 `src/*`，纳入 `src/` 与 `tests/` |
| `vitest.config.ts` | 单测环境 jsdom，挂载 vue 与 UnoCSS 插件 |
| `uno.config.ts` | UnoCSS `presetUno` 预设 |
| `eslint.config.mjs` | flat config：JS/TS recommended + Vue flat/essential，忽略 `dist`、`node_modules` |
| `index.html` | 页面入口，标题取 `VITE_APP_TITLE`，挂载 `#app` 并加载 `/src/main.ts` |
| `.env` / `.env.test` / `.env.prod` | 分环境应用标题（WS超级管理系统，test 加 `-test` 后缀）与 `VITE_SERVICE_BASE_URL`（当前留空） |
| `src/main.ts` | 创建 Vue 应用，装配 Pinia、路由与 `virtual:uno.css` 后挂载到 `#app` |
| `src/App.vue` | 根组件，仅渲染 `<router-view />` |
| `src/app/router/index.ts` | 路由表：`/login` 登录、`/register` 邀请注册、`/` 全局布局 |
| `src/app/layout/LayoutView.vue` | 工作台骨架占位，展示 `@wa/features` 导出的共享标记 |
| `src/features/auth/views/LoginView.vue` | 租户登录表单、MFA 验证码提交和错误状态 |
| `src/features/auth/views/RegisterView.vue` | 邀请令牌注册表单，调用 `POST /api/v1/invitations/accept` |
| `src/env.d.ts` | 引用 `vite/client` 类型，供 `import.meta.env` 使用 |
| `tests/App.test.ts` | 断言外壳经路由渲染出 `骨架占位` 文案 |
| `tests/LoginView.test.ts` | 断言登录占位卡片文案 |
| `dist/` | `build` 产物目录（生成物，不手改） |

## 必要流程

在仓库根执行（pnpm 版本由根 `packageManager` 单源锁定）：

```bash
pnpm install --frozen-lockfile
pnpm --filter @wa/admin dev          # http://127.0.0.1:5173，或 make dev-admin
pnpm --filter @wa/admin run lint     # eslint src --max-warnings 0
pnpm --filter @wa/admin run typecheck
pnpm --filter @wa/admin run test
pnpm --filter @wa/admin run build
pnpm -r run lint && pnpm -r run typecheck && pnpm -r run test && pnpm -r run build   # 全仓，对齐 CI
```

前端全量单测（含覆盖率窗口）必须走固定脚本，不要手写参数：

```bash
pnpm --filter @wa/admin run vitest:full
```

它把五个开关显式钉死：`--isolate`、`--pool=forks`、`--poolOptions.forks.maxForks=1`、`--poolOptions.forks.singleFork=false`、`--no-file-parallelism`。**改动此脚本前先确认五个开关的含义**：`singleFork=true`（或 `isolate=false`）会让整批测试文件共用同一个 jsdom，前序文件 teleport 到 `document.body` 的弹层会残留，body 级断言随之按文件顺序假红/假绿（2026-11-28 已实测并定性）。

后端 OpenAPI 锁工件变更后必须再生成并核对无漂移：

```bash
pnpm --filter @wa/api-client run generate
git diff --exit-code packages/api-client/src/generated
```

## 开发指导规范

- pnpm 版本只由根 `package.json` 的 `packageManager` 字段驱动，本目录不另设版本。
- 页面与业务交互进 `src/features/<domain>`；`src/app/` 只放装配、路由与全局布局。
- 跨端通用组件进 `@wa/ui`，跨端共享领域逻辑进 `@wa/features`；只有两端以上完全一致且无角色特例才上移。
- 访问后端只经 `@wa/api-client`，本应用禁止裸写 `fetch`；`src/generated/` 类型禁止手改，只能再生成。
- 统一 Vue 3 + TS + NaiveUI + UnoCSS + Pinia 栈，`@` 别名指向 `src/`；lint 以 `--max-warnings 0` 执行，警告按失败处理。

## 业务逻辑

当前已接入现有认证契约：登录调用 `/api/v1/auth/login`，MFA 调用 `/api/v1/auth/mfa/verify`，注册使用管理员发放的邀请令牌调用 `/api/v1/invitations/accept`。不提供开放式自助注册；租户归属、角色和 MFA 规则由服务端裁决。`LayoutView` 仍是工作台占位，后续业务页面沿用本端的 features 分层。
