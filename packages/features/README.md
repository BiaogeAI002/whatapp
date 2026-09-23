# packages/features/

## 目录作用

`packages/features/`（`@wa/features`）存放管理端、代理端与 H5 模板三端完全一致且无角色特例的领域逻辑，纯 TypeScript 实现。准入门槛是"两端以上复用且行为相同"，单端业务留在各应用 `src/features/<domain>`。包内不含路由、页面与组件渲染。

## 文件列表与功能

| 文件/子目录 | 功能 |
| --- | --- |
| `package.json` | 包名 `@wa/features`；`exports` → `src/index.ts`；脚本 lint / test / typecheck（`tsc --noEmit`）；无 build 脚本 |
| `src/index.ts` | 包入口；导出 `SKELETON_TAG` 骨架标识，注释说明三端外壳统一标记、业务能力后续增量加入 |
| `tests/index.test.ts` | 断言 `SKELETON_TAG` 取值为 `skeleton` |
| `eslint.config.mjs` | 仅 JS/TS recommended（无 Vue 规则，保持纯 TS 边界） |
| `tsconfig.json` | strict 全开、bundler 模块解析，纳入 `src` 与 `tests` |
| `node_modules/` | 依赖安装目录（生成物） |

本包没有 `vitest.config.ts`，`vitest run` 使用默认 Node 环境；后续引入 DOM 依赖时再补 jsdom 配置。

## 必要流程

在仓库根执行（pnpm 版本由根 `packageManager` 单源锁定）：

```bash
pnpm install --frozen-lockfile
pnpm --filter @wa/features run lint        # eslint src --max-warnings 0
pnpm --filter @wa/features run typecheck
pnpm --filter @wa/features run test
pnpm -r run lint && pnpm -r run typecheck && pnpm -r run test && pnpm -r run build   # 全仓，对齐 CI
```

涉及接口字段时，同步校验生成目录无漂移：

```bash
pnpm --filter @wa/api-client run generate
git diff --exit-code packages/api-client/src/generated
```

## 开发指导规范

- 只收跨端一致的领域逻辑；应用路由、页面与角色特例留在各端 `src/features/<domain>`，不因"看起来通用"提前上移。
- 保持纯 TS：不引 Vue 组件与 UI 框架；确需渲染的组件进 `@wa/ui`。
- 调后端一律经 `@wa/api-client`，本包禁止裸写 `fetch`；生成类型不可手改。
- 导出从 `src/index.ts` 露出，每个导出配 `tests/` 用例；typecheck 用 `tsc --noEmit`，lint `--max-warnings 0`。
- pnpm 版本只由根 `packageManager` 驱动；本包无 build 脚本，不引入第二套构建。

## 业务逻辑

骨架期本包只有 `SKELETON_TAG`（值 `skeleton`），用于三端工作台占位页证明共享包链路已接通，不代表任何业务能力已上线。后续领域规则进入本包前，须已有批准的 F/WF/API/AC 范围与先失败测试。接口字段以 `docs/api/API-CONTRACT.md` §2 公共 DTO 白名单为准，包内不预置白名单外字段。
