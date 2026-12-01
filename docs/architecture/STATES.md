# 状态机与迁移规则

控件补全修订：0.4.0-draft。以下控件状态补充不改变已定义 SM01-SM13 业务状态；新增子状态须与控件验收逐项同步。

版本：0.3.0-draft。状态迁移的规范来源；同组多个维度必须使用限定名（如 SM12.job、SM12.file）。T02-P1 的 SM01 tenant M-face 子集已通过真实 MySQL CI；其余状态仍是候选设计或未实施范围。截图原值不映射成官方事实。

## 通用规则

每个状态对象保存 version、updated_at，变更原因进入相应事件或审计。迁移通过领域服务校验“当前状态+事件+权限+预期版本”；未经列出的命令迁移返回 `STATE_CONFLICT`/409。外部重复、乱序或尚不能关联的事件先耐久保存，再按合并规则处理，不能对已耐久回调无限返回状态冲突。时间由服务端判定，失败/超时不能直接跳过审核或同意。

## SM01 身份会话

`SM01.session` 枚举：`active / revoked / expired`，适用于 tenant/platform/support 三种独立会话表。`SM01.challenge` 枚举：`pending / consumed / expired / locked`，只在 auth_challenges 表；challenge 本身不是有业务权限的会话。未登录不存 logged_out 行。

| 当前 | 事件与守卫 | 下一状态 | 副作用 / 超时 |
| --- | --- | --- | --- |
| 无 | 对应 audience 凭据/成员有效，要求 MFA | challenge.pending | 5 分钟候选有效期、最多 5 次；不发业务会话 |
| challenge.pending | 所需 MFA 验证成功 | challenge.consumed + 新 session.active | 一次性消费和会话创建同事务，重新校验主体状态 |
| 无 | 不要求 MFA 且 tenant 成员有效 | session.active | 不适用于 P/管理员，P 始终需要 MFA |
| active | 退出、改密、撤销、成员停用 | revoked | Cookie 清理，socket 失效 |
| session.active / challenge.pending | expires_at 到期 | 各自 expired | 禁止后续操作 |
| challenge.pending | 第 5 次错误验证 | challenge.locked | 必须重新通过限流的登录流程 |
| revoked/expired | 再登录 | 原记录不变 | 创建新记录，不复活旧 token |

会话时长受 DEC11，不能把候选 5 分钟挑战有效期当成全局登录时长。

platform_memberships 采用 active/disabled 的显式启停，停用撤销其 P 和 S 会话；tenant 的 suspended/expired 不影响独立 P 身份。租户 suspended/expired 的合法管理员可重新认证得到 restricted 会话，仅财务/解除接入/合规处理允许清单，不能调用普通发信/发布。M 不可通过 switch-tenant 变 P，P 不可变 M；S 必须由有效 P+approved grant 创建。

## SM02 租户与成员

租户枚举：`active / suspended / expired / archived`；成员枚举：`invited / active / disabled / removed`，二者独立。

active 租户可 suspend；active/suspended 到期转 expired；续期并经管理员启用可转 active；archived 不恢复为 active，重新开通需明确迁移规格。suspended/expired 只允许预定财务/撤销接入/合规处理权限，不允许新发送/发布。

invited 成员接受有效邀请转 active；active -> disabled -> active 需管理员明确操作；任何可移除状态 -> removed，历史 actor 记录保留。成员停用/移除使其 key、会话和未执行命令失去权限。

## SM03 企业连接

枚举：`pending_authorization / verifying / active / degraded / revoked / disabled / error / archived`。

| 当前 | 事件 / 守卫 | 下一状态 | 动作 |
| --- | --- | --- | --- |
| 无 | 合法企业管理员发起接入 | pending_authorization | 建立一次授权意图，外部细节 DEC04 |
| pending_authorization | provider 内核接入结果核验通过 | verifying | 绑定可信企业资源、凭据仅存 provider 侧 |
| pending_authorization | 授权意图过期/用户取消/可信失败 | error | 意图消费或失效，迟到结果不得启用旧连接 |
| verifying | 健康/权限检查通过 | active | 启用允许能力 |
| verifying | 失败或超时 | error | 公开错误码，不公开 secret |
| active | 上游异常 | degraded | 限制受影响操作、提示最后已知状态 |
| degraded | 复检正常 | active | 记录恢复 |
| pending_authorization/verifying/active/degraded/error | 管理员禁用/请求撤销 | disabled | 先阻止新发送，异步撤销 |
| disabled/revoked | 重复请求撤销 | 当前状态不变 | 返回现有撤销作业/结果，不从 revoked 回退 |
| disabled | provider 内核撤销确认 | revoked | secret 禁用，保留历史 |
| disabled/revoked/error | 明确重新授权 | pending_authorization | 新意图，不复用无效凭据 |
| disabled/revoked/error | 无活动依赖且有权限归档 | archived | 禁止新任务，保留引用 |

