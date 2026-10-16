# packages/api-client/

## 目录作用

`packages/api-client/`（`@wa/api-client`）是前端访问后端的唯一客户端来源：从 OpenAPI 锁定工件 `Service/contracts/openapi.lock.json` 生成 TS 类型，再由 `ApiClient` 封装请求、关联 ID 与错误封套解析。三端及共享包统一从本包取方法与类型，不在应用内直接 `fetch`。以源码形态被消费，`exports` 指向 `src/index.ts`。

## 文件列表与功能

| 文件/子目录 | 功能 |
| --- | --- |
| `package.json` | 包名 `@wa/api-client`；`generate` 跑 `openapi-typescript ../../Service/contracts/openapi.lock.json -o src/generated/schema.d.ts`；lint / test / typecheck；devDep `openapi-typescript ^7.4.0` |
| `src/index.ts` | 包入口：导出 `api` 单例、`ApiClient`、`ApiError` 与 `VersionInfo` 类型 |
| `src/client.ts` | 传输封装：JSON 成功/错误封套、`X-Request-ID`、CSRF、`If-Match`、`Idempotency-Key`、`Retry-After`、`ApiError` 和 `baseUrl` |
| `src/env.d.ts` | 声明 `VITE_SERVICE_BASE_URL` 环境变量类型 |
| `src/generated/schema.d.ts` | openapi-typescript 生成的 paths/components 类型（约 2061 行），文件头标注禁止直接修改 |
| `tests/client.test.ts` | 覆盖成功解包、`X-Request-ID` 请求头、错误封套 code、非 JSON 响应兜底 `internal`、`ApiError` 实例判定 |
| `tsconfig.json` | strict 全开，`lib` 含 ES2022 与 DOM（类型中使用 fetch/Response），纳入 `src` 与 `tests` |
| `eslint.config.mjs` | JS/TS recommended，并忽略 `src/generated`（生成物不参与 lint） |
| `node_modules/` | 依赖安装目录（生成物） |

## 必要流程

在仓库根执行（pnpm 版本由根 `packageManager` 单源锁定）：

```bash
pnpm install --frozen-lockfile
pnpm --filter @wa/api-client run lint        # eslint src --max-warnings 0
pnpm --filter @wa/api-client run typecheck
pnpm --filter @wa/api-client run test
```

契约变更的完整顺序——先重导出锁工件，再生成类型，最后确认生成目录无漂移（CI frontend job 同款）：

```bash
make export-contract
pnpm --filter @wa/api-client run generate
git diff --exit-code packages/api-client/src/generated
pnpm -r run lint && pnpm -r run typecheck && pnpm -r run test && pnpm -r run build
```

## 开发指导规范

- `src/generated/` 禁止手改：唯一改动路径是后端更新锁工件后执行 `generate`，并以 `git diff --exit-code packages/api-client/src/generated` 证明与锁工件一致。
- 本包是契约单一客户端来源：应用与共享包一律 `import { api } from '@wa/api-client'`，禁止裸 `fetch` 绕过（会丢失 `X-Request-ID`、错误封套与后续会话/CSRF 处理）。
- 成功单资源读取 `{data, trace_id}`，列表读取 `{data, page, trace_id}`；`204` 没有 JSON body；`/health` 与 `/version` 是探针例外。
- 请求失败一律抛 `ApiError`，调用方读 `code` / `message` / `status` / `details` / `traceId` / `retryAfterSeconds`，不解析原始响应体。
- `getCsrf()` 消费 `/api/v1/auth/csrf` 的 `{data:{token},trace_id}` 封套并缓存当前 token；`clearCsrf()` 用于退出或会话切换。
- 业务写请求按契约显式传递 `MutationOptions`：`csrf: true` 添加 `X-CSRF-Token`，`ifMatch` 添加 `If-Match`，`idempotencyKey` 添加 `Idempotency-Key`。
- 传输层不自动重试 POST/PATCH/DELETE；未知结果必须使用原幂等键核对，不得换 key 重放。
- `baseUrl` 由 `VITE_SERVICE_BASE_URL` 注入；三端当前留空时走相对路径，由 vite 代理承接 `/health`、`/version`。
- 每新增接口方法同步补 `tests/` 用例；typecheck 用 `tsc --noEmit`；lint `--max-warnings 0`；pnpm 版本只由根 `packageManager` 驱动。

## 业务逻辑

当前封装 `getVersion()`、租户登录、租户 MFA 验证和邀请接受注册；每次请求携带 `X-Request-ID` 并默认带 cookie，便于会话和日志对账。错误码取自后端统一封套（`code` 不可变、`message` 可本地化），非标响应兜底 `internal`。可用字段以 `docs/api/API-CONTRACT.md` §2 公共 DTO 白名单为准，生成 schema 外的字段不得在 `client.ts` 中臆造。
