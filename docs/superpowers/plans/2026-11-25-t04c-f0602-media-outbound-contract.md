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
- **探测未完成前媒体外发一律 409，是预期行为、不是缺陷**：`send_media` 默认 `unverified`（fail-closed），探测置 `supported` 之前，媒体发送 409 `PROVIDER_CAPABILITY_UNSUPPORTED` 是契约约定。FE/测试/台账不得把「未探测连接的媒体发送 409」当作 bug 上报或重新开 debt。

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
| `status` | 发送结果（queued/sending/accepted/delivered/read/failed/unknown），与文本外发同一套；**运行时 `MessageView` 没有 `error_code` 字段**——失败原因码目前只出现在发送接口的同步 409/422 响应里，消息级原因码待 D10 补 |
| `reconciliation_required` | `unknown` 的既有语义 |

**不复用 `attachment`（`MessageAttachmentView`）给出站媒体。** 它是入站「provider 拉取生命周期」视图（pending_fetch/fetching/retrying/scanning/ready/rejected/failed），出站媒体没有"拉取"阶段（File 已就绪）。出站媒体消息的 `attachment` 恒为 `null`。发送前 File 是否 ready 已在入队时用 `MEDIA_FILE_NOT_READY` 硬闸，无需在消息上再挂一套媒体状态。**不给出站造第二套媒体 DTO。**

## §5 · 给 BE 的契约改动清单（D3 收完后执行）

> 全部改动只列 operation/schema 与语义，**不在本阶段改 lock 或生成物**，避免撞锁。BE 实现时同批重导出 lock、重生成 TS。

1. **能力**：`ProviderConfig.capabilities` 增加 `send_media` 键（`CapabilityStatus`，初始 `unverified`）；`GET /connections/{id}/capabilities` 随之返回。
2. **发送请求 schema**：新增 `SendMediaMessageRequest`；`POST /conversations/{id}/messages` 请求体改为按 `kind` 判别的 `oneOf`（`SendTextMessageRequest` | `SendMediaMessageRequest`），discriminator=`kind`。契约 prose（`docs/api/API-CONTRACT.md` §API06 与第 238 行候选）同步，`MediaMessage` 候选形态按本文 §2 定稿。
3. **响应 schema**：`MessageView` **零字段变更**（复用 kind/caption/file_id/status/reconciliation_required；**`error_code` 不在 `MessageView` 里**，见决策 4 与债务 D10）。无需新输出 schema。
4. **错误码**：`core/errors.py` 与 `ERROR_RESPONSES` 增加 §3 四码；`POST /conversations/{id}/messages` 的 responses 声明补齐 409/422 两条媒体码。
5. **File 用途约束（已裁决）**：**放宽 `created_by`，复用 `message_attachment`，不新增用途。** 把 `files` 表 CHECK 里「`purpose='message_attachment'` 要求 `created_by IS NULL`」改为允许 `created_by` 为 `NULL`（服务端拉取，入站）或上传成员（出站）。语义不变：仍是「消息的媒体，不进通用 /files 入口，仅隐私擦除删除字节」，入站/出站是消息方向不是 File 类别，加第二用途只会造第二套访问/下载/擦除规则。

## §6 · 三处补充裁决（已定死，不再留 BE 猜）

**A. File 用途**：放宽 `created_by`，复用 `message_attachment`（见 §5.5），不新增 `outbound_media`。落地要重建 `files` 表**两条 CHECK、共三处子句**（`Service/app/modules/files/models.py`）：① `chk_files_creator_shape` 的 message_attachment 分支去掉 `AND created_by IS NULL`；② `chk_files_upload_terminal_shape` 的 pending_upload 分支把 `purpose='contact_import'` 扩成 `purpose IN ('contact_import','message_attachment')`；③ 同一约束的 message_attachment 终态分支去掉 `AND created_by IS NULL`。`chk_files_purpose`（已含 message_attachment）与 `fk_files_created_by`（NULL 天然跳过）不动。MySQL 不支持原地改 CHECK，这条 revision 要 **drop + recreate** 两个约束。

**B. 出站媒体上传端点**：**复用现有 `POST /files/upload-intents` → `PUT /file-uploads/{token}` → `POST /files/{id}/complete` 三件套**，给 `UploadIntentRequest.purpose` 增加 `message_attachment`（出站）取值；`complete` 对 media 用途走 ClamAV/MIME 扫描 → ready/rejected，而不是 contact_import 的 CSV 解析。不新开独立媒体上传端点，避免第二套上传/扫描表示。上传要求 `files.write` + `Idempotency-Key`，发送再要求 `messages.send` + CSRF + 幂等。上传声明的 MIME 白名单按用途分支：`contact_import` 仍是 CSV/xlsx；`message_attachment` 只收 image/document 闭集，权威判定在扫描后的 `detected_mime`（不信任客户端声明的 mime）。

**C. `sendMedia` 探测与大小/MIME 上限的权威来源**：
- **谁探**：BE 在落地阶段，用 t03 固定验收的 Evolution v2.3.7（入站媒体已用它做过 smoke）做一次真实 `sendMedia` 探测。
- **探不到记什么**：只把「provider 明确返回不支持（4xx/feature-not-available）」记 `unsupported`；探测跑不起来、超时、结果模糊，一律记 `unverified`——**绝不因"没探"填成 `unsupported`，也不拍脑袋填成 `supported`**。两种状态在发送时都 409 fail-closed。
- **大小/MIME 上限**：字节数和 document MIME 白名单**不在契约里硬编码**，写进 provider 适配器（`evolution.py`），数值来源是上面那次真实探测的观测结果。探测未完成前，仓库现有 `file_upload_max_bytes=10 MiB` 就是有效上限（上传早被它截住），`MEDIA_TOO_LARGE` 是防御性守卫，不是拍脑袋填的数字。