`SCAN_QR_CODE` 等是旧资料状态，不在本设计企业连接枚举内。

F21.02-K provider 远端删除（2026-12-01 冻结）：**不新增 SM03 枚举**。只有
`connection_revoke` 得到 provider 明确 logout 成功（2xx）并在同一事务把连接置
`revoked` 后，才可能在同一事务入队 `connection_remote_delete`；远端删除永远发生在
`revoked` 之后，因此不存在“远端已删、本地仍 active/disabled”的中间态。远端回收是
连接上的派生维度，不写 `connection.status`，取值
`not_requested / unsupported / pending / reclaimed / unknown / rejected`（以 API-CONTRACT
F21.02-K 为准）。只有 provider 明确确认删除成功才是 `reclaimed`；超时、网络、408/429、
5xx、无效响应或 worker 死亡为 `unknown`；明确 4xx（408/429 除外）为 `rejected`。
删除结果不改变连接状态、不复活 `active`、不回退 `revoked`；`unknown` 不自动重试、
不转 `reclaimed`，本片不提供改判或重试端点。

## SM04 出站消息与回执

枚举：`queued / submitting / retry_wait / accepted / delivered / read / failed / unknown / cancelled`。入站消息使用 direction=inbound 与接收事实，不假装经历发送状态机。

| 当前 | 事件 | 下一状态 | 条件 |
| --- | --- | --- | --- |
| 无 | 发送请求通过全部规则 | queued | 同事务 message+quota+Outbox |
| queued | worker 领取并复核通过 | submitting | 保存 attempt/dispatch_generation 和当前 policy check 后才开始 I/O |
| queued/retry_wait | 退订/取消/停用阻止发送 | cancelled | 原因留存，释放尚未使用额度 |
| submitting | 上游明确接受 | accepted | 保存 external_message_id |
| submitting | 明确永久拒绝 | failed | 保存错误，释放符合规则预留 |
| submitting | 明确未接受且可重试（例如经渠道合同确认的限流） | retry_wait | 保存 retry_at，最多 5 次；网络超时不能归为此类 |
| retry_wait | 延迟已到、无新取消且当前资格复核通过 | queued | 复用同一 message/recipient/预留，创建新 attempt |
| retry_wait | 次数耗尽或不可再发送 | failed | 不再自动派发；已知未发送才释放额度 |
| submitting | 响应丢失/结果不确定 | unknown | 不盲目重发 |
| submitting | 可信且已关联的先到投递/已读/失败回执 | delivered/read/failed | 验证 external ID 或可信 correlation；不依赖 HTTP 响应先落库 |
| submitting | worker 租约丢失且不能证明未执行外部 I/O | unknown | stale generation 不再派发；结果证据仍由合并器入库 |
| accepted | 可信投递回执 | delivered | 事件去重 |
| accepted/delivered | 可信已读回执 | read | 不要求先到 delivered |
| accepted | 可信失败回执且无投递证据 | failed | 保留回执原事件 |
| unknown | 可信查询/回执确认 | accepted/delivered/read/failed | 外部 ID 与发送意图可关联 |

合并规则：已关联的 late accepted/delivered 不能覆盖 read；delivered/read 后的失败只留异常记录；HTTP 超时/迟到结果也不能覆盖已经确认的成功回执。先到但未关联的回执保存在 message_receipts（message_id=null），待 external_message_id 或可信 correlation 可匹配后应用；绝不以号码+时间猜匹配。长期无法关联保留人工核对告警，不重新发送。

暂停的承诺边界是下一次派发资格检查：queued/retry_wait 停止新派发；已经进入 submitting 的外部请求可能完成，不能承诺原子撤回。相同 message 的租约 generation 只用于防止旧 worker 新发请求，不用于丢弃它实际收到的可靠投递证据。

F06.02A 只实现上述状态机中的 M 成员、纯文本、service/inbound_reply 子路径：
`queued -> submitting -> accepted|failed|unknown`，可信回执可继续推进
`delivered/read`；不开放人为 retry，网络不确定一律 `unknown` 并保留额度待
对账。F21.02-E 补齐 worker 死亡恢复：相同 generation 的 stale submitting
收敛为 unknown/worker_lease_lost，reservation 转 reconciliation_required；
后续 exact external ID/UUID correlation 可结算 consumed/released，已
delivered/read 的状态和额度不会被迟到 failure 回退。媒体、模板、营销和 K
发送继续沿用完整规则，但在独立批次实现。

