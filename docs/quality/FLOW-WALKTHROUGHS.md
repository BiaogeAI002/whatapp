# 逐条流程推演与矛盾修订记录

控件补全修订：0.4.0-draft。旧66条F推演继续作业务骨架；第6节补充本轮实际控件演算及当前解释，旧“闭合”不表示跳过BC或完整schema/运行验证。

版本：0.3.0-draft。日期：2026-11-03。性质：业务流程推演与已实施切片的证据索引，不替代完整运行测试或产品批准。范围：前次 8 类问题、12 条 WF、66 条 Fxx.yy；各条当前阻塞和验收状态以本文状态列、[验收矩阵](ACCEPTANCE.md)及[任务清单](../delivery/TASKS.md)为准，未记录的扩展仍按 `not_run` 处理。

## 1. 推演方法与完成界限

2026-10-19 MAN08 页面回归（F02.02/AC02.02 与 API03 退出边界）：S 退出保留 M，访问成员页先恢复 M Cookie 再 GET /members；M 缺 members.read 时响应 403，UI 显示状态/错误码/trace_id，不用演示数据掩盖拒绝。未登录时显示登录指引，演示仅明确选择后进入；邀请与修改按钮分别按 members.invite/members.update 控制，服务器鉴权规则保持不变。

对每条需求检查：谁能操作 -> 从哪个读取接口取得 ID/版本/依据 -> 提交何种命令 -> 哪张表持久化 -> 哪个状态迁移 -> 重复/并发/越权/失败如何反馈 -> 对应 AC。

“闭合”表示本稿定义了该场景需要的前后关系，不表示所有 OpenAPI schema/物理 DDL/官方协议已验证。表中“条件”表示现有信息不足以承诺具体功能，其安全拒绝和开工门槛已明确，必须在 DEC/DOC 下补充后再实施。所有实现都仍需用户批准。

示例统一使用平台管理员 P、租户 A/B、A 成员 M1/M2、key K1、访客 V1/V2、联系人 C1 等虚构代号；不是截图身份。

## 2. 审查问题对应修订

| 问题 | 原断点 | 本版修订 | 推演证据 |
| --- | --- | --- | --- |
| R01 | 消息用途/依据在异步后丢失 | messages 保存 purpose/initiator/basis/policy/recipient/content；每 attempt 重验当前策略 | F06.02、F11.02；重启后仍按营销同意而非默认 service 判断 |
| R02 | P 只有名字，没有会话/权限来源 | 独立平台 membership/role/session/challenge；明确运维 bootstrap、P 登录、S grant | F01.01/.02、F03.03；零租户也能经批准 P 登录，M 不能换 P |
| R03 | 短时签名 URL 与“B 拿 URL 仍拒绝”冲突 | download_tickets 绑定同主体会话，GET 网关代理字节且不 302 对象存储 | F10.03、F20.01；B/匿名/已登出 A 拒绝 |
| R04 | 限流、回执先到和租约丢失迁移遗漏 | retry_wait、可关联先到回执、未匹配暂存、迟到证据单调合并 | F06.02；429 明确未接受才重试，unknown 永不自动重发 |
| R05 | confirm/publish 要求值却无读取来源 | ImportView、Job.resource/result_resource、PublicationSlot 查询与初次 0 版本 | F10.01、F11.01、F13.02；只按返回值就能完成下一请求 |
| R06 | 有 PV/UV/在线需求，无采集/跨 tab 身份合同 | visit-events、resume Cookie、visitor_tabs、独立 analytics Cookie、consent_version | F15.01、F16.01；页面/重试/跨日/撤回分别演算 |
| R07 | 发信必须已有 conversation，但未定义创建 | POST conversations/ensure_conversation，私聊唯一键、外部 ID 可空 | F06.01、F11.01；合法新订阅者不必先 inbound，首条仍走模板/依据规则 |
| R08 | 整图挂 F 隐藏字段遗漏 | 字段级处理表覆盖全部 66 图；订单补规格/运费/虚构配送/须知快照 | F22.01/.02；业务字段均有保留/简化/条件/排除结论 |

## 3. 逐条推演

路径为 `/api/v1` 下业务路径；完整输入/响应/权限见 API-CONTRACT，不在此复制第二份字段定义。每行 AC 与 F 同号；任务编号沿用 TASKS。

### 身份、权限与工作台

| 需求 | 用户操作与 API 链 | 数据/状态及正常结果 | 失败、并发或恢复推演 | 验收 / 结论 |
| --- | --- | --- | --- | --- |
| F01.01 | P 用 platform-auth/login -> MFA -> me；M 用 auth/login -> me -> switch-tenant（切管理员目标先 POST /auth/mfa/step-up）-> logout | P 入 platform_sessions，M 入 auth_sessions；SM01.session active -> revoked，各自 Cookie/audience 独立；auth_sessions.mfa_verified 记 step-up 标记，切上下文由新会话继承、不回写其他会话 | 无任何租户也能初始化后 P 登录；M 请求平台租户创建拒绝；过期租户管理员仅 restricted 清单，非正常业务会话；未 step-up 切管理员目标（权限∩ADMIN_PERMISSIONS 非空，restricted 降级同适用）403 单一固定文案指路 step-up，非管理员目标不看该标记、管理员直登会话免验；step-up 错码 5 次/15 分钟后 429 RATE_LIMITED+Retry-After（预算按 user_id 跨会话共享），成功清零与会话置位同事务；并发撤销导致 401 时预算不清零、无绑定 403 指路绑定 | AC01.01；闭合，运行参数 DEC11；MFA step-up 子项（裁决② 2026-09-26）CI pass（run 36310989590） |
| F01.02 | 未绑 MFA 管理员 login 得 tenant enrollment challenge -> challenge-bound enrollments（URI 只展示一次）-> confirm -> 重新 login 并走 MFA；password-resets -> confirm | auth_challenges.pending -> consumed；API capability 只存 challenge_hash；用户 MFA envelope 以 user_id 作 AAD，challenge 暂存 envelope 以内部 auth_challenges.id 作 AAD；重置令牌单次消费，旧 tenant/platform/support 会话撤销 | 同一 challenge 重复 start 返回 409 且不再透露 URI；改密不能跳 MFA；tenant challenge 不能验证 P；第 5 次错误锁定并清 pending secret；过期挑战/终态残留密文由访问或轮换任务清理；key rotation 的 user/challenge remaining 均为 0 前旧 key 不可移除；password-resets 滥用同身份 5 次后 429 RATE_LIMITED+Retry-After（命中/未命中同形，防枚举）；step-up 无 MFA 绑定 → 403 固定文案指路绑定（绑定仍走本行登录挑战/enrollment 路径，step-up 不绕道 enrollment、也不消耗其节流预算） | AC01.02；tenant P1 子范围 CI pass；P 面 P2 CI pass；password reset T02-P5 CI pass（run 35998049328） |
| F01.03 | UI 查询已配置身份渠道；选定 OAuth/短信后走该渠道规格 | 预定 identity_links/notification_logs；只有核实供应商并补合同后才启用 | 未配置隐藏或明确不可用，不模拟成功；callback/state、发码/核验合同未冻结，不开展真实接入 | AC01.03；条件 DEC07、DOC04 |
| F02.01 | P POST tenants -> GET tenant -> POST domain -> verify Job；M GET domains | tenants/subscription/invitation 同事务；domain verified 后可用于发布 | 重复 code/host 冲突无部分开通；未验证域发布拒绝；创建 Job 与领域 ID 区分，P 元数据任务 G 表 | AC02.01；闭合 |
| F02.02 | M 创建组织 -> 邀请成员 -> 用户接受邀请 -> GET members | organizations/memberships/member_invitations；invited -> active，role_ids 在消费事务内验证 | 自己作为后代父节点拒绝；跨租户 org/role 拒绝；已有全局 user 要求本人认证，不允许邀请覆盖密码 | AC02.02；闭合，组织业务 DEC03 |
| F02.03 | M 禁用代理/成员或 P 更新租户期限 -> 后续命令与 worker 检查 | SM02 disabled/expired 使当前权限无效；资源只归档/停用不删历史 | 队列早已接受仍在派发前拒绝；已外发不可撤回；有权 restricted 管理员仍能查账/解除企业接入 | AC02.03；闭合 |
| F03.01 | M GET roles/permissions/menus -> PATCH roles If-Match -> GET me | role_permissions/member_roles 更新（或角色停用=收回有效授权）并增加 authz_version，导航与服务器动作交集一致 | UI 隐藏后直接请求也拒绝；并发旧版本 409；不授予自己没有管理权的权限 | AC03.01；闭合 |
| F03.02 | 为组织授权资源，成员角色与套餐分别计算 | resource_grants+entitlements+membership 状态产生允许/拒绝 | 角色允许但套餐禁用拒绝；父代理无明确 message.read 不能看子代理正文；统计/导出同范围 | AC03.02；闭合 |
| F03.03 | P 申请范围 -> M GET 待办/approve -> P 换 S -> S 只读 -> revoke | support_access_requests/grants/sessions；实际平台身份保留审计，S 绑定 tenant | 申请者自批拒绝；S 写消息拒绝；grant/P 会话任一撤销即失效；S 无用户密码/管理员身份 | AC03.03；闭合 |

