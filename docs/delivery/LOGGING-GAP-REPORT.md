# 日志缺口报告（运行/调试/审计/安全/性能）

版本：0.1.0-draft。日期：2026-09-24。状态：**缺口分析报告（已存档，暂不实施）**——2026-09-24 用户指示：先存记录，后续由 Codex 复查并修订方案文档（§4 排期建议随之重议）；不批准任何 DEC，不改变 DEC/T/AC 状态。依据为当日磁盘实测（`Service/app/core/logging.py`、`errors.py`、`db.py`）与 `docs/` 方案原文对照。

## 1. 现状（已有的日志设施）

| 设施 | 位置 | 实测行为 |
| --- | --- | --- |
| 结构化应用日志 | `Service/app/core/logging.py` | JSON 行（ts/level/logger/msg/request_id/exc）→ stdout；root 级别**硬编码 INFO**；幂等初始化 |
| 全链路追踪 ID | `Service/app/core/request_id.py` | 每条日志与每个错误封套带 request_id/trace_id |
| 未处理异常 | `Service/app/core/errors.py:125` | 仅兜底 500 走 `logger.exception`（含堆栈） |
| secret 不落日志红线 | `PRD.md`/T01 设计 | 已成文规则，实现层无 secret 字段进日志路径 |

## 2. 缺口清单

| # | 日志类型 | 应有能力 | 现状 | 等级 | 方案依据 | 建议归属 |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | **运行日志·访问面** | 结构化请求日志（method/path/status/耗时/actor） | uvicorn 默认**文本** access log，与 JSON 应用日志混流；`configure_logging` 只清 root handler，uvicorn logger 不走 JSON | HIGH | T01 设计"结构化 JSON"未覆盖访问面 | 独立小任务（core/logging 扩展） |
| 2 | **运行日志·级别管理** | 环境驱动级别/采样/输出目标 | 级别硬编码 INFO，无 env 开关，无文件/轮转 | MEDIUM | 方案未写 | 随 #1 同任务 |
| 3 | **调试日志** | 开发期 SQL/查询/请求细节开关 | `db.py` `echo=False` **硬编码**；无 SQL 慢查询面；无请求调试钩子（响应体/请求体**有意不记**——保持红线） | MEDIUM | 方案未写；"错误可诊断"要求调试通道存在 | 独立小任务（dev-only 开关，默认关） |
| 4 | **错误日志·业务面** | 业务错误（ServiceError/AppError）入日志（code/status/trace_id/路径） | **零日志**——4xx/5xx 业务路径只回 trace_id，服务端无任何痕迹；仅未处理异常有记录 | **HIGH** | PRD"错误可追踪"（仅部分兑现） | 独立小任务（errors.py handler 内一行级日志） |
| 5 | **审计日志** | 谁在何时对什么做了什么（业务审计） | **零实现**：`audit_logs`/`platform_audit_logs` 未建模未迁移 | **HIGH**（方案已承诺） | DATA-MODEL-SPEC §3.4 三表定义 + API21 `GET /audit-logs` + CODE-FLOWS 五处"同事务审计" + P4 评审挂起的 L6 审计腿 | **audit 三表落库小任务**（业务审计不依赖收集系统） |
| 6 | **安全日志** | 登录成败/节流锁定/MFA 事件/权限拒绝/会话撤销 | **零日志**（全部静默；只有 DB 计数器行） | HIGH | 方案未写（安全事件留痕是上线门槛常识） | 与 #5 同批（安全审计事件进 audit_logs） |
| 7 | **性能日志** | 延迟分布/慢查询/作业耗时 | 零 | MEDIUM | 方案未写 | T14 配套（监控选型后） |
| 8 | **通知日志** | 邮件/短信投递留痕 | 零实现（表已设计） | 低（DEC07 卡） | DATA-MODEL-SPEC `notification_logs` + API21 `GET /notification-logs` | 随 DEC07 外发域 |
| 9 | **作业日志** | job_runs 的执行轨迹/错误细节 | 半：`job_runs.error_code` 有列，无执行日志轨迹 | LOW | SM12/L5 | 随 T12 worker |
| 10 | **收集/运输/检索/告警** | 采集→运输→聚合→检索→告警 | **完全未建**（无 Loki/ELK/Fluentd/OTel/Sentry 任何组件；infra/ 仅 MySQL compose） | **HIGH**（上线门槛依赖） | 方案空白；ARCHITECTURE §6 备份/恢复/告警项依赖它；T14 只承诺"手册" | **T14 前置设计项**：DEC05 保留期 + 选型 DEC 先行 |
| 11 | **保留/脱敏规范** | 日志保留期、脱敏级别、可导出范围 | 半：secret 红线已成文；保留期未定 | MEDIUM | DEC05 pending（保留/可用性/RPO-RTO） | DEC05 裁决 |

## 3. 影响面（谁在等这些日志）

1. **P4 支持访问面**：L6 明文"创建 grant+改 decision+**记 audit 同事务**"——audit 表不落库，该腿永久悬空（已记账 P4 Task 5）。
2. **CODE-FLOWS 五条主流**：租户创建/角色修改/支持访问/配置发布/沙箱支付全部承诺"同事务审计"——当前全部无处可写。
3. **API21 已批准的查询面**：`GET /audit-logs`、`GET /notification-logs` 是契约承诺的端点，无表则永远 404。
4. **T14 交付物**：部署/告警/备份恢复手册没有收集系统支撑会无的放矢。
5. **排障现实**：业务错误零日志意味着线上 4xx/5xx 只能靠用户报的 trace_id 反查——而服务端无对应记录，trace_id 目前只在响应里有效。

## 4. 建议排期（待裁决）

1. **立即（小任务，半天级）**：#4 业务错误日志 + #1/#2 访问日志结构化与级别开关——纯 `core/` 扩展，无表无迁移。
2. **立即（小任务，一天级）**：#5/#6 audit 三表落库 + 安全/审计事件写入（登录/锁定/改权/审批）——补齐方案已承诺面，同时解锁 P4 的 L6 审计腿与 CODE-FLOWS 五处。
3. **T14 前置（决策先行）**：#10/#11——DEC05 保留期 + 收集选型 DEC 裁决后实施收集/检索/告警；选型未批前不猜组件。
4. **按需**：#3 调试开关（dev-only）、#7 性能日志（随监控）、#8/#9（随 DEC07/T12）。

## 5. 结论

方案在**业务审计**层设计完整但零实现；**运维/运行/调试/安全日志**层方案基本空白。当前唯一真实可用的是"JSON 应用日志 + trace_id + 未处理异常堆栈"，且业务错误静默、访问日志非结构化。建议按 §4 的 1→2→3 顺序推进；本报告只登记缺口，不改任何 DEC/T/AC 状态。