F21.02-I 对已有非空 external ID 的 outbound unknown 增加主动只读证据：
provider read/delivered/accepted 分别推进对应状态并 consume reservation；
只在没有任何正向状态且存在 confirmed failed 时 release。空集合、超时、5xx、
无效响应、connection 非 active 或数据库没有 external ID 均保持 unknown 与
reconciliation_required，不允许重发。没有 external ID 或主动查询仍无结论时，
具备 `messages.reconcile` 的 MFA 管理员可提交一次人工补账：provider_export
或 support_ticket 证据指向 accepted/delivered/read/failed，消息、quota、
不可变记录、审计和幂等结果同事务提交；正向 consume、failed release。该命令
不写入 external ID，不调用 provider，也不能覆盖已经确认的 delivered/read。
人工 `failed` 是终态；迟到的 accepted/delivered/read 精确回执只保留审计，
不得翻转消息或重新消费已释放的预留。

## SM04.mediaReceive 入站媒体接收

枚举：`pending_fetch / fetching / retrying / scanning / ready / rejected / failed`。

| 当前 | 事件 | 下一状态 | 条件 |
| --- | --- | --- | --- |
| 无 | 可信 image/document webhook | pending_fetch | 消息和 attachment 同事务，不保存媒体字节 |
| pending_fetch/retrying | 到期 worker 领取 | fetching | tenant/connection active，fetch_attempt+1 且 generation 单调 |
| fetching | provider 明确返回超限/永久拒绝/非法 MIME | failed | 固定 error_code，不创建 File |
| fetching | provider 暂态失败且未满 5 次 | retrying | 有界 next_retry_at |
| fetching | 暂态失败第 5 次 | failed | MEDIA_FETCH_EXHAUSTED |
| fetching | 字节、大小、hash、MIME 校验通过 | scanning | 私有 quarantined File 与 message.file_id 同事务 |
| scanning | ClamAV clean | ready | File ready 后才可签发下载票据 |
| scanning | ClamAV infected | rejected | File rejected，私有字节移除 |
| scanning | scanner 暂态失败且未满 5 次 | retrying | 只重扫已有 File，不重复 provider fetch |
| scanning | scanner 第 5 次失败或永久失败 | failed | 不降级放行 |

租约过期扫描只读 provider/私有字节，可安全重新领取；旧 generation 不得写 File、message
或 attachment 终态。`ready/rejected/failed` 不因迟到 webhook 或旧 worker 结果倒退。
音频、视频和贴纸不进入本状态机，仍按 F06.03 未验证能力处理。

## SM05 联系人导入

枚举：`uploaded / validating / ready / processing / completed / failed / cancelled`。F10.01-A 手工来源从 `validating` 开始；F10.01-B 文件必须先在同租户 F20 `file.ready`，创建 Import 时直接进入 `validating`，`uploaded` 仍不使用，避免把文件域状态复制进 SM05。

手工请求或 scan-clean 文件 -> validating 在 Import 与 validation Job 同事务落库后发生。validating -> ready 必须有行错误、重复、冲突和预览摘要；ready -> validating 由有 If-Match 的冲突选择触发；ready -> processing 需用户确认同一 source/config hash；processing -> completed 可包含行级失败；不可恢复异常转 failed。重复确认不重复写联系人，同意不是联系人 upsert 的副作用。

ready -> validating 仅由有 If-Match 的冲突选择或后续 mapping/default_region 修改触发，替换 validation_job_id 并使旧 hash/version 无效；processing/completed 不再修改输入。failed 的输入修改新建导入，不偷偷复活原记录。

## SM06 营销活动

枚举：`draft / validating / scheduled / running / paused / completed / cancelled / failed`。

draft -> validating -> draft，结果保存到 campaign_validations 并由 job.result_resource 关联；验证失败仍 draft 并有错误。只有对应 config_hash、当前 campaign.version、未过期且无错误的验证结果才能 draft -> scheduled；立即发送也是服务器时间到期的 scheduled。

scheduled -> running 需租户/连接/额度仍有效；scheduled/running -> paused；paused -> scheduled（未来时间）或 running（立即）须重新复核；非终态 -> cancelled 停止新领取，保留已发。所有收件人任务终结后 running -> completed，不代表全部 delivered；系统不可恢复故障 -> failed。completed/cancelled/failed 不重启，复制活动创建新 ID。

F11.01-B 发送执行（2026-11-30 冻结）：

