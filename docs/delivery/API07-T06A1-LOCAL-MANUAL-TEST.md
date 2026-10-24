# API07/T06-A1 话术库与草稿插入本地验收

日期：2026-10-23。范围：F07.02 租户/组织范围话术 CRUD、软停用，以及会话草稿插入。翻译、访客客服、关键词和 WhatsApp 外发不在本批。

## 环境

| 项 | 值 |
| --- | --- |
| 管理端 | `http://127.0.0.1:5175` |
| 后端 | `http://127.0.0.1:8100` |
| 数据库 | `wa_t03_acceptance_test`，rev13 |
| 验收身份 | 现有本地 M 会话，复用已认证 Cookie |

浏览器测试使用租户公共话术，因为本地验收成员没有组织归属。组织专属可见性、越组织 404 和创建越权 403 由集成测试覆盖。临时添加的权限与话术记录已在验收后清理，原 `wa-api-t03-test` 服务已恢复。

## 浏览器记录

| 编号 | 操作 | 实际结果 |
| --- | --- | --- |
| MAN01 | 打开 `/quick-replies` 并复用 M 会话 | 通过，显示 F07.02 connected |
| MAN02 | UI 创建租户公共话术 | 通过，201 后页面出现记录 |
| MAN03 | UI 编辑标题和正文 | 通过，If-Match v1 更新为 v2 |
| MAN04 | 在 `/conversations` 输入已有草稿后选择话术 | 通过，弹出替换确认 |
| MAN05 | 确认替换前读取消息数 | 1 条 |
| MAN06 | 确认替换后读取消息数 | 仍为 1 条，未调用发送接口 |
| MAN07 | 返回话术页并点击停用、确认 | 通过，当前行显示“已停用” |
| MAN08 | 按本次资源 UUID 读取详情 | 200，`enabled=false` |

结果：

```json
{
  "authenticated": true,
  "quick_reply_id": "d9f28459-e353-4421-9711-f1e5c7506601",
  "created_title": "T06A 验收话术 d54178a1",
  "updated_title": "T06A 验收话术 d54178a1 已更新",
  "disabled": true,
  "final_resource_enabled": false,
  "conversation_id": "031d6636-dcba-4fb4-b19c-1bb5a0376341",
  "message_count_before_insert": 1,
  "message_count_after_insert": 1,
  "draft_inserted_without_send": true
}
```

证据：

- `/tmp/t06a-browser.json`
- `/tmp/t06a-quick-replies.png`
- `/tmp/t06a-quick-reply-draft.png`
- `scripts/t06a_browser_acceptance.py`

## 自动与迁移门禁

- 后端 quick replies + OpenAPI lock 定向：14/14。
- Service 全量：608 passed；line 94.30%，branch 82.47%。
- API Client：32/32，typecheck/lint 通过。
- Admin：178/178，typecheck/lint/build 通过。
- rev13 `upgrade → downgrade → upgrade → alembic check` 通过。
- rev13 seed 实查：`quick_replies.read`、`quick_replies.write`、`menu.quick-replies`。
- OpenAPI 锁双跑 SHA-256 一致：`e53e73bc9ca9b20de6659bb9d5fa8d933f33beb685785439898a052577680430`；112 个 `$ref` 可解析。

## 决定

F07.02 话术管理和会话草稿插入转 connected。F07.01 网站客服、F07.03 翻译、F09 关键词、真实公开访客端和 WhatsApp 外发继续保持未完成。
