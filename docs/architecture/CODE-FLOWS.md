# 业务流程与拟建代码调用链

控件补全修订：0.4.0-draft。下面原WF框架不变，文末补充的控件链是相关步骤当前详细定义；仍非已有代码。

版本：0.3.0-draft。**不是从图片恢复的现有源码流程。** 页面证据来自功能清单；服务/事务/状态/重试由本次设计提出，等待批准。66 条需求的逐条演算见[流程推演记录](../quality/FLOW-WALKTHROUGHS.md)。

通用调用链：页面输入 -> DTO 校验 -> 身份上下文 -> 权限/权益/资源 -> 领域服务 -> 带租户仓储 -> 事务提交 -> 返回/Outbox -> worker -> 状态事件 -> UI 重查。任何一步失败都不能用 UI 成功提示覆盖。

## WF01 身份建立与吊销

对应 F01；API01；SM01。页面提交租户标识和凭据 -> `identity.login` 限流/验证码判定 -> 查用户及成员状态 -> 密码核验 -> 必要 MFA -> 创建服务端会话 -> HttpOnly Cookie -> 前端查询 `me` 和菜单。

平台使用独立 platform-auth 路由和 platform_memberships/roles/sessions：运维批准初始化第一个 P -> 仅 enrollment challenge 完成本应用 MFA -> P 登录并强制 MFA -> 获平台 Cookie -> 创建首个租户。M 登录成功仅产生 T 会话，不能转换成 P；无 tenant 的平台任务使用 G 作业/Outbox。没有 MFA 的初始管理员只可完成绑定，不能进入业务。

记住我只改变批准的会话上限，不保存密码。租户切换必须校验 membership 并签发新限权会话，不能改 localStorage 的 tenant_id。登出/管理员撤销 -> 撤销持久会话 -> 失效通知 -> socket 关闭；下一请求拒绝。

重置：统一应答受理 -> 一次性令牌散列入库+通知任务 -> 用户提交新密码 -> 原子消费令牌/改密码/吊销旧会话。邮件失败可重试任务，不回显用户存在性。事务不得覆盖真实邮件网络等待。

有效凭据对应 suspended/expired 租户时，仅有权管理员取得 restricted 会话，允许财务查看/解除接入/合规请求，不允许发送/发布。MFA challenge 的 pending/consumed 与 session 的 active/revoked 分表，不把 challenge 当可用会话。

## WF02 租户、组织、权限和导航

对应 F02/F03/F04；API02/API03/API04；SM02。平台提交租户 -> 校验编码/域名/套餐 -> 同事务创建租户、成员邀请和审计 -> Outbox 通知。管理员建组织/代理 -> 锁定相关树节点并检查无环/同租户 -> 提交。

角色修改 -> 校验修改者可授予范围 -> version 比较 -> 写权限+递增授权版本+审计 -> 所有会话/任务下次操作重新判断。套餐菜单是功能权益上限，不是按钮访问的唯一校验。

支持访问：申请原因/范围/期限 -> 指定租户批准 -> 短时只读支持身份 -> 显示支持状态并审计 -> 到期撤销。没有批准不创建可读私信会话。工作台汇总使用同一 ActorContext，不用前端筛选全局结果。

S 页面恢复：HttpOnly S Cookie -> GET /support-auth/me -> 重验 S 状态、grant 和原 P 会话 -> 仅返回 SupportSessionView 六字段 -> GET S CSRF -> 按最新 allowed_actions 读取范围数据。新标签页及清空浏览器存储不改变这条链；退出重新读取当前 S 视图和 CSRF，DELETE 只提交当前 support_session_id，不复用过期缓存 ID。

P 提交 support-access-request 含 requested_resource_scope；M GET 待办并批准其子集；P 用 grant 换取独立 S Cookie，每次读取同时校验平台会话与 grant。支持访问不是替换为租户管理员，不能发消息/改密/赋权。邀请接受时若 email 已属于全局 user，必须验证本人身份而不是覆盖该 user 密码。

## WF03 企业正规接入与撤销

对应 F05；API05；SM03。企业管理员请求 onboarding -> 服务端创建每个 connection 唯一的接入意图 -> provider 适配层（DEC04：Evolution 首发、WAHA 备选）创建内核会话并配置 webhook -> 返回短时 `qr_code` -> 管理员用自有企业号扫码完成绑定 -> 内核事件/轮询核验连接归属与号码资源 -> 检查归属冲突 -> 会话凭据仅存 provider 侧 -> verifying -> 健康/权限检查 -> active。

