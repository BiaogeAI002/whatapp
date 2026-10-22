# DEC04 Evolution API 冒烟与环境钉版记录

日期：2026-10-21（Pacific/Honolulu；容器事件时间戳为 UTC）。

## 环境

| 项 | 实测值 |
| --- | --- |
| 镜像 | `evoapicloud/evolution-api:v2.3.7` |
| 镜像 digest | `sha256:1bd8afc4a6cf48822e6cf02469aeae7bd35a12a6b616eacd1291926307f4d339` |
| API 健康响应 | `200`，返回 `version=2.3.7`、`whatsappWebVersion=2.3000.1051271848` |
| 本地入口 | `http://127.0.0.1:8201` |
| 隔离网络 | `evolution-smoke-net`，与项目主 infra 网络分离 |
| 依赖 | Redis 8 Alpine、PostgreSQL 16、Python webhook 接收器 |
| 本地密钥 | `infra/evolution-smoke/.env.local`，仅本机、未纳入版本库 |

运行环境与启动步骤见 [README](../../infra/evolution-smoke/README.md)。仓库内只提交占位配置 `.env.example`。

## 许可原文与产品义务

`v2.3.7` 的 `LICENSE` 为 Apache License 2.0，并附以下额外条件：

1. 若使用 Evolution API 的前端组件，不得移除或修改控制台中的 LOGO/版权信息。
2. 若将 Evolution API 用于任何项目，包括闭源系统，必须在系统中显示清晰通知，说明正在使用 Evolution API；通知须对系统管理员可见，并可从系统文档或设置页访问。未满足时，生产方可能要求商业许可。
3. 生产方可以调整开源协议；贡献代码可供其商业使用。

来源：`https://github.com/EvolutionAPI/evolution-api/blob/2.3.7/LICENSE`。

**产品落点：** T03 必须增加管理员可见的“开源组件与许可”通知，并在设置/文档入口可达。该义务进入 Phase F/G 验收。

## 实测端点与行为

| 操作 | 实测 | 契约影响 |
| --- | --- | --- |
| `POST /instance/create` | `201`；创建 `wa-t03-smoke`；返回 instance/hash/qrcode/webhook/settings 等结构 | provider 实例创建成功；本地 T03 不向客户端返回全局 apikey/内核 hash |
| `POST /instance/restart/{instance}` | `200` | 可用于健康检查/恢复意图，T03 暂不自动重启 |
| `GET /instance/connect/{instance}` | `200`；返回 `base64`、`code`、`count`、`pairingCode` | 服务端将短时结果封装为 `qr_code` data URL；provider session 与 apikey 留在服务端 |
| `GET /instance/connectionState/{instance}` | `200`；扫码前 `state=connecting` | 状态映射到 SM03 前须先核验连接归属与事件 |
| `POST /webhook/set/{instance}` | `201`；持久化 URL/events/byEvents/base64 | webhook 必须经独立设置接口，不能依赖 create 的扁平字段 |
| `DELETE /instance/logout/{instance}` | `200`；状态变为 `close` | SM03 disabled → revoked 的真实证据 |
| `POST /message/sendText/{instance}` | `201`；返回 `messageType=conversation`、`status=PENDING` | 仅用于冒烟脚本，不属于 T03 API05 |

创建实例使用 `integration=WHATSAPP-BAILEYS`。实测发现，虽然同版本 JSON schema 中写作大写 `Integration`，运行时请求实际接收小写 `integration`；该差异必须由适配层封装，不能让业务层依赖。

## Webhook 实测

接收器地址：`http://webhook:8300/hook`（Evolution 容器内）。已配置事件：

```text
INSTANCE_CREATE, QRCODE_UPDATED, CONNECTION_UPDATE,
MESSAGES_UPSERT, SEND_MESSAGE, LOGOUT_INSTANCE, STATUS_INSTANCE
```

已实际捕获并脱敏：

```json
{
  "event": "connection.update",
  "instance": "wa-t03-smoke",
  "data": {
    "instance": "wa-t03-smoke",
    "state": "connecting",
    "statusReason": 200
  },
  "destination": "http://webhook:8300/hook",
  "date_time": "2026-10-22T05:17:58.605Z",
  "server_url": "http://localhost:8201",
  "apikey": "<redacted>"
}
```

```json
{
  "event": "qrcode.updated",
  "instance": "wa-t03-smoke",
  "data": {
    "qrcode": "<redacted>"
  },
  "destination": "http://webhook:8300/hook",
  "date_time": "2026-10-22T05:17:59.561Z",
  "server_url": "http://localhost:8201",
  "apikey": "<redacted>"
}
```

`connection.update` 的实际 `state` 取值与事件顺序必须在扫码成功后继续补齐。当前结论：webhook 正文包含 apikey，正式 Inbox 必须先验签/鉴权并立即脱敏，禁止把原始正文写入日志。

## 当前门槛

- Task A1：通过。
- Task A2：扫码已通过。2026-10-21 实测 `GET /instance/connectionState/wa-t03-smoke` 返回 `state=open`；webhook 收到 `connection.update`，其中 `state=open`、`statusReason=200`，并携带脱敏后的已绑定号码引用。
- 测试消息已向用户自有号码 `861517709****` 发送一次，`POST /message/sendText/wa-t03-smoke` 返回 `201`、`messageType=conversation`、`status=PENDING`；webhook 已收到 `send.message`，其 data 字段包含 contextInfo、instanceId、key、message、messageTimestamp、messageType、pushName、source、status。
- 用户已确认另一个号码实际收到冒烟消息。另一号码回发后，webhook 收到 `messages.upsert`：`fromMe=false`、`messageType=conversation`、`status=DELIVERY_ACK`。
- `POST /chat/findMessages/wa-t03-smoke` 按发送消息 ID 查到不可变回执序列：`SERVER_ACK → DELIVERY_ACK → READ`。
- `DELETE /instance/logout/wa-t03-smoke` 返回 `200`；随后 `connectionState` 返回 `state=close`。webhook 依次收到 `status.instance`、`logout.instance`、`connection.update`，其中注销后的 `connection.update` 为 `state=close`、`statusReason=401`。
- **Gate A：通过。** 版本、许可、创建、二维码、扫码、发送、实际到达、入站、三级回执和注销均已取得真实证据。

已绑定号码在证据中只保留掩码，完整号码和个人头像 URL 不写入文档。
