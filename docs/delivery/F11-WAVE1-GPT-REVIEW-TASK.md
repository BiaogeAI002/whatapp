# F11 Wave-1 GPT 审核任务

日期：2026-11-04
审核项：`REV-050`
状态：**独立复评通过；Ready to merge: Yes**
集成分支：`integration/f11-wave1`
代码基线：`337d469`；REV-050 修复 `a3d0a39`；当前主线合并 `7b5301b`；
合并后前端契约修复 `933e9be`；复审修复与组合证据 `dab1f19`

## 审核目标

判断 `integration/f11-wave1` 中的 F11.01-A 增量是否满足产品范围、契约、
安全、验收和文档要求，并明确是否允许后续合并。CI 通过不等于审核通过。

## 审核范围

- F11.01-A / AC11.01-A，归属 T07；T07 和完整 F11.01/AC11.01 仍为
  in progress。
- API11 日志模板读取、模板 detail、模板 sync、Campaign draft/validation。
- 最新 WhatsApp marketing consent 资格及 `CONSENT_MISSING`。
- 独立 `/message-templates` 只读页面。
- 验证后脱敏收件人预览：当前 validation fence、cursor anchor、三权限和
  零发送/provider/quota 副作用。
- 无媒体本地内容预设：版本、归档、Campaign 固定快照、tenant 隔离和无
  media 字段。
- Evolution API v2.3.7 消息模板能力只读 probe。
- 同一幂等键并发用于不同连接时的稳定冲突语义。

## 明确未包含

- schedule、send、pause/resume/cancel、recipient/report、quota。
- media、带媒体 content preset、公开页面、F19 系统设置、F21 审计导出。
- 通用 Platform Job `create/delete` 或 Job 物理删除。
- Evolution/Meta 真实模板同步成功或真实模板发送。

## 分支提交

- `cbd1ca5`：合并营销同意资格与 stale suppression 修复。
- `cde03e3`：合并独立消息模板页面。
- `b86e96f`：合并 API11 detail、approval 与并发幂等加固。
- `a2e7346`：合并 Evolution v2.3.7 只读能力证据。
- `ebd8d16`：增加 validation 零发送副作用断言。
- `b22fe52`：集成验收与进度文档收口。
- `2bf8c9a`：收件人预览复核缺口修复。
- 内容预设实现提交链 `27a65a9`→`62e6ddd`，并在 `85b4d53`、`8ce2728`、
  `4e4bce7` 补齐固定快照、分页、变量顺序和 off-page 标签。
- `c1ffade`：按能力并集合入预览与预设。
- `337d469`：修复无预设 Campaign 误读模板同名 `content_preset` 字段，
  并补齐租户/媒体/权限回归。

## 验证证据

- 最终唯一 MySQL 全量后端：**1445 passed / 24:30**，line **92.79%**、
  branch **80.51%**；Ruff 与 mypy **222 files** 通过。
- Alembic upgrade→downgrade→upgrade 与 `alembic check` 无漂移。
- Admin 54 个测试文件 **347 passed**；API Client **62 passed**；全
  workspace lint/typecheck/test/build 通过。
- 工具测试 **26 passed**；文档一致性检查 0 errors、0 缺链、0 JSON 错误。
- 生成 TypeScript 重跑无漂移。
- 当前预览/预设集成分支的最终 `ci-full` 将在 docs 提交推送后触发；
  run 链接在完成时补入审核交接，不以本地通过替代远端 CI。

## 真实验收证据

- Campaign：真实 Chrome/MySQL 显示 eligible 1、suppressed 1、
  `VARIABLE_MISSING` 1、`CONSENT_MISSING` 1，tenant B Campaign 0；
  预检路径无消息、投递尝试、额度预留或 provider 发送 Job。
- 模板页：真实 Chrome/MySQL 显示 approved/rejected、locale、版本与变量；
  sync failed 显示真实 `PROVIDER_CAPABILITY_UNSUPPORTED`。
- 收件人预览：4 行，eligible 1、suppressed 1、`VARIABLE_MISSING` 1、
  `CONSENT_MISSING` 1，tenant B Campaign 0，无发送/排期控件。
- 内容预设：创建 v1、Campaign 固定 v1、升级 v2、归档后旧 Campaign 仍
  显示固定 v1 和只读正文，无媒体控件。
- Evolution v2.3.7：仅发 GET；8 个实例均为 Baileys，唯一 open 实例无
  businessId，模板 find 返回 `400 UNKNOWN_ERROR/template_find`；发送
  loader 在当前实例不可用。
- 正式证据位于
  `docs/delivery/artifacts/t07-campaign-eligibility/`、
  `docs/delivery/artifacts/t07-message-templates-page/` 和
  `docs/delivery/artifacts/t07-provider-template-probe/`；预览与预设证据见
  `docs/delivery/artifacts/f11.01a-recipient-previews/` 和
  `docs/delivery/artifacts/f11.01a-content-presets/`。

## 已知漂移与限制

