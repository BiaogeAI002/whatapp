# T07 Evolution v2.3.7 消息模板能力只读探测

日期：2026-11-03
范围：F11.01-A / T07 provider 模板能力核实
分支：`test/t07-provider-template-probe`

## 结论

当前本地 Evolution API `v2.3.7` 的 8 个实例全部是
`WHATSAPP-BAILEYS`，其中唯一 open 实例没有 `businessId`。认证正确调用
`GET /template/find/{instanceName}` 仍返回：

```text
HTTP 400
error=Bad Request
provider_code=UNKNOWN_ERROR
context=template_find
```

因此本产品当前 Evolution 首发路径仍必须把模板读取/同步视为不支持：

- 不把 `GET /template/find/{instanceName}` 的 400 当成空列表。
- `POST /message-templates/sync` 继续返回 failed /
  `PROVIDER_CAPABILITY_UNSUPPORTED`，不伪造 provider 审批。
- 不调用 `/message/sendTemplate/{instanceName}`；当前 Baileys loader 明确
  抛“Method not available in the Baileys service”。
- schedule、campaign send 和 quota 消费继续 blocked，直到换成有真实
  WhatsApp Business 凭据的实例并完成单独验收。

机器证据：[acceptance-result.json](acceptance-result.json)

SHA-256：
`5b9293893426e08ebade18dfe3f83bfce1779345bbcd9811fa4946110eee80e6`

## 实测环境与方法

| 项 | 实际值 |
| --- | --- |
| Evolution 版本 | `2.3.7` |
| 本地地址 | `http://127.0.0.1:8201` |
| 实例数 | 8 |
| open 实例数 | 1 |
| open 实例 integration | `WHATSAPP-BAILEYS` |
| open 实例名称证据 | SHA-256 前 12 位 `01c755ad3b32` |
| open 实例 businessId | 不存在 |
| 发出的 HTTP 方法 | 仅 `GET` |
| provider 写入/发送 | 未执行 |

脚本只调用：

```text
GET /
GET /instance/fetchInstances
GET /template/find/{instanceName}       # 无认证
GET /template/find/{instanceName}       # 错认证
GET /template/find/{instanceName}       # 正确认证
GET /template/find/probe-no-such-instance
```

实例名称只保留哈希；错误输出只保留 status/error/provider code/context，
apikey、instance token、owner JID 和号码不落盘。

## 能力矩阵

| 能力 | 状态 | 证据等级 | 结论 |
| --- | --- | --- | --- |
| 模板读取 | `unsupported_on_baileys_instance` | observed | 正确认证直接返回 400 `UNKNOWN_ERROR` |
| 模板发送 | `unsupported_on_baileys_instance` | source observed；未执行发送 | Baileys loader 直接抛不支持 |
| 模板同步 | `not_exposed_by_v2.3.7` | source observed | 只有 find/create/edit/delete，没有 sync 路由 |
| 模板分页 | `not_exposed` | source observed | find 未把 query 传给 Meta，原样返回 `response.data` |
| Meta 模板字段/审批形状 | `unverified` | unverified | 当前无 WhatsApp Business 实例与 Meta 业务凭据 |
| Business loader | `present_not_exercised` | source observed | 接受 `name/language/components`，因禁止发送未实测 |

## 本地镜像源码契约

以下证据来自容器内 v2.3.7 sourcemap，未从外网文档猜测：

- `template.router.ts:72`：只读路由为
  `GET /template/find/:instanceName`。
- `template.router.ts:21`：另有
  `POST /template/create/:instanceName`、`edit`、`delete` 写路由；本探测
  全部未调用。
- `template.service.ts:22-38`：`find` 从实例读取 `businessId/token`，向
  `${WA_BUSINESS.URL}/${version}/${businessId}/message_templates` 发起
  GET，并把上游 `response.data` 原样返回。
- `template.service.ts:166`：模板读取没有本地分页映射或字段归一化。
- `sendMessage.router.ts:44`：发送模板路径为
  `POST /message/sendTemplate/:instanceName`。
- `message.schema.ts:28-38`：发送 schema 必填 `name/language`，可选
  `number/components/webhookUrl`。
- `sendMessage.dto.ts:156-161`：DTO 字段为
  `name/language/components/webhookUrl`。
- `whatsapp.business.service.ts:1513-1534`：Business loader 组装
  `template:{name,language,components}`，并保留 delay/quoted/linkPreview/
  mentioned/webhookUrl 选项。
- `whatsapp.baileys.service.ts:4609-4611`：Baileys `templateMessage()`
  直接抛 `Method not available in the Baileys service`。

因此“模板 identifier”是上游模板 `name + language`，变量载荷在
`components`；不是本地 UUID。未来真实发送适配器只能在 Business loader
可用且模板已审批后映射这三项，不能把本地 `message_templates.id` 传给
Evolution 当作模板标识。

## 真实 HTTP 观测

| 场景 | HTTP | 结果 |
| --- | ---: | --- |
| 根端点 + 正确认证 | 200 | `version=2.3.7` |
| 无认证访问模板 find | 401 | `Unauthorized` |
| 错认证访问模板 find | 401 | `Unauthorized` |
| 正确认证访问 open Baileys 实例模板 find | 400 | `UNKNOWN_ERROR / template_find` |
| 正确认证访问不存在实例 | 404 | `Not Found` |

## 复现

```bash
# EVOLUTION_API_KEY 从本地运行环境注入，不写进仓库或命令输出。
EVOLUTION_API_KEY=... python3 scripts/probe_evolution_templates.py \
  --output docs/delivery/artifacts/t07-provider-template-probe/acceptance-result.json
python3 -m unittest scripts/tests/test_probe_evolution_templates.py -v
```

测试结果：`2 passed`。测试同时证明 probe 调用集合只有 GET，且结果不含
apikey、instance token、实例名称和号码。

## 对后续开发的影响

独立消息模板页面可以继续读取和展示本产品已存的
`message_templates` 行，但不得承诺能从当前 Evolution 实例同步出新模板。
页面上的同步按钮必须展示 failed Job 的真实
`PROVIDER_CAPABILITY_UNSUPPORTED`。

只有新增真实 `WHATSAPP-BUSINESS` 实例、Meta 业务凭据和单独获批的发送
切片后，才能确认上游模板字段、分页、审批状态与变量组件映射；本轮不据此
开启 schedule、send、quota 或媒体消息。
