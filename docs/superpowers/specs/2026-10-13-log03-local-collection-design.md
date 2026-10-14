# LOG03 本地日志收集基础层设计

日期：2026-10-13
状态：设计复查修订稿，待实施计划
范围：本地开发/单机运行日志收集基础；不实现生产远程采集、告警平台或正式保留策略。

## 目标

在现有 LOG01 JSON 日志和 LOG02 审计写入基础上，增加本地文件副本、轮转和只读检索，方便开发排障和离线验收。stdout 保持现状；文件输出与 stdout 使用同一字段白名单和脱敏规则。

## 配置

新增 `Settings` 配置：

- `LOG_OUTPUT`：`stdout`、`file` 或 `stdout,file`，默认 `stdout`。
- `LOG_DIR`：通用默认 `runtime/logs`，相对路径按 Service 工作目录解析。
- `LOG_MAX_BYTES`：默认 `10485760`，范围 4096 至 1073741824。
- `LOG_BACKUP_COUNT`：默认 `5`，范围 1 至 100。

开发环境通过 `/home/agent/.local/share/wa-dev/development.env` 显式设置为 `/home/agent/.local/share/wa-dev/app-logs`；该目录与 `wa-env` 的进程日志目录 `/home/agent/.local/share/wa-dev/logs` 分离。后端和 `wa-logs` 从同一份开发配置读取；`LOG_DIR` 仍可显式覆盖。生产环境要求 `LOG_DIR` 为绝对路径，禁止指向源码敏感目录。配置非法时拒绝启动。

## 文件与轮转

当 `LOG_OUTPUT` 包含 `file` 时：

- 普通日志写入 `app.jsonl`。
- `WARNING` 及以上日志额外写入 `error.jsonl`。
- 使用大小轮转，文件达到 `LOG_MAX_BYTES` 后生成 `.1`、`.2` 等备份，最多保留 `LOG_BACKUP_COUNT` 个备份。LOG03 第一阶段只支持单进程/单实例写入；多 worker 必须使用 stdout，不能共享本地轮转文件。
- 文件写入仍使用 `JsonFormatter`，不新增自由文本格式。
- 文件目录自动创建；路径权限遵循进程用户，命令不修改目录外权限。
- 启动多次不得重复添加 handler；切换配置后不能叠加重复文件输出。
- stdout 与 file 同时开启时，同一受控事件各输出一次。
- 新建日志目录权限为 `0700`，新建日志文件及轮转文件权限为 `0600`；已有目录不自动放宽权限，`wa-logs check` 报告权限不足。文件轮转后的权限必须保持 `0600`。
- 进程只在应用启动时配置一次；相同配置的重复调用幂等。当前 `configure_logging` 的进程级初始化语义保持不变，不支持运行时热切换。测试提供公开的 `reset_logging_for_tests()` 清理 handler 和状态，验证不同配置，不直接修改私有全局标志。若未来需要生产热重配置，另立任务。

## 只读检索命令

新增用户目录命令 `wa-logs`，入口脚本位于 `/home/agent/.local/bin/wa-logs`，源码工具位于项目 `scripts/log_query.py`。命令只读，不修改日志；默认读取 `/home/agent/.local/share/wa-dev/development.env` 的 `LOG_DIR`，支持 `--log-dir` 显式覆盖，不依赖当前 shell 工作目录。用户目录入口是运行环境安装产物，项目源码中的脚本才是版本化实现：

```text
wa-logs tail [--lines N]
wa-logs errors [--lines N]
wa-logs request REQUEST_ID
wa-logs search [--event EVENT] [--status STATUS] [--level LEVEL] [--request-id REQUEST_ID]
```