前置 API05 GET/POST provider-configs -> POST connections 得 connection_id -> POST onboarding 得 intent_id/qr_code；重复 POST 复用同一 pending intent 并取最新二维码。Evolution 的 base URL/apikey 来自部署环境；webhook 通过自定义 header token 校验。接入超时转 error，迟到事件必须核对 connection 和 intent 仍有效；不能伪造成功。

外部接入细节依赖 DEC04 内核 provider（自有账号扫码）；不提供面向他人账号的配对/恢复接口。重试同一接入意图不能生成多个绑定。撤销：先本地禁止新操作并写撤销作业 -> provider 内核登出/撤销 -> 更新结果；失败保持本地禁用并显示未完成撤销，不恢复发送。

归档不删除消息与费用。更改代理分配不跨企业转移所有权，且重新计算授权；需要企业转移时重新验证 provider 接入，而非迁移 secret。

## WF04 消息发送、接收与回执

对应 F06；API06；SM04。发送先校验对话、连接、内容、业务依据/同意、服务窗口、能力和额度；生成 message+quota reservation+Outbox 同事务，返回 202。

首条消息：GET contacts/connections -> POST conversations {connection_id,contact_id} -> 原子 ensure_conversation（201 新线程或 200 现有）-> GET reply-bases -> POST messages。空线程不生成外部 chat ID、不打开服务窗口；无有效 inbound 依据时自由文本拒绝，合法首条模板按官方规则和核验依据发送。营销对未曾聊天的订阅者调用同一 ensure_conversation，不能走另一个直接发送实现。

入队前服务器确认并持久化 purpose、initiator_type/id、business_basis_type/id、policy_version、recipient_snapshot、完整内容及 intent_hash；仅客户端声称 service 无效。worker/retry 重读当前授权、业务依据、退订和连接状态，写 message_policy_checks；暂停/取消在派发前再次检查。权限撤销失败留 cancelled/原因，不换管理员继续执行。

```mermaid
sequenceDiagram
  participant UI as 客服端
  participant API as 消息 API
  participant DB as 数据库
  participant W as Worker
  participant P as Provider 内核
  UI->>API: 发送 + 幂等键
  API->>DB: 消息/额度/Outbox 同事务
  API-->>UI: 202 queued
  W->>DB: 领取并复核权限/状态
  W->>P: 发送授权业务消息
  P-->>W: accepted / rejected / unknown
  W->>DB: 持久化结果
  P->>API: 签名回调
  API->>DB: 验签后耐久 Inbox
  API-->>P: 接收确认
  W->>DB: 规范化回执/去重/Outbox
  UI->>API: 通知后重查或游标补拉
```

入站 tenant 由已验证连接映射，不信任 payload 租户字段。消息/回执外部 ID 有唯一约束；先到 read 后到 delivered 不回退。网络响应丢失标记 unknown，等待回执/查询/人工核对；没有供应商幂等保证不自动重发。

### WF04-B 入站图片与文档

F06.02B 的 image/document webhook 复用同一 Inbox 和会话序号，只额外创建
`message_attachments(pending_fetch)`，不把媒体字节写入 webhook payload、日志
或消息 DTO。独立 media worker 领取后按唯一 Message 的 tenant+connection 和
精确 external message ID 调用 Evolution 媒体读取；解码前后均执行 10 MiB
上限和声明/探测 MIME 校验。精确关联由请求体建立，响应 `mediaType` 必须与
消息 attachment 类型一致；不要求 provider 回显 message key。

成功字节写入私有 quarantine File 后进入 ClamAV，clean 才将 File/attachment
置 ready；感染置 rejected 并移除字节，扫描暂态失败只重扫已有 File。fetch 和
scan 分别有五次上限、租约和 generation；旧 generation 只能清理自己的存储
对象，不能覆盖/删除新结果，已删除 File 也不能被迟到扫描复活。

M `MessageView.attachment` 只返回安全元数据；字节由 60 秒同 member/M auth
session ticket 经 `/file-downloads/{ticket}` 读取，图片可 inline、文档下载。
通用 `/files` API 不暴露该 purpose；Contact 隐私擦除通过 `messages.file_id`
删除字节并撤销 ticket。音频、视频、贴纸、媒体外发和模板不在本流程。

回执先到 HTTP 结果：先耐久保存，能可信关联则 submitting 直接推进 delivered/read/failed；不能关联 message_id=null 等后续匹配，不能靠号码猜。晚到 accepted/timeout 只补 attempt 证据，不覆盖投递事实。明确未接受的限流 -> retry_wait -> 到期复核 -> queued，新 attempt 复用同意图；网络不确定不进入此路。租约丢失防旧 generation 再次派发，但不能丢弃其已经收到的可靠回执。

