# T06-A2F Keyword Rules and Local Scan Design

日期：2026-10-23。范围：F09.01-F09.03 的规则版本、消息命中、成员新增基准、本地范围扫描和两个管理页面。F07.01 网站客服、翻译、公开访客端、营销和外部发送不在本批。

## 目标

租户成员可以维护精确/包含关键词规则，消息入库时只对当前启用规则产生一次命中，并通过成员独立基准区分“新增命中”。此前消息可由本地 Job 在明确时间范围内补扫。

## 核心决定

- 关键词匹配覆盖正文非空的 text 消息，处理双方消息；不复制正文到 hit 或日志。
- `exact` 使用完整正文 casefold 后相等；`contains` 使用 casefold 后字面子串包含。
- 规则修改生成不可变版本；新消息使用当前版本，范围补扫使用请求时快照版本。
- 规则在 worker 执行前被停用时，该规则不再产生命中；仅修改词/mode 不阻断已完成快照的补扫。
- hit 序号在 tenant 级序列表行锁内递增，与 hit INSERT 同事务提交。
- 每个成员有独立 `baseline_seq`。普通 GET、筛选和刷新不推进；只有显式“从现在起看新增”更新。
- 扫描通过 `JobRun` + 独立 `keyword_worker` 执行，不阻塞消息入库或 HTTP 请求。

## 数据模型

rev14 新增：

| 表 | 主要字段与约束 |
| --- | --- |
| `keyword_rules` | tenant+id、phrase 1..200、mode exact/contains、enabled、rule_version、version CAS、created_by |
| `keyword_rule_versions` | tenant+rule_id+rule_version 唯一、phrase、mode、created_by；不可变 |
| `keyword_hit_sequences` | tenant 唯一、latest_committed_seq |
| `keyword_hits` | rule_id、rule_version、message_id、conversation_id、matched_at、tenant 内 hit_seq 唯一；rule/version/message 唯一 |
| `keyword_view_baselines` | tenant+membership 唯一、baseline_seq、version |
| `keyword_scan_runs` | job_id 唯一、requested_by、mode range/gap_fill、from/to、rule_versions JSON、started/finished、last_success_watermark |

权限和菜单：

- `keyword_rules.read`
- `keyword_rules.write`
- `keyword_hits.read`
- `keyword_scan.run`
- `menu.keyword-rules` -> keyword_rules.read
- `menu.keyword-hits` -> keyword_hits.read

## API

- `GET /keyword-rules`：query q/enabled/limit/cursor。
- `POST /keyword-rules`：CSRF、Idempotency-Key。
- `GET/PATCH/DELETE /keyword-rules/{id}`：PATCH/DELETE 要求 If-Match；DELETE 软停用。
- `GET /keyword-monitor/summary`：总命中、新增命中、baseline、latest_seq、规则计数和最近扫描。
- `GET /keyword-hits`：rule_id/conversation_id/only_new/chat_id_query/content_query/from/to/limit/cursor。
- `POST /keyword-view-baselines`：显式捕获当前已提交 hit_seq。
- `POST /keyword-scans`：202 Job；mode range/gap_fill，range=from/to，最长 24h，to>from。
- `GET /keyword-scans/{id}`：脱敏扫描状态；Job 同源读取。

所有端点 M-only。`content_query` 另要求 `messages.read`；正文和完整外联标识不回显。

## 命中与扫描

消息入库后在同一事务调用关键词匹配：

1. 读取当前启用规则。
2. 按 casefold exact/contains 判断。
3. 锁定 tenant sequence，递增 hit_seq。
4. INSERT hit；同 rule/version/message 唯一冲突视为已处理。

扫描 worker：

1. 租约领取 pending/retrying `keyword_scan` Job。
2. 重新核验发起成员、租户和 `keyword_scan.run` 权限；失效时 Job 以安全错误码失败且不读取消息。
3. 按 tenant+时间范围取 text 消息。
4. 只使用扫描创建时的规则版本快照；当前已停用规则跳过。
5. 复用同一 hit 写入原语，重复/重试不重复 hit。
6. Job、扫描行、watermark 同事务成功；失败保留已提交 hit，但 Job failed 且 watermark 不推进。

## 前端

- `/keyword-rules` 替换演示页：列表、创建、编辑、启停和权限态。
- `/keyword-hits` 接入真实汇总、命中列表、本人新增基准和有限范围扫描。
- “从现在起看新增”只调用 baseline POST，不修改普通筛选状态。
- 自动刷新提供 10/30/60 秒选项，只执行 GET；页面不可见时暂停。
- 扫描创建显示 Job 状态和错误码，不伪造完成。

## 明确不做

- 不在本批实现 publication/visitor 网站客服。
- 不做翻译、营销、外部发送、AI 自动回复。
- 不提供任意历史无限扫描；不触碰保留清理策略。
- 不将正文写入日志、Job result 或错误 details。