检索只读取 `app.jsonl`、`error.jsonl` 及轮转文件。轮转文件按数字后缀从大到小读取，当前文件最后读取；这是按 `RotatingFileHandler` 语义形成的时间顺序（`.1` 最新备份，数字越大越旧），并使 `tail` 返回当前文件末尾的最新记录。无效过滤值报参数错误；文件不存在返回空结果和成功状态；坏 JSON 行跳过并向 stderr 报计数，不回显坏行内容。输出使用固定字段，不恢复或拼接原始消息。

## 诊断检查

`wa-logs` 增加：

```text
wa-logs check
```

检查日志目录存在/可读/权限符合、JSON 行可解析、最近日志中的 request_id/event/status 字段结构，以及 error 文件是否存在坏行。坏 JSON 行或权限不符合时返回非零；空目录和不存在的日志文件属于可诊断的空状态，返回成功。

## 安全边界

- 复用 LOG01 `JsonFormatter`，不允许 CLI 直接打印原始日志消息字段。
- 过滤器不得接受 query、Cookie、Authorization、Token、MFA、密码或请求正文作为输出字段。
- `request` 查询只按精确 request_id 比较。
- 不提供删除、清空、修改、上传或远程发送日志命令。
- 不新增 Redis、Loki、ELK、OTel、Sentry 或数据库表。
- `error.jsonl` 是 `app.jsonl` 中 WARNING 及以上记录的快速检索副本，不是第二套事实源；两个文件独立轮转并分别计算备份数量。
- `wa-env` 的进程托管日志仍写在 `/home/agent/.local/share/wa-dev/logs`，不纳入 `wa-logs` 检索；应用日志只读取 `LOG_DIR` 下的 `app.jsonl`、`error.jsonl` 和其轮转文件。

## 验收

1. `stdout`、`file`、`stdout,file` 三种配置各只创建预期 handler。
2. app/error 文件写入均为合法 JSON，错误日志按级别分流。
3. 文件达到大小阈值后轮转并遵守备份上限。
4. 多次配置初始化不重复输出。
5. `tail/errors/request/search/check` 在空目录、轮转文件、坏 JSON 和过滤条件下行为稳定。
6. 敏感哨兵值不出现在文件日志或 CLI 输出。
7. 后端写入后，CLI 使用同一开发配置能按 request_id 查询到该请求。
8. `stdout`→`stdout,file` 的配置边界有测试；进程启动内重复配置不重复输出。
9. 目录/文件/轮转文件权限满足 0700/0600；多进程共享文件明确拒绝或文档化。
10. 现有 HTTP、审计事务和 OpenAPI 契约不改变。
11. 完整后端门禁、前端检查、追踪矩阵校验通过。

## 明确不包含

本阶段不实现远程采集、跨实例聚合、告警通知、日志导出、自动保留期清理、生产 RPO/RTO 或云供应商配置。它们仍属于 LOG03/LOG04/T14 的后续范围。

## 代码框架可实施性复查

- Python 标准库提供 `logging.handlers.RotatingFileHandler`，无需新依赖；现有 `JsonFormatter` 可作为两个文件 handler 的共同 formatter。
- `Settings` 是 pydantic-settings，现有 `wa-dev backend` 会 source `development.env` 后启动后端，因此新增日志变量能沿用当前环境传递链；`wa-logs` 需要显式读取同一配置文件以避免当前工作目录差异。
- `configure_logging` 已是唯一日志装配入口，适合扩展为 stdout/file handler 工厂；必须保留进程启动一次、测试公开 reset 的语义，不能让测试之间残留文件 handler。
- 现有 `wa-env` 将进程 stdout/stderr 写入独立的 manager logs 目录，应用 JSON 文件日志使用 app-logs 子目录即可避免混读。
- `scripts/log_query.py` 可只使用标准库 `argparse`、`json`、`pathlib`，不需要 HTTP、数据库或前端契约变更。
- 当前没有阻塞实施的依赖、数据库迁移或外部服务；实施前需要把 `development.env` 的 `LOG_OUTPUT`/`LOG_DIR` 等变量和用户目录 wrapper 加入本地环境准备步骤。