- `schedule`（`campaigns.edit + messages.send`，If-Match）draft -> scheduled，`scheduled_at` 以命令为准；过期或立即时间也先落 scheduled，由 `campaign_dispatch` worker 首次领取时走 scheduled -> running。
- running 期间 worker 按批（≤200 收件人）物化 campaign Message；每批锁 campaign 行、校验 `status=running`、`lease_generation`、`JobRun.expected_resource_version == campaign.version` 与 `cancel_requested_at is null`。派发批次不改 `campaign.version`（ETag 稳定，pause/cancel 不因批次推进而 409）；只有改状态的命令与完成/失败收口 `version+1` 并同步 expected version。丢失 generation 的 worker 不得写 campaign/Job。
- pause（scheduled/running）：同一事务锁 campaign 与 dispatch Job，`version+1`、`generation+1`，Job -> retrying 且 `error_code=CAMPAIGN_PAUSED`、清租约、`next_retry_at=null`；领取查询同时在 SQL 层要求 campaign.status ∈ {scheduled,running}，所以 paused 的 Job 不会被「retrying+null 可领」误领。已物化的 queued/retry_wait 消息只延后不出网，不写终态，`submitting` 可能完成，`accepted/delivered/read` 保留。批次开始前的守卫失败（租户/连接/模板/授权成员权限/额度桶不可用）按同一形状把活动置 paused、Job retrying 并记 `CAMPAIGN_*` 原因，修复后可 resume，不把活动判 failed。
- resume（仅 paused，需 `campaigns.edit + messages.send`）：先复核租户 active、连接 active、模板仍 approved 且 external_id/版本未变，任一不满足 409 `STATE_CONFLICT` 且不改状态；通过后复用同一 Job，不新增 Job，`version+1`、`generation+1`、expected version 更新，Job -> retrying，`next_retry_at` 按 resume 的 `scheduled_at`（未来）或 now（立即），清 `CAMPAIGN_PAUSED`，并把 `authorized_by` 固定为执行者。
- cancel：pending/retrying 或租约已过期的 running Job 直接改 cancelled；租约仍有效的 running Job 只写 `cancel_requested_at/by`（不增 generation），由持锁 worker 在批次检查点置 cancelled，避免 worker 死亡后 Job 卡死。不把 campaign 改回非终态；campaign Message 由 message worker 判 `cancelled` + `campaign_cancelled`，`accepted/delivered/read` 不回退。`campaign_dispatch` 不进通用 job cancel/retry 白名单。
- 收件人执行状态由 `Message.status` 派生，不写 `campaign_recipients`：`eligible` 且未物化 = `pending`；`queued/submitting/retry_wait` = 未终结；`accepted/delivered/read/failed/unknown/cancelled` = 采用同名字段值；`eligibility` 为 `suppressed/pending` 的收件人显示 `skipped` 并带 validation 的 `reason_code`。`unknown` 对活动完成算终结，但仍可被可信回执推进。活动在没有任何 `pending/queued/submitting/retry_wait` 时 running -> completed：由 dispatch worker 在每批结束时检查收口（还有未终结消息就让 Job retrying 到下一次检查，默认 ≤60s），收口时 `version+1`、Job succeeded，之后不再领取。

F11.01-C 活动媒体（2026-12-01 冻结）：SM06 不新增状态，领取/租约/取消语义不变。
快照 `media_file_id` 非空的活动，派发物化 `kind="media"` 的 Message（`file_id`+
`caption`），非媒体活动仍是 `kind="template"`；消息执行状态仍由既有 Message 状态派生，
不写 `campaign_recipients`。媒体能力/文件中途失效：派发批次守卫 → 活动 `paused`、Job
`retrying`、`CAMPAIGN_MEDIA_UNSUPPORTED`/`CAMPAIGN_MEDIA_UNAVAILABLE`（本批零物化，
可 resume，不判 failed）；message worker 出网前 → 该消息 `failed`
（`provider_capability_unsupported`/`media_file_unavailable`），不降级为 text/template，
不改活动状态；已 `accepted/delivered/read` 不回退。schedule 时 `send_media != supported`
直接 409 `PROVIDER_CAPABILITY_UNSUPPORTED` 零写入。

F11.02-B 派发前逐收件人重验（2026-12-01 冻结）：SM06 不新增活动状态，领取/租约/取消
语义不变；新增的是收件人行在物化前的单向降级。
- 每批领取收件人后、创建 Message 前重验（判定与 message worker 的 campaign basis
  共用同一函数，不另写一套）：`contact.suppressed`/`erased_at` → `contact_suppressed`；
  最新 whatsapp+marketing 同意（`occurred_at<=now`）不存在或不是 `grant` →
  `consent_missing`。
- 跳过即终态：同一事务 `eligibility: eligible → suppressed`、`reason_code` 取上述闭集、
  `version+1`、`message_id` 保持 NULL，不创建 Message；单向不可逆，resume/重领不再选中。
- 不变式：`eligibility='suppressed'` 的行不得有 `message_id`；`message_id` 仍只由物化
  CAS 写一次；执行状态仍只由 `Message.status` 派生——本片只写资格降级，不写执行状态。
- 收口：`remaining` 排除已跳过行；活动在其余行物化且消息终结后 running → completed。
- pause/cancel 语义不变（pause 停新领取、cancel 保留已 `accepted`），本片不复验；派发
  复验之后发生的撤回由 worker 出网闸拦成 `cancelled`，不回写 `suppressed` 行。

## SM07 客服对话

枚举：`open / assigned / waiting / resolved / closed`。

