# API08/T05-C K 会话与消息只读本地验收

日期：2026-10-23。范围：API key `messages.read` scope，以及 K 在 `resource_scope.connection_ids` 内只读会话、消息历史和消息详情。K 发送、reply-bases、已读、归档、关注、分配和 ensure 不在本批。

## 环境

| 项 | 值 |
| --- | --- |
| 管理端 | `http://127.0.0.1:5174` |
| 后端 | `http://127.0.0.1:8100` |
| 后端容器 | `wa-api-t03-test` |
| 数据库 | `wa_t03_acceptance_test`，rev12 |
| 验收成员 | `acme-t04` / `dev-t05`，仅本地验收库 |
| 验收租户 | `a100...0001` |
| 验收连接 | `b100...0001` |

密码和 TOTP secret 只通过环境变量提供，不写入仓库。验收临时 key 已在结束时撤销，active key 数为 0。

## 真实浏览器与 K 流量

| 编号 | 操作 | 实际结果 |
| --- | --- | --- |
| MAN01 | M 密码 + MFA 登录 | 通过 |
| MAN02 | 创建仅 `messages.read` 且限定一个连接的 API key | 通过；secret 只返回一次 |
| MAN03 | K 读取会话列表 | 通过；200，仅返回授权连接内会话 |
| MAN04 | K 读取会话详情 | 通过；200 |
| MAN05 | K 读取消息历史和消息详情 | 通过；200，返回真实消息 |
| MAN06 | K 读取随机范围外会话 | 通过；404 |
| MAN07 | messages-only key 读取连接列表 | 通过；403，scope 分离 |
| MAN08 | K 请求成员未读筛选 | 通过；403 |
| MAN09 | K 读取 reply-bases / POST 发送消息 | 通过；401 |
| MAN10 | 检查 K 会话视图 | 通过；不包含 `unread_count` 和 `assigned_membership_id`，手机号仅为 masked |
| MAN11 | 检查调用审计 | 通过；4 个会话/消息 GET 模板全部进入 `api_requests` |
| MAN12 | K 用授权会话的外部 JID 搜索 | 通过；200，结果为空，外部 JID 不能作为枚举入口 |
| MAN13 | 撤销 key 后读取会话 | 通过；401 |

最终结果：

```json
{
  "k_list_status": 200,
  "external_chat_search_status": 200,
  "external_chat_search_results": 0,
  "k_detail_status": 200,
  "k_message_history_status": 200,
  "k_message_detail_status": 200,
  "outside_conversation_status": 404,
  "connections_without_scope_status": 403,
  "unread_filter_status": 403,
  "reply_bases_status": 401,
  "send_status": 401,
  "member_fields_hidden": true,
  "key_revoked": true,
  "revoked_key_status": 401
}
```

审计 route：

```text
/api/v1/conversations
/api/v1/conversations/{id}
/api/v1/conversations/{id}/messages
/api/v1/messages/{id}
```

证据：

- 页面截图：`/tmp/t05c-k-conversation.png`
- 浏览器结果：`/tmp/t05c-browser.json`
- 验收脚本：`scripts/t05c_browser_acceptance.py`
- 本次搜索边界复验复用已通过 MFA 的 Chrome 会话：`Service/.venv/bin/python scripts/t05c_browser_acceptance.py --reuse-session`
- 跨功能影响记录：[IMPACT-001](IMPACT-REGISTER.md#impact-001)

## 自动门禁

- K API key scope、会话读取与既有 conversation API 定向回归：29/29。
- Service 干净隔离库：598 passed；line 94.41%，branch 83.07%。
- Ruff、mypy：通过。
- OpenAPI 锁双跑 SHA-256 一致（`6fda3b94aeb2daec6b1e3b8621f501369703784e1623181b1de9b4d95b1ea9e4`），107 个 `$ref` 可解析；生成 TypeScript 类型更新；API Client 31/31，typecheck/lint 通过。
- Admin 171/171，typecheck/lint/build 通过。保留既有 UnoCSS inspector 随机端口和主包体积 warning。
- M 原有会话、消息、发送、已读和分配测试继续通过。
- K 组合 scope 可同时读取连接和会话；connections-only 与 messages-only 不会互相扩权。
- 迁移 `head → base → head` 与 `alembic check` 通过，未发现模型/升级操作漂移。

## 决定

F06.01 的 K `messages.read` 只读扩展和 API key `messages.read` scope 转 connected。K 发送、reply-bases、媒体下载、群组、历史全量、在线状态、额度与计费能力仍保持未完成。

## REV-004 复查增补（2026-10-25）

- 修复 K 列表 cursor 只验租户、不验 `resource_scope.connection_ids` 的范围探针。
- K 会话响应移除 `external_chat_id`，避免 `phone_masked` 同时伴随完整号码 JID。
- K 消息响应移除 `caption`、`file_id`、`external_message_id`；已批准的消息正文继续保留。
- 补 key 轮换保持原 scopes 和 connection scope 的数据库回归；K 四个 GET 与全部写面禁止不变。
- API 契约后文的 K create/send、媒体/模板/营销段改标未来候选，不再与 T05-C runtime 混写。
- 运行时 OpenAPI、手写 OpenAPI 和生成 TypeScript 类型已同步；最终回归包含 Service 全量 644 passed、line 94.47% / branch 82.90%、API Client 33/33 和 Alembic 零漂移。

REV-004 技术检查通过；该结论不批准合并 `main`。
