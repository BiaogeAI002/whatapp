# 开发期 Claude Code 基础设施方案（候选草案）

版本：0.3.0-draft 附属·协作工具类。日期：2026-09-15。状态：**候选草案，待用户评审**；不批准任何产品决策，不改变任何 DEC/T/AC/traceability 状态。

> 本文是"分析文章思想并安装展示仓库"任务的延续产出。展示库本体与演示安装位于工作区外的 `~/tools/`；本工作区除本文、登记行与工作记录外未做任何改动（git 状态为空）。

## 1. 目的与边界

把文章与展示库的模式移植到 whatsapp 开发期：只借鉴机制，内容全部按本项目领域与红线重写。三条底线：

1. **机制借鉴、内容领域化**。展示库 4 个技能是 Node/Express/Prisma/React/MUI 范式；本项目技术栈未获批准（DEC02 pending，T01 载明 Java 路线需重定结构），照搬等于给 Claude 注入错误规范。只借鉴其触发器设计、渐进披露结构和守卫机制。
2. **与现有体系合并不覆盖**。工作区已有 ECC/GateGuard 钩子（实测拦截过本会话 Bash 调用）、superpowers 技能族、全局审查 agent，覆盖了大量环节。本文只列增量与合并点；产品仓库获批前不安装任何东西进本工作区 `.claude/`。
3. **守卫是辅助，不是审批**。机械钩子无法判定"是否已获批准"，真正的开发门禁仍是 DOC03-DOC06 与 DEC 流程；任何守卫不自动解除审批义务。

## 2. 事实基线（2026-09-15 实测）

- 展示库（MIT）浅克隆至 `~/tools/claude-code-infrastructure-showcase`。
- 用其自带向导 `setup.ts --yes` 安装到演示目录 `~/tools/claude-code-infrastructure-demo`：退出码 0、复制 88 个文件、npm 依赖安装成功（含原生 better-sqlite3）。
- 自带健康检查 `verify-setup.sh`：8/8 通过，其中端到端检查项把测试提示词真实管道进激活钩子并命中 `frontend-dev-guidelines`。
- 默认模式 `skill_activation_mode: "disabled"`（纯正则、零网络）；AI 增强未启用（未提供密钥，未实测）。
- 钩子接线（原库 `.claude/settings.json`）：UserPromptSubmit→skill-activation-prompt；PreToolUse(Edit|Write|MultiEdit)→skill-verification-guard（可 exit 2 阻塞，两次尝试模型）；PostToolUse(编辑)→post-tool-use-tracker、(Skill)→skill-activation-tracker；Stop→session-doc-updater。构建类 Stop 钩子（tsc-check 等）默认未注册。
- 作者在文章发布后撤回 prettier 自动格式化钩子（system-reminder 文件 diff 令牌成本过高）；PM2 管理体系未随仓库开源。二者本文均不引入。
- 机制参考源（事实文件）：`.claude/skills/skill-rules.json`、`.claude/hooks/skill-activation-prompt.ts`、`skill-verification-guard.ts`、`skill-activation-tracker.ts`、`setup.ts`、`dev/README.md`。

## 3. 拟建领域技能（候选 8 个，内容待获批后编写）

| 技能名 | 对应 F/T | 职责轮廓（拟建） | 红线自检（拦截类） |
| --- | --- | --- | --- |
| whatsapp-identity-tenancy | F01/F02/F03、F17 基础 / T02 | P/M/S 身份分离、租户上下文、授权与吊销、restricted 会话、MFA 初始化 | 跨租户 API/任务/事件/导出必须测试（AC02） |
| whatsapp-connections | F05、F04 连接部分 / T03 | 官方企业授权 onboarding/撤销、provider adapter 边界与事件 | 禁项自检：不设计盗号、仿冒安全验证、欺骗性设备关联、凭据克隆、未经授权恢复、号码枚举、风控规避（对应 EX01–EX04） |
| whatsapp-messaging | F06、F10 基础 / T04 | 签名回调持久化与去重、持久 SendIntent、Outbox 派发、回执乱序/unknown 核对 | 发送前授权意图校验；回执/重复场景必须先写测试 |
| whatsapp-contacts-campaigns | F10/F11 / T07 | 同意/退订/suppression、导入行错误、活动暂停/重启 | 未经同意不触达；导入流程不得变成号码枚举 |
| whatsapp-templates | F12/F13 / T08 | 版本/CAS/原子发布与回滚、恶意包拒绝、slot 查询 | 版本固定；发布/回滚必须原子并有测试 |
| whatsapp-billing-quota | F08/F17 / T05、T11 | 幂等计量、额度原语（bucket/reservation）、账单版本、secret 一次性展示 | 整数金额；无默认真实支付；secret 不落日志、不二次展示 |
| whatsapp-analytics-events | F15/F16 / T10 | 事件采集去重、PV/UV/在线口径、指标可复算、隐私同意边界 | 分析身份与会话/账号身份分离 |
| whatsapp-contract-sync（元技能） | 全部执行期任务 | 把 AI-RULES 工作循环步骤化：改行为先更新 PRD/WF/SM/数据/API/AC/traceability，并核对 FLOW-WALKTHROUGHS 与 SOURCE-FIELD-DISPOSITIONS；任务 done 必须附真实验证证据 | 交接字段不全不得标 done |