2026-10-19 F03.03 页面回归：直接访问支持页先恢复 P/M 各自 Cookie；没有 P 时提供本页平台登录，不将未知状态误标为 M。M 列表权限与审批权限分别判断，失败显示错误和 trace_id。批准后显示 grant ID，由 P 显式提交目标租户 ID+grant ID 换 S，缺值提示且不发请求。桌面 Chrome 正向流程证据见 delivery/API03-LOCAL-MANUAL-TEST.md；S 刷新恢复、页面撤销及跨浏览器交接仍不推断完成。

S 页后续回归：直接打开/刷新必须先 GET support-auth/csrf 重验 S/grant/P 绑定，再读取获批动作对应资源。sessionStorage 仅存展示 DTO 和退出用 ID，不能提升认证状态；无元数据时仍检查 Cookie，缺退出 ID 明示恢复操作。401 清空元数据和旧资源；读接口单项 403 不误判会话失效；500 可重试且带 trace_id。Chrome 已补验同标签页 S 直接访问、强制刷新和退出，页面撤销、跨浏览器交接及移动视口仍待验收。

上述缓存恢复方案已替换：GET /support-auth/me 根据当前 S Cookie 重验绑定并返回六字段白名单，刷新/新标签页从服务器取得租户、动作和退出 ID，不读取本地 metadata；退出先重取当前视图与 CSRF，再按 ID 删除自身。Chrome 已验证清空存储并新开标签页后读取、刷新、退出，P/M 保留；有效 Cookie 不再因浏览器元数据缺失而要求重新创建。
| F04.01 | M GET dashboard 同 from/to/timezone -> 钻取对应资源 | 按统一授权和定义聚合；recent_conversations 与指标来自同范围 | A 看不到 B；数据源部分错误回 partial/errors，不将故障补成零；零分母 null | AC04.01；闭合 |
| F04.02 | M GET products -> 选择支持业务入口 | capability 状态与有效连接决定可操作性；只作产品目录，不伪装其他渠道 | unverified/unsupported 入口不执行接入；过期权限下旧导航仍被服务器拒绝 | AC04.02；闭合，其他渠道 DEC12 |
| F04.03 | 刷新/换时间/无结果/源失败 | 无结果、加载、部分失败与全失败分别显示 | 查询条件变化丢弃旧 cursor/旧响应；不存在固定假 KPI | AC04.03；闭合 |

### 企业消息、客服、API 与联系人

| 需求 | 用户操作与 API 链 | 数据/状态及正常结果 | 失败、并发或恢复推演 | 验收 / 结论 |
| --- | --- | --- | --- | --- |
| F05.01 | M provider-configs -> connections -> onboarding -> provider 内核事件 -> GET connection -> revoke | 每个 connection 唯一 intent；返回短时 `qr_code`；SM03 pending_authorization -> verifying -> active，撤销先 disabled 后 revoked | 二维码过期可刷新但不新建意图；重复/乱序/错误实例事件拒绝；revoked/archived 不被迟到 open/connecting/close 复活；暂时失败按 next_retry_at 退避；面向他人账号的配对/恢复接口不存在 | AC05.01；内部闭合，DEC04 已批内核首发（Evolution 首发、WAHA 备选） |
| F05.02 | M/K GET connections 过滤 -> M 分配/修改 note/归档 | connection_assignments 不改变企业所有权；归档保留消息/费用引用 | 越租户 ID 拒绝；有未终任务不归档；重分配后原成员新读写失权，非删除数据 | AC05.02；闭合 |
| F05.03 | M POST check -> GET Job -> capability/events | SM03 active -> degraded -> active；Job.result 指向连接，错误码脱敏 | 接口暂不可用不当 revoked；返回 unverified 不当 supported；未经 provider 实测能力不编造 | AC05.03；内部闭合，能力 DEC04/12 |
| F06.01 | M 建会话/本人 read；T05-C K 按 messages.read 读取授权连接内会话与消息 | tenant+connection+contact 唯一，201/200；K 视图无成员未读/负责人/原始 JID，消息无供应商 ID/媒体内部引用，连接范围和 cursor 锚点均按 SQL 授权过滤 | 两个并发 M 请求只一线程；K 范围外404、未读筛选403、写/reply-bases401；K的`q`仅匹配显示名，手机号/外部JID不能枚举 | AC06.01、AC08.01K；M+K只读通过 |
| F06.02 | GET reply-bases -> POST messages -> worker -> 回执 -> GET message | messages 保存 SendIntent；policy_checks 重验；queued -> submitting -> accepted/delivered/read；F21.02-E 将 stale submitting 收敛为 unknown | 重启仍按原 purpose+新资格检查；可信 external ID/UUID correlation 结算额度；迟到 failure 不回退；unknown 不自动重发 | AC06.02；F21.02-E connected |
| F06.02B | 可信 image/document webhook -> pending attachment -> 精确 provider fetch -> 私有 quarantine -> ClamAV -> M ticket -> file-downloads gateway | Message 保留顺序和 caption；attachment 记录 fetch/scan attempt、租约和 generation；File purpose=message_attachment 且系统创建人；clean 后 M 同会话读取，图片 inline、文档下载 | 重放不重复；超时/5xx 最多 5 次；非法 base64/超限/MIME 不符不建可读 File；感染 rejected 并删字节；scan 重试不重拉 provider；跨租户/撤权/通用 File 入口拒绝；隐私擦除删字节 | AC06.02B |
| F06.03 | 用户尝试群组/历史全量/联系人外部资料 | 读取 capabilities 和对应受限实现；不将 null/空列表当已支持 | 内部私聊模型不偷偷承担群组；未核实功能返回理由并阻止执行，等待独立协议/模型 | AC06.03；条件 DEC12 |