1. **流程漂移，中高等级**：独立 `/message-templates` 页面在编码前没有单独
   冻结的逐任务 TDD 计划。原 F11.01-A 计划只冻结模板 API 与 Campaign
   范围；事后验收文档不能倒推为事前冻结。请审核是否要求补纠正记录，以及
   是否阻止合并直至流程例外被明确接受。
2. **仓库结构漂移，低等级**：为便于用户查看，主检出存在未跟踪的
   `screenshots/f11-wave1/` 和 ZIP。正式产品证据已正确归档到
   `docs/delivery/artifacts/`；根目录副本不属于
   `PROJECT-STRUCTURE.md`，不得当作正式证据。
3. **组合浏览器边界**：已在当前合并构建上完成 Campaign/validate、独立模板页、
   内容预设、F19 Settings、F21 运行日志和在线成员的真实 Chrome/MySQL smoke；
   证据位于 `artifacts/f11-wave1-merged/`。
4. **Provider 能力边界**：当前只有 Baileys 实例证据，Meta WhatsApp
   Business 模板字段、审批状态、分页和 loader 仍未验证。任何
   schedule/send/quota 继续 blocked。
5. **最终门禁**：本地唯一 MySQL 库的 Alembic 往返、全后端、coverage、
   Ruff、mypy、workspace 全量、tooling 和 docs-check 已通过。集成分支远端
   CI 仍需在最终推送后执行；CI 通过不替代已完成的独立审核。

## 请求 GPT 作出的结论

1. 功能边界是否仍严格属于 F11.01-A / T07，无产品方向漂移。
2. 营销资格、模板页面、API11 并发冲突、收件人预览 fence/cursor 和内容
   预设固定快照实现是否可接受。
3. 独立页面缺少预冻结 TDD 计划是否构成合并阻断，或允许记录流程例外。
4. 是否要求补组合 Chrome/MySQL 复验后才能合并。
5. 是否允许进入 `main` 合并审核；本次任务本身不执行合并。

## 2026-11-23 复审响应

独立 reviewer 首轮结论为 `changes_requested`，无 Critical，提出 5 项
Important / 3 项 Minor。处理结果：

1. audience `tags`/`contact_ids` 在哈希和持久化前稳定排序；新增同一幂等键
   下受众重排返回原 Campaign 的真实 MySQL 回归。
2. API-CONTRACT/AC 登记 10,000 去重联系人上限；validation 先以
   `LIMIT 10,001` 读取去重 contact ID，不在全量加载后才判断，超限在
   `campaign_recipients` 物化前失败。
3. 并发测试改为仅拦截包含新 Campaign 的 ORM flush，barrier 精确位于幂等
   查询后、唯一键插入前，确定性覆盖 IntegrityError 回读路径。
4. 同一合并构建完成 Campaign/validate、独立模板页、内容预设、F19 Settings、
   F21 运行日志和在线成员真实 Chrome/MySQL smoke；证据位于
   `docs/delivery/artifacts/f11-wave1-merged/`。
5. 独立模板页缺少事前冻结 TDD 计划已记录在
   [F11-WAVE1-PROCESS-CORRECTION](F11-WAVE1-PROCESS-CORRECTION.md)；
   不追认事后计划，后续扩展继续受方向门禁约束。

修复后 Campaign/Content Preset 全组 40 passed，Ruff/mypy 通过。合并后全量
仍为唯一 MySQL 后端 1471 passed，line 92.80% / branch 80.37%；API Client
63、Admin 355、全部 workspace lint/typecheck/test/build 通过。请求独立
reviewer 复评。

复评基于 `dab1f19` 读取当前实现与证据，确认首轮 5 项 Important 全部关闭，
无 Critical/Important，结论 **Ready to merge: Yes**。剩余 Minor 为
IntegrityError 分类细化、worker 布尔语义和文档可读性，不阻断 F11 Wave-1
技术合并。

后续维护已关闭前两项：campaign.create 只对目标幂等唯一键执行冲突回读，
外键/其他完整性错误保留失败；worker 遇到过期 generation 后继续领取下一
pending validation。Campaign/Content Preset 全组 42 passed，Ruff/mypy 通过。

## 2026-11-23 最终 main 全量验证

当前 `main@ae8069c` 由 Agentflow 受管执行器运行官方 `make check`，结果为
`COMMAND_OK_CLEANED`，命令退出码 0、残留 PID 为空、lifecycle 已释放。

- 全新 MySQL：upgrade → downgrade → upgrade 通过，单一 head
  `b7f11a0c9d21`。
- 后端：1474 passed，coverage line 92.82% / branch 80.44%。
- 契约、Ruff、mypy 与文档一致性检查通过。
- API Client 63、Admin 55 files / 355 tests；全部 workspace
  lint/typecheck/test/build 通过。

## 审核输出要求

- 给出 `passed / changes_requested / blocked` 明确结论。
- 阻断、高、中、低问题分别列出，附文件:行号或提交证据。
- 若要求修改，给出必须新增的失败测试和禁止扩大范围。
- 不得以 CI 通过替代产品范围、流程纪律或 provider 外部能力判断。
