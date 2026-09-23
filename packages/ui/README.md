# packages/ui/

## 目录作用

`packages/ui/` 是三端共享的 Vue 3 组件包（`@wa/ui`），只放没有业务权限含义的通用界面元素，供管理端、代理端与 H5 模板统一视觉。包内不发起后端请求、不判断角色，展示数据全部经 props 传入。以源码形式被消费：`exports` 指向 `src/index.ts`，无独立构建产物。

## 文件列表与功能

| 文件/子目录 | 功能 |
| --- | --- |
| `package.json` | 包名 `@wa/ui`；`exports` → `src/index.ts`；脚本 lint / test / typecheck（`vue-tsc --noEmit`）；无 build 脚本 |
| `src/index.ts` | 包入口，导出 `VersionBadge` 组件 |
| `src/components/VersionBadge.vue` | 版本徽标：接收 `version` prop，渲染为 `v{version}` 文本 |
| `src/env.d.ts` | `*.vue` 模块声明，供 TypeScript 识别单文件组件 |
| `tests/version-badge.test.ts` | 挂载 VersionBadge，断言输出 `v0.1.0` |
| `vitest.config.ts` | jsdom 环境 + `@vitejs/plugin-vue`，支撑组件挂载测试 |
| `tsconfig.json` | strict 全开、bundler 模块解析，纳入 `src` 与 `tests` |
| `eslint.config.mjs` | flat config：JS/TS recommended + Vue flat/essential，忽略 `dist`、`node_modules` |
| `node_modules/` | 依赖安装目录（生成物） |

## 必要流程

在仓库根执行（pnpm 版本由根 `packageManager` 单源锁定）：

```bash
pnpm install --frozen-lockfile
pnpm --filter @wa/ui run lint        # eslint src --max-warnings 0
pnpm --filter @wa/ui run typecheck
pnpm --filter @wa/ui run test
pnpm -r run lint && pnpm -r run typecheck && pnpm -r run test && pnpm -r run build   # 全仓，对齐 CI
```

改动本包后，契约若同时变更，仍须保持生成目录无漂移：

```bash
pnpm --filter @wa/api-client run generate
git diff --exit-code packages/api-client/src/generated
```

## 开发指导规范

- 进包标准：组件不携带业务权限含义、不直接调用 API；带角色差异的界面留在各端 `src/features/<domain>`。
- 新组件放 `src/components/` 并从 `src/index.ts` 导出，配套 `tests/` 挂载用例。
- 样式类由消费端 UnoCSS 解析（本包不内置 UnoCSS 依赖），类名使用中性语义命名。
- typecheck 用 `vue-tsc --noEmit`（含 `.vue` 文件）；lint 以 `--max-warnings 0` 执行，警告按失败处理。
- 本包无 build 脚本，不引入第二套构建；pnpm 版本只由根 `packageManager` 驱动。

## 业务逻辑

骨架期本包只有 VersionBadge 一个组件，用于登录占位页展示后端 `/version` 返回的服务版本，不代表业务功能已实现。组件不感知租户、会话与权限，可见性由服务端授权结果决定，包内不写角色分支。展示字段以 `docs/api/API-CONTRACT.md` §2 白名单为准（版本来源为 VersionInfo），不得臆造字段。