F06.01 已完成真实 Evolution 入站、浏览器展示、页面展示后本人已读、同租户双成员独立游标、跨租户 404 和 webhook 重放去重，状态转 `connected`。实时验收消息为 MSISDN 发件人回复“收到消息”，webhook trace `e82c25fa…`；另有真实 LID 入库与重放覆盖。证据见 `docs/delivery/API06-LOCAL-MANUAL-TEST.md`。
| F07.01 | A：M list/detail -> claim -> read/reply/hide -> transfer/wait/resolve/close；B/T09：V inquiry 与公开消息/邀请 | A 已落地三表、消息 seq、CAS 和成员独立 view；V 身份与 publication 绑定保持待建 | A：两人 claim 只一成功、hide 不标读、消息幂等、A/B 未读独立；B：V2 猜 V1、closed 新咨询关联旧记录尚待 T09 | AC07.01A passed；AC07.01 full 继续 T09 |
| F07.02 | M CRUD quick-replies -> 编辑框插入 -> 显式发送 | organization_id 空为租户公共、非空仅同组织可见；话术只用于草稿，发送由正常消息服务处理 | 停用/越租户/越组织读取拒绝；插入不形成外发副作用；替换已有草稿需确认，不自动发送；首次授权通过受控部署 bootstrap 完成 | AC07.02；REV-014 passed 2026-10-25 |
| F07.03 | M `POST /messages/{message_id}/translations` {source_channel,target_locale} -> TranslationView -> 人工确认 | translation_jobs 保存译文，原文不覆盖；用户发送时走正常接口 | 超时 failed 原文可用；翻译无权限消息拒绝；未配置正规供应商不启用，生成式自动客服不在范围 | AC07.03；内部闭合，供应商 DEC07 |
| F08.01 | M create key -> 列表 -> rotate -> revoke | api_keys 只存 hash/prefix，secret 首次返回；key.active -> revoked/expired | 丢首次 secret 不能 GET 找回，幂等重放仅元数据；旧 key 按明示撤销时间失效；scope 越权拒绝；K 与 M/P/S 任一 Cookie 混用统一 401 | AC08.01；闭合 |
| F08.02 | 有效 K 业务请求后 M GET api-requests/api-usage | 运行观测、完整安全审计、计费和幂等分开；只统计建立可信 K 身份后的尽力写入记录 | 未知/撤销/过期/缺 scope/混用/禁止路由不入表，写失败不影响响应；trace 可由调用方指定；明细内部 UUID 仅 api_requests.read 可看；usage-only 仅 route 聚合；原始记录 90 天 | AC08.02A；REV-002/REV-005 passed 2026-10-25；生产规格仍归 OPS-001 |
| F08.03 | M 查询契约/Demo -> api-tests 指定 scenario -> Job | 受控连接/场景/服务端白名单，仅在沙箱上下文运行 | arbitrary URL/recipient 拒绝；无真实环境不声称官方成功；SDK 生成等 DOC04 完成 | AC08.03；条件 DOC04、DEC04 |
| F09.01 | M 新增 phrase/mode -> PATCH If-Match -> disable | keyword_rules 递增 rule_version，active 规则供事件消费者查询 | 词过长/未知模式拒绝；停用后不再新命中；删除是停用/归档，保留旧版本追溯 | AC09.01；闭合 |
| F09.02 | 消息耐久后匹配 -> GET hits -> 授权读取正文 | rule+version+message 唯一命中；通知只带 ID | 重放 10 次仍一条命中；仅有规则权限不自动有正文权；旧规则词由版本记录追溯 | AC09.02；闭合 |
| F09.03 | M POST keyword-scans 合法日期范围 -> Job -> results | 固定规则版本、授权历史范围和游标，异步补扫可恢复 | 超保留/越权拒绝或显式缩小范围；轮询不再触发扫描；重复作业不重复命中 | AC09.03；闭合，保留 DEC05 |

2026-10-24 实现与浏览器证据：F09.01–F09.03 已接入 M-only API、rev14 数据表、独立 keyword worker 和两个真实页面；AC09.01–AC09.03 通过，证据见[API09 本地验收](../delivery/API09-T06A2F-LOCAL-MANUAL-TEST.md)。DEC05 已冻结 hit/scan 90 天、规则版本至少 365 天；关键词数据物理清理仍未实现。
| F10.00A | M 创建/搜索/标签编辑联系人；登记 marketing grant、withdraw、opt-out | 默认显示遮罩；PII 权限显示完整号码；旧 grant 只追加历史，later withdraw 保持 suppressed | 重放不清退订；只读成员无写入口；导入/发送不入本切片 | AC10.01A；内部闭合 |
| F10.00B | M 手工号码/结构化行 → validation Job → 预览 → 冲突选择 → confirm Job | 规范行快照先落库；ready 固定 source/config hash；apply 复用既有联系人并忽略原字段 | 校验不建联系人；坏行不扩散；未选 conflict 行变 duplicate；suppression 不被覆盖 | AC10.01B；内部闭合 |
| F10.01 | upload -> file.ready -> import Job -> GET ImportView -> confirm -> error export/ticket | ready 提供 file_hash/mapping_hash/ETag；确认 202 返回处理 Job，资源始终是同 import；error/duplicate/conflict 行可生成脱敏 CSV | 改映射使 hash/version 更新；旧确认 409；导出不含 valid 行；ticket 跨会话、撤权或到期拒绝；联系人全量导出仍另立范围 | AC10.01B 与 F10.01-C 本地链路通过；F10.03 联系人导出仍待 |
| F10.02 | M 按已核验来源登记同意或 V 提交待核验订阅；之后 opt-out | consent_events 与 suppression 独立于 contacts upsert；最新资格执行时查询 | CSV 重导入不覆盖退订；V 只证明网站会话不证明号码；未核验不生成营销 grant | AC10.02；内部闭合，公开核验条件 DOC04 |
| F10.03 | M contacts export -> Job -> export/file_id -> ticket -> GET gateway | contacts.read 必需；完整号码模式额外重验 contacts.pii.read；固定字段/过滤、擦除排除、遮罩默认、公式防护 | B/匿名复制 URL 403；A 登出/撤权或 PII 撤权后拒绝；不 302 对象存储；超行/字节失败 | AC10.03；F10.03-A 本地通过，物理清理后续 |