说明：F07/F14（客服与公开端，T06/T09）、F18–F21（配置与运维，T12/T14）以及前端技能，待 DEC02 技术路线确定后并入或单列；Vue3/NaiveUI 候选路线下前端技能需按 PRD/EVENTS 重写，未获批前不预写具体组件范式。

### 3.1 触发器与强度设计（拟建示例）

借鉴原库 `skill-rules.json` 结构，示例（拟建，非最终配置）：

```json
{
  "version": "2.0",
  "settings": { "skill_activation_mode": "disabled", "conservativeness": "balanced" },
  "skills": {
    "whatsapp-connections": {
      "type": "guardrail",
      "enforcement": "block",
      "priority": "critical",
      "promptTriggers": {
        "keywords": ["连接", "onboarding", "官方授权", "provider", "撤销"],
        "intentPatterns": ["\\b(接入|授权|撤销|绑定).*?(官方|企业|渠道)"]
      },
      "fileTriggers": {
        "pathPatterns": ["Service/**/connections/**", "Service/**/providers/**"],
        "contentPatterns": ["克隆凭据", "设备关联", "官方验证", "风控"]
      }
    }
  }
}
```

- 强度分配：8 个技能中仅 2–4 条红线相关条目 `enforcement: "block"`，其余 `suggest/warn`，避免首轮误伤。
- 分层触发：promptTriggers 关键词/意图正则 → 建议级；fileTriggers 产品仓库路径 + 内容模式 → 守卫级；EX01–EX04 禁项词族 → 拦截级。
- 逃生开关沿用原库机制：`SKIP_MANDATORY_SKILLS`、`PRETOOLUSE_SOFT_BLOCK`，配合"两次尝试"模型防止永久卡死。

## 4. 拟建 guardrail：禁项拦截的可行边界

| 禁项出处 | 拟建检查方式 | 拟建行为 |
| --- | --- | --- |
| 未获批范围实现（AGENTS/AI-RULES） | UserPromptSubmit 相位注入当前 DOC/DEC 状态提示；正则无法可靠判定批准状态 | 仅提示层：提醒先走批准流程 |
| EX01/EX02 操作链词族（盗号、克隆凭据、风控规避、仿冒验证等） | PreToolUse contentPatterns 匹配编辑内容 | block（exit 2），指回 AI-RULES 与 EX 表 |
| 猜测红线（账户所有权、上游能力、费率等） | 意图/内容匹配猜测语境 | warn 级提醒回到证据 |

诚实局限：正则可绕过、注入有令牌成本、可能误伤。守卫是协作辅助，不是安全边界，也不是审批自动化。

## 5. 与现有体系的合并点（拟建）

- **事件占用**：本工作区已有 GateGuard 在 Bash PreToolUse 起效，ECC 生态另占用其余事件。合并原则：获批产品仓库中做 `settings.json` 增量合并（钩子数组并集），不整文件覆盖；双 PreToolUse 阻断钩子叠加前先 dry-run 一轮真实编辑。
- **agent 去重**：复用现有 ecc:code-reviewer / ecc:build-error-resolver / ecc:planner / ecc:tdd-guide / superpowers 执行计划族。原库 8 个 agent 中功能重合者不引入，差异明显的（frontend-error-fixer 等）待栈确定后再评估。
- **构建与错误钩子**：仅当语言栈经 DEC02 确定后按对应命令配置；prettier 钩子不引入（作者已撤回）；PM2 若采纳需单独评估（未开源部分）。

## 6. 落地阶段（拟建，全部以批准为前提）

- **阶段 0（当前）**：本候选评审，工作区零改动。
- **阶段 1（DOC06 批准、T01 ready）**：在获批产品仓库初始化定制版（领域技能 + guardrail + 合并后 hooks），部署后运行 verify-setup 并留存真实输出；默认经典正则模式不联网；如需启用 AI 分类，先由用户决策（编辑片段发送第三方 provider 的隐私成本）。
- **阶段 2（逐工作包）**：plan/context/tasks 三文件沿用工作区既有 `docs/delivery/active/` 与 TASKS 体系，不另设 `dev/` 目录；每步先失败测试 → 最小实现 → 真实命令证据 → 才标 done。

## 7. 未决与风险

- DEC02 栈未定 → 技能正文与构建钩子命令延后到技术路线批准。
- 每次提示注入激活块有令牌开销（正则模式预计较小）。
- block 型守卫可能误伤 → 保留开关与两次尝试模型。
- AI 模式会把编辑片段（≤1000 字符）发送 provider → 默认关闭。

## 8. 参考

- 展示库源码：`~/tools/claude-code-infrastructure-showcase`；演示安装：`~/tools/claude-code-infrastructure-demo`（可在其中运行 `claude` 体验自动激活）。
- 分析对象文章：`docs/Claude Code is a Beast – Tips from 6 Months of Hardcore Use.md`。
- 本方案依赖的产品文档：PRD、DECISIONS、API-CONTRACT、ACCEPTANCE、TASKS（DOC03–DOC06）、AI-RULES。