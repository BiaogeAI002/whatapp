# D11 媒体选择器浏览器验收（一条命令）

真实浏览器跑 D11「我最近上传的附件」选择器：打开即拉、游标分页「加载更多」、点「使用」进发送队列、发送不重传。

## 跑

```bash
cd vue/admin
pnpm install --frozen-lockfile --prefer-offline   # 首次
node media-picker-harness/run.mjs
# 或：pnpm --filter @wa/admin test:browser:media-picker
```

退出码 `0` = 全部断言通过；`1` = 有断言失败（逐条打印 `PASS/FAIL`）。脚本会自己起停 Vite 与 headless Chrome，不建库、不占串行锁、不需要后端。

- 需要 Node 22+（用到全局 `WebSocket`）
- 需要 Chrome/Chromium：默认找 `/usr/bin/google-chrome`、`chromium` 等；可用 `CHROME_BIN=/path/to/chrome` 指定
- 实测 **Chrome 155.0.8059.84**（`--headless=new`）；带 `--remote-debugging-port` 的 Chrome ≥ 120 应该都可用
- 端口默认 FE 5274 / CDP 9334，可用 `HARNESS_FE_PORT`、`HARNESS_CDP_PORT` 覆盖
- 需要留证据时：`HARNESS_OUT=/tmp/picker-result.json node media-picker-harness/run.mjs`

## Make 入口（不在 check-fast / CI）

```bash
make check-media-picker   # 等价于 pnpm --filter @wa/admin test:browser:media-picker
```

这条**不进** `check-fast`、也不进 CI：它要真 Chrome、起真 Vite，比 jsdom 单测重得多，
所以只在需要时手动跑。什么时候跑：

- 改了 `ConversationsView.vue` 的媒体选择器/发送链路；
- 改了 harness 自己（`api-stub.ts`、`auth-store-stub.ts`、`main.ts`、`driver`、断言）；
- 合并 D11 选择器相关改动前的最后一检；
- 需要「真实浏览器 + 真实 DOM 事件」这一层证据时（`HARNESS_OUT=/tmp/picker-result.json`）。

stub 模式不建库、不占串行锁、不需要后端；需要真后端时看 [README-real.md](./README-real.md)，
那条要库、要串行窗口。

## 真实与替身

| 部分 | 来源 |
|---|---|
| `ConversationsView.vue`、模板、ElementPlus、Vue 运行时 | 真实 |
| `@wa/api-client` | `api-stub.ts`：固定夹具 + 记录每次调用 |
| `authStore` | `auth-store-stub.ts`：已登录成员 + 正常权限 |
| 后端 HTTP | 无（列表/发送全走 stub） |

`driver` 使用 Chrome DevTools Protocol 驱动真实 DOM 点击，不是 jsdom。

## 断言（14 条）

1. 点「发送媒体」只调 1 次 `listMessageAttachments({limit:20})`，**无 cursor**
2. 首页渲染 `invoice.pdf`、`photo.png`，出现「加载更多」
3. 「加载更多」按 `{limit:20, cursor:"eyJ2IjoxLCJhbmNob3IiOiJhYmMifQ_-"}` 原样回传严格无填充 Base64URL
4. 第二页追加 `contract.pdf`（3 条，顺序第一页在前）
5. 点「使用」后 `invoice.pdf` 进暂存（扫描完成可发送），`createFileUploadIntent` 0 次
6. 发送按钮可用
7. 点「发送媒体」后 `sendConversationMedia` 恰好 1 次
8. `file_id` 是原附件 id（`lib-file-1`）
9. `kind="media"`、`purpose="service"`、依据为当前入站回复
10. `client_message_id` 为 UUID 且与 Idempotency-Key 相同
11. `createFileUploadIntent` / `uploadPrivateFile` / `completePrivateFile` 均 0 次（不重传）
12. 发送后消息列表出现该媒体消息
13. 暂存区清空
14. 第一页无 cursor（首次加载不带游标）

> 具体断言名为 `libraryFetchedOnOpen`、`firstLimitIs20` … `messageAppended`，见 `main.ts`。

## 真后端联调（real 模式）

需要真实 HTTP + MySQL 时看 [README-real.md](./README-real.md)：`HARNESS_REAL=1` 会切到
`real.html` + 真实 api-client，经 Vite 代理打 `127.0.0.1:8100`，种子与清库步骤都在那份文档里。

## 未覆盖

- 真实后端 HTTP 与数据库
- 真实登录/权限（authStore 是 stub）
- 需要起服务与库的端到端联调

> 注意：harness 的 `.ts` 文件不在 `vue/admin/tsconfig.json` 的 include 内
> （`src/**` + `tests/**`），所以 `vue-tsc --noEmit` **不会**检查它们。
> 改过 `api-stub.ts` / `main.ts` / 断言后，必须跑一次 `run.mjs` 自检，
> 不能拿 typecheck 通过当 harness 没坏的证据。

## 与 jsdom 用例的关系

`vue/admin/tests/ConversationsView.test.ts` 仍是主测试（快、CI 友好）；本 harness 只为补「真实浏览器 + 真实 DOM 事件」这一层，不在 CI 里跑，手动入口是 `make check-media-picker`。