2026-10-26 实现与浏览器证据：F10.01-B 已接入同租户 ready File、CSV/XLS/XLSX 有界解析、列映射、validation/conflict/apply 内核和 `/contact-imports` 文件模式；三种格式均通过真实 ClamAV 与 Chrome。F10.01-C 已接入有界、脱敏、公式防护的错误清单 CSV 与同会话票据下载；真实 Chrome 验证 BOM、仅非 valid 行、HEAD/Range 和跨会话拒绝。联系人全量导出仍归 F10.03，证据见 [F10.01-B](../delivery/API10-F1001B-LOCAL-MANUAL-TEST.md) 与 [F10.01-C](../delivery/API10-F1001C-LOCAL-MANUAL-TEST.md)。

2026-11-01 REV-016–024 补审：并发联系人 ensure、同意历史有界分页与切换对象竞态、导入显式映射、停用租户 worker 拒绝、取消导出 DTO 和全部 owner 引用保护已补回归。逐项检查、实际结果及未重跑的浏览器/扫描证据见[补审报告](../delivery/REV-016-024-TECHNICAL-REVIEW.md)。本批不扩大 F10/F20 的功能状态。

2026-10-26 F10.03-A 证据：`/contacts` 已接入 tag/source/suppressed 过滤和遮罩/PII 导出。真实 Chrome 使用 `contacts.read` 成员下载 369-byte 遮罩 CSV，使用 PII 管理员下载 375-byte 完整号码 CSV；公式防护、擦除/过滤排除、HEAD/Range 和跨会话拒绝均通过。证据见[F10.03-A 本地验收](../delivery/API10-F1003A-LOCAL-MANUAL-TEST.md)。

### 活动、模板、发布与公开页面

| 需求 | 用户操作与 API 链 | 数据/状态及正常结果 | 失败、并发或恢复推演 | 验收 / 结论 |
| --- | --- | --- | --- | --- |
| F11.01 | M 选审批模板/标签建 draft -> validate Job -> result_resource -> 脱敏收件人预览；可选择本地内容预设并固定 v1 快照 | F11.01-A 已落 campaign_validations 的 token/hash/expiry/campaign_version、受众快照和逐人物化；预览只读当前 validation；无媒体预设版本编辑、归档不物理删除；provider 模板同步失败不伪造审批 | 改配置后旧结果拒绝；失败重验证不能复活旧预览；cursor 绑定 tenant/campaign/config/contact；tags 内 OR、tags/contact_ids/import_id 间 AND；Import 只取 selected；撤权 worker fail closed；预设升级/归档不改旧 Campaign | AC11.01-A 子集 local accepted；F11.01-B 发送链路与 F11.03 报告已实现（AC11.01B/AC11.03）；媒体与带媒体预设按 F11.01-C（2026-12-01）冻结，实现未落；媒体能力/文件 fail-closed、不降级 text/template、不假标 accepted；真实 provider sendMedia `not_run` |

2026-11-03 F11.01-A 真实 Chrome/MySQL：approved/rejected 模板同时存在，
Evolution v2.3.7 `templates=unsupported` 返回
`PROVIDER_CAPABILITY_UNSUPPORTED` 失败 Job；Campaign 受众得到 eligible 1、
suppressed 1、`VARIABLE_MISSING(first_name)` 1，租户 B Campaign 0。页面从
Job ID 轮询终态并以 `{campaign.id,result_resource.id}` 读取结果，不用 URL
字符串反解。证据见[F11.01-A 验收](../delivery/F11.01A-CAMPAIGN-VALIDATION-TEST.md)。

| F11.02 | 到时 running -> pause/resume/cancel；期间客户 opt-out | 领取和派发前查询活动状态、当前 authorized_by 与资格；未派发停止 | already submitting 可能完成，UI 明示边界；unknown 不重发；重启不重复 accepted，权限撤销不换管理员 | AC11.02；闭合 |
| F11.03 | GET report/recipients 与作业时间线 | 按 selected/eligible/suppressed/pending/queued/submitting/retry_wait/accepted/delivered/read/failed/unknown/cancelled 分列；九桶之和=eligible，selected=pending+suppressed+九桶之和 | completed 只代表处理完成，不虚报投递；accepted≠delivered，unknown 不并入 failed；回执迟到继续更新统计并可追溯明细 | AC11.03；闭合 |
| F12.01 | P 目录 upload-intents -> uploads -> platform Job -> 版本 draft | catalog_assets 隔离全局素材，扫描/manifest/许可检查通过再生成版本 | 非法路径/压缩炸弹/未知布局拒绝；P 不扫描租户 files；没有可用半安装 | AC12.01；闭合，manifest schema DOC04 |
| F12.02 | P submit/review -> approved；M install 固定 version | page_template_versions 不变内容 hash；template_installs 引用固定审核版本 | 上传者不自批；reviewing/withdrawn 拒绝安装；编辑 approved 必须新版本 | AC12.02；闭合 |
| F12.03 | M GET preview -> 打开 PC/手机预览 | 预览使用受限暂时身份、固定版本/配置，不产生真实消息/付款 | 过期/越租户预览拒绝；操作只本地模拟，无法拿预览身份调用真实 M/K/P | AC12.03；闭合，预览 schema DOC04 |
| F13.01 | M GET installs -> create/edit page-config If-Match -> preview | page_configs 按 schema 记录品牌/内容/语言/地区；install 必须属租户 | script/secret/越租户 install 拒绝；并发旧 ETag 409；非已审模板不发布 | AC13.01；闭合 |
| F13.02 | GET domains/config/slot(version=0) -> publish -> GET slot -> disable/enable/rollback | 同事务配置版本+slot CAS；首发 version=1，后续递增；返回新 publication+slot | 并发首次只一成功；非当前 publication 不能 enable；旧 template withdrawn 阻止恢复；回滚新记录 | AC13.02；闭合 |
| F13.03 | M share -> 客户扫码公开 url -> GET PublicPage | Host+slug 映射当前 slot 指针，分享只打开商家内容 | 域名未验证/发布停用 410；旧链接不绕过当前状态；没有账号配对用途 | AC13.03；闭合 |
| F14.01 | 客户浏览已发布帮助/服务/信息流/画廊 | 从公开安全 DTO 呈现真实商家、固定布局和授权素材 | 不要求消费者关联设备解锁内容；仿冒安全内容审核拒绝；缺素材显示真实失败态 | AC14.01；闭合，素材批准 DEC08/10 |
| F14.02 | 客户切语言/五视口/隐私选择 -> V 咨询 | resume 恢复同 session，各 tab 独立 V；拒绝统计仍可咨询/查看条款 | 字体/表格/弹窗无遮挡；撤回仍可客服；无同意不出现跨天 analytics Cookie | AC14.02；闭合 |
| F14.03 | 选择是否启用本站身份/点赞/评论 | 条件 site_identities/reactions/comments，必须独立身份/审核规格 | 尚无批准认证/审核 schema，不开放写入；不得拿 WhatsApp 消费者配对当本站身份 | AC14.03；条件 DEC08、DOC04 |

