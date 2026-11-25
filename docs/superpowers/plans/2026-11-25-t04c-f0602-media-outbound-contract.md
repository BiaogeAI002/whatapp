# T04-C F06.02 媒体外发 · 能力与契约冻结决策记录

日期：2026-11-25。阶段：包 A 第 1 阶段「能力与契约冻结」（设计＋定口径，不写代码）。本文是 BE 在 D3 收完后的契约落地依据；**本阶段不动 lock 与生成物**。

## 范围边界（硬切）

本切片只做「M 身份、purpose=`service`、business_basis.type=`inbound_reply` 的媒体外发」。以下**一律砍掉**，出现即超范围：

- 模板发送（`kind=template` 仍是远期候选，不开放）
- 营销发送（不新增 marketing purpose）
- 额度 UI / 计费展示
- 群组
- 任意 URL（媒体必须来自已扫描的租户私有 `File`，绝不接受 `media_url`/`url` 字段）

媒体源只能是 `file_id` 引用的、`purpose=message_attachment`、`status=ready` 的 `File`。上传路径是发送的前置（见 §5 开放项）。

## 决策 1 · `send_media` 能力合同与三态语义（fail-closed）

`ProviderConfig.capabilities`（JSON dict）新增键 `send_media`，值沿用 `CapabilityStatus` 三态。语义**定死**：

| 状态 | 行为 |
| --- | --- |
| `supported` | 放行：入队并允许 worker 调 provider `sendMedia` |
| `unsupported` | **硬失败**：409 `PROVIDER_CAPABILITY_UNSUPPORTED`，绝不静默降级或改写为文本 |
| `unverified` | **硬失败**：409 `PROVIDER_CAPABILITY_UNSUPPORTED`（fail-closed；未探测之前不允许发，宁可拒绝也不赌"可能支持"） |

- `unsupported` 与 `unverified` 同码不同文案（"渠道不支持媒体发送" vs "渠道媒体能力未验证"），客户端只按 409 + code 处理。
- **没有静默降级路径。** 三态里只有 `supported` 放行；其余两态都在入队时同步 409 拒绝，不落一条注定失败的出站消息。
- 唯一非硬失败的是异步 provider 结果（`accepted/delivered/read/failed/unknown`），复用现有文本发送语义：`unknown` → `reconciliation_required`、不自动重发。
- `send_media` 初始 `unverified`，仅当 provider 探测成功才置 `supported`。本仓库 Evolution 集成目前只有 `fetch_inbound_media`，尚无 `sendMedia`，故在 BE 补齐集成＋探测前，所有连接对媒体外发都是 `unverified`（即全部 409）。

## 决策 2 · 发送 DTO 形状（逐字定）

`POST /conversations/{id}/messages` 请求体由 `kind` 判别成 `oneOf`（文本 | 媒体）。媒体变体：

```
SendMediaMessageRequest（oneOf 之一，kind="media" 判别）：
  client_message_id : UUID             # 必填、非空（意图去重）
  kind              : Literal["media"] # 判别器
  file_id           : UUID             # 必填、不可空
  caption           : string | null = null   # 可选 + 可空
  purpose           : Literal["service"]
  business_basis    : InboundReplyBasis      # 同文本 {type:"inbound_reply", id:UUID}
```

**`file_id`：必填、非可空。** 必须引用同租户、`purpose=message_attachment`、`status=ready` 的 `File`。不存在/跨租户 → 404；非 ready → 409（§3）。

**`caption`：可选 + 可空，二者语义等价（省略与显式 `null` 均表示无 caption）。** 若提供，必须是 strip 后 1..1024 的非空字符串（`min_length=1, max_length=1024`），空白串 → 422。生成的 schema 为 `anyOf:[{type:string,minLength:1,maxLength:1024},{type:null}]` 且不在 required。

**媒体不携带 `text`/`body`**：`Message.body` 对媒体为 null；标题走 `caption`。**不携带 `filename`/`mime`/`size_bytes`/`media_type`**：这些由服务端从 `File` 读取，客户端不传，避免第二套媒体表示。

## 决策 3 · 错误码白名单（触发条件 + HTTP 码，定死）

