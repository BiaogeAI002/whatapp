# 日志缺口报告（运行/调试/审计/安全/性能）

版本：0.2.0-draft。初稿日期：2026-09-24；Codex 复查更新：2026-10-16。状态：**候选方案与已实施 LOG01/LOG03 本地基础层并存；LOG02、LOG03 远程收集与 LOG04 仍未实施**。复查基线：main dff82b4；不改变 DEC/T/AC 状态。历史基线保留用于追溯，不代表当前代码状态。

## 1. 实施前基线（历史记录）

| 设施 | 位置 | 实测行为 |
| --- | --- | --- |
| 结构化应用日志 | `Service/app/core/logging.py` | JSON 行（ts/level/logger/msg/request_id/exc）→ stdout；root 级别**硬编码 INFO**；幂等初始化 |
| 全链路追踪 ID | `Service/app/core/request_id.py` | 每条日志与每个错误封套带 request_id/trace_id |
| 未处理异常 | `Service/app/core/errors.py:125` | 仅兜底 500 走 `logger.exception`（含堆栈） |
| secret 不落日志红线 | `PRD.md`/T01 设计 | 已成文规则，实现未配置字段白名单或通用脱敏保证；异常字符串、第三方 logger 的敏感内容需单独验证 |

## 1.1 当前状态（2026-10-16）

| 工作包 | 当前状态 | 证据与边界 |
| --- | --- | --- |
| LOG01 | 已实施 | 受控 JSON 访问/错误日志、请求关联、等级配置和 Uvicorn 日志去重；不等于业务审计 |
| LOG03 本地基础层 | 已实施 | JSON 文件副本、大小轮转、权限检查和 `wa-logs` 只读检索；不含远程运输、聚合、告警和自动清理 |
| LOG02 | 未实施 | 审计表、同事务业务审计、安全事件留痕和失败语义仍待独立批准 |
| LOG03 远程层 | 未实施 | 未接入收集、检索、告警、保留和恢复系统 |
| LOG04 | 未实施 | 通知投递、Worker 轨迹、性能度量和 SQL 调试开关仍未接入 |

## 2. 缺口清单

| # | 日志类型 | 应有能力 | 现状 | 等级 | 方案依据 | 建议归属 |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | **运行日志·访问面** | 结构化请求日志（method/path/status/耗时/actor） | uvicorn 默认**文本** access log，与 JSON 应用日志混流；`configure_logging` 只清 root handler，uvicorn logger 不走 JSON | HIGH | T01 设计"结构化 JSON"未覆盖访问面 | 独立小任务（core/logging 扩展） |
| 2 | **运行日志·级别管理** | 环境驱动级别/采样/输出目标 | 级别硬编码 INFO，无 env 开关，无文件/轮转 | MEDIUM | 方案未写 | 随 #1 同任务 |
| 3 | **调试日志** | 开发期 SQL/查询/请求细节开关 | `db.py` `echo=False` **硬编码**；无 SQL 慢查询面；无请求调试钩子（响应体/请求体**有意不记**——保持红线） | MEDIUM | 方案未写；"错误可诊断"要求调试通道存在 | 独立小任务（dev-only 开关，默认关） |
| 4 | **错误日志·业务面** | 业务错误（ServiceError/AppError）入日志（code/status/trace_id/路径） | **零日志**——4xx/5xx 业务路径只回 trace_id，服务端无任何痕迹；仅未处理异常有记录 | **HIGH** | PRD"错误可追踪"（仅部分兑现） | 独立小任务（errors.py handler 内一行级日志） |
| 5 | **审计日志** | 谁在何时对什么做了什么（业务审计） | **零实现**：`audit_logs`/`platform_audit_logs` 未建模未迁移 | **HIGH**（方案已承诺） | DATA-MODEL-SPEC §3.4 三表定义 + API21 `GET /audit-logs` + CODE-FLOWS 五处"同事务审计" + P4 评审挂起的 L6 审计腿 | **租户/平台两张审计表候选任务**（notification_logs 属通知域，另受 DEC07；业务审计不依赖收集系统） |
| 6 | **安全日志** | 登录成败/节流锁定/MFA 事件/权限拒绝/会话撤销 | **零日志**（全部静默；只有 DB 计数器行） | HIGH | 方案未写（安全事件留痕是上线门槛常识） | 与 #5 同批（安全审计事件进 audit_logs） |
| 7 | **性能日志** | 延迟分布/慢查询/作业耗时 | 零 | MEDIUM | 方案未写 | T14 配套（监控选型后） |
| 8 | **通知日志** | 邮件/短信投递留痕 | 零实现（表已设计） | 低（DEC07 卡） | DATA-MODEL-SPEC `notification_logs` + API21 `GET /notification-logs` | 随 DEC07 外发域 |
| 9 | **作业日志** | job_runs 的执行轨迹/错误细节 | 半：`job_runs.error_code` 有列，无执行日志轨迹 | LOW | SM12/L5 | 随 T12 worker |
| 10 | **收集/运输/检索/告警** | 采集→运输→聚合→检索→告警 | **完全未建**（无 Loki/ELK/Fluentd/OTel/Sentry 任何组件；infra/ 仅 MySQL compose） | **HIGH**（上线门槛依赖） | 方案空白；ARCHITECTURE §6 备份/恢复/告警项依赖它；T14 只承诺"手册" | **T14 前置设计项**：DEC05 保留期 + 选型 DEC 先行 |
| 11 | **保留/脱敏规范** | 日志保留期、脱敏级别、可导出范围 | 半：secret 红线与 DEC05 审计 365 天默认值已冻结；LOG02 物理清理和导出仍未实现 | MEDIUM | DEC05 approved；实施待 T14 | 清理、导出与恢复验收 |

