# ADR：OpenAPI 声明与 TypeScript 客户端的表达边界

版本：0.3.0-draft。日期：2026-11-26。状态：已定案（本批不修）。决策范围：E2/E3/E4 的处置；不授权新增客户端能力或修改线上契约。

## 背景

F11.01-A 的 [OpenAPI 锁工件](../../Service/contracts/openapi.lock.json)与[手写 OpenAPI](../api/OPENAPI-31.json)已经声明相关约束，后端仍负责校验请求。[生成命令](../../packages/api-client/package.json)使用 `openapi-typescript` 从锁工件生成结构类型；在当前配置和下列字段上，生成结果不表达 `minLength` / `maxLength`、`pattern`、`minProperties`、`not` 或 `dependentRequired` 的对应语义。能通过 TypeScript 编译不代表已满足服务端契约。

| 确认债 | 声明与后端行为 | 生成类型与现有手写层 |
| --- | --- | --- |
| E2 · `RecipientFilter` | 至少有一个非空选择器（非空 `tags`、非空 `contact_ids` 或非 `null` 的 `import_id`）；声明用 `not` 排除三者均空。标签项声明 1–40 字符，服务端实际先 `strip()` 再校验。 | 生成与手写请求类型均允许空筛选器，标签仍是 `string[]`。这不涉及允许省略键的输出类型 `RecipientFilterOutput`。 |
| E3 · `CampaignPatchRequest` | `minProperties: 1`；六个基础字段可省略、不可显式 `null`；`dependentRequired` 要求预设 ID 与版本成对出现。后端还要求两者同时设置或同时清空。Campaign 声明来自 D1；G7 补的是另外七份 PATCH。 | 生成类型允许 `{}`、六个基础字段的 `null` 与单边预设。手写 `PatchCampaignRequest = Partial<CreateCampaignRequest>` 在严格空值检查下已排除六个基础字段的 `null`，但仍允许 `{}`、单边预设或一空一非空。 |
| E4 · `VariableBinding.source` | 两个固定来源 `recipient.display_name`、`recipient.phone_masked`，以及 `recipient.variables.<safe_key>`；动态键形状为 `[a-z][a-z0-9_]{0,31}`，由后端校验。 | 生成类型为 `string`；手写类型已用两个字面量加模板字面量限制来源前缀，但不能保证动态键非空、字符合法或长度合规。动态键不是有限枚举，不能随模板键增删而修改契约。 |

依据：[后端请求模型](../../Service/app/modules/campaigns/schemas.py)、[标签规范化](../../Service/app/modules/campaigns/service.py)、[生成类型](../../packages/api-client/src/generated/schema.d.ts)、[手写客户端类型](../../packages/api-client/src/client.ts)、[确认债台账](../delivery/DEBT-LEDGER.md)。

## 决定

本批保留现状：发布的 OpenAPI 约束与后端行为不变，不手改生成物，不复制已有手写类型，不为迁就生成器重构线上请求 DTO。有具体调用方需要更早发现非法输入时，优先提议在受影响的请求或表单边界加局部运行时校验；需要编译期反馈时再辅以窄类型。客户端校验不能替代服务端校验，也不改变既有 HTTP 错误行为。

## 备选、触发条件与验收

| 方案 | 收益与代价 | 何时考虑；如何验收 |
| --- | --- | --- |
| 手写窄类型 | 可表达非空 PATCH、预设字段配对、部分非空数组和固定来源前缀。类型不会检查未解析输入，也不能可靠覆盖 `strip()` 后长度和动态键正则；导出的 SDK 类型收窄还可能使现有调用方无法编译。 | 有明确的编译期误用反馈需求时，优先只在受影响边界收窄。加正反类型用例：合法提交、空 PATCH、单边预设、双 `null` 合法清空、禁 `null` 的基础字段及动态来源前缀；既有调用方通过 typecheck，生成物无漂移。 |
| 局部运行时校验 | 能在请求发送前校验选择器是否真正非空、标签规范化后长度、PATCH 字段组合与动态键格式；代价是客户端多一套需与服务端同步的规则和错误提示。 | 重复出现可在本地避免的 422，或有明确的表单即时反馈需求时优先考虑。针对变更面复用相同输入样本，核对客户端判断与服务端结果；覆盖标签 1/40 字符和越界、纯空白、动态键边界、空 PATCH / 预设组合及合法动态键。确认客户端拒绝时不发请求，服务端原有 422 回归仍通过。 |
| 更换或扩展生成器 | 可集中改善跨模块静态表达，但不会天然解决正则或规范化后的值约束；引入依赖与全量类型变更的审查成本。 | 仅在多个模块反复遇到同类问题、局部校验维护成本已有证据且替代工具经试验证明收益时考虑。用同一 OpenAPI 锁工件对照生成，核对每个关键字是否实际被处理、全量类型差异、消费者 typecheck、重复生成零漂移和 contracts 计数；不能通过改线上 DTO 获得更漂亮的生成类型。 |

## 后果与本次验收

服务端仍是输入校验的权威，现有调用与线上请求形状不变；部分非法输入继续在请求后才得到校验错误。仅文档交付：`docs-check` 无错误，提交仅包含本 ADR，运行时代码、OpenAPI、生成物及 SDK 类型均无改动。不因文档通过而声称任何客户端校验、生成器替换或运行时回归已交付。