访客新咨询 -> open；客服接手 version CAS -> assigned；等待访客回复 -> waiting；访客回复 -> assigned（负责人仍有效）否则 open；处理完成 -> resolved；明确关闭/归档 -> closed。resolved 收到新消息可重开 open；closed 新咨询创建新对话并保留关联，不复活关闭记录。转交只变负责人/version，不虚构新消息。

F07.01-A 只实现管理端已存在会话的状态迁移：claim 仅 open；transfer 仅 assigned/waiting 且目标为同租户 active 成员；wait 仅 assigned；resolve 接受 assigned/waiting；close 接受已分配的非 closed 状态。所有迁移要求 If-Match 且通过 `VERSION_CONFLICT` 拒绝陈旧版本。公开访客新消息导致的 waiting→assigned/open 与 closed 新会话接续属 F07.01-B。read/hide 是成员 view 游标，不是 SM07 状态。

F07.01-B 公开访客最小闭环补齐访客侧迁移：访客消息在 open 保持 open、assigned 保持 assigned、waiting 变 assigned（assignee 仍为 active 成员）否则 open、resolved 变 open 并清空 assignee；closed 不接受消息（409），新咨询新建会话并以 `previous_conversation_id` 关联最近一条 closed 会话。每次消息写入与状态迁移同事务，`last_message_seq`/`last_message_at` 更新且会话 version+1；客服侧 claim 仍只接受 open，transfer/wait/resolve/close 不变。访客 read 游标按 `(conversation, visitor_session)` 独立、只增不减，与成员 view 的 read/hide 互不影响；未认证或跨 session 一律 404。

## SM08 页面模板版本

枚举：`draft / reviewing / approved / rejected / withdrawn`。

draft -> reviewing 需安全校验；reviewing -> approved/rejected 需审核权和理由；approved -> withdrawn 停止新安装并禁用相关公开发布。rejected 内容修改创建新版本 draft，不改旧 hash；approved 内容不可原地编辑。模板包安装失败不生成部分可用版本。

## SM09 发布记录

枚举：`draft / published / disabled / archived`。安装配置并非发布记录。

draft -> published 必须引用 approved 模板和固定配置 hash；一次事务对 publication_slots.version 比较并更新指针，旧 published/disabled -> archived。published -> disabled 需权限或模板/租户失效，同时递增 slot.version。disabled -> published 必须是当前 slot 指针仍指向它且版本一致，并重验模板/租户；回滚是新发布记录引用历史 approved 快照，不把 archived 直接重写。删除只对未引用 draft，历史版本不物理删。初次 slot 不存在时使用 expected_slot_version=0，通过唯一键创建实际 version=1；并发失败返回 409。

## SM10 访客存在与分析同意

在线枚举：`online / offline / terminated`；分析同意枚举：`not_granted / granted / withdrawn`。这两个维度不合并。

有效 tab 心跳使所属 session -> online；所有有效 tab 都超过 60 秒无心跳才 -> offline；同一有效 session 新 tab/重连 -> online。管理员合法终止 -> terminated，resume Cookie、所有 tab token 和 socket ticket 都失效；新咨询按反滥用策略新建 session。拒绝分析仍可使用必要客服，不能使用 fingerprint/IP 合并无 Cookie 会话。

not_granted -> granted 需明确同意事件，递增 consent_version 并设置独立 analytics Cookie；granted -> withdrawn 递增版本、停止采集/清除该域分析 Cookie、吊销 analytic identity、所有关联 session 通知停采并清除历史可识别关联。withdrawn -> granted 需新事件和新 anonymous_id，不因刷新自动恢复。较旧 consent_version 的延迟/离线队列事件直接拒绝，不把撤回前排队的事件再次写入。

必要 resume Cookie 仅短期复用同域同 publication 的客服会话；analytics Cookie 只在明确同意后跨 session/跨日复用 anonymous_id。不同域不关联；UV 指标显示当前可计算保留窗口，不能对已擦除或过保留期的身份重建跟踪。

## SM11 额度预留与 API key

预留枚举：`reserved / consumed / released / reconciliation_required`；key 枚举：`active / revoked / expired`。

额度检查和 reserved 写入同事务；已确认计量 -> consumed（唯一 ledger 引用）；明确无计量 -> released；超时不确定 -> reconciliation_required，核对后 consumed/released。不能超时直接释放已经可能发出的用量，不能重复 consumed。

key 创建 active；用户撤销或轮换到期 -> revoked；expires_at 到期 -> expired。revoked/expired 不重新启用，生成新 key。数据库不存可还原原 secret。