### 统计、用量、配置、运行与沙箱

| 需求 | 用户操作与 API 链 | 数据/状态及正常结果 | 失败、并发或恢复推演 | 验收 / 结论 |
| --- | --- | --- | --- | --- |
| F15.01 | 同意后的同身份 tab A 加载 2 页，tab B 加载 1 页；次日加载 1 页 | 前日 PV=3/UV=1，两日 PV=4/UV=1；page_view 重试沿用 ID，日访客集合支持 DISTINCT | 重传不加 PV、心跳不计 PV、撤回旧 consent_version 拒绝；超保留 UV 标不可计算 | AC15.01；闭合，保留参数 DEC05 |
| F15.02 | 主动咨询/核验订阅/人工 qualified -> analytics -> export/erase | lead_events 与 visit_events 分开，来源可解释；敏感明细授权读取 | 企业接入不算客户；未同意咨询可作必要服务记录但不拼画像；擦除不篡改财务/安全事实 | AC15.02；闭合，法规 DEC05 |
| F15.03 | M 选择透视维度/指标和任务时间线 | 固定维度白名单，有界矩阵/异步导出，从真实作业/事件生成 | 未知维度/过大矩阵拒绝；保留窗外不可计算明确标识，不造图；具体维度 schema DOC04 | AC15.03；内部闭合，schema 门槛 |
| F16.01 | V1 两 tab 同 resume；仅 tab A 心跳；全部静默后重新 resume | 任一有效 tab 60 秒内心跳 session 在线=1；全部过期 offline；有效 resume 重连 | 不把 tab 数当 UV；无 Cookie/协调支持时保守分 session，显示限制，不 fingerprint 合并 | AC16.01；闭合 |
| F16.02 | M 看 visitor 详情，浏览器无网络/电池信息 | 必要客服与可选画像分开；国家粗粒度/UA 基础字段按同意策略 | 未采集为 null，不伪造；client 不可指定权威 IP；点击等只聚合统计 | AC16.02；闭合 |
| F16.03 | M 发邀请，V 自主接受/拒绝；M terminate session | service_invitations 与 session/tab/ticket 同域授权；terminate 所有旧凭据失效 | 另一 tab/resume 继续请求拒绝；新咨询另建 session，不能远控其他网站/设备 | AC16.03；闭合 |
| F17.01 | P 定义套餐 -> 租户订阅 -> 降级/续期 | plans 版本和订阅周期固定，当前权益交集决定新动作 | 降级不删超额历史；过期管理员只 restricted；不让套餐变更无声更新旧价格 | AC17.01；内部闭合，计费 DEC09 |
| F17.02 | 剩余额度 10，同时 100 个不同发送意图预留 | quota bucket 原子事务最多 10 reserved；同意图重放不重复预留；accepted 按计量事实 consumed | unknown -> reconciliation_required，不超时直接释放；暂停未发可 released；不能负数/超额 | AC17.02；闭合，需真实并发测试 |
| F17.03 | 写用量 -> 生成账单 -> 改价 -> 重放事件 | event 唯一、价格版本固定、币种分开，调整另写带引用记录 | 不覆盖历史金额；供应商实账与平台估算分开；无钱包/佣金/真实收款 | AC17.03；内部闭合，费率 DEC09 |
| F18.01 | 有权 M 从批准 endpoint 清单建 profile/启停 | egress_profiles 引用固定配置，仅受控网络用途 | arbitrary URL/用户扩大目标拒绝；未批准供应商不启用；不是规避限制策略 | AC18.01；条件 DEC07 |
| F18.02 | M check {approved_target_id} -> Job -> 结果 | egress_checks 保存固定健康目标/耗时/错误，无凭据回显 | 私网/loopback/metadata/危险重定向默认拒绝；批准服务只精确例外 | AC18.02；条件 DEC07，内部拒绝闭合 |
| F18.03 | M GET egress-usage 按 profile/日期 | 使用、成功/失败按租户出口聚合，可钻取 | 非本租户不可见；不称代理分佣；无可用出口显示不可用而不造成功 | AC18.03；条件 DEC07 |
| F19.01 | M 编辑 branding，P 验证域名，上传 Logo -> 候选激活 | 品牌/域名/文件引用分模块关联；前台取安全公开快照 | 未审素材/未验证域名拒绝发布；长中英文走五视口；恢复默认也新候选 | AC19.01；闭合 |
| F19.02 | M/P 提交 secret_input 后查询配置/测试 Job | 分别 T/G secret 引用，GET 仅 configured/masked | 未配置 provider 明确不可用；日志/错误/导出无 secret，平台不借 null tenant 读业务 | AC19.02；内部闭合，供应商 DEC07 |
| F19.03 | GET head -> PUT key 得 candidate/base -> validate -> GET revision -> activate If-Match | configuration head/revisions，passed 且 base 一致才原子激活 | 另一人抢先激活 409；失败不改现用；rollback 新候选重测秘密，不能直返旧无效 secret | AC19.03；闭合 |
| F20.01-A | upload intent -> 一次性 PUT -> complete -> scan Job -> ready/handoff | 隔离字节、服务端 hash/MIME、独立 worker、租约 generation；F10.01-B 仅拿 ready File ID/hash/status | MIME/感染/未 ready/跨租户拒绝；token 重放拒绝；DTO 无 storage/path；下载由 F20.01-B 单独绑定会话和权限 | AC20.01A；本地真实 ClamAV/Chrome 已通过 |
| F20.01-B | export File -> 60 秒 download ticket -> 同会话 GET/HEAD/Range 字节网关 | 下载绑定同 tenant/member/M auth session；import_errors 重验 contacts.import，contacts 重验 contacts.read（完整号码额外 PII）；ticket 只存 SHA-256，每次重验 export/File 状态与到期 | 跨会话/撤权 403，到期/撤销 410，未知/跨租户 404；本切片不开放 S ticket、公开资产或对象存储 302 | AC20.01 租户 M 下载子链通过；通用 File ticket 由 F20.02-B2A 后续完成 |
| F20.02-A | M `files.write` DELETE ready/rejected/failed File -> file_delete Job -> 锁内复验 -> 清字节 -> deleted | 引用先阻断；Job generation/租约、当前权限、If-Match 和 File 状态在字节删除前复核；Contact Import 读取和最终落库拒绝活动删除 Job，并锁定 File 校验解析时版本/hash/MIME | 409 `RESOURCE_IN_USE`/`FILE_STATE_CONFLICT`，跨租户 404，同键重放同 Job；元数据保留，存储错误不伪装成功；不做批量到期清理 | AC20.02A；真实 Chrome、独立 worker、磁盘移除和引用/扫描保留已通过 |
| F20.02-B1 | retention scanner -> due succeeded Export File -> system file_delete -> 清字节 -> deleted | File/Export 双到期、唯一成功 owner、无 Contact Import/额外引用；有界排序/索引、活动 Job 复用、系统类型复验和 generation | 未到期/owner pending/Import File 保持 ready；元数据保留；FileNotFound 成功、存储错误 fail；不做隐私擦除/配额/备份删除 | 真实 Chrome、CLI dry-run/process、磁盘与保留对象证据通过 |
| F20.02-B2A | ready File -> POST File ticket -> same-session GET/HEAD/Range | Contact Import raw 要求 files/import/PII；Export 继续 dataset policy；ticket 60 秒只存 hash，所有读取重验 File/owner/权限 | 跨成员/session 403，跨租户/未知 404，非 ready/活动删除 409，到期 410；固定路径/公开 URL 不开放 | 真实 Chrome 42-byte 下载、Range 206、缺 PII/新会话拒绝 |
| F20.03-A | M create draft -> explicit organization audiences -> publish/edit/stop with If-Match | 正文按安全纯文本；create 持久幂等；组织必须非空、同租户、去重、enabled；发布要求未来到期；DELETE 只停用保留历史 | 空范围、重复/停用/跨租户组织 422；跨租户/未知 404；陈旧版本 409；不执行 HTML、平台全局公告或公开投递 | AC20.03；真实 Chrome 草稿→发布→编辑→停用、只读隐藏和跨租户 404 通过 |
| F20.03-B | M create dictionary value -> optional relabel/disable -> consumers select enabled values | 固定类别、code 小写不可变、tenant+category+code 唯一、幂等创建、label/enabled CAS；业务消费者保存自己的历史标签快照 | 重复 code/旧版本 409；非法类别/code/label 422；跨租户/未知 404；无 DELETE、伪 reference_count 或通用引用表 | AC20.03 字典生命周期；真实 Chrome 归一化、改名、停用/启用、只读和跨租户隔离通过 |

