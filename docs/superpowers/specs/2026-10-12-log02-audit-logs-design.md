# LOG02 审计日志设计

日期：2026-10-12
状态：设计稿，待用户审阅
范围：T01/T02 横切维护；不扩展 T03+ 业务功能，不实施外部日志采集。

## 1. 目标与边界

LOG02 为平台和租户业务操作提供可查询的追加式审计事实。它记录谁在什么请求中对哪个资源执行了什么操作，以及操作是否成功。它服务于安全追溯和业务责任界定，和 LOG01 的运行诊断日志分开：LOG01 记录请求状态、耗时和错误分类；LOG02 记录获准纳入审计的业务动作。

本阶段只实现审计模型、迁移、写入服务、权限隔离和一个代表性业务链路。暂不实现审计查询 API、日志采集系统、导出、轮转和自动清理。DEC05 最终确认前不删除审计行。

## 2. 已确认的决策

- 成功操作及其状态变更与业务事务使用同一个 SQLAlchemy Session 和数据库事务。业务事务回滚时，相关审计行也回滚。
- 业务拒绝暂不写 `audit_logs` 或 `platform_audit_logs`。拒绝信息由 LOG01 运行日志承载，避免在失败语义、失败留存和跨事务写入未冻结时建立不可逆合同。
- 初步保留候选为 180 天；本阶段只在文档中记录候选，不实现清理任务，最终策略由 DEC05 确认。
- 审计日志只追加：应用层没有更新和删除接口，数据库权限和代码审查均按只追加约束设计。

## 3. 数据模型

### 3.1 `audit_logs`

租户业务审计表。字段候选如下：

| 字段 | 类型/约束 | 语义 |
| --- | --- | --- |
| `id` | `BINARY(16)` PK | 审计行 ID |
| `tenant_id` | `BINARY(16)` 非空，复合外键绑定租户 | 所属租户 |
| `actor_id` | `BINARY(16)` 非空 | 执行动作的用户或 API 主体 |
| `actor_type` | 固定枚举 `member`/`api_key`/`system` | 操作者类型；本阶段只启用已存在的 member 路径 |
| `action` | `VARCHAR(100)` 非空 | 代码中固定登记的动作名 |
| `resource_type` | `VARCHAR(40)` 非空 | 资源类型 |
| `resource_id` | `BINARY(16)` 可空 | 资源 ID；批量或无单一资源时为空 |
| `result` | `CHAR(8)`，`success`/`failure` | 本阶段只写 `success` |
| `trace_id` | `VARCHAR(64)` 非空 | LOG01 请求 ID |
| `redacted_diff` | `JSON` 可空 | 仅允许固定白名单字段的脱敏前后差异 |
| `created_at` | `DATETIME(6)` 非空 | 事件时间 |

索引：`(tenant_id, created_at, id)`、`(tenant_id, actor_id, created_at, id)`、`(tenant_id, resource_type, resource_id, created_at, id)`。所有查询范围必须先带可信租户上下文；本阶段不公开查询接口。

### 3.2 `platform_audit_logs`

平台 P 面审计表，避免把 `NULL tenant_id` 当成权限边界：

| 字段 | 类型/约束 | 语义 |
| --- | --- | --- |
| `id` | `BINARY(16)` PK | 审计行 ID |
| `actor_id` | `BINARY(16)` 可空 | 平台成员；系统事件可为空 |
| `actor_type` | 固定枚举 `platform_member`/`system` | 操作者类型 |
| `action` | `VARCHAR(100)` 非空 | 固定动作名 |
| `target_tenant_id` | `BINARY(16)` 可空 | 被操作租户；平台级动作可为空 |
| `resource_type` | `VARCHAR(40)` 非空 | 资源类型 |
| `resource_id` | `BINARY(16)` 可空 | 资源 ID |
| `result` | `CHAR(8)`，`success`/`failure` | 本阶段只写 `success` |
| `trace_id` | `VARCHAR(64)` 非空 | LOG01 请求 ID |
| `redacted_metadata` | `JSON` 非空 | 固定白名单的脱敏元数据，不放业务正文 |
| `created_at` | `DATETIME(6)` 非空 | 事件时间 |

索引：`(created_at, id)`、`(actor_id, created_at, id)`、`(target_tenant_id, created_at, id)`。P 面查询接口不在本阶段实现。

### 3.3 约束与写入白名单

动作名、资源类型和可写差异字段必须在代码中有固定注册表；业务调用方不能传入任意 JSON 字段名。差异值只允许标量、短字符串或 ID，不能包含秘密字段。注册表需要明确拒绝 `password`、`token`、`secret`、`cookie`、`authorization`、`mfa`、`otp`、`uri`、`body`、`query`、`sql` 等字段名及其大小写变体。