T05-A 只启用 key 生命周期和 K `connections.read`：轮换原子替换 prefix/hash 并使旧 secret 立即失效；认证读取时发现到期会物化 expired。K 请求必须单身份使用 `X-API-Key`，与 M Cookie 同时出现即拒绝。
F17.02-A 只读配额快照不新增、不迁移任何预留状态：`GET /quota` 只读当前周期桶的
`limit/reserved/consumed`，其中 `reserved` 含 `reconciliation_required` 的在途占用，
`remaining=limit-reserved-consumed`；读取不 resolve/commit/release、不建桶、不改状态。
`reconciliation_required` 仍是预留的在途状态，未知发送在人工或可信回执结算前不得当已释放
（结算正确性归 SM11 既有规则与 F11.02 证据，本片只读）。

## SM12 通用作业与文件

作业枚举：`pending / running / retrying / succeeded / failed / cancelled`；文件枚举：`pending_upload / quarantined / scanning / ready / rejected / retrying / failed / deleted`。

pending -> running 领取租约；临时明确失败 -> retrying -> running（延迟且未超上限）；永久错误或次数耗尽 -> failed；成功 -> succeeded。F21.02-B 开放 `pending + lease_until IS NULL -> cancelled`，要求 `jobs.cancel` 与精确 If-Match。F21.02-D 对 `file_scan`、`contact_import_validate`、`contact_import_apply`、`export_generate`、`keyword_scan` 扩展取消：retrying 立即 -> cancelled；running 首次取消只写入 `cancel_requested_at/by` 并返回 202，worker 在不可逆提交前检查并完成领域清理后 -> cancelled。完成先提交则保持 succeeded，之后取消 409；取消请求先提交则 worker 不得继续业务。带取消请求的 worker 死亡后，过期租约只能用于完成 cancelled，不能重跑。外部写、file_delete、连接检查/撤销、域名验证、通知和平台 Job 禁止进入该协议。租约过期重新领取前仍须核对副作用，不自动重做 unknown 外部发送。

F19.01-A `SM12.setting_revision`：初始 revision 为 `passed + active`；新候选、
defaults 和 rollback 为 `pending`，验证后进入 `passed|failed`。只有 passed 且
base_version 等于当前 configuration head version 的候选可激活。激活在 head 行锁
内先撤销旧 active，再设置新 active、替换六条 settings 并递增 head version；
failed/pending/stale 候选不得激活。rollback 只能从历史 passed revision 复制出新的
pending 候选，不直接复活历史行。

F21.02-G 对 `connection_check` / `connection_revoke` 使用独立外部作业恢复：
领取提交 `running + lease + generation`。check 的暂态读失败进入 retrying，
第五次失败后 failed；revoke 不允许 retrying，任何无法证明未执行的失败直接
failed/EXTERNAL_RESULT_UNKNOWN。过期 running check 可重新领取并再次只读
查询；过期 running revoke 只能被收束为 unknown，绝不能再次调用外部 logout。
两者的 cancel/retry 命令继续拒绝。后台实际改变 connection 状态时递增资源
version，旧 check generation/version 不得覆盖较新的连接命令。

F21.02-H1C-A 的 `domain_verification` 使用 global Platform Job：
pending/retrying 到期或过期 running -> running，attempt/generation+1；
TXT 暂未传播或解析暂态失败且未满五次的 running -> retrying；
第五次仍无匹配或 DNS 失败 -> failed/DNS_RETRY_EXHAUSTED；持有当前 generation
且宿主 TXT 精确匹配 token 哈希 -> succeeded。成功提交同时设置 domain
verified_at/enabled 并递增 domain version。域名版本变化、tenant 非 active、
domain 不存在或 resource 类型异常均 failed 且不得启用 domain。已验证 domain
被重复执行时 Job 可直接 succeeded，不再发送 DNS 查询。普通 verify 与 retry
共用 domain 行锁，同域同版本最多一个 pending/running/retrying Job。worker 在
DNS 前复核发起 membership、User 与 `platform.tenant.update`；撤权后
failed/INITIATOR_PERMISSION_REVOKED 且不得启用 domain。取消保持业务计数不变，
以 `error_code=JOB_CANCELLED` 表示非失败终态。

F21.02-H1C 对 `domain_verification` Platform Job 开放显式命令：
pending/retrying -> cancelled；running 首次取消只写
`cancel_requested_at/by` 并返回 202，worker 在 DNS 前、DNS 后但领域提交前
以及过期租约收束时转 cancelled。取消先提交则不得启用 domain；完成先提交则
Job 保持 succeeded，后续取消 409。failed 且仅
`error_code=DNS_RETRY_EXHAUSTED` 可创建唯一 pending retry child；源 Job
不变，child 继承源 `platform_member` 发起人、domain/version，attempt 从 0
开始。unknown、其他错误码、非 domain_verification、权限失效、domain/tenant
失效均拒绝。当前版本重复取消返回同一 200/202；其他终态操作 409。