## 3. 影响面（谁在等这些日志）

1. **P4 支持访问面**：L6 明文"创建 grant+改 decision+**记 audit 同事务**"——audit 表不落库，该腿永久悬空（已记账 P4 Task 5）。
2. **CODE-FLOWS 五条主流**：租户创建/角色修改/支持访问/配置发布/沙箱支付全部承诺"同事务审计"——当前全部无处可写。
3. **API21 文档中的拟建查询面**：`GET /audit-logs`、`GET /notification-logs` 是拟建契约端点，尚不能因文档存在而视为已批准实现；无表无路由时不可用。
4. **T14 交付物**：部署/告警/备份恢复手册没有收集系统支撑会无的放矢。
5. **排障现实**：业务错误零日志意味着线上 4xx/5xx 只能靠用户报的 trace_id 反查——而服务端无对应记录，trace_id 目前只在响应里有效。

## 4. 复查后的实施拆分（候选，待裁决）

| 工作包 | 范围与边界 | 验证出口 | 前置条件 |
| --- | --- | --- | --- |
| LOG01 | 业务错误与结构化访问日志；等级配置默认 INFO。访问路径使用 route 模板，不记录原始 URL/query、请求响应正文、Cookie/Authorization、密码、验证码、MFA URI、数据库绑定参数。已知业务错误与未处理异常分开分级；相同 request_id 贯穿访问/错误日志 | 真实 HTTP 正常、401/403/429/500 均有有限字段 JSON；请求 ID 一致；敏感哨兵值不出现在日志；第三方 logger 和异常文本路径验证脱敏 | 需独立小任务范围与计划批准，不扩展身份 API |
| LOG02 | audit_logs 与 platform_audit_logs 两表、权限隔离与只增写入；事务性业务事件与领域操作同事务；拒绝/失败事件用独立写入策略，不能被业务 rollback 抹掉。notification_logs 单列 LOG04，不混为第三张审计表 | 业务提交/回滚注入、跨租户与 P/M/S 隔离、P4 grant/decision/audit 同事务；日志失败的 fail-open/fail-closed 行为先冻结再测试 | 先细化 DMS/契约、DEC05 保留期与日志失败语义、迁移与事件白名单 |
| LOG03 | 收集/检索/告警、访问权限、导出与保留/清理；本地 stdout 与上线采集分别规划 | 发布环境追踪、断链缓冲、容量、清理、备份恢复的真实证据 | T14；DEC05 与收集选型批准后推进，不预装 Loki/ELK/OTel 等候选组件 |
| LOG04 | 通知投递留痕、worker 执行轨迹、性能度量与开发 SQL 开关；各自独立 scope | 使用模拟供应商的确定性测试与获批真实联调；SQL 日志禁止参数/secret 泄漏 | 通知 DEC07；worker T12；性能 T14；开发 SQL 开关默认关闭 |