2026-10-26 F20.01-B 实现证据：rev23 新增 `export_jobs`、`download_tickets`，独立 export worker 生成 24 小时内部 CSV File，票据 URL 支持 HEAD 与单段 Range 且不属于 bearer 权限。真实 Chrome 下载、同会话 Range、跨会话拒绝，以及自动化撤权、过期、撤销、跨租户和权限撤销测试均通过；证据见[API10 F10.01-C 本地验收](../delivery/API10-F1001C-LOCAL-MANUAL-TEST.md)。
| F20.02 | 用户删除无业务引用 File，或未来申请 privacy erase -> 审批 -> 作业 | F20.02-A 普通删仅清私有字节并保留元数据；privacy erase 仍需协调引用、缓存、导出和备份到期 | 不删其他租户；活动引用不删；擦除记录可审计；批量到期/隐私擦除不在 A 切片 | AC20.02A 本地验收；AC20.02 隐私擦除仍待 DEC05/后续 |
| F20.03 | M 创建公告可见组织；编辑/停用字典 | 公告范围关联同租户组织；字典历史值保留，新增选择只显示 enabled | 不允许租户写平台公告；富文本消毒；被引用字典停用不破坏历史 | AC20.03；闭合 |
| F19.01-A | 管理员逐字段创建品牌候选 -> 验证 Job -> CAS 激活/历史回滚 | 候选绑定 namespace/key/base version 与幂等，默认值只创建 pending 候选；settings.write 请求级 MFA | 媒体、secret、其他 namespace 与平台设置不开放；失败候选不可激活 | 真实 Chrome/MySQL 候选、验证、激活、只读、回滚和租户隔离通过 |
| F21.01 | 身份/权限/通知失败发生 -> M/P 查看各自日志 | A M 租户审计；B 权限变化审计；C 认证失败脱敏平台审计；D 通知日志与受控 retry；E P-only 单进程安全日志摘要；F M-only 在线成员只读（最近 5 分钟 active 会话按 membership 去重） | 不伪造 tenant；秘密、验证码、正文、令牌不写查询面；unknown 不通用重发；运行日志不暴露原始消息/路径/查询/异常栈；在线成员不回 token/user_id/联系方式/IP | F21.01-A/B/C/D/E/F connected；AC21.01 本地通过，真实 SMTP smoke 未运行 |
| F21.02 | Job 领取/租约失效/retry/cancel -> 重新读资源；unknown 消息 -> 可信回执、provider 主动查询或人工证据结算 | A 实现列表/详情；B 取消无租约 pending；C 对五类本地 failed Job 创建 retry lineage；D 支持 running/retrying 停止请求；E 收敛 unknown 并结算可信回执；F-A 用双 Session 竞争和 stale-generation 回归证明五类本地 Job 单领取、零旧写回；G 隔离外部 connection Job 的未知副作用；H1C 为域名 Platform Job 提供 P-only cancel/retry；I 只按精确 external ID 主动查询 provider；M 用受控人工证据一次性补齐 outbound text unknown | 完成先提交则 succeeded；旧 generation 不写资源；permission revoked 失败且清租约；人工补账不调 provider、不重发、不猜 external ID；外部 tenant Job 的通用 cancel/retry 仍排除 | F21.02-A/B/C/D/E/F-A/G/H1C-A/H1C/I/M connected；AC21.02 的外部 tenant Job 和恢复演练仍待后续 |
| F21.03 | Contact 隐私请求 -> 独立审批 -> approved export/erase | F21.03-A 创建/审批；B1 生成有界 Contact JSON + 私有时限下载；B2 清理 identities/同意/会话/消息/关键词、Import/Inbox PII 和派生 File，保留无 PII tombstone/receipt；跨租户和 unknown/active 状态 fail-closed | Provider/WhatsApp 远端副本、既有备份改写、对象存储/缓存和恢复演练不在本地擦除内；visitor/site identity 等 T09 | F21.03-A/B1/B2 connected；AC21.03 仍部分 |
| F22.01 | 商店展示商户/固定规格/须知，选择单价 250 数量 2 | 快照商品名/规格/介绍，subtotal=500；不扩展 SKU/库存/真实物流 | 改价版本不一致 409 重确认；负/超限数量拒绝；截图品牌/个人数据不用作种子 | AC22.01；沙箱候选闭合，DEC06 |
| F22.02 | GET 虚构配送 profiles -> POST order，运费 80 -> 结果页/换 token | shipping=80、amount=580，delivery/notice/merchant 固定快照；同 V token 可轮换 | 不接真实地址/客户端金额；新 token 不延长订单时间；另一 V 无法换，production 无模拟付款 | AC22.02；沙箱候选闭合，DEC06 |
| F22.03 | pending -> pay 模拟 -> paid/failed，或 cancel/expire | SM13 终态不复活，可信模拟 event 去重 | 重复 success 幂等；cancelled 后 success 冲突；无真实支付/履约行为，页面明确模拟 | AC22.03；沙箱候选闭合，DEC06 |

