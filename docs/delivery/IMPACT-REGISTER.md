# Impact Register

日期：2026-10-23。本文件集中记录已实施批次对其他功能、身份面、契约、前端、数据、观测和审核门禁的影响。这里记录的是影响范围，不替代 API 契约、验收标准或用户批准。

<a id="impact-001"></a>

## IMPACT-001：T05-C K 会话与消息只读

### 基线

| 项 | 当前值 |
| --- | --- |
| 功能分支 | `feat/api04-dashboard-catalog` |
| 实现提交 | `c28934b` |
| `main` | `dff82b4`，未合并 |
| 用户批准范围 | K 在明确连接范围内只读会话和消息正文 |
| 实现状态 | accepted |
| 独立技术复查 | REV-004 GPT review pending |

### 直接影响

| 编号 | 功能 | 变更前 | 变更后 | 边界 |
| --- | --- | --- | --- | --- |
| F06.01 | 会话与消息读取 | K API key 无会话读取能力 | K 使用 `messages.read` 可读取授权连接内的会话列表、会话详情、消息历史和消息详情 | 不支持任何 K 写操作或 reply-bases |
| F08.01A | API key 管理 | scope 固定为 `connections.read` | `/api-keys` 支持 `connections.read`、`messages.read` 单独或组合授权 | 每个 key 仍必须选择至少一个连接 |
| F08.02A | API 请求观测 | 仅连接读取路由进入 K 请求观测 | 四个会话/消息 GET 模板进入 `api_requests` | 只记录路由模板、状态、耗时和 trace，不记录 query、正文或 secret |

### 跨层影响

| 层 | 影响 |
| --- | --- |
| K 身份鉴权 | route 按所需权限选择 `connections.read` 或 `messages.read`；M/K 身份同时出现仍拒绝 |
| M 身份鉴权 | M 仍按原 `messages.read` 权限读取，M 搜索和成员未读行为不变 |
| 会话读取 SQL | `resource_scope.connection_ids` 在列表分页、会话详情、消息历史和消息详情查询前生效 |
| K 返回 DTO | 使用 `ApiConversationView`，不返回 `unread_count` 和 `assigned_membership_id`；手机号保持脱敏 |
| K 搜索 | `q` 仅匹配联系人显示名；完整或部分手机号、外部 JID 均不能作为枚举入口 |
| HTTP 契约 | 四个 GET 从 M-only 调整为 M/K；所有写路径和 reply-bases 仍为 M-only |
| 开放 API | 新增 `messages.read` key scope；旧 key 不自动获得该 scope |
| 管理端页面 | `/api-keys` 增加 scope 多选；`/conversations` 工作台仍按 M 会话使用，不改为 K 登录入口 |
| API Client | 新增 `ApiConversationView`；原生 OpenAPI 类型包含 M/K 响应联合，Admin 客户端继续使用 M 形态，避免改变现有页面语义 |
| OpenAPI 与生成类型 | 运行时锁、文档 OpenAPI、生成 TypeScript 类型已同步，并通过双跑哈希和引用检查 |
| 数据模型 | 复用现有 `api_keys`、`conversations`、`messages` 和权限数据；本批没有新增表、列或 Alembic revision |
| 供应商适配 | Evolution 的扫码、连接状态、入站 webhook、发送 worker 和回执处理未修改 |

### 安全与兼容性结论

- K 会话和消息的租户及连接范围在 SQL 层收窄，范围外资源返回 404，不能借 ID 判断存在性。
- K 请求 `unread` 筛选返回 403；K 调用写接口、reply-bases、已读、归档、关注、分配或 ensure 返回 401。
- K 不能同时携带 M Cookie 使用，避免 M/K 身份歧义。
- M 原有会话、消息、发送、已读和搜索行为保持不变；M 仍可按手机号和外部会话 ID 搜索。
- `messages.read` 权限码此前已存在，本批新增的是 API key scope 接受和 K 读取路由开放，不是新的权限种子。
- 现有 API key 的 scope 不回溯变更；需要消息读取的调用方必须新建包含 `messages.read` 的 key。
- 轮换只替换 prefix、secret hash 和版本，不改变已有 key 的 scope 或连接范围。
- 消息正文向 K 开放属于用户已批准范围，但 REV-004 的独立技术复查尚未完成。

### 明确不受影响

