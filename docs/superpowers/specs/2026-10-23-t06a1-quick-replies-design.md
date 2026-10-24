# T06-A1 Quick Replies Design

日期：2026-10-23。范围：F07.02 话术库及会话草稿插入。翻译、网站客服访客会话、关键词扫描、WhatsApp 外发和额度计费不在本批。

## 目标

租户成员可管理不会被自动发送的文本话术，并在微信群聊工作台把话术插入当前草稿。话术支持租户公共和单一组织专属两种可见范围，具备租户隔离、权限门、CAS 更新、创建幂等和软停用。

## 方案选择

1. **租户公共 + 可选组织专属（采用）**：`organization_id=null` 表示全租户可用，非空时只对同组织成员可见。保留通用话术，同时满足 AC07.02 的跨组织隔离。
2. 每条话术必须绑定组织：隔离最严格，但无法维护租户通用话术，数据和运营成本更高。
3. 仅做租户级话术：实现最简单，但无法满足跨组织访问验收，不能标记 F07.02 完成。

## 数据模型

新增 `quick_replies`：

| 字段 | 类型 | 规则 |
| --- | --- | --- |
| `tenant_id` | UUID | 复合主键，租户隔离 |
| `id` | UUID | 复合主键 |
| `organization_id` | UUID? | 空为租户公共；非空必须属于同租户 |
| `title` | VARCHAR(80) | 必填，去首尾空白后非空 |
| `category` | VARCHAR(40)? | 可选，去首尾空白后空串转为 null |
| `body` | VARCHAR(4096) | 必填，去首尾空白后非空 |
| `enabled` | Boolean | 默认 true；DELETE 软停用 |
| `created_by` | UUID | 创建成员，复合外键 |
| `created_at/updated_at/version` | 公共列 | version 用于 If-Match CAS |

索引按 `tenant_id + organization_id + enabled + created_at + id` 设计，并为 `created_by` 和租户复合外键提供约束。

新增权限 `quick_replies.read`、`quick_replies.write` 和菜单 `menu.quick-replies`（路由 `quick-replies`，读取权限）。本批不把写权限默认授予任何角色，部署者通过现有角色管理显式授权。

## 可见性与权限

- 所有端点仅接受 M 会话，不接受 K/P/S 身份。
- 列表和详情要求 `quick_replies.read`。
- 创建、编辑、停用要求 `quick_replies.write`，写请求检查 Origin/CSRF。
- 租户公共话术对所有具有读取权限的成员可见。
- 组织专属话术只对 `member.organization_id` 与记录 `organization_id` 相同的成员可见。
- 当前成员没有组织时可创建公共话术；创建或选择组织专属话术返回 403。
- 跨组织或跨租户详情统一返回 404，不泄露资源存在性。
- 组织归属创建后不可修改，避免绕过范围检查转移资源。

## API

### List

`GET /api/v1/quick-replies`

query：

- `q`：最多 100，匹配标题或分类的字面子串；
- `enabled`：可选；
- `organization_id`：可选；只允许当前可见范围；
- `limit`：1-100，默认 20；
- `cursor`：租户内游标。

返回 `ListEnvelope<QuickReplyView>`。

### Detail

`GET /api/v1/quick-replies/{id}` -> `SingleEnvelope<QuickReplyView>`，返回 ETag。

### Create

`POST /api/v1/quick-replies` + `Idempotency-Key` + CSRF -> 201 `QuickReplyView`，返回 Location、ETag。

请求：

```json
{
  "title": "欢迎语",
  "category": "售前",
  "body": "您好，感谢咨询。",
  "enabled": true,
  "organization_id": null
}
```

同一 actor、`Idempotency-Key` 和请求 hash 重放返回原资源；同 key 不同内容返回 409。

### Patch

`PATCH /api/v1/quick-replies/{id}` + `If-Match` + CSRF

允许修改 `title/category/body/enabled`。缺 If-Match 返回 428，版本过期返回 409，成功后 version 加一并返回 ETag。`organization_id` 不在 PATCH 闭集内。

### Disable

`DELETE /api/v1/quick-replies/{id}` + `If-Match` + CSRF -> 204。

DELETE 只设置 `enabled=false` 并递增 version，不物理删除。已停用资源重复停用保持幂等 204。

错误码：

- 未登录 401 `AUTH_REQUIRED`
- 缺权限 403 `FORBIDDEN`
- 跨范围或不存在 404 `RESOURCE_NOT_FOUND`
- 创建参数错误/未知字段 400/422
- 幂等 key 内容冲突或版本冲突 409 `STATE_CONFLICT`
- 缺 If-Match 428 `PRECONDITION_REQUIRED`

## 前端

新增真实 `QuickRepliesView.vue`：

- 列表、搜索、启用状态筛选；
- 权限门：读取失败不回退演示；
- 创建/编辑弹窗，支持公共或本组织范围；
- PATCH/DELETE 发送 ETag；
- 错误信息带 HTTP 状态、业务码和 trace_id。

现有 `/conversations` 编辑区增加话术选择：

- 仅具有 `quick_replies.read` 且加载到启用话术时显示；
- 选择只插入草稿，不调用发送 API；
- 非空草稿被替换前必须确认；
- 服务端错误显示在现有错误区，不伪造插入成功。

## 安全与兼容性

- 查询和详情都先应用租户与组织可见条件，再返回 DTO。
- Idempotency record、quick reply 和 ETag 版本在同一事务提交。
- 话术正文允许进入管理页面和会话草稿，但不进入审计日志或控制台日志。
- 本批新增 rev13 表与权限；回滚删除表、权限和菜单，并能从 rev13 降回 rev12。
- 开放 API、K scope、WhatsApp 供应商、消息 worker 和现有会话发送语义不变。

## 测试与完成条件

- 迁移测试覆盖 `rev12 -> rev13 -> rev12 -> rev13` 和 `alembic check`。
- API 测试覆盖鉴权、权限、租户、组织、幂等、CAS、软停用和 OpenAPI M-only。
- UI 测试覆盖真实 CRUD、错误展示、话术插入不发消息和草稿替换确认。
- 真实浏览器验证创建、编辑、停用、插入草稿；Network 中没有消息发送请求。
- Service 全量、line/branch 80% 独立门禁、Ruff、mypy、API Client 与 Admin 全套门禁通过。

