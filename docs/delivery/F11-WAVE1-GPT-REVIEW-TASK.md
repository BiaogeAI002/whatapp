# F11 Wave-1 GPT 审核任务

日期：2026-11-03
审核项：`REV-050`
状态：**ready for GPT review；禁止合并 `main`，等待审核结论**
集成分支：`integration/f11-wave1`
代码与验收基线：`b22fe52`

## 审核目标

判断 `integration/f11-wave1` 中的 F11.01-A 增量是否满足产品范围、契约、
安全、验收和文档要求，并明确是否允许后续合并。CI 通过不等于审核通过。

## 审核范围

- F11.01-A / AC11.01-A，归属 T07；T07 和完整 F11.01/AC11.01 仍为
  in progress。
- API11 日志模板读取、模板 detail、模板 sync、Campaign draft/validation。
- 最新 WhatsApp marketing consent 资格及 `CONSENT_MISSING`。
- 独立 `/message-templates` 只读页面。
- Evolution API v2.3.7 消息模板能力只读 probe。
- 同一幂等键并发用于不同连接时的稳定冲突语义。

## 明确未包含

- schedule、send、pause/resume/cancel、recipient/report、quota。
- media、content preset、公开页面、F19 系统设置、F21 审计导出。
- 通用 Platform Job `create/delete` 或 Job 物理删除。
- Evolution/Meta 真实模板同步成功或真实模板发送。

## 分支提交

- `cbd1ca5`：合并营销同意资格与 stale suppression 修复。
- `cde03e3`：合并独立消息模板页面。
- `b86e96f`：合并 API11 detail、approval 与并发幂等加固。
- `a2e7346`：合并 Evolution v2.3.7 只读能力证据。
- `ebd8d16`：增加 validation 零发送副作用断言。
- `b22fe52`：集成验收与进度文档收口。

## 验证证据

- 隔离 MySQL 全量后端：**1428 passed / 23:25**，line **92.66%**、
  branch **80.41%**；Ruff 与 mypy 217 files 通过。
- Alembic upgrade→downgrade→upgrade 与 `alembic check` 无漂移。
- Admin 52 个测试文件 **335 passed**；全 workspace
  lint/typecheck/test/build 通过。
- 工具测试 **26 passed**；文档一致性检查 0 errors、0 缺链、0 JSON 错误。
- 生成 TypeScript 重跑无漂移。
- [ci-full 41792128484](https://github.com/BiaogeAI002/whatapp/actions/runs/41792128484)
  成功：backend 1428 passed / 35:40，frontend 3m20s。
- `feat/t07-campaign-eligibility` 的
  [ci-fast 41792097398](https://github.com/BiaogeAI002/whatapp/actions/runs/41792097398)
  成功。
- `feat/t07-message-templates-page` 的
  [ci-fast 41792099020](https://github.com/BiaogeAI002/whatapp/actions/runs/41792099020)
  成功。

## 真实验收证据

- Campaign：真实 Chrome/MySQL 显示 eligible 1、suppressed 1、
  `VARIABLE_MISSING` 1、`CONSENT_MISSING` 1，tenant B Campaign 0；
  预检路径无消息、投递尝试、额度预留或 provider 发送 Job。
- 模板页：真实 Chrome/MySQL 显示 approved/rejected、locale、版本与变量；
  sync failed 显示真实 `PROVIDER_CAPABILITY_UNSUPPORTED`。
- Evolution v2.3.7：仅发 GET；8 个实例均为 Baileys，唯一 open 实例无
  businessId，模板 find 返回 `400 UNKNOWN_ERROR/template_find`；发送
  loader 在当前实例不可用。
- 正式证据位于
  `docs/delivery/artifacts/t07-campaign-eligibility/`、
  `docs/delivery/artifacts/t07-message-templates-page/` 和
  `docs/delivery/artifacts/t07-provider-template-probe/`。

## 已知漂移与限制

1. **流程漂移，中高等级**：独立 `/message-templates` 页面在编码前没有单独
   冻结的逐任务 TDD 计划。原 F11.01-A 计划只冻结模板 API 与 Campaign
   范围；事后验收文档不能倒推为事前冻结。请审核是否要求补纠正记录，以及
   是否阻止合并直至流程例外被明确接受。
2. **仓库结构漂移，低等级**：为便于用户查看，主检出存在未跟踪的
   `screenshots/f11-wave1/` 和 ZIP。正式产品证据已正确归档到
   `docs/delivery/artifacts/`；根目录副本不属于
   `PROJECT-STRUCTURE.md`，不得当作正式证据。
3. **组合浏览器边界**：Campaign 页与模板页分别完成真实 Chrome/MySQL
   验收；合入集成分支后没有再次执行一个包含两页面的组合浏览器脚本。
   后端全量与前端全量 CI 已通过。请审核是否要求合并前补组合浏览器复验。
4. **Provider 能力边界**：当前只有 Baileys 实例证据，Meta WhatsApp
   Business 模板字段、审批状态、分页和 loader 仍未验证。任何
   schedule/send/quota 继续 blocked。

## 请求 GPT 作出的结论

1. 功能边界是否仍严格属于 F11.01-A / T07，无产品方向漂移。
2. 营销资格、模板页面、API11 并发冲突和零发送副作用实现是否可接受。
3. 独立页面缺少预冻结 TDD 计划是否构成合并阻断，或允许记录流程例外。
4. 是否要求补组合 Chrome/MySQL 复验后才能合并。
5. 是否允许进入 `main` 合并审核；本次任务本身不执行合并。

## 审核输出要求

- 给出 `passed / changes_requested / blocked` 明确结论。
- 阻断、高、中、低问题分别列出，附文件:行号或提交证据。
- 若要求修改，给出必须新增的失败测试和禁止扩大范围。
- 不得以 CI 通过替代产品范围、流程纪律或 provider 外部能力判断。