F21.02-J 的 `ops_restore` 平台 Job（2026-12-01 冻结）：沿用 SM12.job，不新增状态；
CLI 在导入前写 `running` + 30min 租约，成功/失败用同一行写 `succeeded`/`failed` 并清租约；
本 kind 不进入 P cancel/retry。成功必须 `failed=0 AND succeeded=processed` 且证据
`verdict=succeeded`、`checks` 全过；导入/校验失败 DROP 目标库并落明确 `error_code`；
被杀后租约过期只能由 `restore-verify` 收束为 `failed/OPS_RESTORE_LEASE_EXPIRED`，
不重试、不标成功；部分目标库不得复用。

F21.02-C 对安全内部 failed Job 增加显式补救：M 使用 `jobs.retry`、源 Job 精确 If-Match 和 Idempotency-Key，创建 `retry_of_job_id=源 Job` 的新 pending Job。源 Job 终态和版本不变；新 Job 沿用 tenant/kind/resource/原 member initiator，attempt 从 0 开始。仅 `file_scan`、`contact_import_validate`、`contact_import_apply`、`export_generate`、`keyword_scan` 可按各自资源前置条件重试；外部写、unknown 结果、`file_delete`、连接撤销、域名验证、通知和平台 Job 不允许使用该命令。

文件 pending_upload -> quarantined -> scanning -> ready/rejected；扫描器或存储暂时不可用 -> retrying，次数耗尽 -> failed。`ready`/`rejected`/`failed` 且无 Contact Import 或 Export 引用时可提交 `file_delete` Job；worker 在 File 锁内重新校验当前权限、版本、状态和引用后，将私有字节删除并把 metadata 迁移到 `deleted`。活动删除 Job 同时阻止新的 Contact Import 引用；Import 最终落库锁定同一 File 并重验解析时的版本/hash/MIME。处理中状态不能进入删除；被引用时拒绝且状态不变。rejected/failed 不允许下载、发布或交给 F10.01-B。文件扫描“成功”不同于模板审核“通过”。

文件/导入/验证 Job 成功仅表示该阶段完成，result_resource 必须指出领域对象；Job.version 与资源版本分别读取，不能用 Job ETag 提交 Import 或 Publication 的 If-Match。privacy_requests 未批准不执行 erase，系统任务不得绕过同一批准记录。

F21.03-A 隐私请求状态：创建 -> `pending`，不生成 Job；有 `privacy.approve` 的另一成员批准 -> `approved` 并同事务创建 pending `privacy_export/privacy_erase` Job；审批人驳回 -> `rejected`，不生成 Job。申请人与审批人必须不同；pending 之外的重复决定和陈旧 If-Match 返回 409。批准仅代表可进入后续执行队列，不代表导出生成、主体擦除或备份删除已完成。

F21.03-B1 导出执行状态：approved `privacy_export` Job pending -> running ->
succeeded；worker 发现主体缺失、approver 撤权、超限或存储失败时 -> failed
并记录稳定 error_code。succeeded 必须关联同一 tenant 的 ready private File、
24 小时到期和 ExportJob.file_id；报告不截断。File 到期/删除后不可下载；
本切片不改变 approved PrivacyRequest，不执行 erase。

F21.03-B2 擦除执行状态：approved `privacy_erase` Job pending -> running；
receipt `preflight -> files -> database -> succeeded`。File 或数据库阶段出现
可恢复存储/租约问题时 Job 可内部 retrying，但始终重跑同一 Job 与 receipt；
权限撤销、活动导出/Import、未知外发、文件超限或存储失败进入 failed。只有
文件字节、当前本地数据库内容、Inbox redaction 和 Contact tombstone 全部
完成后 receipt 才 succeeded；任何失败都不得单独推进 succeeded。

内部 `purpose=export` File 由 `export_generate` Job 直接生成 ready CSV，不重新经过用户上传 capability；生成失败不得留下 succeeded Job，File 写入成功但事务失败时尽力删除对象。import_errors 与 contacts 使用固定 dataset policy；contacts 默认遮罩，完整号码模式在创建、worker、ticket 和网关均重验 contacts.pii.read。Export File 到期后保持数据库状态，但下载网关拒绝。Download ticket 只有 active -> expired/revoked 的读取时判定，不把 ticket 是否打开等同于 File 是否仍有效。

DEC16 后 `download_tickets` 同时服务 Contact Import 原文件和 Export File：每次读取按当前 File/owner 重新推导权限，ticket 只固定 tenant/member/M auth session 和短时窗口。File 非 ready 或存在活动 file_delete 时即使 ticket 未到期也不可下载。

F20.03-A 公告状态由 `published` 与 `expires_at` 派生：创建为 draft；PATCH 显式发布后为 published，超过到期时间为 expired；DELETE 设置为未发布以停用，不物理删除历史。组织 audience 每行显式关联同租户组织，空集合不代表全租户。发布和停用均使用资源 version/If-Match，陈旧写入不得覆盖新状态。

