# 验收标准与测试矩阵

### 2026-10-24 AC09.01–AC09.03 T06-A2F 关键词验收

F09.01–F09.03 已在独立 MySQL 8.4 验收库和真实 Chrome 中完成规则版本、双方文本命中、成员独立新增基准、24 小时有界扫描、后台 Job 与页面接入验收。

- 规则创建/编辑/停用具备 M 权限门、CSRF、创建幂等和 If-Match；phrase/mode 变化生成不可变规则版本，enabled-only 变化不新增规则版本。
- 入站和外发文本在消息事务内按当前启用规则生成命中；同规则版本+消息唯一。历史消息由 `keyword_scan` Job 按请求时规则版本快照补扫，worker 在每条消息事务内验证并续期 generation 对应租约，防止陈旧执行继续写命中。
- 每个成员独立 baseline，仅“从现在起看新增”显式推进；GET、筛选、刷新和自动刷新不推进。正文查询额外要求 `messages.read`，`%`/`_` 使用字面匹配。
- 浏览器实际验证：规则 v1 -> 扫描历史消息 -> 编辑 v2 -> 显式 baseline -> 新消息新增 -> 重复扫描不重复 -> 停用后不再命中。
- 验收中发现并修复扫描默认窗口丢失当前分钟最后 59 秒的问题，以及 rev14 downgrade 删除外键支撑索引的问题；两者复验通过。
- REV-015 独立复查补齐无效 PATCH 版本、服务器时间终点、24 小时积压分段、未来水位恢复和 500 行 keyset 分批；rev15 增加 `messages(tenant_id, occurred_at, id)` 索引。六项回归均经历 RED->GREEN，第四轮 `gpt-6-sol` 无可执行问题。

证据见[API09 本地验收](../delivery/API09-T06A2F-LOCAL-MANUAL-TEST.md)。

### 2026-10-19 AC03.03 当前 S 会话恢复维护回归

新增 GET /api/v1/support-auth/me：仅 S Cookie，逐次重验 S/grant/原 P 会话，响应严格为既有 SupportSessionView 六字段并设置 no-store。前端不再依赖浏览器存储恢复租户、动作与退出 ID；退出先取得服务器当前 S ID 和 CSRF。对应 F03.03/WF02/SM01/API03/T02，未扩展租户业务能力或身份权限。

- 真实 MySQL 8.4 独立库 wa_support_restore_regression_test：完整当前分支 pytest 494 passed，2 个既有弃用警告，310.91s；独立覆盖率门禁 line=96.62%、branch=90.14%，均超过 80%。人工验收账号所在库未被清表。
- 新增 test_support_me.py 8 条集成：Cookie-only 恢复、精确六键/no-store/无凭据输出、凭恢复 ID 退出自身、原 P 保留、grant 撤销或过期/P 撤销后 401、无 Cookie/其他 audience/垃圾 token 拒绝。
- API Client 22 passed、Admin 144 passed；两包 typecheck/lint、Admin build、Ruff 全通过，mypy 48 文件无错误。OpenAPI 锁定工件及 TS 类型再次生成哈希一致。
- Chrome 真实表单申请/批准/建立 S 后，清空 localStorage/sessionStorage，新开标签页读取服务端会话信息，无“缺少会话信息”；强制刷新和退出通过，退出后 P/M/S=200/200/401，再刷新无旧资源数据。结果 /tmp/wa-api03-browser-result.json，截图 /tmp/api03-support-session.png。
- 上述恢复子范围 pass；API03 整体仍 adapter-ready，移动视口、页面撤销入口和独立审批人跨浏览器交接没有由本次结果推定完成。

当前控件补全修订：0.4.0-draft。原AC01-AC22仍作业务验收组，新增的[控件台账](CONTROL-ACCEPTANCE.md)是最小执行单位；关联AC通过不代表所有BC控件通过。T02-P1 tenant-M、T02-P2 platform-P、T02-P3 组织·成员·授权、T02-P4 支持访问 S 面、T02-P5 密码重置·切换租户·会话管理、T02-P5b MFA step-up（DEC11 ②）各子范围已有 pass 记录（见下各运行记录），其余运行结果仍 not_run。

版本：0.3.0-draft。T01 骨架已验收；T02-P1 tenant-M 子范围已通过真实 MySQL/HTTP CI，T02-P2 已补 AC01.01 的 P 子范围与 AC01.02 平台 audience 隔离（见下 T02-P2 运行记录），T02-P3 已补 AC02/AC03 的组织·成员·角色·授权与 P 面租户子范围（见下 T02-P3 运行记录），T02-P4 已补 AC03.03 的 S 面支持访问只读与撤销（见下 T02-P4 运行记录），T02-P5 已补 AC01.01 的 password reset/switch-tenant/sessions 管理子范围（见下 T02-P5 运行记录；password reset 与 sessions 管理两项自 P1 起挂 not_run，随本相位转 pass），T02-P5b 已补 AC01.01 的 DEC11 ② MFA step-up 子范围（见下 T02-P5b 运行记录）；其余未批准/未实施范围仍为 `not_run`。纸面推演和离线测试见[FLOW-WALKTHROUGHS](FLOW-WALKTHROUGHS.md)及 WORK-LOG，不能替代范围外验收。

2026-11-03：F11.01-A 模板读取与 Campaign 草稿预检在独立集成分支完成
真实 Chrome/MySQL 验收，状态为 local accepted/connected。该结果只对应
AC11.01-A，不关闭完整 AC11.01 或 F11.02/F11.03；证据见
[F11.01-A 验收](../delivery/F11.01A-CAMPAIGN-VALIDATION-TEST.md)。

### T02-P1 运行记录（2026-09-21）

| 验收范围 | 环境 / 命令 | 实际证据 | 状态 |
| --- | --- | --- | --- |
| AC01.01 tenant-M 子范围 | GitHub Actions MySQL 8.4.11；migration roundtrip + `REQUIRE_MYSQL_TESTS=1 pytest` | 登录、非管理员直登、restricted、CSRF、退出后旧凭据失效、archived 拒绝、login_name 租户优先；包含在 122 passed | pass |
| AC01.02 tenant 子范围 | 同上 | enrollment URI 单次展示、capability hash-only、purpose 隔离、重放/过期/5次锁定、AES-GCM AAD、旧 key 读取/轮换/过期清理；包含在 122 passed | pass |
| P/platform、password reset、sessions 管理、P2-P5 | 不在 T02-P1 | 未运行，不由 P1 结果推断 | not_run |

门禁：line 94.76%、branch 82.32%，均达到 80%；health/version smoke 通过。原始日志摘要见 WORK-LOG。

### T02-P2 运行记录（2026-09-23）

