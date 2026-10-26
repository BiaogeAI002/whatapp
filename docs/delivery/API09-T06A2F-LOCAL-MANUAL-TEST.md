# API09/T06-A2F 关键词规则与本地扫描验收

日期：2026-10-24。范围：F09.01–F09.03 规则版本、双方文本命中、成员新增基准、24 小时内有界本地扫描、规则与命中页面。F07.01 网站客服保持暂缓。

## 环境

| 项 | 值 |
| --- | --- |
| 管理端 | `http://127.0.0.1:5176` |
| 后端 | `http://127.0.0.1:8100` |
| 数据库 | `wa_t03_acceptance_test`，rev14 `a2f14c0d1e23` |
| worker | `wa-api-t03-keyword-worker-test` |
| 浏览器 | 隔离 Chrome，CDP `127.0.0.1:19223` |
| 验收身份 | 临时最小权限 M 成员，验收后已删除 |

浏览器使用真实 M 会话和 HTTP API；受控消息通过现有 Evolution webhook 入站归一化路径写入，不伪造前端成功状态。

## 浏览器记录

| 编号 | 操作 | 实际结果 |
| --- | --- | --- |
| MAN01 | 登录租户 M 会话并打开 `/keyword-rules` | 200，显示 `F09 · connected` |
| MAN02 | 在规则页创建 `contains` 规则 v1 | 201，页面出现规则，规则版本/资源版本均为 1 |
| MAN03 | 在规则创建前注入一条包含规则短语的受控文本消息 | webhook 200；消息存在但尚无命中 |
| MAN04 | 在 `/keyword-hits` 提交最近 24 小时扫描 | 202 Job，keyword worker 执行为 `succeeded` |
| MAN05 | 按正文短语筛选命中 | 显示历史消息正文预览与规则 v1 命中 |
| MAN06 | 编辑规则短语 | If-Match/CAS 成功，规则版本和资源版本均升为 2 |
| MAN07 | 点击“从现在起看新增” | 显式捕获本人 baseline，新增数归零 |
| MAN08 | 注入一条匹配规则 v2 的新消息 | 自动命中规则 v2，页面新增数为 1；普通读取前 baseline 未被推进 |
| MAN09 | 再提交同一 24 小时范围扫描 | Job 成功，扫描前后总命中数均为 5，未重复创建 hit |
| MAN10 | 停用规则后注入新匹配文本 | 规则页显示已停用，命中数不再增加 |

受控消息正文和规则短语都带本次随机后缀；停用后验证只按该规则 ID/随机短语计数，不混入其他验收数据。验收创建的规则、消息、扫描、成员、角色和会话已清理，`/tmp` 证据保留。

结果：

```json
{
  "authenticated": true,
  "rule_version_after_edit": 2,
  "scan_created_historical_hit": 1,
  "scan_rule_version": 1,
  "baseline_explicit": true,
  "post_baseline_new_count": 1,
  "post_baseline_hit_version": 2,
  "second_scan_hit_count_before": 5,
  "second_scan_hit_count_after": 5,
  "disabled_rule_rejected_new_hit": true
}
```

证据：

- `/tmp/t06a2f-browser.json`
- `/tmp/t06a2f-keyword-rules.png`
- `/tmp/t06a2f-keyword-hits.png`
- `/tmp/t06a2f-keyword-scan.png`
- `scripts/t06a2f_browser_acceptance.py`

## 验收中发现并修复

1. 浏览器默认扫描结束时间原先只精确到分钟，立即扫描会漏掉当前分钟内刚发生的消息。改为秒级 `datetime-local` 值并增加页面回归断言；复验后历史消息被扫描命中。
2. rev14 downgrade 原先在 `keyword_hits` 表仍存在外键时显式删除其索引，MySQL 拒绝执行。改为随表删除索引；独立库 `upgrade → downgrade rev13 → upgrade → alembic check` 全部通过。
3. REV-015 自查发现 `gap_fill` 仅记录模式、未从最近成功水位续扫。现由服务端以租户最近成功水位替换补扫起点，再校验有效窗口不超过 24 小时。
4. REV-015 自查发现旧 worker 仅在写 Job 终态时检查 generation，租约失效后仍可能继续写 hit。现于每条消息事务内锁定 Job、检查 generation/status/lease 并续租，失去租约立即停止新命中。
5. 独立 GPT 复查发现 phrase/mode 提交相同值仍追加规则版本。现先比较规范化值，只有实际变化才递增 `rule_version` 和写不可变版本。
6. 独立 GPT 复查发现 `gap_fill` 信任客户端 `to_at`，可能遗漏请求后、执行前已到达的消息。现结束时间由服务器当前时间决定。
7. 独立 GPT 复查发现 worker 会把 24 小时范围内全部消息 ID 一次载入内存。现按 `(tenant_id, occurred_at, id)` 以 500 行 keyset 分批读取。
8. 独立 GPT 复查发现成功水位落后超过 24 小时时，单次 gap-fill 因窗口超限而无法恢复。现每次最多推进 24 小时，后续请求从新水位连续续扫。
9. 独立 GPT 复查发现 keyset 查询缺少对应复合索引。rev15 增加 `messages(tenant_id, occurred_at, id)`，迁移往返验证索引列顺序。
10. 独立 GPT 复查发现未来 range 成功水位会持续阻断 gap-fill。现只采用不晚于服务器当前时间的成功水位；未来水位被忽略。

以上独立复查问题均先以真实 MySQL 回归复现失败，再修复为通过；第四轮 `gpt-6-sol` 复查未发现可执行的正确性问题，REV-015 于 2026-10-25 通过。

## 自动与迁移门禁

- F09 定向集成：31/31。
- 关键词模块覆盖率：API line 98% / branch 83.33%；schema line/branch 100%；service line 94% / branch 88.33%。
- worker 执行前重新核验发起成员、租户状态和 `keyword_scan.run`；权限撤销用例确认 Job 安全失败、不读取消息且不推进水位。
- rev15 `downgrade rev14 → upgrade rev15 → alembic check` 通过；降级后索引不存在，升级后列顺序为 `tenant_id,occurred_at,id`。
- Ruff、mypy 通过。
- API Client：33/33，typecheck/lint 通过。
- Admin：190/190，typecheck/lint/build 通过。
- OpenAPI lock 双跑 SHA-256 一致：`ae05e10e3b4fc4946cfba1e1ba9cdf40d0fc19f241d36a328e369f9a1a5e7523`；运行时 1,226 个 `$ref`、文档 OpenAPI 998 个 `$ref` 均可解析。
- Service 全量：640 passed；line 94.36% / branch 82.76%，分别通过 80% 门禁。

## 决定

F09.01–F09.03 满足自动化、迁移、真实浏览器验收和 REV-015 独立技术复查，F09 保持 `connected`。网站客服 F07.01、翻译、媒体、模板、营销、群发和其他未批准能力不因本验收获得实现或上线许可。DEC05 已冻结 hit/scan 90 天、规则版本至少 365 天；关键词物理清理和容量验收仍需后续实施。