## WF05 联系人导入、同意与导出

对应 F10；API10；SM05。联系人内核可先单独创建/编辑并登记追加式同意；导入路径为选择手工/文件 -> 安全上传/扫描 -> 解析列和 E.164 -> 行错误/重复预览 -> 用户确认 -> 单次导入作业 -> 按租户唯一联系人 upsert -> 同意证明另行写入 -> 导出结果。

POST contact-imports 返回验证 Job 和 resource.import_id -> 轮询 Job -> GET ImportView 获取 ready/file_hash/mapping_hash/version -> confirm 原样回传两个服务器 hash 和 Import ETag -> 处理 Job。mapping 变动 ready -> validating，使旧确认无效；Job ETag 不能代替 Import ETag。任务结果使用 result_resource URL，不让前端猜 Job ID 等于 Import ID。

号码为合法格式不代表已有 WhatsApp 或当前活跃。导入重复联系人不能覆盖退订；同意需要来源/用途/版本/时间证据。重新订阅必须显式新事件，不让 CSV 的 `subscribed=true` 自动恢复。

F10-A 的当前决定按 tenant+contact+purpose 的 `occurred_at,id` 倒序取最新事件；乱序旧 grant 只保留历史，不覆盖较晚 withdraw。opt-out 追加 marketing withdraw；联系人 upsert、标签编辑和导入都不得清除 suppression。

导出执行时重验权限，输出脱敏/授权列并防公式注入；Job -> export -> file_id -> download-ticket -> 同 M/S 身份 GET downloads 流式网关。网关每次检查当前权限/会话/文件范围，不重定向对象存储 URL；另一租户即使复制 ticket URL 仍拒绝。文件已下载到用户设备的字节不可撤回，不作过度保证。

## WF06 营销活动

对应 F11；API11；SM06。draft 配置 -> validate 固定模板版本/受众/变量/政策 -> validation token 绑定配置 hash -> schedule 时验证 hash 未变化 -> 创建计划任务 -> 到时 scheduled 转 running -> 按收件人调用 WF04 -> 汇总回执。

validation Job.result_resource -> GET campaign validation 取得 validation_token/config_hash/expiry/campaign_version -> schedule 绑定这些值；tags 采用联系人标签字符串，不使用无定义 tag ID。authorized_by 固定为提交计划的成员；执行重新查询其当前权。实际模板内容与版本快照固定，不因上游/本地模板后来变化偷偷改变已审核内容。

每个发送步骤再次检查同意、tenant、连接、预算和暂停状态。暂停阻止新领取；已经 accepted 的消息不撤回。继续操作重新检查条件；取消使未领取项 cancelled/suppressed，保留已发记录。

外部 429 遵循 Retry-After，明确可重试失败有限次数，unknown 单独核对。活动任务完成不代表所有人收到；报告保留 accepted/delivered/read/failed/unknown 差异。

## WF07 网站客服、话术、翻译、关键字

对应 F07/F09；API07/API09；SM07/SM12。访客主动咨询 -> 限权访客身份 -> 网站消息入库 -> 客服收到通知 -> 接手通过 version CAS -> 同一对话只能一位主负责人 -> 回复入库 -> 访客拉取/通知。

话术插入编辑框，不自动发送。翻译提交原消息 ID+目标语言 -> 校验正文权限 -> 正规翻译适配器 -> 保存译文而不覆盖原文 -> 客服确认才发。失败展示可诊断状态并保留原文。

关键字从已保存且获授权的消息消费 -> 规则版本化匹配 -> message_id+rule_version 唯一命中 -> 通知。补扫仅重放授权保留范围中的本地消息，不读取别人的历史。Web 客服清空与审计/隐私删除分开。

## WF08 模板审核、安装、发布

对应 F12/F13/F14；API12/API13/API14；SM08/SM09。上传包 -> 文件扫描 -> manifest/schema/大小/路径校验 -> 审核内容和许可 -> approved 版本 -> 安装固定版本 -> 配置 -> 无副作用预览 -> 发布事务切换指针 -> 公开域访问。

P 上传目录素材进入 catalog_assets/platform_job_runs，不借租户 files；审核和租户安装分身份。M 保存 page_config -> GET domains 得 verified domain_id -> GET publication-slots 得 slot.version（初次 0）和 GET config ETag -> publish 同时校验 expected_config_version/expected_slot_version。唯一约束处理并发初次发布，旧版本被归档，返回 publication+slot 新版本。启停/回滚也以 slot CAS，不能以 Publication 自己的 ETag 代替位置版本。

