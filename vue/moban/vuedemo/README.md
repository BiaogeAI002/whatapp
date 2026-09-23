# vue/moban/vuedemo/

## 目录作用

`vue/moban/vuedemo/` 是公开 H5 模板演示应用（包名 `@wa/vuedemo`），面向访客侧展示模板页面形态，开发端口 5175。技术栈与另两端一致：Vue 3 + TypeScript + Vite + NaiveUI + UnoCSS + Pinia + vue-router，页面按 `features/<domain>` 组织。通过 workspace 依赖 `@wa/ui`、`@wa/features`、`@wa/api-client`，不复制共享实现。

## 文件列表与功能

| 文件/子目录 | 功能 |
| --- | --- |
| `package.json` | 包名 `@wa/vuedemo`；脚本 dev/build/preview/test/typecheck/lint；依赖三共享包与 naive-ui/pinia/vue/vue-router |
| `vite.config.ts` | 启用 vue 与 UnoCSS 插件，`@` 别名指向 `src/`，端口 5175，`/health`、`/version` 代理到 127.0.0.1:8100 |
| `tsconfig.json` | strict 全开、bundler 模块解析、`@/*` 映射 `src/*`，纳入 `src/` 与 `tests/` |
| `vitest.config.ts` | 单测环境 jsdom，挂载 vue 与 UnoCSS 插件 |
| `uno.config.ts` | UnoCSS `presetUno` 预设 |
| `eslint.config.mjs` | flat config：JS/TS recommended + Vue flat/essential，忽略 `dist`、`node_modules` |
| `index.html` | 页面入口，标题取 `VITE_APP_TITLE`，挂载 `#app` 并加载 `/src/main.ts` |
| `.env` / `.env.test` / `.env.prod` | 分环境应用标题（WS模板演示，test 加 `-test` 后缀）与 `VITE_SERVICE_BASE_URL`（当前留空） |
| `src/main.ts` | 创建 Vue 应用，装配 Pinia、路由与 `virtual:uno.css` 后挂载到 `#app` |
| `src/App.vue` | 根组件，仅渲染 `<router-view />` |
| `src/app/router/index.ts` | 路由表：`/login` 指向登录占位，`/` 指向全局布局 |
| `src/app/layout/LayoutView.vue` | 工作台骨架占位，展示 `@wa/features` 导出的共享标记 |
| `src/features/auth/views/LoginView.vue` | 登录占位卡片：挂载时经 `@wa/api-client` 请求 `/version`，用 `@wa/ui` 的 VersionBadge 展示服务版本 |
| `src/env.d.ts` | 引用 `vite/client` 类型，供 `import.meta.env` 使用 |
| `tests/App.test.ts` | 断言外壳经路由渲染出 `骨架占位` 文案 |
| `tests/LoginView.test.ts` | 断言登录占位卡片文案 |
| `dist/` | `build` 产物目录（生成物，不手改） |

## 必要流程

在仓库根执行（pnpm 版本由根 `packageManager` 单源锁定）：

```bash
pnpm install --frozen-lockfile
pnpm --filter @wa/vuedemo dev       # http://127.0.0.1:5175
pnpm --filter @wa/vuedemo run lint  # eslint src --max-warnings 0
pnpm --filter @wa/vuedemo run typecheck
pnpm --filter @wa/vuedemo run test
pnpm --filter @wa/vuedemo run build
pnpm -r run lint && pnpm -r run typecheck && pnpm -r run test && pnpm -r run build   # 全仓，对齐 CI
```

后端 OpenAPI 锁工件变更后必须再生成并核对无漂移：

```bash
pnpm --filter @wa/api-client run generate
git diff --exit-code packages/api-client/src/generated
```

## 开发指导规范

- pnpm 版本只由根 `package.json` 的 `packageManager` 字段驱动，本目录不另设版本。
- 页面与业务交互进 `src/features/<domain>`；`src/app/` 只放装配、路由与全局布局。
- 公开面不放管理/代理权限界面，也不在前端裁决访客能力；能力开关以已发布配置为准。
- 跨端通用组件进 `@wa/ui`，跨端共享领域逻辑进 `@wa/features`；访问后端只经 `@wa/api-client`，禁止裸写 `fetch`。
- `src/generated/` 类型禁止手改，只能由 `generate` 再生成；统一 Vue 3 + TS + NaiveUI + UnoCSS + Pinia 栈；lint `--max-warnings 0`。

## 业务逻辑

当前为 T01 骨架阶段：登录占位未接真实认证，工作台为占位页，唯一真实交互是读取 `/version` 冒烟。本端对应公开 H5 模板面（5175），与管理面（5173）、代理面（5174）共用共享包但身份边界不同，真实公开站点能力尚未实施。接口字段以 `docs/api/API-CONTRACT.md` §2 公共 DTO 白名单为准，白名单外字段不得臆造。
