# packages/

## 目录作用

本目录收纳三端（管理端 / 代理端 / H5 模板）共享的 pnpm workspace 包：`api-client/` 提供契约生成类型与统一传输客户端，`features/` 承载多端一致的领域逻辑，`ui/` 存放无业务权限含义的界面组件。三包均以源码形态被 `vue/` 下应用直接消费（`exports` 指向 `src/index.ts`），不单独发布。目录自身无 `package.json`，成员由根 `pnpm-workspace.yaml` 的 `packages/*` 收录。

## 文件列表与功能

| 文件/子目录 | 功能 |
| --- | --- |
| `api-client/` | `@wa/api-client`：从 `Service/contracts/openapi.lock.json` 生成 TS 类型，封装 `ApiClient`/`ApiError`，是前端访问后端的唯一通道 |
| `features/` | `@wa/features`：跨端共享领域逻辑（纯 TS），当前仅导出骨架标识常量 |
| `ui/` | `@wa/ui`：共享 Vue 组件（VersionBadge 等），不含角色与权限语义，不直接调用 API |

## 必要流程

在仓库根执行（pnpm 版本由根 `packageManager` 单源锁定）：

```bash
pnpm install --frozen-lockfile
pnpm -r run lint
pnpm -r run typecheck
pnpm -r run test
pnpm -r run build
# 单包校验示例
pnpm --filter @wa/api-client run typecheck
pnpm --filter @wa/ui run test
```

契约变更后的再生成与漂移校验（`make export-contract` 先更新后端锁工件）：

```bash
make export-contract
pnpm --filter @wa/api-client run generate
git diff --exit-code packages/api-client/src/generated
```

## 开发指导规范

- 包职责边界：组件进 `ui/`，跨端领域逻辑进 `features/`，后端传输进 `api-client/`；`features/` 不放应用路由、页面与角色特例，`ui/` 不直接调用 API。
- `api-client/src/generated/` 禁止手改，只能 `pnpm --filter @wa/api-client run generate` 再生成；生成后必须跑 `git diff --exit-code packages/api-client/src/generated`。
- 三包无独立构建脚本，消费端经 Vite 直接编译源码；新增导出从各包 `src/index.ts` 露出。
- 新包必须自带 lint / typecheck / test 脚本，纳入 `pnpm -r` 递归校验；pnpm 版本只由根 `packageManager` 驱动，成员增删同步改根 `pnpm-workspace.yaml`。

## 业务逻辑

三包目前都是骨架级实现：`api-client` 只有 `/version` 封装，`features` 只有共享标识，`ui` 只有版本徽标，尚无生产业务能力。前端可用字段以 `docs/api/API-CONTRACT.md` §2 公共 DTO 白名单为准，生成 schema 之外的字段不得在包内臆造。权限判定属服务端职责，共享包不承载任何角色可见性规则。