发布位置由 tenant+domain+slug 唯一；同一位置只有一个当前快照。失败不替换旧发布；回滚新建发布记录引用已审核快照，不改历史。撤回模板或停用租户时使公开入口不可用。

内容互动依赖 DEC08；必须本站身份/审核/举报/删除，不能在本工作流偷偷加入 WhatsApp 消费者设备绑定。

## WF09 公开访问、在线与分析

对应 F15/F16；API14/API15/API16；SM10。根据已发布 slug 解析租户 -> 返回不含 secret 的公开 DTO -> 访客选择隐私 -> 必要客服会话可用；仅同意分析后生成第一方分析标识并上报允许字段。

首次 tab 调 visitor-sessions，后续同域同 publication 使用 HttpOnly 短时 resume Cookie 换取自己的 tab V；首次并发用同源协调，不能用 IP/指纹合并不支持 Cookie 的客户端。同意后另设 analytics Cookie 并绑定 anonymous_id，可在其有效保留窗口跨日复用；必要客服 session 本身不作跨天追踪标识。F07.01-B 冻结版改为 Bearer-only：`POST /public/visitor-sessions/resume` 轮换 token（无 Cookie、无 publication、无心跳），完整 Cookie/分析设计仍属 T09/T10。

心跳 20 秒一次仅更新 tab，所有有效 tab 超过 60 秒无心跳 session 才离线，不计 PV。每次页面加载/SPA 导航 POST visit-events，page_view_id/event_id 在重试中稳定；累计 engagement 按页面取 max，不能累计重传。撤回递增 consent_version、吊销分析 Cookie/关联标识并通知其他 tab，迟到旧版本事件拒绝。terminate 只关闭本站 session 与所有 tab，不能远控设备。

事件去重后 -> 聚合 worker -> 选定时区窗口、维度和权限 -> 指标 API -> 可钻取明细/异步导出。原始数据页仍需字段白名单和脱敏，不是未过滤 JSON 转储。

PV/UV 只在 granted 事件上计算；当前可计算窗口内 UV 使用 analytics_daily_visitors 的 DISTINCT anonymous_id；数据擦除或超期后不能用每日总数拼历史 UV。非同意访客咨询仍可用，但不展示分析画像；图中电池/网络等字段的简化见字段处理表。

## WF10 API key、额度和账单

对应 F08/F17；API08/API17；SM11。授权用户创建 key -> 随机 secret 一次返回 -> 库存 prefix+hash+scope+资源 -> 服务端请求核验 -> 业务规则 -> 额度原子预留 -> 结果推进使用/释放 -> 持久调用记录。

同 idempotency key+同请求 hash 返回原结果，不再计量；hash 不同 409。key 轮换有明确旧 key 撤销计划，不能永久双有效。沙箱测试只调用固定允许的测试动作，不接受任意 URL。

账单由 usage ledger+价格版本+币种生成；调整另写正负调整，不改原记录。套餐降级限制新增但不删超额历史；供应商账单与平台估算单独标识。

## WF11 配置、文件、任务和恢复

对应 F18/F19/F20/F21；API18/API19/API20/API21；SM12。配置提交 -> 按类型验证 -> secret 安全保存 -> 测试候选配置 -> version CAS 发布 -> 保留前版本 -> 审计。候选测试失败不影响现用配置；URL 防 SSRF，受控出口测试只能访问预批准目标。

文件 upload intent -> 私有 quarantine -> 扫描 -> ready -> 引用 -> 私有下载或经审核发布；正在引用时删除返回冲突，隐私删除需显式处理引用。公告发布有可见范围和到期；字典值被引用时停用不破坏历史。

配置 GET namespace head -> 写 key 生成 candidate_version/base_version -> Job validate -> GET revision 看到 passed -> activate If-Match 当前 head.version；另一个人先激活则 409，原版本仍有效。rollback 产生新候选并重测 secret 引用，不直接激活无效旧秘密。P 使用独立 G 配置 head/revision/job。

F19.01-A 的 branding 按 key 创建完整六字段快照候选；候选/验证/默认值/回滚都不改变
active 或 head version。验证使用本地完成的 `settings_validate` Job，Job succeeded
只表示执行完成，revision 保存 passed/failed。activation 锁 head，校验 If-Match、
passed 和 base version 后，在同一事务替换 active entries、切换 active revision 并
递增 head version；revision 列表按 `(created_at,id)` 有界分页。只有本期明确扩展的
`GET /settings/{namespace}/revisions` 是新增读取面。

