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

### 基线

| 项 | 当前值 |
| --- | --- |
| 分支 | `feat/t06a-quick-replies` |
| 实现提交 | `46f350c` |
| 功能状态 | F07.02 connected |
| 独立技术复查 | REV-014 GPT review pending |
| 合并状态 | 未合并 `main` |

### 直接影响

| 编号 | 功能 | 变更前 | 变更后 | 边界 |
| --- | --- | --- | --- | --- |
| F07.02 | 话术管理 | `/quick-replies` 是通用演示页 | M 可真实列表、查看、创建、编辑和软停用话术 | 不提供外发或客服会话能力 |
| F07.02 | 范围控制 | 没有 quick reply 数据 | 支持租户公共和单一本组织话术，跨范围统一 404 | 没有组织层级继承 |
| F07.02 | 会话草稿 | 只能手工输入文本 | 可选择已启用话术填充草稿；替换非空草稿需确认 | 不自动发送，不创建 outbound message |
| API07 | 共享客户端 | 没有 quick reply 方法和 DTO | 新增 5 个客户端方法和核心 schema/信封类型 | K/P/S 客户端入口不开放 |

### 跨层影响

| 层 | 影响 |
| --- | --- |
| 数据库 | rev13 新增 `quick_replies`；tenant+id 主键、可选 organization_id、created_by、version、组合 FK 和查询索引 |
| 权限字典 | 新增 `quick_replies.read`、`quick_replies.write` 和 `menu.quick-replies` |
| 角色授权 | 迁移不自动把新权限绑定给租户管理员或既有角色；上线后必须由有授权权限的成员显式分配 |
| MFA 语义 | 两个 quick reply 权限没有加入 `ADMIN_PERMISSIONS`；持有写权限不会单独触发管理员 MFA |
| restricted 会话 | quick reply 权限不在 restricted 白名单，受限租户会话不能读取或修改话术 |
| M 鉴权 | 所有端点只接受 M 会话；读取和写入分别按 read/write 精确授权 |
| K 鉴权 | K 中间件不允许 quick reply 路由；K 请求返回 401，且不进入有效 K 调用观测 |
| P/S 身份 | P 与 S Cookie 不能使用这些端点；S 能力注册表也没有 quick reply 条目 |
| 组织语义 | `organization_id=null` 对全租户可见；非空只对当前成员完全相同 organization_id 可见；父子组织不自动继承 |
| 全局话术写权 | 任何拥有 `quick_replies.write` 的成员都可创建或修改租户公共话术；当前没有 tenant-owner 专属门 |
| HTTP | POST 要求 CSRF+Idempotency-Key；PATCH/DELETE 要求 CSRF+If-Match；GET 详情与写响应返回 ETag |
| 幂等 | POST 在同 actor+key+hash 下返回原资源，首次 201、重放 200；同 key 不同 hash 返回 409 |
| 删除语义 | DELETE 仅把 enabled 设为 false 并递增 version，可再次通过 PATCH 启用；没有物理删除接口 |
| API Client | 新增 `list/get/create/update/disableQuickReply`；管理端使用生成的 request/view 类型 |
| 管理页面 | `/quick-replies` 从 demo-only 转 connected；无读权限不展示本地假数据，无写权限隐藏变更入口 |
| 会话页面 | 有 `quick_replies.read` 时额外请求启用话术；替换草稿前确认；选择动作不调用发送接口 |
| 迁移入口 | `migrations/env.py` 注册 quick reply metadata，避免 autogenerate 误报删表 |
| 现有消息链 | M 会话读取/发送/分配/已读、Evolution adapter、message worker 和回执逻辑未改变 |

### 数据与部署影响

- rev13 是新增表，不需要回填既有业务数据；既有租户升级后话术列表为空。
- 数据库组合外键保证 organization_id 和 created_by 与 tenant_id 一致，服务层再做可访问范围校验。
- 降级到 rev12 会删除 quick_replies 表、两个权限和菜单；表内话术不会保留。
- 软停用记录永久保留在当前 schema 中，标题、分类、正文和 created_by 不会自动清理。
- 本地验收升级后的数据库为 rev13；临时权限、话术和测试身份变更已清理。
- 生产部署前必须为目标角色分配权限；未分配时菜单不可见、API 返回 403，这不代表服务部署失败。

### 兼容性与性能影响

- OpenAPI 新增 2 条路径和 4 个核心 schema；旧接口返回结构和鉴权语义保持兼容。
- 新 POST 的消费者必须同时处理首次 201 和幂等重放 200，并按 ETag/Location 读取版本与资源。
- `/conversations` 对具有 quick reply 读权限的成员新增一次 `quick_replies?enabled=true&limit=100` 请求。
- `/quick-replies` 管理页和会话选择器当前都只取前 100 条，没有前端翻页或“加载更多”。
- 当前列表 cursor 复用通用 `created_at_cursor_page`，只绑定 tenant 与锚点；改变 q/enabled/organization_id 后旧 cursor 尚未返回 400。
- 管理页和会话页都退出时不会缓存话术正文；正文只在页面内存和正常 HTTP 响应中存在。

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

### 已记录的剩余风险

| 风险 | 影响 | 当前处理 |
| --- | --- | --- |
| cursor 未绑定 q/enabled/organization_id | 改变筛选后复用旧 cursor 可能得到非预期后续页，违反通用筛选游标口径 | 本批记录；进入 REV-014，后续补过滤指纹或移除公开 cursor |
| 列表最多 100 条 | 话术超过 100 个时，管理页和会话选择器无法访问后续记录 | 本批记录；后续接前端游标分页 |
| 会话页依赖 quick reply 请求 | quick reply 读取失败会使整个 `/conversations` 加载失败，即使消息 API 正常 | 本批记录；后续把话术降级为可选局部能力 |
| 无独立审计记录 | 只能看到行内 created_by/version/时间，不能完整回答谁在何时停用/启用了什么旧值 | 本批记录；等待审计范围和 DEC05 |
| 软停用数据无清理策略 | 正文长期保留，缺少物理删除、导出入和保留期 | 本批记录；由 DEC05/隐私能力统一处理 |
| 组织权限采用精确匹配 | 父组织成员不自动看到子组织话术，子组织也不继承父组织话术 | 当前设计选择；若需要层级授权另立契约 |

### 未关闭门禁

- REV-014：T06-A1 等待 GPT/独立技术复查。
- REV-003：quick reply OpenAPI 变化随本批复查。
- REV-001：功能分支仍禁止合并 `main`。
