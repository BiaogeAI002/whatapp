# API06/T04-B AC06.02A 本地真实发送验收

日期：2026-10-23。范围：F06.02A M-only 纯文本、`service + inbound_reply` 外发、独立 message worker、最小额度预留与 Evolution 发送回执。K/API key、媒体、模板、营销、群组、历史全量和通用 retry 不在本批次。

## 环境

| 项 | 值 |
| --- | --- |
| 管理端 | `http://127.0.0.1:5174` |
| 后端 | `http://127.0.0.1:8100` |
| 后端容器 | `wa-api-t03-test` |
| 独立 worker | `wa-api-t03-message-worker-test` |
| 数据库 | `wa_t03_acceptance_test`，rev10 |
| 验收租户/成员 | `acme-t04` / `m-t04` |
| Evolution 实例 | `wa-3774113d-aef0-480c-8a13-74ae28ab1ce5`，`open` |
| API06 连接 | `b1000000-0000-4000-8000-000000000001`，`active` |
| 会话 | `5f67e2bf-26b6-41c2-a207-6a3096287a1f`，验收联系人（显示名不写入仓库） |
| 目标号码 | `+86*******2143`（不记录完整号码） |

密码只通过交互式 stdin 提供给浏览器脚本，不写入仓库、日志或本文。验收库临时权限角色为 `F06.02A Sender`，额度桶仅为本地测试配置，不作为产品默认额度。

## 执行结果

| 编号 | 操作 | 实际结果 |
| --- | --- | --- |
| MAN01 | 浏览器登录并打开 `/conversations` | 通过；使用真实 M 会话读取 2 个会话，页面显示回复依据、文本编辑器与发送按钮 |
| MAN02 | 选择目标验收会话并读取 `/reply-bases` | 通过；只返回同会话可信入站文本，默认选中入站消息 `48410d2e-f4c7-4a70-b8ca-5ff9be45759a` |
| MAN03 | 页面发送纯文本回复 | 通过；API 返回 202，消息状态 `queued`，随后 worker 领取 |
| MAN04 | 调用 Evolution `POST /message/sendText/{instance}` | 通过；accepted 消息 `72beef7f-4526-430b-96c2-c49c4c4b786a`，外部 ID `3EB07E6E45682F1066BE1C` |
| MAN05 | worker 当前资格复核与额度事务 | 通过；policy decision=`allow/reason=allowed`，delivery attempt=`accepted`，reservation=`consumed`，bucket `reserved=0` |
| MAN06 | 同一 `client_message_id=9c5f0288-438f-40a9-9cde-642566a25bec` 与同一 intent 重放 | 通过；两次均 202 且返回同一 message ID，没有新增消息、attempt 或额度消耗 |
| MAN07 | 重启 `wa-api-t03-message-worker-test` 后观察 | 通过；message 保持 `dispatch_generation=1`、attempt_count=1，没有再次调用 provider |
| MAN08 | 检查并修复验收实例 webhook 订阅 | 通过；修复前实际仅订阅 `MESSAGES_UPSERT`、`CONNECTION_UPDATE`；修复后为 `INSTANCE_CREATE`、`QRCODE_UPDATED`、`CONNECTION_UPDATE`、`MESSAGES_UPSERT`、`MESSAGES_UPDATE`、`SEND_MESSAGE`、`SEND_MESSAGE_UPDATE`、`LOGOUT_INSTANCE`、`STATUS_INSTANCE` |
| MAN09 | 接收真实 provider 发送事件 | 部分通过；Inbox 收到 `send.message`，状态 `PENDING`；本地 worker 已把 HTTP accepted 结果落为 `accepted` |
| MAN10 | 等待真实 delivery/read 回执 | 通过；Evolution 依次产生 `DELIVERY_ACK`、`READ`，本地 `message_receipts` 两条均按 `keyId` 匹配到目标消息，消息单调推进为 `read` |
| MAN11 | unknown 安全验证 | 自动化通过；超时/网络/5xx 路径落 `unknown`、reservation=`reconciliation_required`，下一轮 worker 不再调用 provider |
| MAN12 | 浏览器最终读取 | 通过；同 client ID 只显示一条目标消息，回执后刷新显示“已读”；目标设备随后回复“111”，页面实时入库显示 |
| MAN13 | 真实扁平回执兼容 | 通过；真实 `messages.update` 只接受 `key.id`/`keyId` 关联外部消息，`messageId` 是 provider 行 ID，单独出现时必须忽略；先写 RED，再通过 targeted GREEN |
| MAN14 | 浏览器“已读”证据防假阳性 | 通过；旧消息仍为“已接受”、另一条消息已“已读”时，旧检查会误判通过；修复后必须定位到目标消息自身并确认其包含“已读”，错误消息负例拒绝、真实已读正例通过 |

## 证据

- 最终“已读”页面截图：`/tmp/f0602a-read-visible.png`
- 浏览器“已读”验收 JSON：`/tmp/f0602a-read-visible.json`
- 最终消息读取 trace：`c27b315f-3b21-4968-a06b-3731e73150cb`
- API06 基线入站证据：`docs/delivery/API06-LOCAL-MANUAL-TEST.md`

补充数据核对：

```text
message.client_message_id = 9c5f0288-438f-40a9-9cde-642566a25bec
message.external_message_id = 3EB07E6E45682F1066BE1C
message.status = read
message.dispatch_generation = 1
delivery_attempt_count = 1
message_policy_check = allow / allowed
quota_reservation = consumed
message_receipts = delivered, read
```

## 自动门禁

- rev10 migration：upgrade -> downgrade -> upgrade -> `alembic check` 通过。
- F06.02A API、worker、回执与 OpenAPI/contracts 定向测试通过。
- API Client：28 passed，lint/typecheck 通过。
- Admin：162 passed，typecheck/lint/build 通过；既有 UnoCSS inspector 随机端口和主包体积 warning 保留。
- Service 全量在干净环境中的最终结果见 `docs/WORK-LOG.md` 当次记录。

REV-001 复查将发送模式的成功判定收紧为：首次与幂等重放均为 202、返回同一 message ID，并且目标消息在轮询窗口内到达 `delivered` 或 `read`。`failed`、`unknown`、持续 `accepted` 和超时均使脚本失败；unknown 不自动重发的安全语义继续由故障注入测试验收。判定正负例 9/9 通过。

## 决定

F06.02A 转 `connected`。真实浏览器完成 202 入队、Evolution `sendText`、外部 ID、单一 provider 调用、幂等重放、worker 重启安全、额度 consumed、真实 `DELIVERY_ACK → READ` 单调合并和页面“已读”显示；目标设备随后回复“111”并经同一实时 webhook 入站，进一步确认双向链路可用。
