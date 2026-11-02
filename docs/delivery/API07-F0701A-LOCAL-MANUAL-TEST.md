# API07 / F07.01-A 网站客服管理端本地验收

日期：2026-10-25。范围：管理端网站客服会话内核。公开访客创建、邀请接受/拒绝、发布页绑定和访客实时在线仍属 F07.01-B/T09。

## 环境

| 项 | 值 |
| --- | --- |
| 管理端 | `http://127.0.0.1:5174` |
| 后端 | `http://127.0.0.1:8101` |
| 数据库 | `wa_f0701a_acceptance_test`，rev18 `d5a8b0c2e4f6` |
| 浏览器 | 隔离 headless Chrome，CDP `127.0.0.1:19224` |
| 身份 | `acme-f0701a` 下 `support-a` / `support-b`，验收后保留在独立测试库 |
| 数据 | 两条内部创建的 open 会话，各有一条访客 seq1 消息 |

公开入口未实现，因此会话与 visitor_session_id 由受控验收种入；`publication_id` 为 null，符合 A/B 边界。

## 浏览器流程

| 编号 | 操作 | 实际结果 |
| --- | --- | --- |
| A07-MAN01 | support-a 登录并打开 `/customer-service` | 页面显示 `F07.01-A · connected`，列表显示 2 条真实会话 |
| A07-MAN02 | 打开目标会话并接手 | 200；状态 open→assigned，A 成为负责人，版本 1→2，原未读仍为 1 |
| A07-MAN03 | 明确点击“标记已读” | A 的 my_read_seq=1、unread=0；未由接手动作代替已读 |
| A07-MAN04 | 点击隐藏此前并确认 | 204；A 的 hidden_before_seq=1，消息未删除；A 仍可见 seq2 回复 |
| A07-MAN05 | 发送站内回复 | 201；新消息 seq2，正文进入页面，不经过 WhatsApp |
| A07-MAN06 | 将会话转交 support-b | 200；负责人变为 B，status 仍 assigned |
| A07-MAN07 | support-b 登录并打开同一会话 | B 的 unread=1、my_read_seq=0，仍能看到 seq1；A 的隐藏/已读不影响 B |
| A07-MAN08 | B 执行等待访客 → 解决 → 关闭 | assigned→waiting→resolved→closed，版本和陈旧 If-Match 拒绝由 API 回归覆盖 |

真实脚本首次运行还暴露了一个前端缺陷：动作表直接提取 `api.waitVisitorConversation` 等方法后调用，丢失客户端实例 `this`，页面显示 `Cannot read properties of undefined (reading 'request')`。修复为显式调用实例方法并增加组件回归后，完整浏览器流程通过。

## 结果

```json
{
  "tenant": "acme-f0701a",
  "a_detail_status": "assigned",
  "a_assignee_is_b": true,
  "a_read_seq": 1,
  "a_hidden_before_seq": 1,
  "a_visible_sequences": [2],
  "b_unread_before_read": 1,
  "b_final_status": "closed",
  "reply_present": "F07.01-A 管理端回复"
}
```

证据：

- `/tmp/f0701a-browser.json`
- `/tmp/f0701a-customer-service.png`
- `/tmp/f0701a-seed.json`
- `scripts/f0701a_browser_acceptance.py`

## 自动化门禁

- rev18 isolated migration + downgrade/upgrade/check：通过。
- Web-support backend/contract tests：9 passed。
- Service 全量：698 passed，line 94.52% / branch 82.51%。
- Admin：195 passed；typecheck、lint、build 通过。
- API Client：34 passed；typecheck、lint 通过。
- 运行时 OpenAPI 双跑 SHA-256：`4c3a6b77f46f96b5843e6a6cc2e8483559fbc029f4c04d9606571f87818164cd`。

## 决定与边界

`F07.01-A` 管理端内核满足管理端 claim/transfer/wait/resolve/close、幂等消息、成员独立已读/隐藏和真实页面验收，注册表转 `connected`。F07.01 整体仍为部分完成：公开访客会话创建、公开消息读取/已读、邀请和 publication 绑定未实现，F07.01-B/T09 继续 planned。