F20.03-B 字典值只有 enabled/disabled 两个选择状态；category 和 code 创建后不可变，PATCH 只更新 label/enabled 并按 version CAS。停用不修改消费者已保存的历史标签，不建立通用引用计数或级联状态。`service_region` 字典仅是显示标签，不改变 F13 `service_regions` 的事实源和访问行为。

F20.02-B1 在有界 retention 扫描中把“成功生成的 Export File 且 File/Export 均到期”从 ready 迁移到 deleted；系统 Job 不冒充成员权限，必须再次校验唯一 Export 所有权和 generation。未到期、Export 未成功、Contact Import 或额外引用的 File 保持原状态。deleted 保留审计元数据，不代表隐私擦除或备份删除已完成。

F21.02-K 的 `connection_remote_delete` 沿用 SM12.job，只使用
`pending -> running -> succeeded|failed`；不使用 `retrying`、不使用 `cancelled`，
也不进入 `jobs.cancel` / `jobs.retry`（两者对本 kind 返回 409 STATE_CONFLICT）。
领取使用 60 秒租约与单调 `lease_generation`，与 `connection_check/revoke` 相同；
过期 running 或 worker 死亡收束为 `failed/EXTERNAL_RESULT_UNKNOWN`、回收状态
`unknown`，绝不再次调用 provider delete。`succeeded` 仅在 provider 明确确认删除时
成立；其余结果一律不成功，且不得把“已撤权”写成“已回收”。

## SM13 沙箱订单

枚举：`pending / paying / paid / failed / cancelled / expired`。

服务器创建 pending；模拟付款请求有效 -> paying；可信沙箱结果 -> paid/failed；pending/paying 到期 -> expired；待付状态取消 -> cancelled。paid/failed/cancelled/expired 为终态，重新支付创建新订单；终态重复相同事件返回原结果，冲突事件 409 并审计。无真实收费行为。

## SM14 通知投递

枚举：`pending / processing / retrying / accepted / failed / unknown`。

pending 和 retrying 在计划时间可被 worker 以租约领取并进入 processing。
供应商明确受理 -> accepted；发送前或明确可重试失败 -> retrying，达到次数上限后
failed；永久拒绝 -> failed；调用开始后结果无法证明 -> unknown。accepted、
unknown 和过期载荷不可重发。failed 只有在 `retryable=true` 时可由具备
`notifications.retry` 的 M 管理员通过 CAS + Idempotency-Key 重新置为 pending。
SMTP accepted 不代表收件人最终送达。

## 控件子状态补充

| 控件对象 | 合法状态/动作 | 不允许的行为 |
| --- | --- | --- |
| 图形 CAPTCHA（区别 MFA） | pending -> consumed（任一次提交），pending -> replaced（刷新成功），pending -> expired（120 秒）；均不可复活 | 正确验证码不可免除密码/MFA；refresh 网络失败不替换仍有效旧图；验证码不能跨 preauth/audience 复用 |
| 本地内容预设 | enabled -> archived（删除）；编辑递增 version，选择复制固定版到草稿 | 没有 approved/provider 状态；保存不提交上游、不直接发送；归档不改旧活动快照 |
| 变量冲突 | import ready/conflict 下选择保留行 -> validating -> ready；选择与映射进入 hash | unresolved conflict/missing variables 不允许确认或 schedule；空值不能自动转别人的值 |
| 网站已读 | member/visitor 各自 read_seq 单调 max，不是 SM07 对话状态 | claim/transfer/close/hide/后台刷新不能代替 read；新消息不因旧 read 请求被一起清掉 |
| 关键词查看基准 | GET 不变；显式 reset-baseline 捕获最高已提交 hit_seq；only_new/普通 reset/自动刷新不变 | 不按消息发生时间判断“新命中”（补扫旧消息也会产生新 hit）；不让他人基准影响本人 |
| 配置预览 | 创建 active 快照 -> revoked 或 expired；重新预览新对象，10 分钟到期 | 保存之外的编辑草稿不能默默预览为旧版本；预览不改变 slot、不建真实访客/消息/订单 |
| 品牌素材转换 | source quarantined -> scanning/converting -> ready 派生 PNG，失败 rejected/Job.failed | 不直接使用输入 SVG/ICO；转换失败不得跳过隔离/扫描，也不得激活空品牌 |
| 服务地区说明 | all + [] 或 listed + 非空 ISO2 列表；编辑通过配置版本流程 | 没有 region-denied 状态，不根据访客 IP 切换/阻止访问；访问限制另审批 |

界面共同状态：idle -> submitting -> succeeded/validation_error/conflict/unavailable。重复点击写入复用业务幂等键；已成功后下一次主动命令必须新 key；网络未知不直接显示成功。取消未提交表单不写数据库，取消已提交作业只遵循对应业务 cancel，不能撤回已完成副作用。
