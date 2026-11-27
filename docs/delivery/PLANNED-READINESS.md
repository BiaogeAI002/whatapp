# `planned` 任务就绪度表（T08–T11 / T13 / T15）

状态：**只读盘点** · 初版基线 `main@ca91520`（2026-11-26）· 按 2026-11-27「四选全 A」拍板更新 · 责任人 后端BE

用途：给用户拍 DEC 时对照。本页只记录「要开工还差什么」，不构成范围批准，也不改变任何任务状态或 DEC。

**2026-11-27 更新**：用户拍板「四选全 A」。本页据此只改 T13 一行与他处相关措辞——DEC06 已定为 A（不交付结账、仅保留原型），T13 **不进入编码**。DEC09、DEC08 **仍为 `pending`**，T11、T08/T09 的阻塞结论不变。DEC06 的拍板记录见 [DECISIONS](../product/DECISIONS.md) 文末 2026-11-27 小节；本页不改 DEC 状态本身。

## 1. 一句话结论

六个 `planned` 任务里，**还待用户拍 DEC 的是两个**：T11 缺 DEC09、T08/T09 缺 DEC08；**T13 的 DEC06 已于 2026-11-27 定为 A（不交付结账、仅保留原型），因此 T13 不进入编码**，不再需要拍板；**T10 不缺新 DEC**（DEC05 已批），它缺的是一份指标口径专项计划；**T15 不缺新 DEC**，它是发布门禁，缺的是前面全部任务做完。而这五个要吃新契约的任务，对应的 API 路径在锁工件里**一条都没有**——比 DEC 更硬的共同前置是 DOC04 契约冻结。

## 2. 总表

| 任务 | 当前状态 | 缺哪个 DEC | 要冻结哪份契约（锁里实测） | 依赖的 T | `ready` 还差什么 |
| --- | --- | --- | --- | --- | --- |
| **T08** 模板目录 | `planned` | **DEC08**（模板范围，`pending`） | **API12**（F12）+ **API13**（F13）；`/page-templates`、`/page-template-versions`、`/template-installs`、`/page-configs`、`/publication*` 在锁里 **0 条** | T02 `done` / T04 `in progress`（F06.03 `planned`） | ① DEC08 批准；② 冻结门槛点名的「模板 manifest/content」写成 OpenAPI 3.1；③ API12/13 落锁（含审核不自批、安装固定版本、发布 CAS 与回滚语义） |
| **T09** 公开端 | `planned` | **DEC08**（公开 O/V、页面发布、条件互动） | **API14**；`/public/*` 在锁里 **0 条**（已实现的 `visitor-conversations` 属 T12 的 M 侧，不是公开端） | T06 `in progress`（F07.01-B/F07.03 `planned`）/ T08 未开始 | ① DEC08 批准；② API13 的发布链路先落（slug + 已验证 Host 映射、未发布 410、slot CAS）；③ 冻结门槛点名的「公开订阅号码归属验证」与「条件互动接口」合同 |
| **T10** 分析与实时 | `planned` | **不需要新 DEC**（DEC05 已于 2026-10-25 批准） | **API15**（F15）+ **API16**（F16）；`/analytics`、`/visitors` 在锁里 **0 条** | T05 / T07 / T09（T09 未开始） | ① 冻结门槛点名的「指标 dimensions」允许清单；② **REV-011** 仍 `planned`，要求「指标口径与计划批准 + 容量/保留证据」；③ 专项计划批准（不是 DEC） |
| **T11** 套餐与额度 | `planned` | **DEC09**（套餐与费用计量单位，`pending`） | **API17**；`/plans`、`/subscription`、`/quota`、`/usage-ledger`、`/billing*` 在锁里 **0 条** | T02 `done` / T05 `in progress`（F08.02B、`sandbox_send`、F17 均 `planned`）/ T07 `in progress` | ① DEC09 批准（功能/额度 + 不可变用量；不含分润/钱包/真实支付）；② 冻结门槛点名的「套餐权益/价格 schema」；③ 与 T05 已落地的 intents/配额原语对齐口径（现有周期桶是配额原语，不是账单） |
| **T13** 沙箱商店 | `planned`（条件能力） | **DEC06 已定为 A**（2026-11-27 拍板：不交付结账、仅保留原型） | **API22**（标「条件」）；`/demo-products`、`/demo-orders`、`/demo-delivery` 在锁里 **0 条**（锁里唯一的 `demo` 是 `/api/v1/developer/demo`，属 F08.03-A 只读探针，不是本任务） | **T09**（未开始） | **不进入编码**。DEC06=A 的选择是不交付结账、仅保留原型；若日后要重启，需新的范围决定 + API22 冻结 + T09 的公开 V 会话先就位 |
| **T15** 发布门禁 | `planned` | **不需要新 DEC**；依赖「全部获批任务 + DOC06」 | 不消费新契约——它是验收出口 | **T14** `in progress` + 全部获批任务；`conditional_release_dependencies` 里 **T15 → T13** | ① 所有获批 AC 有可复现证据；② 合并队列与自托管 nightly runner 配置完成；③ T13 已按 DEC06=A 退出编码，T15 的条件范围按此收窄（不是阻塞项） |