- P 平台身份和 S 支持会话。
- API key 创建、轮换、撤销、过期和 `resource_scope` 数据结构。
- K 连接读取的既有 scope、分页和范围语义。
- M 会话工作台的页面设计和发送闭环。
- 媒体、模板、营销、群组、全量历史、在线状态、额度计费和沙箱发送。
- 数据库迁移版本；验收库仍使用 rev12。

### 验证证据

| 门禁 | 结果 |
| --- | --- |
| K、API key、conversation 定向回归 | 29/29 |
| Service 全量 | 598 passed；line 94.41%，branch 83.07% |
| 迁移 | `head → base → head`、`alembic check` 通过 |
| OpenAPI | 双跑一致；107 个 `$ref` 可解析 |
| API Client | 31/31；typecheck、lint 通过 |
| Admin | 171/171；typecheck、lint、build 通过 |
| 真实浏览器 | K 四个 GET 通过，外部 JID 搜索 0 条，范围外 404，权限边界 403/401，撤销后 401 |

证据入口：

- [T05-C 本地验收](API08-T05C-LOCAL-MANUAL-TEST.md)
- [T05-C 实施计划](../superpowers/plans/2026-10-23-t05c-k-conversation-read.md)
- [API 契约](../api/API-CONTRACT.md)
- [前端 API 接入矩阵](FRONTEND-API-INTEGRATION-MATRIX.md)
- [审核与批准登记](REVIEW-APPROVAL-REGISTER.md)
- [追踪矩阵](../traceability.json)

### 未关闭门禁

- REV-004：K 消息正文只读的实现和安全边界等待 GPT 独立技术复查。
- REV-003：本次 OpenAPI 变化需纳入当前批次独立复查。
- REV-001：功能分支仍禁止合并 `main`，等待整体复查和用户合并决定。

## IMPACT-002：T06-A1 话术与草稿插入

### 直接影响

| 编号 | 功能 | 变更 | 边界 |
| --- | --- | --- | --- |
| F07.02 | 话术管理 | 新增 M-only 话术列表、详情、创建、编辑和软停用 | 不产生外发消息 |
| F07.02 | 会话草稿 | `/conversations` 可选择启用话术插入当前草稿 | 非空草稿替换需确认，选择不调用发送接口 |
| API07 | API Client | 新增 quick reply 五个方法和两套 request/view 类型 | K 不开放 |

### 跨层影响

| 层 | 影响 |
| --- | --- |
| 数据模型 | rev13 新增 quick_replies；tenant+id 主键，可选组织范围，created_by 和复合 FK |
| 权限 | 新增 `quick_replies.read/write` 和 `menu.quick-replies`，不默认扩大现有角色 |
| HTTP | 新增 M-only CRUD；POST 要求 CSRF+Idempotency-Key，PATCH/DELETE 要求 CSRF+If-Match |
| 前端 | 话术库从 demo-only 转 connected；会话页只增加草稿选择入口 |
| 迁移入口 | `migrations/env.py` 注册 quick reply metadata，避免 autogenerate 误报删表 |
| 现有消息 | M 会话读取/发送/回执、Evolution 和 worker 未改变 |

### 明确不受影响

- 翻译 F07.03 仍受 DEC07。
- 网站客服 F07.01、关键词 F09、真实公开访客端 T09。
- K/P/S 身份、开放 API scope、WhatsApp 外发和额度计费。

### 验证证据

- 后端 quick replies + OpenAPI 锁：14/14；Service 全量 608 passed，line 94.30%，branch 82.47%。
- API Client：32/32；Admin：178/178，typecheck/lint/build 通过。
- rev13 `upgrade → downgrade → upgrade → alembic check` 通过，权限/菜单 seed 已实查。
- OpenAPI 双跑 SHA-256 一致：`e53e73bc9ca9b20de6659bb9d5fa8d933f33beb685785439898a052577680430`；112 个 `$ref` 可解析。
- 真实浏览器：UI 创建、编辑、停用成功；草稿替换后消息数 1→1，未发送。
- [验收记录](API07-T06A1-LOCAL-MANUAL-TEST.md)

### 未关闭门禁

- REV-014：T06-A1 等待 GPT/独立技术复查。
- REV-003：quick reply OpenAPI 变化随本批复查。
- REV-001：功能分支仍禁止合并 `main`。
