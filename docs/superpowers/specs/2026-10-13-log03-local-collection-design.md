# LOG03 本地日志收集基础层设计

日期：2026-10-13
状态：设计稿，待审阅
范围：本地开发/单机运行日志收集基础；不实现生产远程采集、告警平台或正式保留策略。

## 目标

在现有 LOG01 JSON 日志和 LOG02 审计写入基础上，增加本地文件副本、轮转和只读检索，方便开发排障和离线验收。stdout 保持现状；文件输出与 stdout 使用同一字段白名单和脱敏规则。

## 配置

新增 `Settings` 配置：

- `LOG_OUTPUT`：`stdout`、`file` 或 `stdout,file`，默认 `stdout`。
- `LOG_DIR`：默认 `runtime/logs`，相对路径按 Service 工作目录解析。
- `LOG_MAX_BYTES`：默认 `10485760`，范围 4096 至 1073741824。
- `LOG_BACKUP_COUNT`：默认 `5`，范围 1 至 100。

生产环境仍要求显式配置安全的日志目录；禁止把日志目录指向源码敏感目录。配置非法时拒绝启动。

## 文件与轮转

当 `LOG_OUTPUT` 包含 `file` 时：

- 普通日志写入 `app.jsonl`。
- `WARNING` 及以上日志额外写入 `error.jsonl`。
- 使用大小轮转，文件达到 `LOG_MAX_BYTES` 后生成 `.1`、`.2` 等备份，最多保留 `LOG_BACKUP_COUNT` 个备份。
- 文件写入仍使用 `JsonFormatter`，不新增自由文本格式。
- 文件目录自动创建；路径权限遵循进程用户，命令不修改目录外权限。
- 启动多次不得重复添加 handler；切换配置后不能叠加重复文件输出。
- stdout 与 file 同时开启时，同一受控事件各输出一次。

## 只读检索命令

新增用户目录命令 `wa-logs`，入口脚本位于 `/home/agent/.local/bin/wa-logs`，源码工具位于项目 `scripts/log_query.py`。命令只读，不修改日志：

```text
wa-logs tail [--lines N]
wa-logs errors [--lines N]
wa-logs request REQUEST_ID
wa-logs search [--event EVENT] [--status STATUS] [--level LEVEL] [--request-id REQUEST_ID]
```

检索只读取 `app.jsonl`、`error.jsonl` 及轮转文件，按文件名排序后输出 JSON 行。无效过滤值报参数错误；文件不存在返回空结果和成功状态；坏 JSON 行跳过并向 stderr 报计数，不回显坏行内容。输出使用固定字段，不恢复或拼接原始消息。

## 诊断检查

`wa-logs` 增加：

```text
wa-logs check
```

检查日志目录可读、JSON 行可解析、最近日志中的 request_id/event/status 字段结构，以及 error 文件是否存在坏行。检查结果不判断“业务正确”，只报告收集层状态。

## 安全边界

- 复用 LOG01 `JsonFormatter`，不允许 CLI 直接打印原始日志消息字段。
- 过滤器不得接受 query、Cookie、Authorization、Token、MFA、密码或请求正文作为输出字段。
- `request` 查询只按精确 request_id 比较。
- 不提供删除、清空、修改、上传或远程发送日志命令。
- 不新增 Redis、Loki、ELK、OTel、Sentry 或数据库表。

## 验收

1. `stdout`、`file`、`stdout,file` 三种配置各只创建预期 handler。
2. app/error 文件写入均为合法 JSON，错误日志按级别分流。
3. 文件达到大小阈值后轮转并遵守备份上限。
4. 多次配置初始化不重复输出。
5. `tail/errors/request/search/check` 在空目录、轮转文件、坏 JSON 和过滤条件下行为稳定。
6. 敏感哨兵值不出现在文件日志或 CLI 输出。
7. 现有 HTTP、审计事务和 OpenAPI 契约不改变。
8. 完整后端门禁、前端检查、追踪矩阵校验通过。

## 明确不包含

本阶段不实现远程采集、跨实例聚合、告警通知、日志导出、自动保留期清理、生产 RPO/RTO 或云供应商配置。它们仍属于 LOG03/LOG04/T14 的后续范围。