顺序建议：先完成 LOG01 候选规格与批准，再实施其最小可诊断面；LOG02 先冻结审计失败语义及保留策略，不能只凭“方案已有表”直接建库；LOG03/04 按前置决策推进。日志方案不改变已接受的 T02 范围，未批准项保持 planned。

## 4.1 本轮复查证据与修订理由

- 核对 `Service/app/core/logging.py`、`errors.py`、`request_id.py`、`app/db.py`、`app/main.py`、身份模型与服务、infra/compose.yml，以及 DMS §3.4。业务错误 handler 仍仅返回封套；未处理异常才 logger.exception；INFO 与 echo=False 仍固定；模型无两张 audit 表/notification 表。
- 初稿“secret 不进日志”的表述过强：源码没有通用字段脱敏，SQLAlchemy/外部库异常可携带参数，JSON 格式本身不提供秘密保护。因此 LOG01 的验收必须检查异常及第三方 logger 入口，不能只测手写日志字段。
- 初稿“audit 三表”把通知表混入审计；候选修正为租户/平台两表，通知另受 DEC07。初稿也不能把 API21 拟建路径误称为已批准功能。
- P4 audit 同事务腿仍为已登记的实现缺口；本轮不建表、不修改领域事务、不引入外部收集依赖。以上是源码和文档复查证据，不是任何日志功能已通过测试的声明。

## 5. 结论

方案在**业务审计**层设计完整但零实现；**运维/运行/调试/安全日志**层方案基本空白。当前唯一真实可用的是"JSON 应用日志 + trace_id + 未处理异常堆栈"，且业务错误静默、访问日志非结构化。候选排期见 §4；本报告已完成复查修订，但仍只登记缺口，不改任何 DEC/T/AC 状态。

## 2026-10-12 LOG01 实施范围与边界

用户在复查修订后要求“下一个”，本轮按 LOG01 推进运行诊断最小实现：受控 JSON 访问/错误日志、LOG_LEVEL 配置、500 请求 ID 关联、第三方自由文本省略与 Uvicorn 原 access logger 去重。实现和测试详情见 Service/app/core/README；最终验收证据在 WORK-LOG 追加。本段不代表 LOG02-LOG04 或整个 T14 已完成。

相对候选方案的明确选择：不新增 actor 字段或审计表；访问日志从路由模板取路径，未知路由使用固定标签；保留实际 HTTP 状态，流式/后台失败另标 completed=false；异常只留类型与末20个栈帧的位置，不保留异常文本/源码行/locals；未知日志来源的原始文本和参数省略，自定义额外 handler 需单独遵守策略。

这轮不做文件轮转、采集/检索/告警、SQL echo、日志导出或保留期裁决；LOG02 审计事务/失败语义、LOG03 收集与 DEC05、LOG04 通知/worker 仍保持候选状态。旧缺口表属于复查时基线，LOG01 的本轮变更以实现条目和执行证据为准。

## 2026-10-14 LOG03 本地收集基础层实施

LOG03 本阶段已落地本地 JSON 文件副本、大小轮转、权限检查和只读检索命令。后端继续支持 stdout，并可通过 `LOG_OUTPUT=stdout,file` 同时写入 `app.jsonl` 与 WARNING 以上的 `error.jsonl`；开发配置使用 `/home/agent/.local/share/wa-dev/app-logs`，与进程管理器日志目录分离。

版本化入口为 `scripts/log_query.py`，用户命令为 `wa-logs`。查询只读取允许的文件名和数字轮转文件，使用固定字段投影；本阶段不实现远程运输、聚合、告警、自动清理或跨进程共享文件。测试与权限/轮转验收证据记录在 LOG03 实施提交及工作记录中。