`trace_id` 从当前请求上下文取得；没有 HTTP 请求的系统任务必须显式传入系统上下文，不能默认使用用户身份。

## 4. 事务与调用边界

审计写入函数接收现有 SQLAlchemy `Session`，只执行 INSERT 和 flush，不调用 `commit()`、`rollback()` 或创建独立 Session。业务服务负责在同一个事务中调用业务写入和 `record_*_audit()`，最终由业务服务一次提交。

代表性第一条链路建议选 P4 支持访问审批：审批成功时在同一 Session 内创建 grant、更新 request decision、写 `audit_logs` 或 `platform_audit_logs`，任一失败全部回滚。该链路已有明确的 L6 “grant + decision + audit 同事务”记账，可以用来闭合已登记缺口。

第二条链路暂不实现；角色改权、租户状态变更、平台租户创建等动作只在注册表和任务计划中登记，避免扩大本阶段。

业务拒绝在权限检查、状态检查或输入校验阶段发生时，不写审计表。系统应继续通过 LOG01 记录错误码、状态码和 trace_id。

## 5. 权限和租户隔离

- `audit_logs` 行必须绑定租户；写入前由服务层从可信会话或已验证资源上下文取得 `tenant_id`，不能从请求 JSON 直接信任。
- P/M/S 会话不互换。M 或 S 不能写 `platform_audit_logs`；P 不能使用 M 的租户审计写入路径。
- 本阶段无查询 API，因此不新增读取权限；未来查询需单独定义 `audit.read` 与 `platform.audit.read` 的租户/P 面守卫。
- 审计写入失败属于业务事务失败：如果 INSERT 或 JSON 校验失败，整个业务动作回滚并由 LOG01 记录 500。不能静默吞掉成功动作的审计失败。

## 6. 错误和恢复

- 审计行 INSERT 失败：回滚业务事务，返回统一 `INTERNAL`，不向客户端暴露 SQL 或 JSON 细节。
- 审计字段超长、非法动作或敏感字段：在服务边界拒绝，业务事务回滚；测试必须证明没有部分业务写入。
- 业务事务回滚：审计行不残留。
- 未来的审计查询、清理、导出失败不属于本阶段；不得通过当前写入服务临时添加删除或修复接口。

## 7. 实施文件与迁移

拟修改/新增：

- `Service/app/modules/identity/models.py`：新增两个模型及索引/约束。
- `Service/app/modules/identity/audit.py`：固定动作注册表、脱敏白名单和两个写入函数。
- `Service/migrations/versions/<rev>_audit_logs.py`：新增两表和索引，按现有单 head 规则接在 `1d2c12068b6a` 后。
- `Service/app/modules/identity/support_access.py` 或其实际审批服务文件：在成功审批同一 Session 内写租户/平台审计。
- `Service/tests/integration/identity/test_audit_logs.py`：真实 MySQL 迁移、成功写入、回滚、租户隔离、敏感字段拒绝和 L6 审批链路。
- `Service/tests/unit/identity/test_audit.py`：注册表和脱敏边界。
- `Service/app/modules/identity/README.md`、`Service/tests/integration/README.md`、`docs/quality/ACCEPTANCE.md`、`docs/WORK-LOG.md`：同步实际证据。

不修改 `OPENAPI-31.json` 或生成 TS 客户端，因为本阶段没有新增 HTTP API。

## 8. 验收标准

1. migration upgrade/downgrade/upgrade 在真实 MySQL 8.4 测试库通过，单 head 无漂移。
2. 成功审批同时产生 grant、decision 更新和一条审计行；三者同事务提交。
3. 任一审计 INSERT/白名单校验失败时，grant 和 decision 均不残留。
4. 租户审计行只能由可信租户上下文写入；跨租户资源不会被写到错误租户。
5. P 面审计与租户审计使用不同模型和调用入口；M/S 不能写平台表。
6. 审计行不包含密码、token、MFA、Cookie、Authorization、请求正文、SQL 或秘密字段。
7. 审计写入不调用 commit/rollback，不创建独立数据库会话。
8. 现有 LOG01 运行日志仍记录错误状态和 trace_id；没有查询 API、清理任务或外部采集系统被冒充为已完成。

## 9. 未决事项

- DEC05 最终保留期、清理窗口、备份/擦除要求。
- 审计失败时是否始终 fail-closed；本设计选择成功动作 fail-closed，需在 DEC05/LOG02 任务批准中记录。
- `actor_type=api_key/system` 的正式来源与生命周期；本阶段不伪造调用方。
- 审计查询 API 的字段白名单、分页、导出权限和 P/M/S 读取边界。
