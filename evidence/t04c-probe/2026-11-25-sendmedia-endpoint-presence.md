# 2026-11-25 Evolution v2.3.7 `sendMedia` 端点在场确认（只读）

- 靶子：`wa-evolution-smoke`，镜像 `evoapicloud/evolution-api:v2.3.7`，`127.0.0.1:8201`，
  容器 Up 自 `2026-11-25T09:52Z`。
- 方式：带容器内 `apikey` 的只读 GET + **必然失败**的 POST（缺少必填字段）；
  未发送任何媒体消息、未改实例配置、未写库。
- 实例：`GET /instance/fetchInstances` → 只有 `wa-t03-smoke`，`connectionStatus="close"`。

## 观测

| 请求 | 状态码 | 响应摘要 |
|---|---|---|
| `POST /message/sendMedia/wa-t03-smoke`，空体 | 400 | `{"status":400,"error":"Bad Request","response":{"message":[["instance requires property \"number\"","instance requires property \"mediatype\""]]}}` |
| `POST /message/sendMedia/__t04c_probe_missing__`，空体 | 404 | `The "__t04c_probe_missing__" instance does not exist`（handler 抛出） |
| `POST /message/sendNoSuchRoute/x`（对照） | 404 | `Cannot POST /message/sendNoSuchRoute/x`（route-not-found） |
| 仅 `number`+`mediatype`、缺 `media` | 400 | `Owned media must be a url or base64`（handler 守卫，未进发送） |
| `mediatype="bogus"` | 400 | `mediatype is not one of enum values: image,document,video,audio` |

两条 404 文案不同，证明 `sendMedia` 是已注册路由（handler 层），而不是路由缺失。

## 判定

- 端点存在，`mediatype` 闭集为 `image,document,video,audio`，媒体以 base64/URL 传入，
  与适配器当前形态一致。
- **没有**出现 feature-not-available；但实例 `close`、没有一次成功发送，
  因此不能据此把 `send_media` 置 `supported`，也不能置 `unsupported`。
  能力值保持 `unverified`（fail-closed），翻 `supported` 需 t03 窗口内
  已连接实例 + 一次真实小媒体发送（`--confirm-live-send`）。

## 判定口径：端点在场 ≠ 能力 `supported`

- 端点存在只证明 provider 实现了这条路由，不等于「本账号/实例能发媒体」。
- 明确成功发送 → `supported`；明确 feature-not-available → `unsupported`；
  本次「端点在场 + 实例 close + 无成功发送」→ 只能 `unverified`。
- 所以 `send_media` 保持 `unverified`（fail-closed，发送门禁 409）：
  不因端点存在而放宽，也不因实例未连接而误判 `unsupported`。
- 解除阻滞：t03 窗口内用已连接实例真实发送一条小媒体成功（`--confirm-live-send`）
  → 才可置 `supported`；或该端点明确返回 feature-not-available → 才可置 `unsupported`。
  真实观测到的 MIME/大小上限届时写进 `evolution.py`。
- 本观测同时固化了 `mediatype` 闭集 `image|document|video|audio`（见
  `Service/app/integrations/providers/evolution.py` 的 `MEDIA_SEND_TYPES`）。
