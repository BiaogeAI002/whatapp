# Development Direction Guard

日期：2026-11-03
审计基线：`integration/f11-wave1@72eb3e2`
目的：防止把候选能力、支撑功能或未冻结切片误当成下一项产品开发任务。

## 事故记录

F11.01-A 完成后，我先后提出 F11.01-A2、F19.01-A 和 F21.01-G
作为下一并行批次。该判断错误，原因如下：

1. 把文档中的未来候选能力误当成已批准任务。
2. 自行创造了不存在于 TASKS、traceability、API 或 AC 中的切片编号。
3. 把 F19 系统设置和 F21 审计导出放在 T07 营销主线之前，导致产品方向
   从核心业务闭环偏向支撑功能。
4. 忽略了 F21.01-A 现有契约明确不提供审计导出。

错误建议只存在于会话中，没有进入代码、迁移、API、测试或已提交文档。

## 文档权威顺序

发生冲突时按以下顺序核对，低层文档不能扩大高层范围：

1. 当前用户明确指令。
2. `docs/AI-RULES.md` 与根 `AGENTS.md`。
3. `docs/product/PRD.md` 的产品目标与业务规则。
4. `docs/product/DECISIONS.md` 的决策状态和阻塞项。
5. `docs/product/FEATURE-INVENTORY.md` 与 `docs/traceability.json` 的 F 编号。
6. `docs/api/API-CONTRACT.md`、状态机、数据模型和 `docs/quality/ACCEPTANCE.md`。
7. `docs/delivery/TASKS.md` 与已冻结的逐任务计划。
8. WORK-LOG、IMPACT、REVIEW 和验收证据。
9. 历史方案、截图观察和未冻结候选。

## 开发方向门禁

任何下一任务提案在进入编码前必须通过以下检查：

1. 对应 F 编号必须存在于 `FEATURE-INVENTORY.md` 和 `traceability.json`。
2. 对应 AC 必须写入 `ACCEPTANCE.md`，并说明该切片关闭或未关闭什么。
3. 对应 API、权限、状态和错误必须写入 `API-CONTRACT.md`、`STATES.md`
   或明确的数据合同。
4. 对应 T 必须在 `TASKS.md` 中处于允许实施的 `ready` 或
   `in_progress` 范围；`planned` 不得直接编码。
5. 所有阻塞 DEC 必须已有批准记录；未批准项不得由实现反向视为批准。
6. 必须存在冻结的逐任务 TDD 计划；计划不得只写目标而缺少文件、
   失败测试、命令、预期结果和提交边界。
7. 该任务必须推进当前产品主线，而不是在核心闭环未完成时转向支撑面。

任一项不满足时必须停止编码，先补决策、契约、验收或计划。
未登记切片不得实现。不得自行新增切片编号。

## 当前方向快照

- 2026-11-25 复核：F06.02B 入站媒体实现为本地 accepted、已合入本地 `main`（`dbaf1ff`），真实 Evolution/Chrome 外部入站验收仍 `not_run`；T04-C 媒体外发与 F06.02C 模板发送为本地/mock 已合入，真实 `sendMedia`/`send_template` 保持 `unverified`、`not_run`；额度仍 `not_run`。DEC09/DEC08 约束继续有效，本文其余限制不变。

- 以下为 2026-11-03 历史快照；排期性条目（F11/T07 下一步、F19 批次限制）不再约束 2026-11-25 后批次；provider/DEC/发布约束继续有效。

- （历史）F11.01-A 已完成、推送并通过 `ci-full 41772235250`，但只关闭
  AC11.01-A；完整 F11.01、AC11.01 和 T07 仍未完成。
- （历史排期，2026-11-03）下一步为 F11/T07 主线的门禁处理或已登记后续 UI；该排期不再约束 2026-11-25 后批次。
- provider 模板能力尚未解决。Evolution v2.3.7 报告
  `templates=unsupported`，不得伪造模板同步或发送成功。
- DEC09 额度与结算口径未解决，schedule、send 和 quota reservation
  不能进入实现。
- （历史排期，2026-11-03）F19 系统设置当时列为后续支撑能力，不作为下一获批开发批次；是否排期待新范围批准。
- F21.01-A 现有契约明确不提供审计导出；审计导出不得直接开发。
- （2026-11-25 复核）F06 媒体已按 F06.02B/T04-C/F06.02C 本地合入；F07.01-B 公开访客、F08.03 sandbox_send、F12-F14、F17 和 F22 均继续受各自依赖或待批准项限制。

## 全库审计

2026-11-03 对当前分支全部文档执行机械与语义核对：

- 共 267 个文件：175 个 Markdown、43 个 JSON、48 个 PNG、1 个 SVG。
- 175 个 Markdown 共 46,930 行、1,988 个标题，全部纳入标题和状态扫描。
- 43 个 JSON 全部可由标准 JSON 解析器读取。
- 545 个 Markdown 相对文件链接全部存在；代码块中的示例括号不参与判断。
- FEATURE-INVENTORY 与 traceability 均为 22 个 F、66 个 Fxx.yy，差集为空。
- TASKS 包含且仅包含 T01-T15。
- traceability 中 246 个实现/证据路径全部存在。
- 扫描 1,752 处状态、范围、禁止和依赖标记，复核产品主线与剩余项。

## 复验

运行：

```bash
python3 scripts/check_documentation_consistency.py
python3 -m unittest discover -s scripts/tests \
  -p 'test_documentation_direction.py'
```

脚本会重新读取全部 Markdown 和 JSON，验证相对链接、JSON、F/需求/T 编号
以及本门禁文档和 AI-RULES 中的开发方向规则。
