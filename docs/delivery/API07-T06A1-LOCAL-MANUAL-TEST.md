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

- 后端 quick replies + OpenAPI lock 定向：15/15。
- Service 全量：609 passed；line 94.24%，branch 82.45%。
- API Client：32/32，typecheck/lint 通过。
- Admin：181/181，typecheck/lint/build 通过。
- rev13 `upgrade → downgrade → upgrade → alembic check` 通过。
- rev13 seed 实查：`quick_replies.read`、`quick_replies.write`、`menu.quick-replies`。
- OpenAPI 锁双跑 SHA-256 一致：`e53e73bc9ca9b20de6659bb9d5fa8d933f33beb685785439898a052577680430`；112 个 `$ref` 可解析。

## T06-A1H 加固复验

| 检查 | 实际结果 |
| --- | --- |
| 话术管理首屏 | 100 条，显示“加载更多话术” |
| 点击加载更多 | 总行数变为 105，后续记录可访问 |
| 复用旧 cursor 并改变 q | 400 INVALID_REQUEST |
| 会话页服务端搜索 | 输入 `T06AH-101` 后选择器精确返回 1 条 |
| quick reply 读取失败 | 自动测试确认消息、会话和回复编辑区继续可用，只显示局部警告 |

浏览器结果：

```json
{
  "authenticated": true,
  "first_page_rows": 100,
  "after_load_more_rows": 105,
  "cursor_filter_mismatch_status": 400,
  "composer_search_match": 1,
  "screenshot": "/tmp/t06a1h-quick-replies-page.png"
}
```

证据：

- `/tmp/t06a1h-browser.json`
- `/tmp/t06a1h-quick-replies-page.png`
- `scripts/t06a1h_browser_acceptance.py`

临时 101 条话术与权限已在验收后删除，原后端服务已恢复。

## 决定

F07.02 话术管理、分页/搜索和会话草稿插入转 connected。本文验收当时 F09 尚未实施；F09 随后由 T06-A2F 单独完成并通过验收，见[API09 验收](API09-T06A2F-LOCAL-MANUAL-TEST.md)。F07.01 网站客服、F07.03 翻译、真实公开访客端和其他未批准能力继续保持未完成；审计、软停用保留和组织层级授权继续由后续决策处理。

## REV-014 复查增补（2026-10-25）

- 修复同幂等键并发首建的间隙锁风险、24 小时到期记录永久占用、原 If-Match 重放 DELETE 返回 409，以及 `%/_` 被当作 SQL 通配符。
- 新增真实 MySQL 回归覆盖过期键复用、并发收敛、DELETE 网络重试和字面搜索。
- 租户/组织隔离、M-only、CSRF、CAS、软停用、filter-bound cursor 与“只插草稿不发送”复查保持正确。
- 发布阻断仍存在：新权限不默认授予任何角色，同时角色 API 的授权天花板禁止操作者授予自己没有的权限；当前验收通过数据库临时赋权。首次授权必须另批 bootstrap/系统角色或 owner 例外方案。
- 最终回归包含 Service 全量 644 passed、line 94.47% / branch 82.90%、Admin 191/191 和 Alembic 零漂移。

2026-10-25 已采用受控部署 bootstrap 关闭首次授权缺口。运维 CLI 对现有租户角色一次性追加 T06 六项权限，完整预校验后原子写入；实际变化时失效旧成员会话并写 system actor 审计，重复执行不重复失效。REV-014 转 passed。
