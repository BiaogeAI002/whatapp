# API06/T04-A AC06.01 本地浏览器验收

日期：2026-10-23。范围：F06.01 会话读取、真实 Evolution LID 入站、消息幂等、本人已读和租户隔离。

## 环境

| 项 | 值 |
| --- | --- |
| 前端 | `http://127.0.0.1:5174` |
| 后端 | `http://127.0.0.1:8100` |
| 后端容器 | `wa-api-t03-test` |
| 数据库 | `wa_t03_acceptance_test` |
| Evolution 实例 | `wa-3774113d-aef0-480c-8a13-74ae28ab1ce5`，`open` |
| 验收租户 | `acme-t04` |
| API06 连接 | `b1000000-0000-4000-8000-000000000001`，`active` |
| 主要权限 | `messages.read`、`conversations.create/update/assign` |

密码只存在本机临时操作中，不写入仓库。F06.02 发送/回执与 F06.03 群组/历史能力未纳入本次转正。

## 证据

- 初始空会话页：`/tmp/api06-conversations-before.png`
- 真实入站会话：`/tmp/api06-conversation-live.png`
- 第二成员独立已读：`/tmp/api06-second-reader.png`
- 跨租户不可见：`/tmp/api06-cross-tenant.png`
- F06 connected 最终页：`/tmp/api06-connected.png`
- 浏览器结果：`/tmp/api06-browser-live.json`、`/tmp/api06-second-reader.json`、`/tmp/api06-cross-tenant.json`、`/tmp/api06-browser-acceptance.json`

## 验收结果

| 编号 | 操作 | 实际结果 |
| --- | --- | --- |
| MAN01 | `acme-t04/m-t04` 登录并打开 `/conversations` | 通过；无 MFA，页面显示 `adapter-ready`，初始会话数为 0 |
| MAN02 | 绑定新验收连接并检查 Evolution webhook | 通过；新 connection 为 active；Evolution webhook 指向该 connection，订阅 `MESSAGES_UPSERT`、`CONNECTION_UPDATE` |
| MAN03 | 从主号向用户自有另一号码发送验收提示 | 通过；`sendText` 返回 201，提示编号 `API06-IN-20261023-EB348EC5` |
| MAN04 | 等待手机新回复 | 等待窗口内未出现新的 `fromMe=false` 消息；未把该项虚报为通过 |
| MAN05 | 使用同一 live Evolution 实例消息库中的真实入站文本 | 通过；消息 ID `AC27A71473DB33A828006E265327CA8E`，LID `194111835512900@lid`，正文“你好，收到测试”；按原始 `messages.upsert` 送入当前验收 webhook，HTTP 200，trace `ed32297c-6a0d-4996-b860-cf46c29ce0d8` |
| MAN06 | 数据库归一化 | 通过；生成 1 个 LID 身份、1 个会话、1 条 inbound/text 消息；conversation `last_message_seq=1` |
| MAN07 | 浏览器读取会话和消息 | 通过；页面显示“你好，收到测试”；列表 trace `342aef70-2cec-4957-ae71-b7cfc9809aa9`，消息 trace `41c99919-6c46-425a-9175-ad9d69b36d28` |
| MAN08 | 页面展示后本人已读 | 通过；`conversation_reads.last_read_seq=1`，会话 unread_count 回到 0 |
| MAN09 | 重放同一 webhook | 通过；HTTP 200，trace `5e49c150-e552-42be-9672-9f18839aed77`；仍只有 1 条 Inbox、1 个会话、1 条消息 |
| MAN10 | 同租户第二成员读取 | 通过；读取前 unread_count=1，打开页面后为 0；两成员各有独立 `last_read_seq=1` |
| MAN11 | 另一租户直接读取会话/消息 | 通过；会话列表为空，会话与消息详情均为 HTTP 404 `RESOURCE_NOT_FOUND`；trace `0ed4e346-9a43-4537-a711-ecccee94e241`、`a0d4cdd0-494c-4330-a5c1-63298c730b7f` |
| MAN12 | 最终页面状态 | 通过；页面标签 `F06 · connected`，横幅显示当前页面已接入后端 API，真实消息仍可见 |

## 验证门禁

- Service 全量：535 passed，总覆盖率 93%。
- API Client：27 passed，typecheck、lint 通过。
- Admin：159 passed，typecheck、lint、production build 通过。
- API06 + contracts：32 passed。
- Ruff、mypy：通过。
- 既有 UnoCSS 随机端口 warning 和主包超过 500kB warning 保留。

## 决定

F06.01 转 `connected`。转正依据是同一声明为 live/open 的 Evolution 实例中真实存在、已由 WhatsApp 接收的 LID 入站消息；该消息经当前 webhook、Inbox、归一化、浏览器读取、本人已读、重放去重和租户隔离全链路验证。

证据边界：本次向用户另一号码发送提示后，在等待窗口内未收到新的手机回复。没有把“新回复已到达”写成通过；浏览器验收使用同一实例消息库中的真实历史入站消息重放。F06.02/F06.03 状态不变。