## 3. 共同前置：契约冻结门槛（比 DEC 更硬）

[API-CONTRACT](../api/API-CONTRACT.md) 第 4 节「契约冻结门槛」原文列了「不能靠 AI 猜测补成实现」的项，其中四项正好落在这几个任务上：

| 冻结门槛点名的项 | 归属任务 | 现状 |
| --- | --- | --- |
| 模板 manifest/content | T08 | 只有 API12 的文字规格，无 schema |
| 公开订阅号码归属验证 | T09 | 只有「须正规独立确认或人工核验前置验证」的原则，无合同 |
| 条件互动接口 | T09 | 只有「须 DEC08 独立补齐」的说明，无接口 |
| 指标 dimensions | T10 | 只有「维度和指标固定允许清单」的表述，无清单 |
| 套餐权益/价格 schema | T11 | 只有 entitlements/price_version 的概念，无 schema |

DOC04 的要求是：把选定范围的每个方法、路径、query、header、body、response、enum、错误与示例全部转成 OpenAPI 3.1/schema，并跑 lint、引用解析、正负示例验证；**只有对应子系统契约冻结后才允许生成 SDK 和开发**。

## 4. 五个任务的锁工件实测

`main@ca91520` 的 `Service/contracts/openapi.lock.json`：**168 paths / 205 operations**，全部在 `/api/v1/` 下（另有 `/health`、`/version`）。上表涉及的能力路径逐项统计均为 **0**：

```
/page-templates 0   /page-template-versions 0   /template-installs 0
/page-configs 0     /publication* 0             /public/ 0
/analytics 0        /visitors 0
/plans 0            /subscription 0   /quota 0  /usage-ledger 0   /billing* 0
/demo-products 0    /demo-orders 0    /demo-delivery* 0
```

也就是说：这几个任务在契约侧是**从零开始**，不是「补声明」；这与 G6/G7/G9/G10 那批「把已有运行时行为落到声明」性质完全不同，不能用同一套流程直接套。

## 5. 给明早的顺序建议

**要用户拍的只有两个 DEC，按下列顺序收益最大：**

1. **DEC09（T11）**——T11 的依赖里 T02 已完成、T05/T07 在跑，DEC09 是唯一的外部阻塞；而且 T05 已经落地配额原语与 `unknown` 对账语义，先批 DEC09 能立刻接上，不用等别的任务。
2. **DEC08（T08 → T09）**——T08 只额外等 T04 的 F06.03；T09 串在 T08 后面，所以 DEC08 越早批，T08/T09 这条链越早能进。
3. **DEC06（T13）已定 A（2026-11-27）：不交付结账、仅保留原型**，T13 不进入编码，因此不再需要拍板。

**不需要拍 DEC 的两项，走计划审批即可：**

- **T10**：DEC05 已批，缺的是指标口径专项计划 + REV-011 要求的容量/保留证据。
- **T15**：发布门禁，等前面收敛。

**一个提醒**：即使剩下两个 DEC（DEC09、DEC08）全批，T08/T09/T10/T11 也**不会立刻可编码**——它们还缺 DOC04 级契约冻结。建议把「DEC 批准」和「契约冻结」当两个独立闸门排，别把「DEC 批了」当成「可以开工」。T13 已按 DEC06=A 退出编码范围，不在这个提醒之内。

## 6. 复现命令

```bash
# 任务状态与依赖
grep -E '^\| T(08|09|10|11|13|15) ' docs/delivery/TASKS.md
python3 -c "import json;d=json.load(open('docs/traceability.json'));print(d['task_dependencies'],d['conditional_release_dependencies'])"

# DEC 批准状态（已批准列表不含 DEC06/08/09）
grep -n "已批准" docs/product/DECISIONS.md | head -3

# 契约冻结门槛原文
grep -n "不能靠 AI 猜测补成实现" docs/api/API-CONTRACT.md

# 锁里这些能力的路径数（全为 0）
python3 - <<'PY'
import json
ps = list(json.load(open('Service/contracts/openapi.lock.json'))['paths'])
for sub in ('/page-templates','/page-template-versions','/template-installs','/page-configs',
            '/publication','/public/','/analytics','/visitors','/plans','/subscription',
            '/quota','/usage-ledger','/billing','/demo-products','/demo-orders','/demo-delivery'):
    print(f'{sub:24s}', len([p for p in ps if sub in p]))
PY

# REV-011 状态
grep -n "REV-011" docs/delivery/REVIEW-APPROVAL-REGISTER.md
```