作业租约/attempt/重试上限持久化。重试前重验资源版本和权限；恢复库/对象后核对账单、Outbox、发送 unknown，不能全部重新发送。恢复只涵盖企业平台业务数据，不实施他人账号凭据恢复。

Contact privacy export：approved `privacy_export` Job -> privacy worker 领取并复核 Contact/approver/lease -> 有界读取 Contact、identities、同意、会话、文本消息和关键词命中 -> 生成 private JSON File -> requester/approver 获取 60 秒同 M 会话 ticket -> GET/HEAD/Range 重验权限和到期 -> 24 小时后 retention 清理。报告超限 failed，不截断；erase、附件字节和备份处理仍走独立后续。

## WF12 沙箱商品与订单

对应 F22；API22；SM13。发布测试商品 -> 服务端读取价格/数量规则 -> 幂等创建订单及价格快照 -> 返回 expires_at -> 用户选择模拟方式 -> 服务器沙箱事件 -> 订单 CAS 转移 -> 结果页。

商品保留固定规格/商户/介绍/购买须知/配送区；GET demo-delivery-profiles 只提供虚构收件信息 -> POST order 传商品版本、数量、profile_id。服务端锁定价格/规格、运费最大值和地址快照，amount=subtotal+shipping；改价冲突必须用户重确认。公开请求拒绝真实地址/客户端金额，截图收货信息以虚构资料演示而非删除该 UI。

示例：商品单价 250 最小货币单位、数量 2、运费 80，则 subtotal=500、amount=580；商品后改价不变更原订单。相同 V 丢失 order_token 可通过 access-token 换新 token，不能延长 expires_at，也不能靠猜订单号恢复其他会话的订单。

所有域必须显式 sandbox；不存在真实支付接口或未经签名的公开“mark paid”。生产公开访问禁用模拟管理操作。修改客户端金额不能改变订单；过期/取消后的支付事件进入拒绝/审计，不继续成功。

## 故障处理共同规则

400/422 不自动重试，401 重新认证，403 不尝试其他身份绕过，409 重新读取版本/解决冲突，429 遵循延迟，5xx/网络结果先辨认是否已产生副作用。通知丢失可通过 REST 重查；页面刷新不能触发新的真实发送或发布。

## 0.4 控件链补充

- WF01：图形码签发绑定preauth -> 用户填写六字符 -> login单次消费 -> 校验密码 -> MFA。刷新只替换验证码，不清账号/密码；图形挑战失败不进入MFA。验证码不是外部账号登录码。
- WF05/WF06：下载固定列模板/手工名单 -> 逐行变量mapping -> 明确解决重复号码变量冲突 -> 确认hash -> 活动绑定source/fallback -> validate逐人快照 -> 预览C1/C2不同结果 -> schedule固定快照。缺值阻止计划，隐私擦除取消受影响未发任务，不能恢复旧变量发送。
- WF06：另存本地content-presets -> 可搜索下拉 -> 明确替换当前草稿 -> 选择实际approved模板 -> 匹配变量。预设保存/选择都无外发，模板审批仍独立；既有活动不随预设编辑改变。
- WF07：网站消息持久递增seq -> 读取展示 -> 当前主体POST read through_seq -> 原子max -> 返回其unread_count；后台页/隐藏历史/转交不标已读。关键词入库同事务取得hit_seq -> GET summary读取本人基准 -> only_new仅筛选 -> 显式捕获基准才更新。旧消息补扫的新hit不是旧命中，扫描水印只完整成功后推进。
- WF08：服务地区保存为说明metadata -> 任何来源访问均同样处理；需要访问限制必须另规格。我的配置未保存先确认保存 -> POST preview固定已保存版本 -> 返回公开内容的只读短时快照/二维码 -> PC手机查看 -> 撤销/过期；市场示例预览不是此配置内容。预览禁止正式分析/咨询/订单/发信。
- WF09：仅granted且采集类别批准时，可信入口IP标准解析 -> 即时掩码网段并丢主机位；客户端referrer按URL解析 -> 丢全部除origin外字段。列表/详情/导出用同白名单和权限；拒绝/撤回不留此画像，不用网段去重用户，不以来源字段做授权。
- WF11：brand_asset上传 -> 安全解析/离线转换SVG/ICO -> 派生PNG扫描 -> 候选品牌预览 -> namespace版本激活 -> 打开/复制active资源。任何转换失败保留旧active，原始SVG不直接提供给浏览器执行。

每个控件的失败/取消/重复点击与显示反馈见 CONTROL-ACCEPTANCE 的G01-G05及BC行，以上链路不能代替具体控件验收。