| 验收范围 | 环境 / 命令 | 实际证据 | 状态 |
| --- | --- | --- | --- |
| AC01.01 platform-P 子范围 | GitHub Actions MySQL 8.4 服务容器；migration roundtrip + `REQUIRE_MYSQL_TESTS=1 pytest`；[run 35835149584](https://github.com/BiaogeAI002/whatapp/actions/runs/35835149584) | 空租户库（tenants=0）下 bootstrap → platform enrollment 绑定 → login 202 → mfa/verify 200 + `wa_platform_session` Cookie → me/csrf → logout 204 → 旧凭据回放 401；`platform_admin` 种子 5 项权限随会话下发；包含在 166 passed | pass |
| AC01.02 平台 audience 隔离子范围 | 同上 | tenant/platform 双向 purpose=login 挑战互换用于对方 mfa/verify 均 409 CHALLENGE_EXPIRED，拒绝不消费挑战（两行仍 pending）；`test_ac0102_audiences_never_interchange`；包含在 166 passed | pass |
| AC01.02 其余（绑定 URI 单次展示、purpose 隔离、重放/过期/5 次锁、AES-GCM、轮换） | 见 T02-P1 运行记录 | 由 P1 覆盖，不由 P2 结果替代或推断 | pass（P1 证据） |
| password reset、sessions 管理、P3-P5 | 不在 T02-P2 | 未运行 | not_run |

门禁：line 95.95%、branch 86.59%，均达到 80%；ruff/mypy、health/version smoke 通过；CI run conclusion=success（backend+frontend 双 job）。本地同口径复跑同为 166 passed / line 95.95% / branch 86.59%。原始日志摘要见 WORK-LOG。

### T02-P3 运行记录（2026-09-23）

| 验收范围 | 环境 / 命令 | 实际证据 | 状态 |
| --- | --- | --- | --- |
| AC02.01 租户/域名唯一与验证意图子范围 | GitHub Actions MySQL 8.4 服务容器；migration roundtrip（rev5 up→down→up）+ `REQUIRE_MYSQL_TESTS=1 pytest`；[run 35882747148](https://github.com/BiaogeAI002/whatapp/actions/runs/35882747148) | P 创建同 code 租户 409 固定文案且零部分写入（memberships/organizations=0）；域名 host 全局唯一 409；域名创建/verify 只登记意图——verified_at/enabled 恒不生效、verify 只落 pending+attempt=0 意图行（不触网不假成功）、明文 TXT 目标值仅 201 一次库存 sha256；M `GET /domains` 脱敏读回同一未验证域名；`test_ac0201_tenant_code_conflict_domain_intent_and_m_visibility`，包含在 321 passed | pass |
| AC02.02 组织树/跨租户/邀请一次性子范围 | 同上 | 建树 root→child→grandchild + 环移动 409 且无部分变更（树/version 原样）+ O2 单根兜底 409 + 跨租户父/组织关联 404；SM02 全迁移（invited→active 仅 accept 指路 409、active⇄disabled、*→removed、removed 终态 409）；邀请全流程：发放 202 Job→accept 新用户 201 active+argon2 设密+角色同事务→重放 409→过期 410→跨租户角色 422 零插入→已存在 user 携密 422 / 缺归属证明 401 / 错误证明 401 / 正确证明 201 且密码哈希逐字节不变；`test_ac0202_*` ×3 + `test_sm02_transitions_and_authz_version_invalidation`，包含在 321 passed | pass |
| AC03.01 授权/掉线子范围 | 同上 | 授权天花板三处（角色创建、角色修改、成员改权、邀请发放）403 FORBIDDEN details 逐码且零写入、窗内放行 201/200/202；改权即掉线：status/role_ids 变更后旧会话 `/auth/me` 401（仅改名对照组 200 钉住 token 切换有效）；零权成员 PATCH 自己 role_ids 403（自提权链回归 HIGH-1）+ 菜单可见 ≠ API 授权（无码菜单 200、`GET /members` 403）；`test_ac0301_*` ×2 + 掉线写侧用例，包含在 321 passed | pass |
| AC03.02 授权面子范围（O9 resource-grants） | 同上 | 越租户 subject/resource 双侧与跨租户 DELETE 统一 404 且零落库；同租户 201→DELETE 204→重复 DELETE 404；`test_ac0302_resource_grants_cross_tenant_rejected_404`，包含在 321 passed | pass |
| AC02.01-H1CA | 域名 verify 重复/并发、TXT matched/unmatched、DNS timeout、五次耗尽、generation/domain version 变化 | active 域版本只产生一个 Platform Job；精确 TXT token 成功才启用域；失败/超时/耗尽保持未验证；旧 generation/版本零写；页面无 mutation controls | local pass |
| AC02.01 P 面租户 CRUD + M/P 凭据互斥 + 真实 Job 读取 | 同上 | P 租户 201 Location/ETag → GET 200 → 缺 If-Match 428 → 白名单外 422 → CAS 200（v2）→ 陈旧 409 VERSION_CONFLICT；M Cookie 打 P 与 P Cookie 打 M 双 401（`AUTH_REQUIRED`）；`GET /jobs/{id}` 与发放响应同形相等、ETag、resource.url 真实可读、域名 verify 作业 url=null 如实形状；`test_p_tenant_crud_and_m_p_credential_mutual_exclusion` + 邀请用例内 Job 断言，包含在 321 passed | pass |
| AC02.03 停用/到期后队列停发；AC03.02 完整（套餐禁用交集、父子消息授权）；AC03.03 S 面只读与撤销 | 不在 T02-P3（消息/套餐/S 支持面属 T04/T11/P4-P5） | 未运行，不由 P3 结果推断 | not_run |

门禁：line 96.78%、branch 89.63%，均达到 80%；ruff/mypy 干净、`alembic check` 对单 head `e8c94ded1db7` 零漂移、契约工件双跑幂等（lock 重导 + TS 生成后 `git diff --exit-code` 0）、health/version smoke 通过；CI run conclusion=success（backend+frontend 双 job）。本地同口径复跑同为 321 passed / line 96.78% / branch 89.63%。原始日志摘要见 WORK-LOG。

### T02-P4 运行记录（2026-09-23）

| 验收范围 | 环境 / 命令 | 实际证据 | 状态 |
| --- | --- | --- | --- |
| AC03.03 S 面只读与撤销（支持访问全链路子范围） | GitHub Actions MySQL 8.4 服务容器；migration roundtrip（至 rev6 `9aa6e72e7174` up→down→up）+ `REQUIRE_MYSQL_TESTS=1 pytest`；[run 35967428891](https://github.com/BiaogeAI002/whatapp/actions/runs/35967428891) | `test_ac0303_*` ×6，包含在 383 passed：①全链路——P 申请 201 pending（批准前伪造 grant 换会话 404、零支持身份）→ M 待办可见 → 同事批准（动作丢 `messages.read`+范围只留 org_in 双子集收窄、If-Match v1→v2、落库 grant.support_user_id=申请 P）→ P 换 S 201+独立 `wa_support_session`（落库三重绑定 grant/platform_session/sha256 token、换会话前后 membership 计数不变=不造假 M）→ S 读 `/support/members`+`/support/organizations`（resource_scope 行级过滤：范围外/无组织成员与子组织不出现；脱敏键集精确、联系方式类与 version 零出网）→ 退出 204 后手动塞回 Cookie 读仍 401（服务端吊销）；②grant 撤销→再换会话 403 且既有 S 会话读 401+DB `expired`、过期 grant 同口径 403 零签发、P 会话撤销后 S 读同 kill（三重绑定第二腿）；③自批 403 零写入、越子集 422 details 逐码（allowed_actions/resource_scope 各一）且申请仍 pending v1 零 grant；④未注册动作 403 双层（注册表撤条目 403"只读能力未开放"+未挂载路径 404）+ 会话动作缺失 403"当前授权范围不含该操作"；⑤S 写拒绝——读路径 POST 405、S Cookie 打业务写端点 401 且组织零新增；⑥M/P/S 三 Cookie 3×3 矩阵：本面 200、异面全 401 AUTH_REQUIRED；⑦他人 grant 借换 403（与撤销同文案不可枚举）+ 本人正对照 201 | pass |
| AC03.03 下载面（download/socket ticket 校验同 S、保留平台真实身份） | 不在 T02-P4（票证本体属 T12 拟建，API20/21） | 未运行，不由 P4 结果推断 | not_run |
| AC02.03 停用/到期后队列停发；AC03.02 完整（套餐禁用交集、父子消息授权）；P5；AC01.03 | 不在 T02-P4（消息/套餐属 T04/T11，密码重置/切换租户/会话列表属 P5） | 未运行 | not_run |

门禁：line 97.24%、branch 91.12%，均达到 80%；ruff/mypy 干净（44 source files）、`alembic check` 对单 head `9aa6e72e7174` 零漂移、契约工件双跑幂等（lock 重导 ×2 + TS 生成后 `git diff --exit-code` 0）、health/version smoke 200 通过；CI run conclusion=success（backend+frontend 双 job）。本地同口径复跑同为 383 passed / line 97.24% / branch 91.12%。原始日志摘要见 WORK-LOG。

### T02-P5 运行记录（2026-09-24）

| 验收范围 | 环境 / 命令 | 实际证据 | 状态 |
| --- | --- | --- | --- |
| AC01.01 password reset 子范围 | GitHub Actions MySQL 8.4 服务容器；migration roundtrip（至 rev6 `9aa6e72e7174` up→down→up）+ `REQUIRE_MYSQL_TESTS=1 pytest`；[run 35998049328](https://github.com/BiaogeAI002/whatapp/actions/runs/35998049328) | `test_ac0101_password_reset_revokes_cross_tenant_m_p_and_s_sessions` + `test_password_reset.py`（7 用例），包含在 419 passed：防枚举命中/未命中 canonical 剥 trace_id 逐字节同形且响应体不含明文 token、TTL 候选 30 分钟按列值生效、L3 重放 409 STATE_CONFLICT/过期 410 TOKEN_EXPIRED（不被消费）/未知 404 分型、confirm argon2 轮换后同一自然人跨租户两条 M 会话与 P 会话全数落库 revoked、S 会话读侧惰性置 expired（P4 三重绑定第二腿连带）、三面旧 Cookie `/auth/me`、`/platform-auth/me`、S 读全部 401、O 面最小节流同身份 5 次后 429 RATE_LIMITED+Retry-After 且命中/未命中 429 错误体同形（记账 2） | pass |
| AC01.01 switch-tenant 子范围 | 同上 | `test_ac0101_switch_tenant_*` ×2 + `test_switch_tenant.py`，包含在 419 passed：五分支（租户不存在/未加入/invited/disabled/removed）统一 403 FORBIDDEN canonical 同形、archived 目标 403 TENANT_DISABLED、active 目标 200 换上下文（新 Cookie 下发、原会话落库 revoked、旧 Cookie 401、`/auth/me` 已是目标租户上下文）、suspended 目标持管理码 200 且 access_mode=restricted 权限裁剪至 `{tenant.read, domains.read}`、受限源会话切往 suspended 非管理员目标 403 拒绝零写入（评审 HIGH-1 回归）且目标内补管理码后合法降级 200 restricted | pass |
| AC01.01 sessions 管理子范围 | 同上 | `test_ac0101_sessions_list_whitelist_and_revoke_five_states` + `test_session_admin.py`，包含在 419 passed：列表页信封四键白名单（id/status/expires_at/last_seen_at）、token 明文与 token_hash 出网缺席、他人与跨租户行不出现；撤销五态——本人 204 落库 revoked 且该 Cookie 401、授权管理员（`members.update`）撤他人 204 且被撤 Cookie 401、无权 403 零写入、越租户与未知目标 404 canonical 同形、重复撤销两型（管理员重撤他人 401 SESSION_REVOKED；**撤己当前后重复 DELETE → 401 AUTH_REQUIRED 分型显式断言**，评审 LOW-3/记账 14） | pass |
| AC01.03、AC02.03 停用/到期后队列停发、套餐禁用交集、T03+ | 不在 T02-P5（短信/OAuth 属 DEC07、消息/套餐属 T04/T11、业务域待 T03+） | 未运行 | not_run |

门禁：line 97.40%、branch 91.71%，均达到 80%；ruff/mypy 干净（46 source files）、`alembic check` 对单 head `9aa6e72e7174` 零漂移、契约工件双跑幂等（lock 重导 ×2 + TS 生成后 `git diff --exit-code` 0）、health/version smoke 通过；CI run conclusion=success（backend+frontend 双 job）。本地同口径复跑同为 419 passed / line 97.40% / branch 91.71%。原始日志摘要见 WORK-LOG。

### T02-P5b 运行记录（2026-09-27）

| 验收范围 | 环境 / 命令 | 实际证据 | 状态 |
| --- | --- | --- | --- |
| AC01.01 DEC11 ② MFA step-up 子范围（切管理员上下文二次验证） | GitHub Actions MySQL 8.4 服务容器；migration roundtrip（至 rev7 `1d2c12068b6a` up→down→up）+ `REQUIRE_MYSQL_TESTS=1 pytest`；[run 36310989590](https://github.com/BiaogeAI002/whatapp/actions/runs/36310989590) | `test_mfa_step_up.py`（17 用例）+ `test_mfa_step_up_acceptance.py`（6 用例），包含在 442 passed：①列规格——`auth_sessions.mfa_verified` 非空、无 DB 默认、INSERT 显式 0/1 回读（rev7）；②登录赋值——管理员 MFA 登录 1、非管理员直登 0（落库断言）；③主链——未 step-up 切管理员目标 403 唯一固定文案（active/suspended 两目标剥 trace_id 逐字节同形、文案含 step-up 指路）→ step-up 204 且当前会话行置 1 → 再切 200（`/auth/me` 已是目标上下文、新会话继承标记、旧会话 revoked）；④旁路——非管理员目标 0 标记照常 200、管理员直登会话（P1 必 MFA）免 step-up；⑤拒绝面——错码 5 次后 429 RATE_LIMITED+Retry-After、无 MFA 绑定 403 指路绑定且不消耗节流预算（闸文案不因无绑定松动）；⑥L5 补强——节流预算按 user_id 计数，同账号换会话不重置猜测预算（第二会话首试即 429）；⑦并发与作用域——撤销/并发改写 401 分型、CAS 落空回滚、step-up 只升当前会话行不跨会话传播 | pass |
| AC01.01 其余子范围（password reset、switch 非管理员分支、sessions 管理） | 见 T02-P5 运行记录 | 由 P5 覆盖，不由 P5b 结果替代或推断 | pass（P5 证据） |
| AC01.03、AC02.03 停用/到期后队列停发、套餐禁用交集、T03+ | 不在 T02-P5b（短信/OAuth 属 DEC07、消息/套餐属 T04/T11、业务域待 T03+） | 未运行 | not_run |

门禁：line 97.44%、branch 91.87%，均达到 80%；ruff/mypy 干净（46 source files）、`alembic check` 对单 head `1d2c12068b6a` 零漂移、契约工件双跑幂等（lock 重导 ×2 + TS 生成后 `git diff --exit-code` 0）、health/version smoke 通过；CI run conclusion=success（backend+frontend 双 job）。本地同口径复跑同为 442 passed / line 97.44% / branch 91.87%。原始日志摘要见 WORK-LOG。

每个 `ACxx.yy` 对应 `Fxx.yy`；AC 组与 API 组、数据实体和工作包由 traceability.json 关联。下列是可观察验收条件，后续任务必须转为自动化测试与必要的真实授权联调。

## 1. 通用测试条件

建立独立测试租户 A/B、A 的父/子代理组织、受限客服、管理员、只读财务、受限 API key、访客 V1/V2；数据完全虚构，不能用截图号码/地址/密钥。核心库测试用生产同类数据库，不用 SQLite 替代事务/并发约束。

每个用例至少验证：状态码/错误码、持久数据、事件/任务副作用、前端结果、审计和无敏感泄露。外部依赖 mock 用于可重复异常；真实供应商结果独立报告，禁止把 mock 通过称为平台接入成功。

## 2. 功能验收

| 编号 | Given / When | Then（包括失败和边界） |
| --- | --- | --- |
| AC01.01 | 有效 A 成员登录/退出；无租户存在时已初始化 P 登录；M Cookie 请求 P API | 各自正确工作区/会话表；P 不依赖租户；M 不能提权，退出旧凭据失效；受限租户管理员仅允许清单 |
| AC01.02 | 未绑 MFA 管理员以 tenant enrollment challenge 完成本应用绑定；重复 start；绑定后走 MFA 登录；挑战重放、过期、5 次错误、MFA key rotation | enrollment/login audience 与 purpose 不可互换；URI 只通过首次 challenge 返回，重复 start 409；DB 只存 AES-GCM envelope（用户 AAD=user_id，pending AAD=内部 auth_challenges.id；API capability 只存 hash）；第 5 次失败锁定并清 pending secret，过期挑战访问/轮换任务清密文；新旧 key 并存轮换后用户与有效 pending envelopes 可读，新记录使用 active key，remaining 未归零时轮换命令非零退出；pending challenge 不访问业务 |
| AC01.03 | 未配置短信/OAuth 与已配置测试渠道分别登录 | 未配置明确不可用，不能显示假成功；回调/state 错误拒绝；秘密不出前端 |
| AC02.01 | P 创建同 code/域名的两个租户；访问未验证域名 | 唯一冲突明确，不生成部分成员/套餐；未验证域名不能承载公开发布 |
| AC02.02 | A 管理员把组织父节点改为自身后代，或成员放入 B 组织 | 拒绝循环/跨租户关联；无部分变更；合法邀请只生效一次 |
| AC02.03 | 代理停用/租户到期后运行已排队任务 | 新动作被拒绝，后台也不继续发信；允许的财务/解除授权通道仍按权限可用 |
| AC03.01 | UI 隐藏角色操作但直接调用 API；撤销权限后重放旧请求 | 服务器拒绝；旧会话/缓存不继续授权；只改菜单不等于赋予 API 权限 |
| AC03.02 | 成员角色允许、套餐禁用；父代理未获子代理消息授权 | 交集拒绝；不能仅凭父子层级读取正文或导出 |
| AC03.03 | P 未获 grant、获批换 S、P 会话/租户 grant 到期；S 试图写消息 | 未批准/过期拒绝，S 仅明确资源只读；不创建假的 M；下载也校验同 S，操作保留平台真实身份 |
| AC04.01 | 给定固定 A/B 数据，A 打开工作台和钻取明细 | KPI 与同一授权范围明细一致，不含 B；零分母为无数据 |
| AC04.02 | 供应商能力为 unverified 的产品卡片被点击 | 不当作已开通，不生成无能力的真实操作；快捷导航符合当前权限 |
| AC04.03 | 统计接口部分失败/全失败/筛选无结果 | 展示对应状态和重试，不能用固定数字或零覆盖失败 |
| AC05.01 | 自有账号经内核 provider（Evolution 首发）扫码接入成功、二维码过期、重复/乱序事件、已撤销 | 正确状态和可信绑定；过期二维码刷新但不重复创建意图；重复/错误实例事件拒绝且不回退状态；不提供面向他人账号的配对/恢复接口；扫码收发/撤销真实联调另存证 |
| AC05.02 | 代理筛选已分配连接后猜 B 连接 ID；归档有消息连接 | 只看到授权资源；越权 404/403；归档不级联删除消息/费用 |
| AC05.03 | 上游断开/恢复/返回不支持能力 | active/degraded 等状态真实，秘密不回显；不支持明确拒绝，不伪造空成功 |
| AC05.03A | 打开连接详情、三种能力、事件 cursor、健康检查 running→succeeded 和 failed 终态 | 能力原值/说明真实；事件 20+5 分页无伪总数；202 不显示 healthy；Job succeeded 但 provider degraded 时页面显示异常 |
| AC06.01 | 首次联系人无会话时两次并发 ensure；两名客服独立读消息 | 一个私聊线程，外部 ID 初始 null，建线程不打开服务窗口；已读按成员，未授权联系人拒绝 |
| AC06.02 | 营销意图入队后重启/退订；限流、回执先到、迟到 accepted/timeout、重复 10 次及失租约 | purpose/basis/initiator 从库恢复并重新查权；退订取消。明确未接受才 retry_wait，保持同意图；早到事件可持久待匹配/直接合并；read 不回退，unknown 不自动重发；客户端自称 service 无依据拒绝 |
| AC06.02A | M 成员选择同会话真实 inbound 消息，发送纯文本 service 回复；重放同一 client_message_id、重启 worker；随后收到 delivery/read 回执；再模拟明确拒绝与响应丢失 | 首次 202 queued，同 ID+hash 不重复 provider 调用/额度；worker 重验当前权限/依据/连接；明确接受后 accepted→delivered→read，late delivered/failure 不回退；明确 4xx 为 failed 并释放尚未使用额度；超时/5xx 为 unknown、reservation=reconciliation_required，后续 worker 不再重发 |
| AC06.02B | M-only 私聊收到可信 image/document webhook；worker 按同 tenant+connection 精确 provider message ID 拉取；图片/文档经过 10 MiB 限制、MIME、ClamAV 和私有 quarantine；attachment 覆盖 pending/fetching/retrying/scanning/ready/rejected/failed；K 读取消息；通用 File API 请求该 File；跨租户/撤权/票据重放 | Message 保留顺序与 caption，attachment 不暴露 provider URL/mediaKey/缩略图；ready 后 M 同会话可 inline 图片或下载文档，扫描/失败/拒绝/非 ready 明确不可下载且通用 File 入口统一 404；重放不重复 provider 调用，超时/5xx 有界重试，感染删除字节；K 不返回 caption/file_id/attachment；真实 Evolution/Chrome 未跑前只记 local accepted |
| AC06.02C | F06.02C：M 成员在会话内选择本连接 `approval=approved` 模板，带精确 `locale` 与变量发送 `kind="template"`；`service` 取同 tenant+conversation+connection 的可信入站，窗口 N 小时可配置（默认 24h、到期带 UTC 偏移，本地假设）；`marketing` 取联系人 `channel="whatsapp"` 当前已生效的最新 grant，不绑连接、不虚构 grant TTL；覆盖重放、重启、撤权、已生效撤回/擦除、未来撤回边界、模板撤审/换版、变量非法、能力 `unsupported`/`unverified`、超时/5xx、提交后租约丢失；不建额度预留；真实 provider 不参与 | 首建与同意图重放均 `202`，同 `client_message_id` 不重复外发；模板同租户+同连接、`approved`、非空外部标识、精确 locale、受控 `send_v1` 与变量精确匹配（32 键/键 1–80/值 ≤1024/JSON ≤16KiB）；已生效撤回/擦除 → `409 STATE_CONFLICT`；当前 grant 不存在/不匹配/已失效 → `409 CONSENT_MISSING`（不假装 grant 有 provider 侧过期时间）；`send_template` 独立三态，`unverified`/`unsupported` → `409 PROVIDER_CAPABILITY_UNSUPPORTED` 且不外发、不降级 text/media；worker 终态：前置条件不满足 → `cancelled` + 具体 `error_code`，模板自身问题 → `failed`，超时/5xx/无可信 ID/**提交后**租约丢失 → `unknown` 且不再被领取、不重发；`MessageView` 只回模板 id/version/locale，不回变量值；模板发送 **0 条 `QuotaReservation`**；K/访客不可见不可用；四个已修边界（可配置窗口+UTC、同连接入站、最新已生效 grant、写入口提前窗口）由 QA `8a7dea3` 四件套验证（含 HTTP 擦除补测 2/2）；真实 provider、DEC09 记账、全量门禁、远端 CI、历史 OCR 挂账为范围外/`not_run`（上面**已验各项**的证据为 `/home/biaogeai002/qa-evidence/p4-8a7dea3-2bFo3m9N/report.md`——**本机私有证据，仓库内不可复核**；前面列为 `not_run` 的那几项**没有任何证据**，不得因为该路径存在就当成已验） |
| AC06.03 | 请求尚未验证的群组/历史全量/在线资料 | 返回 unsupported/unverified 的明确原因；只有真实联调证明才标 supported |
| AC07.01 | 两位客服CAS接手；V2猜V1对话；A读取seq2后seq3同时到达 | 一人接手；越权拒绝；A未读保留seq3，B原未读不变；后台刷新/hide/close不标read；visitor游标另算；BC020-BC026逐实例执行 |
| AC07.01A | F07.01-A：两名 M 客服对待接手会话 claim；A 显式已读并 hide；A 发送与转交；B 登录同一会话；B 等待/解决/关闭 | 陈旧 claim 409；A 接手不自动已读；A read=1/hide=1 仅影响 A，A 仅见后续 seq2；B 初始未读 1 且仍见 seq1；消息 client ID 重放不增 seq；状态按 assigned→waiting→resolved→closed；公开 V 端不在本 AC |
| AC07.01B | F07.01-B 公开访客最小闭环：匿名签发 32B Bearer V；首条咨询建会话（201）/复用（200）/已关闭则新建并带 `previous_conversation_id`；访客发消息、按 seq 读游标；客服侧现有列表+claim 即转人工 | 缺 tenant/slug 启动失败；开关默认关闭时六端点固定 404 且零写入；库里只存 SHA-256、resume 轮换后旧 token 401；`(visitor_session, client_message_id)` 幂等，重放 200、同键异正文 409、并发同键只一行；跨 session/不存在/非法 UUID 一律同形 404 且无 403；不写内部 messages/conversations/contacts/quota、provider 零调用；`/public` 所有响应含 `Cache-Control: private, no-store`；错站点先于 body 校验；AC07.01 全域、邀请、转人工独立端点与 bot/AI 不在本子集 |
| AC07.02 | 使用话术插入、编辑、禁用、跨组织访问 | 插入不自动发送；替换非空草稿需确认；停用不可再次使用；范围外不可读取。T06-A1 已通过 API 测试、真实浏览器和消息数不变证据 |
| AC07.03 | 翻译超时/错误或成功后未人工确认 | 原文不丢、不自动外发；成功译文待确认；日志无供应商密钥 |
| AC08.01 | 创建/重放创建/撤销/过期/scope 越权 key | secret 仅一次返回；重放只元数据；撤销和过期立即拒绝，不能重新读取 secret |
| AC08.01A | T05-A：M 管理员创建/轮换/撤销 key；同键同内容重放、并发重试与不同内容冲突；K 读取 scope 内连接 | 创建/轮换 secret 一次且 no-store；并发同键只产生一个 key/一次轮换；列表无 secret/hash；resource_scope 在 SQL 分页前过滤；M/K 歧义、写路由K、未知/撤销/过期统一 401；有效 K 请求含未处理 500 均写最小 api_requests |
| AC08.02A | T05-B：有效 K 请求产生真实明细；M 按时间/key/actor/route/status 查询并按 actor/route 查看观测分组；执行 DEC05 清理 | 明细模板化且租户隔离；`api_requests.read` 可见租户内内部 UUID/trace；usage-only 只允许 route 聚合，身份维度 403；默认24h、最长90天，cursor绑定筛选；secret/header/query/body 不进响应；90 天边界保留，更旧记录按 `(created_at,id)` 有界批次清理且重放收敛；只做观测，不声明计费/额度 |
| AC08.01K | T05-C：messages-only、connections-only 和组合 scope；K 读取授权连接内会话/消息 | messages-only 只读4个会话/消息 GET，connections-only仍403；范围外404，未读筛选403；K写/reply-bases401；视图无成员未读/负责人字段；`q`仅匹配联系人显示名，手机号/外部JID不能枚举；撤销/过期立即失效，M行为不变 |
| AC08.02 | 固定请求中有成功/失败/重放和健康探针 | 指标按批准口径，重复意图不重复计量；key/响应秘密不在日志 |
| AC08.03 | 沙箱工具传入任意 URL/真实收件人或未配置场景 | 拒绝未定义字段/场景；Demo 不包含 secret；无副作用测试清理可追踪 |
| AC09.01 | 创建相同词不同模式、修改规则、停用后新消息到达 | 校验词长/模式，变更递增版本；停用规则不产生新命中 |
| AC09.02 | 同消息重放；基准seq10后新hit11/12；普通刷新与开关only_new | 一次命中；新增为11/12，GET不推进基准；显式重设基准才归零；旧消息补扫生成新hit算新增；其他成员基准不变；模糊ID/内容筛选分别生效 |
| AC09.03 | 扫描失败、并发重复范围、自动刷新、超保留范围 | last_scan展示真实失败而非成功；失败不推进扫描水印；同范围在途复用；10/30/60秒自动只GET，后台标签暂停，不生成无限Job |
| AC10.01A | F10-A：创建、搜索、标签筛选、CAS 编辑联系人；登记 marketing grant/withdraw/opt-out；双成员访问 | 号码规范化 E.164，重放不覆盖既有联系人；默认遮罩，只有 PII 权限见完整号码；标签与联系人 CAS 生效；同意历史只追加，乱序旧 grant 不覆盖较晚 withdraw；opt-out 立即抑制；只读成员无写入口；不出现导入、公开订阅或营销发送入口 |
| AC10.01B | F10.01-A：手工号码列表/结构化行；坏号码、完全重复、变量冲突；冲突选择后重新校验并确认 | 1,000 行上限；校验不创建联系人；缺 import 权拒绝；跨租户 404；默认遮罩、PII 权限见完整号码；旧 hash/If-Match 409；确认复用既有联系人且不覆盖名称/标签/同意/suppression；重复确认和 worker 重试不重复创建 |
| AC10.01 | 导入姓名/自定义变量、同号码不同值、修改映射、旧hash确认 | 变量逐行保存且需明确冲突行选择；无选择禁止确认；新hash包含映射/行选择，旧版本409；纯手工和Excel同规则；不覆盖营销同意 |
| AC10.02 | 导入已退订联系人，再用 CSV 宣称 subscribed；陌生人提交他人手机号订阅 | 不覆盖退订；无可信来源/号码归属证明不授予营销资格 |
| AC10.03 | 导出含公式前缀；同 URL 被 B/匿名使用；A 撤权后新 Range 请求 | CSV/Excel 转义；export 返回 file_id，ticket 网关同 A 会话才可读；B/匿名拒绝；撤权后拒绝，不发生对象存储 302；不承诺撤回已收到字节 |
| AC11.01 | C1=Alice、C2=Bob、C3姓名空；选择recipient绑定；另存本地预设后复用 | 分别渲染Alice/Bob，无fallback时C3阻止schedule；显式fallback才可继续；预览不发送，计划后变量快照不随改联系人变化；预设provider_approved=false，不能绕上游审批；变更旧validation失效 |
| AC11.01-A | approved/rejected 模板并存；Evolution `templates=unsupported`；独立模板页读取并显示真实审批/语言/版本/变量；Campaign 选择 tags/contact_ids/completed Import，C3缺姓名变量，C4无 marketing grant；点击预检后读取 Job 终态、result_resource 与脱敏收件人预览；创建无媒体预设 v1、绑定 Campaign、升 v2 并归档后重开旧 Campaign | 只允许 approved、同租户、同连接模板；同步返回 `PROVIDER_CAPABILITY_UNSUPPORTED` 失败 Job且不伪造审批；独立模板页无发送/排期控件，detail 跨租户 404，非法 approval 422，同幂等键并发用于不同连接稳定 409 且只落一个 Job；三类受众 AND、tags 内 OR、Import 仅 selected；最新 WhatsApp marketing grant 才可计入 eligible，撤回/显式 suppression 计入 suppressed，联系人 suppression 聚合字段陈旧时仍以最新 withdraw 为准，无 grant 产生 `CONSENT_MISSING`；`eligible/suppressed/VARIABLE_MISSING` 如实展示；预览只读当前未过期且 hash 未失效的 validation，返回脱敏号码、固定变量、原因和 snapshot_hash，不发送/调用 provider；预设 `provider_approved=false`，编辑递增版本、归档不物理删除、旧 Campaign 保留固定 v1 正文快照，媒体字段 422；跨租户 Campaign/预览/预设不可见。仅 F11.01-A provider-independent 子集 local accepted，不关闭完整 AC11.01，schedule/send/report/media 均未执行 |

AC11.01 本批 provider-independent 子集已实现并完成真实 Chrome/MySQL 验收：
收件人预览只读当前未过期 validation 物化结果，要求
`campaigns.read + contacts.read + messages.read`，返回脱敏收件人、固定
变量、缺失原因与 snapshot_hash，绝不发送或调用 provider；本地预设支持
无媒体 create/list/get/version edit/archive，`provider_approved=false`，
Campaign 选择固定 version 并保存 content snapshot。带媒体预设、
schedule/send/quota/report 仍不属于该子集。
| AC11.01B | F11.01-B 活动发送链路：已确认真实入站回复的收件人入队、worker 领取与租约围栏、provider 明确接受/拒绝/超时三态、取消收口、resume 未来闸 | 领取只用 job_runs 依据、无 HAS_OF 子查询；每 client_id 只一行；明确 4xx 记 failed 并释放额度，超时/5xx 记 unknown 不再重发；取消以 CAS 置 cancelled，租约到期被清扫；resume 未到期 messages=0、到期后才发送；真实 provider 发送 smoke `not_run` |
| AC11.01B-A | F11.01-B 验证期营销同意的生效时点：未来 grant、等号边界、撤回转未来 grant | validation 期「最新 whatsapp+marketing 同意」与 `campaign_basis_decision()` 同口径：`channel=whatsapp`、`purpose=marketing`、`occurred_at<=now`（含等号，`now` 在 validation 执行时单次取值）、按 `(occurred_at,id)` 倒序最新一条必须 `action=grant`。未来 `occurred_at` 的 grant 不计入：只有未来 grant 的联系人不得进 eligible（`CONSENT_MISSING`/pending）；`withdraw@t0` + `grant@t1>now` 在验证期即计 suppressed（不靠派发兜底）；`occurred_at==now` 的 grant 计入。只改 validation；`campaign_basis_decision()`/派发、API 形状、锁/手写件/`schema.d.ts`、迁移均不变。必红（至少两条真红）：未来 grant 仍算 eligible；把 `occurred_at<=now` 改成 `<now` 后 `occurred_at==now` 的 grant 不再计入（需可替换时点，如模块级 `_now()` 用 monkeypatch 冻结）；撤回转未来 grant 场景验证期仍 eligible。QA2 既有 `test_future_grant_is_not_effective_so_latest_withdraw_wins` 的旧期望（validation_eligible=True）随本片改为 suppressed |
| AC11.01C | F11.01-C 活动媒体：带媒体内容预设创建/编辑/快照；活动排期按 `send_media` 三态拒绝；派发物化 `kind="media"` 消息并走既有 sendMedia | 预设 `media_file_id` 只接受同租户 `message_attachment`+`ready` 文件（跨租户/不存在 404、未就绪 409 `MEDIA_FILE_NOT_READY`、类型/大小 422）；带媒体时 body 1–1024、预设变量是模板变量子集；快照 `media_file_id` 恒返键且不可变；`send_media=unverified/unsupported` 时 schedule 409 `PROVIDER_CAPABILITY_UNSUPPORTED` 零写入；媒体消息 `kind=media`、caption 按逐人变量渲染、模板字段 null，`client_message_id` 确定性且 `message_id` 只写一次；能力/文件中途失效时派发 pause+retrying（`CAMPAIGN_MEDIA_*`）或 worker failed（`provider_capability_unsupported`/`media_file_unavailable`），绝不降级 text/template、不假标 accepted；DTO 不含完整号码/媒体 URL/mediaKey；真实 provider sendMedia smoke `not_run` |
| AC11.02 | 活动运行时暂停/客户退订/取消/worker 重启 | 下一领取前生效；已 accepted 不假撤回；重启不重复已确认发送 |
| AC11.02A | F11.02 活动暂停/恢复/取消的前端接线：三按钮按 `messages.send` 权限回收、`scheduled_at` 按浏览器本地时区展示、IF-MATCH 版本随请求 | 无 send 权限不出现 resume；无 edit 权限不出现 pause/cancel；`scheduled_at` 以本地时区渲染（naive UTC 补 `Z` 解析），换 TZ 不改语义；`vue-tsc --noEmit` exit 0，admin 全量 86 files / 726 passed 连跑 5 次一致 |
| AC11.02B | F11.02-B 派发前逐收件人重验退订/同意：验证后撤回、resume 后撤回、抑制/擦除、重复派发 | 每次批次领取收件人后、物化 Message 前逐个重验（与 message worker campaign basis 同一判定、共用实现）：`contact.suppressed`/`erased_at` → 跳过并 `reason_code=contact_suppressed`；最新 whatsapp+marketing 同意（`occurred_at<=now`）不存在或非 `grant` → 跳过并 `consent_missing`。跳过行同事务 `eligibility: eligible→suppressed`、`version+1`、`message_id` 保持 NULL，**不创建 Message、不写 policy check、不调 provider、不占额度**；报告 `suppressed` 含这些行且 `selected`/`eligible=九桶` 不变，`GET .../recipients` 显示 `status=suppressed` 且可按 suppressed 过滤；resume 后首批同样重验；重复领取/resume 不重发、不二次物化；`suppressed` 永不回退 `eligible`；API/锁/DTO/迁移零变更。必红（至少两条真红）：去掉重验 → 撤回联系人仍出现 `queued` Message；跳过但仍创建 Message → 红；让跳过行仍被 `eligible+message_id IS NULL` 选中或把降级写回 `eligible` → 红 |
| AC11.03 | 部分 accepted、delivered、failed、unknown 后看报告 | 分别显示；completed 不等于全部 delivered；unknown 单列不并入 failed；时间线和明细可对账；selected=eligible+suppressed+pending 且 eligible=九个投递桶之和（分桶之和=总数） |
| AC11.03-B | F11.03-B 活动报告 CSV 导出：CSV 对账、字段白名单、suppressed 行、权限、上限、时点 | 复用 `POST /exports` 新增 `dataset="campaign_report"`（零新端点、零新权限码）：`filters.campaign_id` 必填、`status?` 同报告明细枚举，`fields` 限 `contact_display_name/phone_masked/step/status/reason_code/occurred_at/message_id`，`include_full_phone` 出现即 422；需 `campaigns.read`+`contacts.read`（缺一 403，跨租户/未知活动 404）。CSV 只含所选列：不出现正文/caption、变量、`contact_id`、完整号码、provider/JID、审计字段；`phone_masked` 恒为 `mask_phone` 结果（擦除联系人为空），`contact_display_name` 原值（可空）。行与派生必须与 `GET /campaigns/{id}/report`、`/recipients` 同一表达式：`suppressed`/`pending` 行必须出现，`suppressed` 带 `reason_code=contact_suppressed`、`pending` 带 `reason_code=consent_missing`，均 `message_id` 空；`status` 过滤导出的行数等于报告该桶计数；`occurred_at` 取 `messages.occurred_at` 否则空。上限写死 10,000 行/10 MiB、拒绝不截断：创建超行数 422 `EXPORT_ROW_LIMIT` 不建 Job，生成时超限 Job `failed` 且无文件；0 行导出表头文件。生命周期沿用 202 + `GET /exports/{id}` + 60 秒 same-session 票据 + 24 小时到期（410）+ 取消/失败不可下载（404）；生成时点为准、单条 SELECT 内部一致、不缓存；生成前撤权 `EXPORT_PERMISSION_REVOKED`。机器条目：零 operation 增量，锁 schema-only 漂移（`CreateExportRequest` 新增两 component），手写件总数行改 `183 路径 / 221 操作 / 292 schemas`，迁移仅扩展 `chk_export_jobs_dataset`（downgrade 有 `campaign_report` 行时拒绝）。必红（至少三条真红）：① CSV 出现正文/变量/完整号码或白名单外列 → 红（断言表头与值白名单）；② `suppressed`/`pending` 行被漏掉，或 `reason_code` 与状态不匹配（suppressed→contact_suppressed、pending→consent_missing）/与报告不一致 → 红；③ 只有 `campaigns.read` 无 `contacts.read` 仍能创建或下载导出 → 红；④ 超限时截断行集而非 422/Job failed → 红 |
| AC12.01 | 上传模板包缺 manifest/未知布局/恶意路径/压缩炸弹 | 拒绝且不执行脚本；审核员可见明确原因，不保留部分可用安装 |
| AC12.02 | 租户尝试安装 reviewing/withdrawn 版本或更改 approved 内容 | 拒绝；安装固定版本；变更内容必须新版本 |
| AC12.03 | 市场默认预览、我的已保存配置预览、分享给未登录手机、过期/撤销token | 两类内容明确区别；可分享token只读允许公开快照、无后台/secret；手机可看但不能用token发真实消息/订单；过期/撤销410；未登录分享不是私有管理鉴权漏洞 |
| AC13.01 | 编辑服务地区与品牌；未保存点击预览；保存后预览；跨租户创建preview | 未保存先确认保存/取消，取消零写；成功snapshot为指定config version不是默认模板；B不能创建A的preview；service_regions仅说明，范围外/未知IP不阻断浏览；非法国家/旧regions422 |
| AC13.02 | GET 不存在 slot 得 0，两次并发首发；旧版本禁用/启用/回滚 | 只一个创建成功并返回 slot version=1；其余 409 后可 GET 重试；config.version 也校验；禁止对非当前指针 enable，回滚新记录 |
| AC13.03 | 扫描分享二维码、访问旧版本或被禁用域名 | 指向真实公开内容，不生成设备配对；访问受发布/域名当前状态校验 |
| AC14.01 | 查看浅/深帮助、服务、信息流、画廊 | 真实品牌及授权素材，无官方恐吓/关联账号内容门槛 |
| AC14.02 | 五种视口和中英文，拒绝分析后使用网站客服 | 无文字溢出/遮挡；语言有效；拒绝分析仍可咨询，不偷偷建分析身份 |
| AC14.03 | 条件互动启用后重复点赞、提交恶意评论、删除本站身份 | 使用本站权限和审核，重复不累加，删除可追踪；未获 DEC08 批准不显示为已完成 |
| AC15.01 | 同匿名身份两 tab 共 3 次 page_view，重传一次，次日再 1 次；随后撤回并提交旧 consent_version | 前日 PV=3/UV=1，跨两日 PV=4/UV=1（保留窗内）；心跳不增加 PV；撤回后旧事件拒绝、识别关联清除，历史不可计算不伪造日 UV 相加 |
| AC15.02 | 授权网段过滤/撤权后导出；来源URL含userinfo/path/query；拒绝或撤回分析 | 只/24或/48，裸IP/通配422；失权403而非忽略筛选；只存referrer origin，不抓取URL；未知来源不伪直接访问；无同意不存，撤回清关联；导出范围与屏幕一致 |
| AC15.03 | 数据透视选非法维度/超大矩阵、时间线数据缺失 | 白名单/大小限制；无假图；返回可解释错误或异步任务 |
| AC16.01 | 同 resume Cookie 创建两个 tab；一 tab 超时另一仍活跃；全部超时/重连；Cookie 不支持 | session 在线为 1 而不是 2；只在所有 tab 超时离线；可恢复同会话；不支持时保守分会话并标限制，不按 IP 合并 |
| AC16.02 | 浏览器不提供电池/网络数据、伪造客户端 IP | 未知为 null，不伪造；使用可信服务端网络信息且最小化存储 |
| AC16.03 | 管理员终止 session、另一 tab 继续心跳/resume；访客拒绝邀请 | 所有旧 V/resume/socket ticket 失效，拒绝继续，不远控设备；正常重新咨询需新 session，不能恢复已终止身份 |
| AC17.01 | 套餐降级/租户续期/角色允许但权益禁用 | 按版本权益，超额不删历史；新操作限制一致 |
| AC17.02 | 额度 10，100 个真实并发预留；发送结果未知 | 最多 10 成功；unknown 转对账不直接释放；重放不重复 consumed |
| AC17.03 | 同使用事件重放、后续改价、多币种账单 | 一条流水；历史价格不变；币种分开，整数精确，不擅自生成佣金/钱包 |
| AC17.04 | 当前租户消息配额只读快照：有桶、有配置无桶、无配置无桶、月初/跨月、reserved 含 reconciliation_required、并发预留中读取 | M `GET /quota` 只返回当前租户当前自然月（`period_start` 为 UTC 月初带 Z）快照；`remaining=limit-reserved-consumed` 严格成立且不 clamp；`reserved` 取桶计数、含 reconciliation_required，不从 reservations 重算；有配置无桶时 `configured=true`、`limit=配置`、`reserved=0`（不得 `limit:null`）；无配置无桶时 `configured=false`；读取零写入、零 provider、零金额字段；401/403 生效；本片不关闭 AC17.01/02/03 |
| AC17.05 | F17.02-A 管理端配额只读展示：有桶、有配置无桶、未配置、加载中、请求失败重试、缺 `usage.read` | 唯一落点为管理端工作台概览（`vue/admin/src/app/layout/DashboardView.vue`，路由 `/`）的只读区块，只调既有 `GET /api/v1/quota`（无参数、无新路由、无写操作）。① 有桶：`limit/reserved/consumed/remaining` 全部原样绑定响应字段，`remaining` 不得用 `limit-consumed` 或任何本地公式重算，负漂移值原样显示、不 clamp；② `configured=true` 无桶：显示配置额度且 `remaining=limit`，不得显示「未配置」；③ `configured=false`：`limit`/`remaining` 显示「未配置」，不得显示 `0`/`∞`/「不限」（`reserved`/`consumed` 仍显示服务端 0）；④ 请求中显示加载态；失败显示错误与「重试」并清空旧数值，不得把上一次结果当当前值继续展示；⑤ 会话无 `usage.read` 时区块不渲染；服务端 403（如权限已撤销）显示「无权限」提示，不得空白或显示旧值；⑥ `period_start` 以 `YYYY-MM`（UTC）展示；快照不落 localStorage/sessionStorage、不新增依赖、不引图表库。前端必红（至少两条真红）：把 `remaining` 改成 `limit-consumed` → 夹具 `limit=10/reserved=4/consumed=3` 期望 `3` 实得 `7`；`configured=false` 渲染成 `0` 或 `∞`；先成功渲染再让请求失败 → 断言旧数值不在 DOM 且出现错误与重试 |
| AC17.06 | F17.02-A 活动排期抽屉的额度预检提示：有桶、未配置、超额、读取失败/无权限、无预检结果 | 唯一落点为 `vue/admin/src/features/workspace/views/CampaignView.vue` 的「排期发送」抽屉内、日期选择器之前，只读、不新开路由、不加依赖、不改接口。① 打开抽屉时清空旧值并调用一次既有 `GET /api/v1/quota`（不在页面加载时拉、不轮询、关闭后不复用上次结果）；② 显示服务端 `remaining` 与 `limit`，`remaining` 直接绑定、不得用 `limit-consumed` 重算，负值原样显示；`configured=false` 时 `limit`/`remaining` 显示「未配置」、不评超额（无 remaining 可比），不得显示 0/∞；③ 预计发送人数只取与当前排期活动 `campaign_id` 相同的预检结果 `eligible_count`（无预检或预检属其他活动时不评超额、只显示额度）；当 `eligible_count > remaining` 时显示含两个数字的警示（如「本次预计发送 12 人，本月剩余 5」），但**不阻断排期**——确认按钮仍可提交、不加后端校验；④ 读取中显示加载态；读取失败或无 `usage.read` 时显示「额度信息暂不可用」，不得显示 0、不得沿用上次结果、不得阻断排期；⑤ 只读：不写任何数据、不新增依赖、不引图表库；锁/手写件/`schema.d.ts` 与 221 组计数不变。前端必红（至少三条真红）：把 `remaining` 改成 `limit-consumed` → 夹具 `limit=10/reserved=4/consumed=3` 期望 3 实得 7；`eligible_count=12`、`remaining=5` 时无警示或缺任一数字；读取失败/无权限时显示 0 或把「确认排期」按钮禁用 |
| AC18.01 | 普通租户配置任意 proxy URL/未批准出口 | 拒绝；只有明确合同和安全范围内的 profile 可启用 |
| AC18.02 | 测试目标是 loopback/私网/云元数据/重定向危险地址 | 默认拒绝；批准固定服务例外受精确清单控制 |
| AC18.03 | 固定出口成功/失败记录查看统计 | 仅当前租户、字段脱敏；不将网络统计命名为分销费用 |
| AC19.01 | 上传合法SVG/ICO、带script/外链SVG、损坏图片、转换超时；打开/复制未设置图标 | 合法输入隔离转扫描PNG后可激活；恶意/损坏拒绝，超时不覆盖active品牌；未设置按钮禁用；剪贴板失败不提示成功；五视口显示派生素材 |
| AC19.01-A | F19.01-A：租户文本品牌六字段 per-key 候选；同步验证 Job；并发 revision、陈旧版本、撤权；CAS 激活、defaults、revision 详情与 rollback；只读成员与跨租户访问 | 候选 v2 经 Job succeeded 后激活，历史回滚生成新 revision；并发/陈旧版本 409；验证失败不覆盖 active；`settings.read` 只读，`settings.write` 需管理员 MFA；媒体、secret、其他 namespace/平台设置不在本切片 |
| AC19.02 | 配置邮件/翻译 secret 后 GET/导出/失败日志 | 只显示 configured/masked，不泄露秘密；无供应商时明确不可用 |
| AC19.03 | 两人同时改配置，候选测试失败后尝试激活/回滚 | 版本冲突；失败不破坏现用配置；回滚有审计与新版本 |
| AC20.01 | MIME 不符/感染/未 ready；A ticket 被 B/S 超范围重用；P 处理目录包 | 私有下载网关逐次校验主体/范围且不公开对象地址；P 只写 catalog_assets/G job，不读取租户 files；扫描通过才能使用 |
| AC20.02 | 删除仍被发布引用文件和执行隐私擦除 | 普通删除 409；合法擦除协调引用、缓存、导出和保留，无误删其他租户 |
| AC20.03 | 发布公告到授权范围；字典创建、重命名和停用 | 公告范围与富文本安全由 F20.03-A 验证；字典 category/code 不可变、启停 CAS 和新增选择过滤由 F20.03-B 验证。真实消费方是否保存自身历史快照在其接入验收中检查，不用虚构 reference_count 代替 |
| AC21.01 | 登录失败、角色撤销、通知重试和审计查询 | 事件可追踪、范围只读、秘密/验证码/正文不入日志 |
| AC21.02 | 本地与外部 Job 重复领取、租约失效、超限重试、权限撤销、取消与 unknown | 本地安全 Job 不重复副作用；connection_check 最多五次安全只读重试；connection_revoke 的未知/5xx/网络结果禁止自动 logout 重放；失去 generation 的 worker 不写回；有失败/取消/告警；unknown 发送禁止通用 retry；平台 Job 与 provider 主动对账仍单列 |
| AC21.02-H1A | P 读取 global Platform Job；M/S/K 访问；cursor 跨筛选复用；tenant/platform Job 使用相同 UUID 查询 | P 具备 `platform.jobs.read` 可列表/详情；缺权限 403，M/S/K 401；无效时间/cursor 400，未知 ID 404；DTO 无 tenant/initiator/lease/payload/secret；两种 Job 物理隔离；平台命令路径 404 |
| AC21.02-EF | F21.02-E/F-A：stale submitting 消息、外部回执 exact external ID/UUID、五类本地 Job 双会话、Contact validation/apply、Export 旧 generation 写入 | stale worker 转 unknown 且不重发；仅 exact external ID/UUID 结算 quota，accepted/delivered/read consume、failed release，未知/空/故障保持 unknown；五类本地 Job 双会话仅一个副作用；旧 generation 写入被 fence；不新增 runtime/API/migration |
| AC21.02-H1C | P cancel/retry Domain Verification Platform Job；current-version replay、cancel race、DNS retry exhaustion、撤权和同 UUID | pending/retrying 立即取消，running 停止请求由 worker 在 DNS 前后执行；仅 DNS_RETRY_EXHAUSTED 创建唯一 child，24h 同 key 重放，source 不可变；M/S/K 401、缺权限 403、跨租户/namespace 隔离；无通用 create/delete |
| AC21.02-I | 已有/未知 Provider external ID、真实 delivered/read、空集合、故障、连接失效与并发新状态 | 已有精确 ID 可推进并结算额度；未知、空集合、故障和连接失效保持 unknown/reconciliation_required；正文/JID 不进入 adapter 结果；不按号码/正文/时间猜 ID；启用 message worker 时零重发 |
| AC21.02-M | outbound text unknown 且存在 reconciliation_required 预留；M 提交可信人工证据；匿名/S/K、无权限、缺头、跨租户、陈旧版本、非法证据、重复 key | 仅 MFA M + messages.reconcile 可执行；消息、quota、不可变记录、审计和幂等同事务；accepted/delivered/read consume、failed release；K 不暴露资格；跨租户 404、缺 If-Match 428、冲突/陈旧 409、非法输入 422；不重发、不调 provider、不猜 external ID |
| AC21.03 | 从干净环境和加密备份恢复后重启任务 | 核对行数/文件 hash/权限/账单，未知发送不重放；恢复必须登记 `ops_restore` 平台 Job 并产出机器可读证据（源/目标库名、备份与 dump hash、起止、逐表行数、worker 停止声明、失败点）；成功=`job succeeded`+证据 `verdict=succeeded`+`checks` 全过+`restore-verify` exit 0；失败/中断落 `failed` 明确 `error_code`，不标 success、不自动重试、不复用部分目标库；控制库与目标库均 `_test`；真实耗时达批准 RPO/RTO 仍属 OPS-001 |
| AC21.04 | 同一 `log_dir` 下多实例日志、实例 UUID 与文件名不一致、旧格式文件、超行/超字节/超实例数、跨主机与无文件出口 | 每条可见日志带服务端生成的 UUIDv4 `instance_id` 与 `stream=app/error`，客户端无法注入实例名；文件名 UUID 与记录 `instance_id` 不一致整行丢弃；旧格式不再出现在接口且不被自动删除；超限只截断（保留较新条目）不报错；只可见共享同一 `log_dir` 的实例，`log_output` 无 `file` 时返回空列表；运行日志不进入审计 |
| AC21.05 | provider 远端删除：能力 supported/unsupported/unverified、logout 成功/unknown、删除明确成功/超时/5xx/4xx、worker 死亡、越权与陈旧版本 | 本地撤权（disabled→revoked）确认后才入队 `connection_remote_delete`；能力非 supported 拒绝发起、零调用并标 `unsupported`（unverified 同）；只有 provider 明确确认删除才 `reclaimed`+Job succeeded+审计 success；超时/网络/5xx/无效响应/worker 死亡为 `unknown`（Job `failed/EXTERNAL_RESULT_UNKNOWN` 只表示尝试未成功，不标成功、不自动重试）；明确 4xx 为 `rejected`；远端结果不改连接状态、不复活 active；DTO 无 provider 标识；真实 provider 联调 not_run |
| AC22.01 | 单价 250、数量 2、运费 80；商品改价、负数量、输入真实地址/客户端金额 | subtotal=500、shipping=80、amount=580；原订单快照不变，过期商品版本 409；错误/额外字段拒绝；保留固定规格/须知和虚构配送展示 |
| AC22.02 | 同 V 丢 token 换新、刷新倒计时、另一 V 猜订单、过期付款 | 同会话可换且旧 token 吊销，expires_at 不延长；他人/过期拒绝；production 禁用模拟；所有支付选项明确是模拟 |
| AC22.03 | 重复成功事件、取消后成功、模拟失败 | 同事件幂等；冲突 409；终态不复活；沙箱标识贯穿 |

AC11.02 拆解（2026-12-01 F11.02-B 冻结）：`暂停阻止新领取` 与 `取消保留已 accepted` 已由既有实现满足——`campaigns/dispatch.py` 的 `process_claimed_dispatch` 在 cancel/pause 时只收口 Job、不物化新消息，`campaigns/service.py` 的 `pause_campaign`/`resume_campaign`/`cancel_campaign` 负责状态与 Job park，既有 `test_qa_ac1102_campaign_ctl.py::test_pause_blocks_new_claims` 与 cancel 矩阵用例覆盖；本片不重复实现、QA 不重复验这几条。`客户退订在下一领取前生效` 由 AC11.02B 补齐；AC11.02 整体待该子项验收后收口。

F17.02-A 只覆盖 M 配额只读快照：读取 `quota_buckets` 当前周期计数与 `Settings.message_quota_limit`，不修不重算预留语义；AC17.01/02/03 不因本片关闭，unknown 结算与 100 并发预留仍归 F11.02 原语证据，不得用展示数字冒充。

F21.01-A 覆盖 M 租户审计查询、独立 `audit.read`/MFA、cursor 过滤、租户隔离、响应脱敏和只读 UI；F21.01-B 覆盖角色/成员权限变更审计；F21.01-C 覆盖租户/P 登录、MFA 与限流失败的脱敏平台审计和 P 查询。AC21.01 仍保留通知重试/通知日志闭环，只有对应证据齐全后才能整体通过。

F21.02-A 只覆盖 M 租户 Job 列表/详情读取、`jobs.read`、cursor 过滤、租户隔离和只读 UI。重复领取、租约失效、超限重试、权限撤销、cancel/retry 和 unknown 外部结果仍归 AC21.02，F21.02-A 不能关闭该验收。

F21.02-M 覆盖 outbound text unknown 的一次性人工补账。M 视图的
`reconciliation_required` 只由同 tenant+message 的
`QuotaReservation(reconciliation_required)` 派生，K 视图不暴露。正向补账后
可信 provider 事实仍可依 SM04 单调推进；人工 `failed` 为终态，迟到正向回执
只保留审计、不得翻转消息或重新消费已释放额度。人工记录与 provider 回执是
两个事实来源，不把人工证据复制成 external ID 或原始载荷。

F21.02-B 只覆盖尚未领取 pending Job 的取消、`jobs.cancel`、CSRF/If-Match、无租约状态门和 worker 不再领取。running/retrying 取消、retry、unknown 外部结果、租约丢失和权限撤销仍归 AC21.02，F21.02-B 不能关闭该验收。

F21.02-C 只覆盖五类本地内部 failed Job 的人工重试、`jobs.retry`、不可变源 Job、`retry_of_job_id` 谱系、Idempotency-Key、资源重置和原发起人权限复验。外部写、unknown 结果重放、running/retrying 取消、`file_delete`/连接撤销重试、租约丢失和平台 Job 仍归 AC21.02，F21.02-C 不能关闭该验收。

F21.02-D 只覆盖 `file_scan`、`contact_import_validate`、`contact_import_apply`、`export_generate`、`keyword_scan` 五类本地 Job 的 retrying 立即取消和 running 持久停止请求：pending/retrying 返回 200 cancelled，running 首次请求返回 202 且携带 `cancel_requested_at`，worker 在不可逆提交前完成领域清理。完成先提交保持 succeeded 并令后续取消 409；取消先提交后 worker 不得重跑业务；过期租约只能完成取消。外部写、连接检查/撤销、文件删除、域名验证、通知和平台 Job 仍归 AC21.02 后续，不能由本切片关闭完整取消/unknown/恢复验收。

F21.02-G 只覆盖外部 `connection_check` / `connection_revoke` 的 Job 恢复：
领取使用 60 秒租约和 generation；两 Session 仅一次 provider 调用；原发起人
active 且当前权限有效才可执行。check 可对暂态读失败安全重试最多五次；
revoke 网络/5xx/无效响应或 running worker 死亡为
`failed/EXTERNAL_RESULT_UNKNOWN`，禁止自动二次 logout，连接保持 disabled。
明确 4xx 为 `PROVIDER_REJECTED`；陈旧 check 为
`CONNECTION_VERSION_CHANGED`；权限撤销为
`INITIATOR_PERMISSION_REVOKED`。两者不开放通用 cancel/retry。平台 Job、
provider 主动对账和人工 unknown 补账仍不包含。

F21.02-H1A 只覆盖 global `platform_job_runs` 和 P 只读列表/详情：
`platform.jobs.read`、稳定 cursor、白名单 DTO、P/M/S/K 身份隔离以及
tenant/platform Job 物理分离。它不实现平台 worker、创建、cancel、retry、
delete、H1B 页面或 provider 主动对账，不能关闭完整 AC21.02。

## 2026-11-02 F21.01-F 在线成员只读

范围：F21.01 的在线成员只读子切片。无 migration、无新权限码；M `GET /online-members`
复用现有 `members.read` 与 `auth_sessions.last_seen_at`。

- 服务只统计当前租户内 status=active、expires_at>now、last_seen_at>=now-5min 的
  active membership 会话，按 membership 去重并返回 session_count。
- DTO 只含 id/display_name/last_seen_at/session_count；token、session id、user_id、
  email/login_name/phone、IP 与 authz_version 均不出网。
- 真实 MySQL 定向 `7 passed`；路由覆盖 M 会话 200、缺 members.read 403、无会话 401，
  以及有效 S 会话、有效 API Key、跨租户隔离。
- Admin `MembersView` 在线卡片只读，无 mutation；API Client `57 passed`、Admin
  `300 passed`，两处 typecheck 通过。
- 真实 Chrome 已验证在线卡片只显示 active 去重成员、停用成员和 demo fallback
  均不出现；F21 运行日志与整体 AC21.01 仍未关闭。
- E/F 合并批次代码 `7401f62` 的全量 CI 通过：后端 1328 passed / line 92.92% /
  branch 80.87%，前端全量通过；仍未合并 `main`。

2026-11-23 与当前主线合并复验：全新 MySQL 完成三头 merge revision
`b7f11a0c9d21` 的 upgrade→downgrade→upgrade；后端 1471 passed，line
92.80% / branch 80.37%；Ruff/mypy、契约 16、API Client 63、Admin 355、
workspace test/build 通过。真实组合 Chrome、远端 CI 与 REV-050 独立复审
仍待完成。

REV-050 复审修复后补充：audience tags/contact_ids 在哈希和持久化前稳定排序；
同一幂等键的受众重排返回原 Campaign。validation 先以 `LIMIT 10,001` 读取
去重 contact ID，超限时以 `CAMPAIGN_AUDIENCE_LIMIT_EXCEEDED` 在物化前失败，
不再全量加载 Contact 或 Import 行。

## 2026-10-29 F21.02-H1A Platform Job 只读基础

- rev39 建 global `platform_job_runs`，字段严格限定为当前 DATA-MODEL；
  initiator_type 支持完整的 `platform_member`。
- `platform.jobs.read` 只授予 P；平台与租户 Job 即使用相同 UUID 也物理隔离。
- P 列表/详情、cursor、时间/状态/类型筛选和无 store 响应通过；
  M/S/K 401、P 缺权限 403、未知 ID 404。
- 本切片没有 worker、任务创建、cancel、retry、delete 或 H1B 页面。
- 证据：[F21.02H1A-PLATFORM-JOBS-READ-TEST.md](../delivery/F21.02H1A-PLATFORM-JOBS-READ-TEST.md)。
- 全量产品测试 1166 passed；旧审核断言修复后最终定向 37 passed；coverage
  line 92.72% / branch 80.20%；Ruff、mypy 191、Alembic、`pnpm check`、
  Compose、JSON 和 diff check 通过。
- H1A backend local accepted；REV-042 independent review pending。

## 2026-10-29 F21.02-H1B Platform 任务页面

- API Client 新增 P-only Platform Job list/detail，完整 Client 55 passed。
- `/platform-jobs` 使用平台 P Session 和 `platform.jobs.read`，支持筛选、分页、
  详情和 trace 错误；无 M/S/K fallback。
- null resource URL 不生成链接，页面不显示 tenant、发起人、lease 或秘密。
- 页面无创建、取消、重试、删除入口；P Cookie 访问 tenant `/jobs` 返回 401，
  缺权限 P 账号显示明确提示。
- 真实 Chrome 与全 workspace 门禁通过；REV-042 pending。

## 2026-10-29 F21.02-H1C-A 域名验证 Platform Job worker

范围：F02/API02 的 domain verify 意图、`platform_job_runs` 与独立 DNS worker。

- verify 在 domain 行锁内复用同域同版本 pending/running/retrying Job；已验证域
  返回 409，不创建租户 `job_runs` 占位行。
- Job `status_url=/api/v1/platform-jobs/{id}`；现有 `JobView` 与
  `verifyDomain()` Client 签名保持兼容。
- 标准库 UDP DNS 只查询精确 host TXT；响应上限 4096 bytes、100 records、
  1024 chars/value，nameserver、端口和 0.1–30 秒超时可配置。
- worker claim 提交 60 秒租约和 generation；DNS I/O 后重新锁 Job/domain。
  库里 token SHA-256 与剥离固定前缀后的 TXT token 常量时间比较。
- 成功设置 verified_at/enabled 并递增 domain version；五次失败
  `DNS_RETRY_EXHAUSTED` 且 domain 保持未验证；旧 generation/版本零写。
- 定向 72 passed，coverage line 90.60% / branch 83.33%；Admin 281 passed。
- 真实回环 UDP DNS + Chrome：success Job/domain 成功，failure Job 五次失败，
  页面无 mutation controls。证据：
  [F21.02H1CA-DOMAIN-VERIFICATION-TEST.md](../delivery/F21.02H1CA-DOMAIN-VERIFICATION-TEST.md)。
- F21.02-H1C-A connected；REV-044 pending。

## F21.02-H1C Platform Job commands

- P-only cancel/retry require independent permissions, CSRF/Origin and exact
  `If-Match`; retry additionally requires an idempotency key.
- Cancel handles pending/retrying immediately, running by durable request,
  current-version replay, and terminal-state 409 without domain mutation.
  Cancellation preserves business counters and records `JOB_CANCELLED`.
- Retry accepts only failed
  `domain_verification/DNS_RETRY_EXHAUSTED`, enforces one active Job per
  domain/version together with normal verify, revalidates tenant/domain and the
  active original `platform_member`/User with `platform.tenant.update`, and
  creates one immutable child that inherits the original initiator. Worker
  rechecks that permission before DNS and before domain activation.
- P/M/S/K identity separation, current permission revocation, tenant/resource
  isolation and Platform/tenant same-UUID isolation are mandatory.
- Generic Platform Job POST create and DELETE remain absent; domain verification
  intent remains the only creation path.

## 2026-10-29 F05.03-A 连接详情与状态事件

范围：F05.03 的现有 API05 capabilities/events 读取和健康检查 Job 终态刷新。
本切片没有 migration、公开 API、权限或后端业务变化。

- 详情抽屉只读展示号码 mask、状态、最近检查、error code、version、能力和事件。
- supported/unsupported/unverified 原值与中文标签同时显示；secret、
  instanceName、apikey 和原始 provider payload 不出现。
- 事件首屏 20 条，cursor 原样续页；页面不渲染总数或伪进度。
- health check 202 后轮询 Job，succeeded/failed/cancelled 才刷新；
  failed/unknown 显示 error_code。
- Admin 全量 286 passed。
- 真实 Evolution check Job succeeded，provider 状态 degraded；
  Chrome 显示“异常”，事件 20+5 条。证据：
  [F05.03A-CONNECTION-OBSERVABILITY-TEST.md](../delivery/F05.03A-CONNECTION-OBSERVABILITY-TEST.md)。
- F05.03-A connected；REV-045 pending。

## 2026-10-29 F21.02-I Provider 主动消息对账

范围：F06.02/AC06.02A 的 outbound unknown 消息、AC21.02-I 和 API06 内部
provider evidence。客户端 HTTP 契约不变化。

- Evolution v2.3.7 `findMessages` 必须使用非空精确 `where.key.id`；空条件
  可能返回最近 50 条，adapter 在发请求前拒绝空 ID，并要求恰一条
  `key.id`、`key.fromMe=true` 匹配 record。
- adapter 只返回规范化状态，丢弃正文、remote JID、push name、context 和
  原始 provider 响应；真实 `DELIVERY_ACK/READ` 归一到 delivered/read。
- bounded selector 只领取 active evolution connection 下、有 external ID、
  due 的 outbound unknown 文本，batch 1–100、默认 20；使用既有
  `messages.next_attempt_at` 退避 30–86400 秒、默认 300。
- 应用证据重新锁 tenant+connection+message，要求 external ID 与 unknown
  仍当前；read > delivered > accepted，纯 failed 才 release reservation，
  正向证据 consume；空证据与失效连接零写。
- F21.02-I core/worker/E regression **63 passed**；受影响域完整回归
  **91 passed**；定向 coverage line **93.58%** / branch **88.78%**。
- 真实 Evolution：精确外部 ID -> read；未知 ID -> 保持 unknown；bucket
  `reserved=1 / consumed=1`，provider write 0。
- 真实 Chrome：一条“已读”、一条“待对账”，无 retry/重发按钮；截图
  `fc1eab8a97993d4e83034d06b417ca6a8bc77827bbbeea8d404c5999a55e844c`。
- 证据：[F21.02I-PROVIDER-ACTIVE-RECONCILIATION-TEST.md](../delivery/F21.02I-PROVIDER-ACTIVE-RECONCILIATION-TEST.md)。
- F21.02-I connected；没有 external ID 的响应丢失恢复、人工补账和平台 Job
  仍开放；REV-043 independent review pending。

F21.03-A 只覆盖 Contact 隐私请求的创建、读取、批准和驳回事务：创建始终
pending 且零 Job；另一 `privacy.approve` 成员批准后同事务创建唯一 pending
`privacy_export` 或 `privacy_erase` Job；驳回零 Job；申请人不能自审批。
`privacy.review/approve` 都要求管理员 MFA，restricted 会话不保留。
visitor/site identity、实际导出/擦除执行、平台请求、缓存/对象/备份处理和
恢复演练仍归 F21.03/T09/T14/AC21.03，不能由本切片关闭。

F21.03-B1 只覆盖 approved Contact `privacy_export` 的执行和下载：独立
worker 生成有界 JSON、24 小时私有 File 和状态元数据；只有原 requester/
approver 可获取 60 秒同 M session ticket。附件字节、erase、
visitor/site identity、平台请求、缓存/对象/备份处理和恢复演练仍不包含。

F21.03-B2 只覆盖 approved Contact `privacy_erase` 的企业平台本地生命周期：
删除 identities/同意/会话/消息/消息子记录/关键词；Import 行与匹配 Inbox
payload 脱敏；删除隐私/联系人/Import 派生 File 字节；保留无 PII Contact
tombstone、receipt、审计、Job、额度和金额事实。Provider/WhatsApp 远端副本、
既有备份改写、visitor/site identity、平台主体和恢复演练仍不包含。

## DEC05 分域保留运行验收

| 编号 | 输入 | 预期 |
| --- | --- | --- |
| AC-DEC05.01 | 在 cutoff、cutoff 前 1 微秒、当前时间的身份/支持/审计/关键词数据；active session、future challenge、pending support request、running scan job、current/referenced rule version；支持会话引用平台会话 | 身份 30 天、支持 90 天、审计 365 天、hit/scan 90 天严格按 `< cutoff`；cutoff、active/pending/running/current/referenced 保留；支持删除顺序 session→request→grant；关键词顺序 hit→version→scan；被其他批次子记录引用的 grant/平台会话留待后续收敛 |
| AC-DEC05.02 | batch_size 2、max-batches 上限、重复运行、dry-run | 每表每批最多 10,000；dry-run 不写入并模拟同批子记录删除；重复运行收敛；CLI 输出结构化 JSON，非法参数或 DB 错误返回 2；审计不新增清理审计行 |

## 3. 发布级验收

- 22 组获批范围全部有实现/用例/证据，不允许“无截图”就静默跳过；条件延期须 DEC 记录。
- 核心行/分支覆盖率分别至少 80%，公开函数正常/边界/错误路径测试；并发配额、越权、幂等必须有真实数据库测试。
- Playwright 覆盖管理/代理/H5 的正常与失败全流程，指定五视口；人工检查素材、长文本和不合理遮挡。
- OpenAPI/schema 正负示例和实际 handler 合同一致；STATE 与事件版本一致；无未说明字段或操作。
- 真实 provider 测试使用自有企业号和授权白名单；外部能力 unsupported/unverified 不标成成功。
- 秘密扫描、依赖/素材许可、备份恢复、故障降级、隐私擦除、部署与回滚报告齐全。

## 4. 验收记录格式

每条 AC 记录版本、测试环境、执行人、前置数据、步骤/命令、期望、实际、证据路径、状态（not_run/pass/fail/blocked）、缺陷和批准的例外。只有 pass 或明确范围决策可关闭，不把没有环境的 blocked 改为 pass。

本轮文档校验只验证索引/编号/覆盖/链接等结构，不证明产品用例已通过；最终记录见 WORK-LOG。

## 5. 控件级专项反例与准入

AC01.01 增加 BC011：一次验证码两个并发login只有一次消费；刷新后旧验证码409；120秒过期410；错误答案422且不清用户名密码；tenant challenge跨platform拒绝。验证码签发服务故障必须显示不可用，不能默认跳过。

同一图片出现的按钮/输入/筛选/徽标，每个实例必须绑定BC及一次运行记录。记录字段：source_image、control_name、behavior_id、F/AC、角色、前置状态、输入、请求/响应（或local）、数据库/事件副作用、可见结果、失败/取消、实际截图、status=not_run/pass/fail/blocked。没有API的纯本地动作也测试无业务写请求；被禁用/排除行为只能通过对应负向验收，不可声称原危险功能已实现。

合格门槛从“66张图有引用”改成：所选获批范围内每个可辨识业务控件的来源映射、正常与失败规则、当前实现及证据齐全。缺少一个控件行为即退回规格补全；新增/未知子页面不得由AI默默发明。除上方 T02-P1 tenant-M 运行记录外，其余运行层仍为 not_run。

## 2026-10-12 T02/P5b 审查修复补充验证

范围：F01、API01、SM01、AC01.01/AC01.02；不扩张已验收范围，也不把其他 not_run 改为 pass。

- 并发撤销回归先观察旧实现清零 4→0 的失败，再验证失败预算保持 4；成功路径验证会话置位与计数清零均落库。撤销由验码回调内独立 MySQL 连接受控注入，不是并发压力测试。
- 完整隔离 MySQL 门禁：`make check-db`（DATABASE_URL 指向 wa_local_test、REQUIRE_MYSQL_TESTS=1、APP_ENV=test）通过；迁移往返通过，442 passed、2 条既有弃用警告；line 97.44%、branch 91.89%，ruff/mypy 通过。
- 独立只读复审无阻断项，详见 WORK-LOG 2026-10-12 条目。测试时间助手与固定向量改动不放宽生产 TOTP 的 valid_window=0。
- 本轮未推送；上述为本地执行证据，不宣称本轮 GitHub CI 已通过。真实认证器设备和生产/供应商联调仍未运行。

## 2026-10-13 LOG02 审计日志补充验证

- `20261012audit` migration 在真实 MySQL 8.4 测试库完成 upgrade→downgrade→upgrade，`alembic check` 无漂移。
- `test_audit_logs.py` 验证两张表/索引、P4 审批成功写入审计、审计失败时 grant/decision 回滚；共 475 个后端测试通过，coverage line 97.19% / branch 91.32%，ruff/mypy 通过。
- 审计行只在成功状态变更事务内写入；业务拒绝不写审计；本阶段没有查询 API、清理任务、导出或外部采集系统。
- OpenAPI 锁文件和 TS client 生成无差异，因为本阶段没有 HTTP 契约变更。

## LOG03 本地日志收集基础层（2026-10-14）

状态：本地开发范围通过；远程采集、生产保留策略、跨进程聚合和告警保持未实施。

证据：`Service/tests/unit` 122 passed；ruff/mypy 通过；`wa-logs check` 通过；真实开发请求写入 `/home/agent/.local/share/wa-dev/app-logs`，`wa-logs request` 按 request_id 查询成功；目录/文件权限为 0700/0600。OpenAPI 导出无业务契约变化。前端 TS 生成因环境缺少 `openapi-typescript` 未执行，不将该项记为通过。

补注（2026-11-27，不改上文）：本节是 LOG03 当时的历史证据，按其当时的 `wa-logs` 入口记录。**本机现未安装 `wa-logs` 包装命令**（`type -a` 与 `find /` 均 0 命中），重跑请改用仓库内入口 `python3 scripts/log_query.py check` / `python3 scripts/log_query.py request <id>`，见 `DEVELOPMENT.md` 与 `docs/delivery/LOGGING-GAP-REPORT.md`。

## 2026-10-27 F21.01-A 租户审计只读查询

范围：F21.01、F21.01-A、API21 的租户审计查询子切片；不把 AC21.01 整体标为通过。

- rev28 `d2a7f9c4e610` 在真实 MySQL 完成权限/菜单/action 索引验收和 upgrade→downgrade→upgrade→`alembic check`。
- `audit.read` 属于管理员 MFA 权限且不在 restricted 允许集；无权限返回 403，无 M 会话返回 401，跨租户 actor 查询返回空结果。
- API 测试覆盖稳定倒序、同时间 id 次序、cursor 过滤绑定、篡改/删除锚点、UTC 时区与反序时间、无效 limit/result/actor、ACTION 精确匹配和读侧 legacy 秘密键清理。
- `/audit-logs` 真实 Chrome 使用支持审批产生 `support_access.approve`；页面过滤返回 1 行，只读成员可见，无权限 403，跨租户 0 行，无 mutation 按钮，口令/TOTP/Cookie/CSRF 值未进入页面或响应。
- 完整 Service **882 passed**，line **92.88%** / branch **80.15%**；OpenAPI 双跑 SHA-256 `0bbee5bb93c9d08496979a20d14b279069642d3268527f228a698df602d8eaf2`；API Client 45/45、Admin 238/238、Ruff、mypy 153 文件、全 workspace 门禁和 Compose 通过。
- 证据：[F21.01A-AUDIT-LOG-READ-TEST.md](../delivery/F21.01A-AUDIT-LOG-READ-TEST.md)、验收 JSON 和 Chrome 截图。
- F21.01-A 转 connected；AC21.01 仍缺登录失败、角色撤销、通知重试和完整跨日志追踪。F21 运行日志、Job、通知、隐私审批和运维继续后续；REV-027 独立复查 pending。

## 2026-10-27 F21.02-A 租户 Job 只读查询

范围：F21.02、F21.02-A、API21 的租户 Job 列表/详情读取子切片；不把 AC21.02 整体标为通过。

- rev29 `e3b8a1c5d720` 在真实 MySQL 完成权限/菜单/三索引验收和 upgrade→downgrade→upgrade→`alembic check`。
- `jobs.read` 属于管理员 MFA 权限且不在 restricted 允许集；无权限列表 403，跨租户列表为空，跨租户详情 404。
- API 测试覆盖精确 status/kind、倒序、同时间 ID 次序、cursor 过滤绑定、篡改/删除锚点、UTC 时区、反序时间和无效 limit/status。
- 既有 `GET /jobs/{id}` 继续允许当前租户 M 会话读取，自动化与真实 Chrome 都验证无 `jobs.read` 的成员仍能使用旧 `status_url`。
- `/jobs` 真实 Chrome 使用邀请发放生成 succeeded Job；过滤和详情通过，页面没有 cancel/retry/delete/clear、伪总数或伪进度。
- Service 完整运行 888 passed；运行开始后仍加载的旧审核台账断言更新为 F21.02-A 后单项通过，当前总计 889。coverage line 92.91% / branch 80.23%。
- 证据：[F21.02A-JOB-READ-TEST.md](../delivery/F21.02A-JOB-READ-TEST.md)、验收 JSON 和 Chrome 截图。
- F21.02-A 转 connected；AC21.02 仍缺重复领取、租约失效、cancel/retry、unknown 外部结果和权限撤销。REV-028 独立复查 pending。

## 2026-10-27 F21.02-B 待领取 Job 取消

范围：F21.02、F21.02-B、API21 的 worker 领取前 pending Job 取消子切片；不把 AC21.02 整体标为通过。

- rev30 `f4c9b2d6e831` 在真实 MySQL 验证 `jobs.cancel`、管理员 MFA 语义和 restricted 裁剪。
- `POST /jobs/{id}/cancel` 要求 M 会话、CSRF、精确 If-Match 和 tenant-bound 行锁；只允许无租约 pending Job 迁移到 cancelled/version +1。
- stale version 409、running/retrying/已租约 pending 409、未知或跨租户 404；失败路径不写状态，成功不改 File、计数、result resource 或 error code。
- cancelled Job 不再满足 file scan worker 领取条件；本切片不提供 retry，running/retrying cancel 仍需后续 cancel-requested 协议。
- `/jobs` 只对有 `jobs.cancel` 的 pending 行显示取消入口，确认文案明确 worker 领取前边界，以服务端响应更新行。
- 真实 Chrome：`be338de1-96d2-43a5-bd51-d3e640df890d` 对应 Job 从 pending 变为 cancelled v2；worker claim 为空、File 不变、stale 409、reader 403、跨租户 404、retry path 404 且无按钮。
- 完整 Service 894 passed；coverage line 92.98% / branch 80.31%；API Client 47/47、Admin 244/244、全 workspace 门禁通过。
- 证据：[F21.02B-PENDING-JOB-CANCEL-TEST.md](../delivery/F21.02B-PENDING-JOB-CANCEL-TEST.md)、验收 JSON 和 Chrome 截图。
- F21.02-B 转 connected；AC21.02 仍缺 retry、running/retrying cancel、unknown 外部结果、租约丢失和权限撤销。REV-029 独立复查 pending。

## 2026-10-28 F21.02-C 安全内部 Job 重试

范围：F21.02、F21.02-C、API21 的五类本地 failed Job 人工重试子切片；不把 AC21.02 整体标为通过。

- rev31 `a6f1c8d2e947` 在真实 MySQL 验证 `jobs.retry`、`retry_of_job_id` 唯一 lineage、自关联外键和 round-trip。
- 命令要求 M 会话、CSRF、源 Job 精确 If-Match 和持久 Idempotency-Key；源 failed Job 完全不可变，child 使用新 Job 和 attempt 0。
- 只允许 `file_scan`、`contact_import_validate`、`contact_import_apply`、`export_generate`、`keyword_scan`；外部写、unknown、file_delete、连接撤销、域名验证、通知和平台 Job 全部拒绝。
- 原 member initiator 必须 active 且保有业务权限；File/Import/Export/Keyword Scan 资源按各自规则重置，Export 不延长到期、Keyword 保留范围与规则快照。
- 真实 Chrome 制造三次扫描失败后从页面创建 child：源 Job 保持 failed/version 7，File retrying，child pending 并可被 worker 领取。
- 幂等重放 200 同一 child；不同 key 409；unsupported kind 409 且无按钮；reader 0 按钮/403；跨租户 404。
- F21.02-C-H 补齐 200/202/428 契约、24 小时重放窗口、并发同 key 同 child、过期 key 清理、五类资源指针/状态/到期、原发起人停用、审计失败回滚、API 输入边界和 restricted 会话；源 Job 唯一 lineage 未放宽。
- 硬化最终门禁：Service 941 passed；coverage line 93.21% / branch 80.56%；retry policy/API 42 passed；API Client 48/48、Admin 247/247、全 workspace、Ruff、mypy、Alembic、Compose 和 OpenAPI 双跑通过。
- 证据：[F21.02C-SAFE-INTERNAL-JOB-RETRY-TEST.md](../delivery/F21.02C-SAFE-INTERNAL-JOB-RETRY-TEST.md)、验收 JSON 和 Chrome 截图。
- F21.02-C 转 connected；AC21.02 仍缺外部重试、running/retrying cancel、unknown 外部结果、租约丢失和权限撤销。REV-030 独立复查 pending。

## 2026-10-28 F21.02-D 本地 running/retrying Job 取消

范围：F21.02、F21.02-D、API21 的五类本地 Job 取消子切片；不把 AC21.02 整体标为通过。

- rev32 `b7c2d9e3f104` 增加 nullable `cancel_requested_at/by`、同租户成员复合 FK 和 Job DTO `cancel_requested_at`，真实 MySQL 迁移往返通过。
- `file_scan`、`contact_import_validate`、`contact_import_apply`、`export_generate`、`keyword_scan` 的 pending/retrying 可立即取消；running 首次请求返回 202 并持久化停止请求，同一当前版本重复请求不增加 version。
- worker 在领取、业务处理前和最终提交前检查取消；过期租约只完成取消；contact validation/apply、export 和 keyword 在最终锁内避免取消后继续提交成功结果。
- 真实 Chrome：running file_scan v1 → 请求后仍 running v2；重复请求 202/v2；worker 后 Job cancelled、File failed/`FILE_SCAN_CANCELLED`、无 retry child；外部 running 无按钮/直接 409、reader 0 按钮/直接 403、跨租户 404、秘密值缺席。
- 完整 Service 961 passed；coverage line 93.18% / branch 80.68%；API Client 49/49、Admin 252/252、Ruff、mypy 155 文件、Alembic、全 workspace、Compose 和 OpenAPI 双跑通过。
- 证据：[F21.02D-LOCAL-INFLIGHT-CANCEL-TEST.md](../delivery/F21.02D-LOCAL-INFLIGHT-CANCEL-TEST.md)、验收 JSON 和 Chrome 截图。
- F21.02-D 转 connected；AC21.02 仍缺外部 unknown 对账、外部 Job 取消、租约丢失故障注入、权限撤销恢复和平台 Job。REV-031 独立复查 pending。

## 2026-10-28 F21.03-A 隐私请求复核与 pending Job 事务

范围：F21.03、F21.03-A、API21 的隐私请求审批事务；不把 F21.03 或
AC21.03 整体标为通过。

- 有 `privacy.review` 的 M 成员可创建/读取 Contact 请求；创建持久幂等，
  首次 201、同意图重放 200，任何申请阶段都不创建 Job。
- 有 `privacy.approve` 的不同成员可在精确 If-Match 下批准或驳回；批准在
  请求行锁与同一事务中创建唯一 pending privacy Job，驳回保存原因且零 Job。
- self-approval 403、stale 409、unsupported visitor/site identity 409、
  跨租户 404、reader/restricted 403；两项权限均要求 MFA。
- 真实 Chrome 使用 Contact 请求完成申请、他人批准、pending Job 展示、
  驳回、权限和租户边界；页面无执行入口且不泄露秘密。
- 自动化：privacy API 6 passed、rev33 往返 2 passed、Service 970 passed、
  line 93.03% / branch 80.36%；OpenAPI、API Client 50、Admin 257、
  `pnpm check`、Ruff、mypy、Alembic 和 Compose 通过。
- F21.03-A 转 connected；实际 export/erase execution、worker、visitor/site
  identity、平台请求、缓存/对象/备份处理和恢复演练继续后续。REV-032 独立
  复查 pending。

## 2026-10-28 F21.03-B1 Contact 隐私导出执行

范围：F21.03-B1 的 Contact JSON 导出；不关闭完整 F21.03 或 AC21.03。

- approved export 创建 privacy Job 和 `privacy_contact` ExportJob；erase
  不创建导出工件。
- 独立 worker 复核 approved/Contact/approver 权限和 lease，生成 Contact、
  identities、同意、会话、文本消息和关键词命中 JSON，限制在
  1,000/10,000/10,000/10 MiB。
- 结果 File 24 小时到期并可由 retention 清理；通用 `/files` 隐藏隐私产物。
- requester/approver 获得 60 秒同 M session ticket；其他 reviewer、新会话、
  跨租户及通用 File 请求拒绝。
- 真实 Chrome 下载 2,692-byte JSON，包含 2 条消息和 1 条命中，不含另一
  租户数据。
- rev34 在存在已生成 privacy File 时拒绝 downgrade，避免遗留不可追踪 PII
  字节。
- Service 真实 MySQL 全量 992 passed，line 93.02% / branch 80.22%；rev34
  3 passed、报告 4 passed、worker/retention 10 passed、API 4 passed。
- OpenAPI lock/TypeScript 双跑幂等、API Client 51/51、Admin 259/259、
  `pnpm check`、Ruff、mypy 163 files、Alembic head/check 和 Compose 通过后，
  F21.03-B1 转 connected。
- 附件字节、erase、visitor/site identity、平台请求、缓存/对象/备份处理和
  恢复演练继续后续；独立复查 pending。

## 2026-10-28 F21.03-B2 Contact 隐私擦除执行

范围：F21.03-B2 的 Contact 本地生命周期擦除；不关闭完整 F21.03 或
AC21.03。

- rev35 新增无 PII erase receipt/file task；存在 succeeded receipt 时拒绝
  downgrade。
- preflight 汇总 tenant-bound Contact 域、Import、Inbox 和 File，活动
  Import/export、未知外发、非文本媒体、未知 File 或超过 200 Files
  fail-closed。
- 独立 worker 删除派生 File 字节、撤销 ticket，再按子表到父表顺序删除
  identities/同意/会话/消息/消息子记录/关键词；Import 行、Inbox payload 和
  PrivacyRequest reason 脱敏，Contact 保留无 PII tombstone。
- 真实 Chrome 与 MySQL：2 Files 删除、主体 404、Import/Inbox/reason
  脱敏、非主体 File/Inbox 保留、跨租户 404、页面无 retry/cancel。
- Service 完整 1012 passed；最终 coverage line 92.87% / branch 80.07%；
  API Client 52/52、Admin 260/260、OpenAPI、Ruff、mypy 168 files、Alembic
  rev35 和 Compose 通过。
- F21.03-B2 转 connected；provider 远端副本、备份改写、visitor/site
  identity 和 T14 恢复重放继续后续。REV-034 独立复查 pending。

## 2026-10-28 F21.02-F-A AC21.02 本地 Job 恢复证据

范围：AC21.02 的五类已支持本地 Job 恢复证据；外部 provider Job、
平台 Job、通知和 AC21.03 恢复演练不进入本切片。

- 五类 Job 各自使用两个线程和独立数据库 Session 竞争一个过期 running
  Job；每例只有一个 claim 成功，attempt 与 lease_generation 只递增一次。
- Contact validation、Contact apply 和 Export 在 generation 被推进后，
  旧 worker 返回 false，且不写 ready/completed、不生成 Export File。
- 已有权限撤销、cancel-requested、过期租约、replay、retry lineage 和终态
  不可领取测试通过证据矩阵复用，没有增加统一五次重试或运行时恢复 worker。
- 目标本地 Job 文件 20 passed。真实 Chrome 读取五类 succeeded Job，
  状态/计数/ID 来自服务端，succeeded 行无取消/重试控件。
- Full 首跑 1038 passed + 旧审核台账断言；更新 REV-036 后断言通过。
  Coverage line 92.75% / branch 80.15%。
- F21.02-F-A 转 connected。AC21.02 外部 Job unknown/cancel/retry、
  平台 Job 和 AC21.03 备份恢复仍留给后续；REV-036 independent review
  pending。

## 2026-10-29 F21.02-G 外部连接 Job 恢复

范围：`connection_check` / `connection_revoke` 的租约、权限复验、有界 check
重试和 revoke unknown 边界；不关闭完整 AC21.02。

- 两个 Session 竞争同一 Job 时只有一次 claim；同一连接存在 live lease 时
  第二个 Job 保持 pending。
- check 恰好在第五次 provider 失败后落
  `failed/PROVIDER_RETRY_EXHAUSTED`；明确 4xx 落
  `failed/PROVIDER_REJECTED`。
- revoke 网络失败落 `failed/EXTERNAL_RESULT_UNKNOWN`，Job 不再被领取，
  connection 保持 disabled；running worker 死亡后同样不二次调用 logout。
- 发起人停用或撤权时零 provider 调用；陈旧 check 落
  `CONNECTION_VERSION_CHANGED`。
- 真实 Evolution smoke 的 `open/close` 状态正确处理，Job succeeded，
  connection 按 `close` 进入 verifying，provider 写操作为 0。
- 真实 Chrome 显示 unknown 说明与错误码，外部 Job 只有详情按钮；
  cancel/retry 直调均 409 STATE_CONFLICT，跨租户 Job 不出现。
- 证据：[F21.02G-EXTERNAL-CONNECTION-JOB-RECOVERY-TEST.md](../delivery/F21.02G-EXTERNAL-CONNECTION-JOB-RECOVERY-TEST.md)、
  acceptance JSON 和 Chrome 截图。
- F21.02-G 转 connected；平台 Job、provider 主动对账、人工 unknown 补账和
  完整 AC21.02 仍待后续；REV-041 independent review pending。
- 最终 Service 1162 passed；connection 集成 37 passed、JobsView 13 passed；
  coverage line 92.68% / branch 80.20%；Ruff、mypy 186、Alembic、
  `pnpm check`、Compose、JSON 和 diff check 通过。

## 2026-10-28 F21.01-B 权限变更审计

范围：角色创建/修改、成员角色/状态变化的租户审计；不关闭 AC21.01。

- `role.create`、`role.update`、`member.roles_changed`、
  `member.status_changed` 复用现有租户审计表和 `/audit-logs`。
- HTTP 路由显式传当前 M actor；审计与角色/成员更新、`authz_version` 和
  member_roles 在同一事务。
- 空 PATCH、display_name/organization-only 修改不写权限审计。
- 审计 writer 故障时角色、成员版本、authz_version 和角色绑定均回滚。
- 邀请接受授予角色写 `member.roles_changed`；审计失败回滚邀请消费、成员、
  用户和角色绑定。
- 角色/成员完整集成 77 passed、邀请 19 passed；完整 Service 1048 passed，
  coverage line 92.77% / branch 80.28%。
- 真实 Chrome 清除 `files.write`、停用角色后，`role.update` 的 before/after
  在审计页可过滤并查看；无口令、TOTP、Cookie、CSRF 或 session token。
- F21.01-B 转 connected。登录失败、MFA 失败、通知重试、平台审计/Job 和
  角色历史恢复仍待后续；REV-037 independent review pending。

## 2026-10-29 F21.01-C 登录与 MFA 失败审计

范围：租户/P 密码失败、MFA 失败、限流锁定及 P 专用只读查询；不关闭
AC21.01 的通知重试/通知日志部分。

- writer 固定 `actor_type=system`，metadata 仅含 realm/stage/reason；
  不接收用户名、邮箱、密码、TOTP、Cookie、CSRF 或身份哈希。
- 登录失败计数、challenge attempts 和审计写入同事务；writer 失败时在
  真实 MySQL 中验证计数与 attempts 回滚，外部错误码/文案保持原样。
- rev36 `e2101c8f4a2b` 新增 `(action,created_at,id)` 索引；确认索引存在、
  downgrade 移除、upgrade 恢复且 `alembic check` 零漂移。
- P `GET /platform-audit-logs` 验证权限/Cookie、M/S/K 拒绝、过滤/cursor、
  读侧秘密键过滤和 `Cache-Control: private, no-store`。
- API Client 53 passed；Admin 页面与 registry 定向 19 passed，全工作区
  `pnpm check` 通过。
- 最终 Service 全量 **1067 passed**；coverage **line 92.77% / branch
  80.30%**；Ruff、mypy 174 source files、Alembic、Compose、JSON 和 diff
  check 通过。
- 真实 Chrome/MySQL：租户密码 401、租户 MFA 401、P 失败序列
  5×401+429；页面内 P MFA 登录后按 MFA/目标租户过滤并显示 trace，页面
  无 mutation 控件、无原始 identity/秘密，清除 Cookie 后 API 401。
- F21.01-C 转 connected；AC21.01 仅剩通知重试/通知日志。
  REV-038 independent review pending；不合并 `main`。

## 2026-10-29 F21.01-D 通知记录与受控重试

范围：email 通知入队、投递状态、attempts、M-only 查询和受控 retry；
短信/OAuth/翻译/出口与真实 SMTP smoke 不在本地证据内。

- DEC07-A 冻结 email 优先、SMTP 协议适配器、开发/测试 capture provider。
- rev37 分离可变 delivery 与不可变 attempts；邀请/重置令牌进入短时加密载荷，
  API、审计和普通日志不暴露 recipient、正文、令牌或 ciphertext。
- worker 区分 accepted/failed/unknown；失败三次停止自动重试，unknown 和
  payload expiry 不调用 provider。
- rev38 新增 `notifications.read/retry` 和菜单；read/retry 均为 MFA 管理员
  权限，retry 要求 CSRF、If-Match 和 Idempotency-Key。
- API Client 54 passed；Admin 真实页面、registry、登录回归通过；全工作区
  `pnpm check` 通过。
- 最终 Service 全量 1103 passed；聚合 coverage line 92.76% / branch 80.01%；
  Ruff、mypy 184 source files、Alembic、Compose、JSON 和 diff check 通过。
- 真实 Chrome 使用 capture provider 展示 accepted/failed/unknown；failed→
  pending retry 成功，unknown `retryable=false` 无重试入口，响应
  `private, no-store`。
- AC21.01 的本地通知日志/重试闭环完成；真实 SMTP 仍为 not_run。
- F21.01-D 转 connected；REV-039 independent review pending。

## 2026-11-03 F21 Wave-2 累计集成

范围：H1C Platform Job 命令、F21.01-E/F 可观测性和 F21.02 人工 unknown
补账的组合迁移、权限、契约、页面和真实 Chrome/MySQL；不关闭完整 AC21.02。

- 合并后 Alembic 链为 rev40 H1C → rev41 runtime logs → rev42 manual，
  单 head；定向 upgrade/downgrade/check 通过。
- 独立审查首轮 3 Important / 2 Minor 全部修复并由复评关闭：
  日志最新性、在线成员 authz_version、Platform Job runtime 命令头、
  对话框错误可见性和手写路径计数。
- Platform Job pending/running/failed 控件按状态与权限显示；
  `POST /platform-jobs` 和物理 `DELETE /platform-jobs/{id}` 仍为 405。
- Runtime logs 返回 3 条安全摘要且不泄露 path/message/stack/secret；
  online members 只显示最近 5 分钟 active、同 authz_version 会话。
- 人工补账 unknown→delivered、quota consumed、记录/审计/幂等各 1；
  跨租户 404、陈旧 409、tenant B 零写入、provider 调用和重发控件均为 0。
- 全量后端 1408 passed，line 92.79% / branch 80.77%；Admin 318、
  API Client 59 和全 workspace build 通过。
- 证据：[F21-WAVE2-INTEGRATION-TEST.md](../delivery/F21-WAVE2-INTEGRATION-TEST.md)。

## 2026-11-02 F21.01-E 运行日志只读

范围：P-only 安全日志摘要查询与只读页面；多实例聚合、长期保留、告警和删除不包含。

- rev41 新增 `platform.runtime_logs.read` 并只授 platform_admin，upgrade→downgrade→upgrade→check 通过。
- 只读 parser 固定读取 `app.jsonl`/`error.jsonl` 及 1–9 数字轮转，跳过损坏行和符号链接，受行数/字节上限约束。
- `GET /platform-runtime-logs` 要求 P 会话，支持 level/component/event/request_id 和 limit；响应 `private, no-store`；M/S/K 401，缺权限 403。
- 单元 6 passed；隔离 MySQL 集成 6 passed（迁移往返、OpenAPI、API、M/S/K）；
  Client 56 passed；RuntimeLogsView 6 passed；typecheck 通过。
- `RuntimeLogsView` 改为真实 P 页面，无 demo fallback；返回字段不包含 method/path/query/msg/异常帧/文件绝对路径。
- 真实 Chrome 已验证 P MFA 登录、200/`private,no-store`、安全摘要、秘密/
  path/msg 缺席和无 mutation；生产多实例采集与长期保留仍归后续 OPS/T14。
- E/F 合并批次代码 `7401f62` 的全量 CI 通过：后端 1328 passed / line 92.92% /
  branch 80.87%，前端全量通过；仍未合并 `main`。

## 2026-10-29 T14-A 本地加密备份与隔离恢复

范围：单个 `_test` MySQL schema、私有文件目录、AES-256-GCM 加密归档和
全新隔离目标恢复；不关闭 AC21.03 的生产 RPO/RTO。

- manifest v1 记录 migration revision、数据库 dump hash、排序文件 hash、
  关键表计数与 notification/message/job external state。
- backup 前后核对 source 状态，期间业务状态变化即拒绝生成备份。
- restore 要求新 schema、空目录和显式 workers stopped；逐层校验密文、
  安全路径、dump hash、文件集和文件 hash。
- restored counts、migration head 与 external state 必须完全匹配；失败时
  删除新建 schema，不自动启动 worker/provider。
- 真实 Docker MySQL/文件验收：两个租户、2 会话/2 消息、accepted/pending/unknown
  和 1 个 pending Job 保持；unknown `next_attempt_at=null`；1 个 FileRecord
  的 storage key、size、SHA-256 与私有字节保持；源写入停止为显式人工确认；
  2.296 秒完成本地往返。
- 截断密文和已存在目标均被拒绝；生产 RPO/RTO 保持 not_run。
- 最终 Service 1142 passed；审核/备份定向 38 passed；聚合 coverage
  line 92.70% / branch 80.11% 通过。
- T14-A local accepted；REV-040 independent review pending。

## 2026-11-22 F19.01-A 租户文本品牌设置

范围：API19 文本品牌六字段、per-key 候选、同步验证 Job、CAS 激活、
defaults、revision 详情与 rollback。`settings.read` 只读，
`settings.write` 纳入管理员 MFA；媒体、secret、其他 namespace 和平台设置
不在本切片。

- 真实 MySQL 覆盖并发 revision、validation/defaults 幂等、陈旧版本、
  撤权、审计回滚和租户隔离。
- 真实 Chrome 完成候选 v2→Job succeeded→激活→历史回滚、只读成员和租户隔离；
  最终独立后端 1328 passed，line 92.90% / branch 80.61%。
- 远端 ci-fast 与 ci-full 通过；完整 F19 和 AC19.01 仍部分，F19.01-B 继续
  等待 DEC10/DEC13。

## 2026-11-20 F06.02B 入站图片与文档

范围：M-only Evolution image/document webhook、精确 provider 读取、私有
quarantine、ClamAV、附件 DTO/ticket、通用 File 隔离和隐私擦除；不包含媒体
外发、模板、营销、K 发送、群组、音频或视频。

- rev `f0602b1c3d4e` 新增 `message_attachments` 和系统拥有的
  `message_attachment` File；迁移 downgrade/upgrade 和 `alembic check`
  通过；存在媒体 metadata/File 时 downgrade 在任何 DDL 前 fail-closed。
- webhook 只落消息/caption/attachment 元数据；重放不重复。worker 仅按精确
  external message ID 拉取，base64 解码前后均受 10 MiB 限制，声明/探测
  MIME 必须一致；响应流有界，响应 mediaType 必须与 image/document
  attachment 一致。Evolution 响应不回显 key，精确关联由请求体建立。
- fetch/scan 各有五次上限与 lease/generation；generation 隔离私有存储，
  旧 worker 不得删除新 worker 字节；scan retry 不重复 provider fetch，
  且不得把隐私擦除后的 File 从 deleted 复活为 ready。感染字节删除失败进入
  有界清理重试，不静默提交 rejected。
- M `MessageView.attachment` 和 60 秒同 member/M auth session ticket 通过；
  K 不返回 caption/file_id/attachment；通用 File API 对消息附件统一隔离。
- 跨租户使用原 ticket 返回 404；跨 M session/撤权返回 403。
- Contact 媒体消息可从真实预检完成到附件字节、ticket、attachment/message、
  Job 和 receipt；不留外键失败或伪造成功。媒体仍在 scanning 等活动状态时
  Job 保持 retrying，扫描终态后可继续完成。
- HTML/SVG/XML 伪装 `text/plain`、408/425/429 永久化、Provider 无界响应、
  repr 字节泄漏和媒体日志字段漂移均有回归。
- 真实 ClamAV：普通内容 `clean`，完整 EICAR `infected`。API Client 57
  passed；Admin 302 passed；Vue 附件组件和消息工作台定向 16 passed。
- 最终审核修正后真实 MySQL 全量 **1345 passed / 39m54s**，line **92.42%**、
  TOTAL **90%**；Ruff、mypy 198 files、Alembic 往返和文档/契约回归通过。
- 当前 Evolution 无 `open` 实例，真实图片/文档收发和 Chrome 外部截图
  `not_run`；F06.02B 保持 local accepted、GPT technical review passed、
  merge pending，不标 connected。

## 2026-11-26 G6 第三批收尾检查口径（摘要；正文见 TASKS §7）

- 范围：G6 第三批 45 条 legacy 枚举列收紧（3a–3f、3h，每笔 ≤10 列）+ 3g 对 8 个含枚举复合 CHECK 的逐条判定。
- 收口只认四项：专库往返五步 `exit 0`、逐列定向回归、contracts 在 `REQUIRE_MYSQL_TESTS=1` 下 **78+ passed**、`alembic heads` 单头。
- `not_run`（原因与兜底见 [TASKS](../delivery/TASKS.md) §7）：`make check-db`、`make check` 全绿集、`check-media-picker`（stub 模式）、`ci-status`、live 存量盘点；`not_run` 不等于通过。另：D11 picker 有 `HARNESS_REAL=1` 真实后端 + 专库链路历史 14/14（`eab76ee`/`5adfdbc`），本轮未重跑，不据此改本条。
- 最终计数以 stage 4 在**最终 main** 上实跑为准（绑 SHA + 专库名 + `db_remaining`）；本摘要只记口径，不复述数字。
- 本摘要不新增/不改 AC 编号，也不改 `traceability.json` 的机读语义。
## 2026-11-26 G6 第三批收口（45 条全部收紧）

- 范围：G6 第三批 **45 条** legacy 枚举列（3a 8、3b 7、3c 9、3d 7、3e 6、3f 5、3h 3）全部按字节精确 `CAST(... AS BINARY)` 收紧，**值集一个没增删**；3g 对 8 个含枚举复合 CHECK 逐条判定——7 条保留原结构、1 条（`delivery_attempts.outcome`）并入 3h 收紧。
- 状态：45 条**全部已合入 main**（最后一笔 3f+3h `main@efbe324`）；G6 累计 **68 列**（第三批 45 + 此前 23）；`alembic heads` 单头 **`f6c1d4b8e3a7`**。
- 3g 七条复验：**7/7 有结论**并回填 [TASKS §8](../delivery/TASKS.md)（#1/#2/#3 依赖 3b、#7 无依赖、#4 依赖 3e、#5/#6 依赖 3f），每条绑 SHA、库名与命中约束名。
- 终局门禁已在**最终 main `e0970c5`** 上实跑通过：`check-fast`、contracts（DB 口径）、`docs-check`、`alembic heads` 四项 **exit 0**，单头 **`f6c1d4b8e3a7`**，全线 `wa_*_test` 总数 **0**；日志路径、被跑 SHA 与回填边界见 [TASKS §7](../delivery/TASKS.md)，此处不重抄计数。
- `not_run` 维持不变（`make check-db`、`make check` 全绿集、`check-media-picker`、`ci-status`、live 存量盘点）。
- 本记录不新增/不改 AC 编号，也不改 `traceability.json` 的机读语义。