F21.01-A 实现证据：真实 M 支持审批同事务写入 `support_access.approve`，随后通过 `GET /api/v1/audit-logs` 和 `/audit-logs` 页面按 actor/action/result 查询；响应只含白名单字段和脱敏差异，无权限 403、跨租户 0 行，页面无修改/删除/清空/导出入口。证据见[F21.01A-AUDIT-LOG-READ-TEST](../delivery/F21.01A-AUDIT-LOG-READ-TEST.md)。

F21.01-B 实现证据：角色清除 `files.write` 并停用后写
`role.update`，审计页可精确过滤 actor/action/resource/trace 和安全
before/after；成员 roles/status 同时变化写两条审计并共享 trace，审计失败
回滚业务。证据见
[F21.01B-PERMISSION-AUDIT-TEST](../delivery/F21.01B-PERMISSION-AUDIT-TEST.md)。

F21.01-C 实现证据：真实租户错误密码、MFA 错误码、P 未知主体连续失败和
限流锁定分别写 `auth.login_failed`、`auth.mfa_failed`、
`auth.rate_limited`；P 通过页面 MFA 登录后按动作和目标租户过滤，响应为
`private, no-store`，M/S/K 被 API 拒绝，页面与 JSON 均无原始账号、密码、
TOTP、Cookie、CSRF 或身份哈希。证据见
[F21.01C-AUTH-FAILURE-AUDIT-TEST](../delivery/F21.01C-AUTH-FAILURE-AUDIT-TEST.md)。

F21.01-D 实现证据：capture provider 在真实 Chrome/MySQL 中产生 accepted、
明确 failed 和 unknown；failed 经受控 CAS/幂等 retry 进入 pending，
unknown `retryable=false` 且无重试控件。邀请和密码重置载荷与业务事务同写，
API 不返回令牌、正文或 ciphertext。证据见
[F21.01D-NOTIFICATION-LOGS-RETRY-TEST](../delivery/F21.01D-NOTIFICATION-LOGS-RETRY-TEST.md)。

F21.01-E 实现证据：`GET /platform-runtime-logs` 仅 P 会话读取当前进程
`app.jsonl/error.jsonl` 及数字轮转的安全摘要；损坏行与符号链接跳过，响应
`private, no-store`，M/S/K 401、缺权限 403。页面不包含 method/path/query/
原始消息/异常栈。多实例聚合与长期保留仍未包含。

F21.03-A 实现证据：真实 Chrome 创建两条 Contact 请求均为 pending/零 Job；
另一审批人批准后仅创建一个 pending `privacy_erase` Job，驳回请求保持
`job_id=null`；stale 409、self 403、unsupported 409、跨租户 404、
reader/restricted 403。页面无执行入口且秘密值缺席。证据见
[F21.03A-PRIVACY-REQUEST-REVIEW-TEST](../delivery/F21.03A-PRIVACY-REQUEST-REVIEW-TEST.md)。

F21.03-B1 实现证据：真实 Chrome 批准 Contact export 后，独立 worker 生成
2,692-byte JSON，包含 2 条消息和 1 个关键词命中，另一租户 secret 被排除。
requester/approver 下载 200；其他 reviewer、新 M 会话 ticket 403；通用 File
与跨租户 404。证据见
[F21.03B1-CONTACT-PRIVACY-EXPORT-TEST](../delivery/F21.03B1-CONTACT-PRIVACY-EXPORT-TEST.md)。

F21.03-B2 实现证据：真实 Chrome 创建并批准 Contact erase 后，独立 worker
删除 identity/同意/会话/2 条消息/关键词/Import PII 和 2 个派生 File，Contact
仅保留无 PII tombstone；非主体 File/Inbox 保留，跨租户 404。证据见
[F21.03B2-CONTACT-PRIVACY-ERASE-TEST](../delivery/F21.03B2-CONTACT-PRIVACY-ERASE-TEST.md)。

F21.02-E 实现证据：真实 Chrome/MySQL 创建两条 stale `submitting` 消息，
独立 worker CLI 将两者收敛为“待对账”；可信 UUID correlation `READ` 回执让
一条变 read/consumed，另一条保持 unknown/reconciliation_required，最终
bucket `reserved=1 / consumed=1`，页面无 retry/重发控件。证据见
[F21.02E-MESSAGE-RECONCILIATION-TEST](../delivery/F21.02E-MESSAGE-RECONCILIATION-TEST.md)。

F21.02-I 在 F21.02-E 之后增加真实 provider 主动查询：只对已保存 exact
external ID 的 unknown 文本调用 Evolution `findMessages`。真实
DELIVERY_ACK/READ 推进 read/consumed；provider 无结果的另一条保持
unknown/reconciliation_required。adapter 丢弃正文和联系人字段，worker 永不
重发。证据见
[F21.02I-PROVIDER-ACTIVE-RECONCILIATION-TEST](../delivery/F21.02I-PROVIDER-ACTIVE-RECONCILIATION-TEST.md)。

F21.02-M 为仍缺少可信 provider 结果或 external ID 的 outbound text unknown
提供一次性人工补账。MFA-M 必须同时具备 `messages.reconcile`、同 Origin、
CSRF、精确 If-Match 和幂等键；目标只允许 accepted/delivered/read/failed，
证据只允许 provider_export/support_ticket。消息、quota、不可变记录、租户
审计和幂等在同一事务提交，accepted/delivered/read consume，failed release；
不调用 provider、不重发、不猜测 external ID，也不开放批量、物理删除或原始
证据回显。真实 Chrome/MySQL 验证未知消息 v1 → delivered v2、consume 1、
记录/审计/幂等各 1，跨租户 404、陈旧版本 409，provider 调用和重发控件均为
0。证据见
[F21.02-MANUAL-RECONCILIATION-TEST](../delivery/F21.02-MANUAL-RECONCILIATION-TEST.md)。

F21.02-H1C-A 将域名 verify 意图切到 Platform Job：worker 只查询精确 host 的
TXT，剥离展示前缀后与库存 token 哈希比较。真实回环 DNS 成功启用 domain，
无目标连续五次后 Job failed 且 domain 保持未验证；真实 Chrome 只在平台任务页
显示状态，不开放 mutation。证据见
[F21.02H1CA-DOMAIN-VERIFICATION-TEST](../delivery/F21.02H1CA-DOMAIN-VERIFICATION-TEST.md)。