| code | 触发条件 | HTTP |
| --- | --- | --- |
| `MEDIA_FILE_NOT_READY` | `file_id` 指向的 File 存在且可访问，但 `status != ready`（pending_upload/quarantined/scanning/rejected） | **409 STATE_CONFLICT** |
| `MEDIA_TYPE_UNSUPPORTED` | File 的检测 MIME 不在可发送白名单（image 仅 jpeg/png/webp；document 按 provider 可接受 MIME 闭集） | **422 VALIDATION_FAILED** |
| `MEDIA_TOO_LARGE` | `File.size_bytes` 超过该 media_type 的 provider 发送上限 | **422 VALIDATION_FAILED** |
| `PROVIDER_CAPABILITY_UNSUPPORTED` | `send_media != supported`（unsupported 或 unverified） | **409 STATE_CONFLICT** |

配套复用既有码，**不新增**：
- `file_id` 不存在 / 跨租户 / 无访问权 → **404 `RESOURCE_NOT_FOUND`**（现有）
- `file_id` 指向非 `message_attachment` 用途的 File → **422 `VALIDATION_FAILED`**（现有，语义错误）
- 连接非 `active`、依据无效、发起人撤权等 → 沿用文本发送的 deny_reason 与现有码

**结论：四个新码全部需要，无多余、无缺失。** `MEDIA_FILE_NOT_READY` 统一覆盖所有非 ready 状态；终态的 `rejected` 由 File/attachment 状态区分，不给第二个发送码。

## 决策 4 · 与入站媒体字段的边界（复用，不造第二套表示）

**复用** `MessageView` 现有字段，`Message`/`MessageAttachment` 不加新列、`MessageView` 不加新字段：

| 字段 | 出站媒体用法 |
| --- | --- |
| `kind` | `"media"`（现有） |
| `file_id` | 出站媒体的 File id（现有 `UUID\|null`，媒体必非空） |
| `caption` | 出站媒体 caption（现有 `string\|null`） |
| `status` / `error_code` | 发送结果（queued/sending/accepted/delivered/read/failed/unknown + 错误码），与文本外发同一套 |
| `reconciliation_required` | `unknown` 的既有语义 |

**不复用 `attachment`（`MessageAttachmentView`）给出站媒体。** 它是入站「provider 拉取生命周期」视图（pending_fetch/fetching/retrying/scanning/ready/rejected/failed），出站媒体没有"拉取"阶段（File 已就绪）。出站媒体消息的 `attachment` 恒为 `null`。发送前 File 是否 ready 已在入队时用 `MEDIA_FILE_NOT_READY` 硬闸，无需在消息上再挂一套媒体状态。**不给出站造第二套媒体 DTO。**

## §5 · 给 BE 的契约改动清单（D3 收完后执行）

> 全部改动只列 operation/schema 与语义，**不在本阶段改 lock 或生成物**，避免撞锁。BE 实现时同批重导出 lock、重生成 TS。

1. **能力**：`ProviderConfig.capabilities` 增加 `send_media` 键（`CapabilityStatus`，初始 `unverified`）；`GET /connections/{id}/capabilities` 随之返回。
2. **发送请求 schema**：新增 `SendMediaMessageRequest`；`POST /conversations/{id}/messages` 请求体改为按 `kind` 判别的 `oneOf`（`SendTextMessageRequest` | `SendMediaMessageRequest`），discriminator=`kind`。契约 prose（`docs/api/API-CONTRACT.md` §API06 与第 238 行候选）同步，`MediaMessage` 候选形态按本文 §2 定稿。
3. **响应 schema**：`MessageView` **零字段变更**（复用 kind/caption/file_id/status/error_code/reconciliation_required）。无需新输出 schema。
4. **错误码**：`core/errors.py` 与 `ERROR_RESPONSES` 增加 §3 四码；`POST /conversations/{id}/messages` 的 responses 声明补齐 409/422 两条媒体码。
5. **File 用途约束（BE 需先裁决）**：出站媒体 File 由 M 成员上传，但现有 `message_attachment` 约束 `created_by IS NULL`（仅服务端拉取）。需**放宽该约束或新增用途**，并补上传→扫描→ready 的媒体上传路径；在迁移前由 BE 定夺，但媒体外发依赖 `purpose=message_attachment` 且 `status=ready`，不得另起炉灶。

## 开放项（本阶段不阻塞契约冻结，但 BE 落地前须闭合）

- 出站媒体上传路径（M 上传 → File → ClamAV/MIME 扫描 → ready）是否已有端点，还是本切片新开。
- Evolution `sendMedia` 能力探测与 `send_media` 状态机的具体落地（含 provider 返回错误如何反推 unsupported）。
- 各 media_type 的 provider 发送大小上限与 document MIME 白名单的权威来源（真实 Evolution 探测结果，不拍脑袋）。
