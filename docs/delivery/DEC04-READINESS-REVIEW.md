# DEC04 T03 Readiness Review

日期：2026-10-21。范围：API05/T03 契约冻结前检查。结论：Phase A 已通过，但契约存在 6 个阻断项；本文件记录关闭结果。

| 编号 | 问题 | 解决方式 | 状态 |
| --- | --- | --- | --- |
| R01 | onboarding 仅返回 `session_handle`，浏览器无法展示二维码 | 改为返回 `qr_code` data URL；重复 POST 返回同一 pending intent 的最新二维码 | resolved |
| R02 | Evolution apikey/base URL 无来源定义 | T03 使用部署环境变量 `EVOLUTION_BASE_URL`、`EVOLUTION_API_KEY`；租户请求和响应不携带密钥 | resolved |
| R03 | Adapter 未配置 webhook | 增加 `configure_webhook`，调用 Evolution `/webhook/set/{instance}`，使用自定义 `X-WA-Webhook-Token` | resolved |
| R04 | 声称耐久 Inbox，但数据模型没有 Inbox 表 | 新增 `connection_event_inbox`，保存脱敏 payload、事件时间、去重键和处理状态 | resolved |
| R05 | T03 权限码和菜单未定义 | rev8 seed `connections.read/create/update/revoke`、`menu.connections`、`menu.provider-configs` | resolved |
| R06 | OAuth 遗留 `state_hash`/`nonce_hash` 与扫码流程不符 | 改为 `qr_generation`/`last_qr_at`；验收改为二维码过期、重复/乱序事件、错误实例和撤销 | resolved |
| R07 | API05 原先声明 K 可读连接，但 T05/F08 的 API key 认证尚不存在 | T03 收紧为 M-only；K 等 API key、scope、resource_scope 实现后再加入 | resolved |

另有实现级补充：`check`/`revoke` 的 202 Job 必须有最小 worker 执行；`GET /connections` 与 `/events` 使用列表封套和游标分页。