F21.02-H1C 为同一 Platform Job 增加 P-only 取消和安全重试：pending/retrying
立即 cancelled；running 写入取消请求，worker 在 DNS 前、DNS 后领域提交前和
过期租约收束时检查，取消先提交则 domain 不启用。仅
failed/DNS_RETRY_EXHAUSTED 可创建唯一 pending child；普通 verify 与 retry
共用 domain 行锁，同域同版本最多一个活动 Job。原发起人的 membership/User
必须 active 且仍有 `platform.tenant.update`，worker 在 DNS 前和 domain
提交前再次复核；tenant/domain version 必须仍有效，24 小时幂等重放同一 child。
取消保留业务计数并写 `JOB_CANCELLED`。通用 Platform Job create/delete 不开放。证据见
[F21.02H1C-COMMANDS-TEST](../delivery/F21.02H1C-COMMANDS-TEST.md)。

F21.02-F-A 实现证据：五类本地 Job 各自用两个独立数据库 Session 竞争同一
过期 running Job，每例只有一个 claim 成功；Contact validation/apply 和
Export 的旧 generation 均零业务写回。真实 Chrome 读取五类 succeeded Job，
无错误 mutation 控件。证据见
[F21.02FA-LOCAL-JOB-RECOVERY-TEST](../delivery/F21.02FA-LOCAL-JOB-RECOVERY-TEST.md)。

## 4. 依然不能视为完成的事项

真实供应商版本/能力/授权回调、公开订阅电话号码归属验证、短信/OAuth/翻译合同、条件互动身份/审核、具体 schema/DDL、真实并发与浏览器测试、容量/法律保留和生产恢复全部仍需对应 DEC/DOC/AC。推演已将条件明确暴露，没有把它们写成 pass。

本轮只修正设计文档和证据映射。无产品代码、无真实消息发送、无依赖安装或 Git 提交。结构检查和修订回归检查的实际结果记录在 WORK-LOG，不能取代这里列出的运行验收。

DEC05 域保留已于 2026-10-25 另行实现和验收：终态按真实时间字段判断；支持与关键词分别依赖有序子记录删除；dry-run 和重复运行均有真实 MySQL 证据。该实现不关闭生产备份、恢复演练或其他业务数据的隐私擦除。

## 5. 推演发现的附带修正

为使八类修订真正前后衔接，同步明确了：平台全局 Job/Outbox；MFA enrollment 与 login challenge；支持 S 的受限 ticket/退出例外；失效租户 restricted 管理通道；首次对话外部 ID 可空；Job 与资源版本区分；候选配置 head/revision CAS；平台上传 hash 未完成前可空；客服 closed 后新对话/本人视图隐藏；旧关键词规则版本；公告组织范围；隐私请求先批准后创建作业；带 If-Match 的每个资源必须可读取 version。

这些都是文档设计修正，未把任何 DEC 标 approved。后续审阅仍可发现未覆盖场景，本记录不作“所有业务已证明正确”的保证。

## 6. 原图控件缺口补全后的演算

| 场景 | 具体输入/操作 | 演算结果（纸面） | BC / AC |
| --- | --- | --- | --- |
| 姓名变量逐人渲染 | 同意联系人C1的first_name=Alice，C2=Bob，C3为空；binding=recipient.first_name | 两个预览分别Alice/Bob；C3缺值阻止schedule；设置明确fallback后C3显示fallback。修改C2后旧计划仍快照，不会误发C1名字 | BC031/BC033/BC034；AC10.01/AC11.01 |
| 重复号码但变量不同 | 第1行C1=Alice，第4行同号码=Alicia | conflict预览不确认；明确选keep_row_id后新mapping_hash/版本，旧confirm409；不是静默最后一行覆盖 | BC032；AC10.01 |
| 另存/选择内容模板 | 保存P1本地预设v1，再编辑v2，旧活动仍引用v1内容 | provider_approved=false；选择只复制草稿；未有approved消息模板不能发送；预设归档不改旧活动 | BC035-BC037；AC11.01 |
| 网站独立未读 | 两条visitor消息seq1/2，M1展示后read2；同时seq3入库 | M1未读1，M2未读3；隐藏历史不修改任何读游标；访客未读只数member消息 | BC020/BC021；AC07.01 |
| 仅看新增 | M1基准10，补扫旧消息生成hit11；刷新/切开关；M2基准0 | M1新增1，M2包含历史；GET不变基准；显式reset捕获11才归零，之后12仍新增 | BC041-BC045；AC09.02/.03 |
| 服务地区说明 | config listed=[CN]，访客地区US或未知 | 页面/客服均可访问，地区仅显示商家声明；all+非空列表422；不会无意地理封锁 | BC050；AC13.01 |
| 我的配置预览 | 品牌从A改B但未保存；点击预览后取消，再保存v3预览 | 取消零写，保存后返回config_version=3/品牌B；不是市场默认A。分享手机无管理Cookie可读公开快照，不能发送，过期410 | BC051-BC053；AC12.03/AC13.01 |
| 图形验证码 | 取challenge X，刷新得Y，再交X；Y提交两次 | X replaced拒绝；Y一次消费，另一次409；凭据失败后换新图，密码/MFA仍需正常校验 | BC010-BC012；AC01.01 |
| SVG/ICO转换 | 合法图标与含外部URL的SVG分别上传；转换服务故障 | 合法派生PNG才可配置；危险SVG拒绝；服务故障保持原品牌，不原样下发SVG | BC060-BC063；AC19.01 |
| 网段与来源 | ingress为203.0.113.7；referrer为https://user:pass@example.test/path?q=secret#x | 仅存203.0.113.0/24、https://example.test；不存主机IP/secret，不请求URL；查询该网段需专用权，撤回清画像 | BC070/BC071；AC15.02 |

本轮不重跑前次全部图片读取，采用刚完成的66图独立复查所列证据与当前契约核对；上述演算是文档自审，不是浏览器/API测试。BC095/096的原危险行为及未批准条件能力仍不可执行，不能把禁用负向验收等同完整功能实现。

## 2026-11-01 补审失败分支

- 公告草稿组织停用 → 省略 audience 的编辑/发布仍重验 → 422，不发布。
- 隐私非法 JSON 结构 cursor → 400；导出生成中审批人撤权 → 拒绝发布；擦除旧 generation/过期租约/失效授权 → 不删除私有字节。
- 通知发送前 capability 消费或租户失效 → 零 provider 调用；SMTP 开始提交后断连或 worker 租约遗失 → unknown，无自动重发；已消费链接的新 retry → 409。
- 连接领取后租户停用 → 执行前拒绝且 provider 调用为零。
- WABK2 缺认证结束块或有尾随字节 → 拒绝；真实隔离恢复保留 unknown，不启动 worker。

这些分支对应本次实现和失败回归；历史 Chrome 证据没有冒充本次重跑，完整功能域和生产门槛未因补审而关闭。见[报告](../delivery/REV-025-042-TECHNICAL-REVIEW.md)。
