# API03 本地人工测试清单

日期：2026-10-19。分支：feat/log01-observability。对应 F01.01/F01.02/F03.03、T02、AC03.03。

## 当前环境和账号入口

前端统一使用 http://127.0.0.1:5173/，同一次测试不要混用 localhost。后端容器为 wa-api03-backend；本机 8100 由临时转发进程连接容器内后端，再由已有 Vite 代理提供 /api 请求。本次转发器位于 /tmp/wa_api03_bridge.py，使用 docker exec 转发，仅供本机验收，不能用作部署网关。该终端会话结束后需要重新启动转发器。

测试库：wa_local_acceptance_test。已升级到当前分支 head 20261012audit。不要在人工验收期间运行会清表的完整 pytest。

| 身份 | 页面 | 租户代码 | 用户名或邮箱 | 权限 |
| --- | --- | --- | --- | --- |
| M 租户审批人 | /login | acme-75f5cfba | m.api03@example.test，也可用 m-api03 | support.approve、support.requests.read |
| P 平台申请人 | /support-access → 右上角“平台登录”（/tenants 入口也保留） | 不填；P 登录弹窗没有租户字段 | p.api03@example.test | platform.support.request、platform.tenant.read |
| S 支持会话 | /support-session | 由获批 grant 确定 | 没有独立账号密码 | 仅限 grant 批准的动作和资源 |

账号密码和 TOTP 密钥见本次本地交付凭据，不写入版本库。用认证器手工添加基于时间的 TOTP：6 位、30 秒。Base32 密钥不是验证码；页面填写认证器当前显示的六位数字。

登录用的租户代码是 acme-75f5cfba；支持申请表的“租户 ID”必须填 UUID：6fb790c0-b50b-4280-9437-1c8cf61ee137。这是两个不同字段。

## 按顺序执行

支持访问页直接打开/刷新会恢复有效的 P/M Cookie；批准后 grant ID 自动显示在输入框中，也可手工粘贴。建立 S 后可通过侧栏、地址栏或新标签页进入 /support-session。当前视图和退出 ID 由 GET /support-auth/me 根据 S Cookie 恢复，不依赖 localStorage/sessionStorage，旧缓存会被清理。强制刷新和新标签页无本地数据时仍可展示租户、授权动作、范围资源并退出。

| 编号 | 打开页面并操作 | 预期结果 |
| --- | --- | --- |
| MAN01 | /login：填 M 租户代码、邮箱、密码，点击登录，再填 M 的六位 TOTP 并点击“验证并登录” | 登录返回 202 挑战，MFA 返回 200；浏览器获得 wa_session |
| MAN02 | /support-access：点击右上角“平台登录”，填 P 邮箱、密码，再填 P 的六位 TOTP | MFA 返回 200，显示“平台 P 会话已建立”，申请表和“提交支持申请”按钮可见；保留 M Cookie，同时有 wa_platform_session。刷新本页后申请表仍可见 |
| MAN03 | /support-access：按下面的表单值提交支持申请 | POST 返回 201；新申请 decision=pending；批准之前不产生 S Cookie |
| MAN04 | 留在 /support-access，找到刚提交的 pending 行，点击“批准” | 使用现存 M 会话审批，POST 返回 201；已批准的授权 ID 自动填入 grant ID，列表刷新为 approved；批准本身不创建 S 会话 |
| MAN05 | 保持申请表中的租户 ID，确认 grant ID 已填写，点击“建立 S 支持会话” | POST 返回 201；提示 S 会话已建立，出现 wa_support_session，M/P Cookie 不被覆盖。缺少 ID 时显示明确提示，不再无声返回 |
| MAN06 | 用侧栏、地址栏或新标签页进入 /support-session，再强制刷新一次 | 页面先显示“检查中”，support-auth/me、S CSRF 与获批动作的只读 GET 返回 200；租户为 acme-75f5cfba，成员表包含 API03 M Approver，组织表包含 API03 acceptance root；没有“缺少会话信息”提示，退出按钮可用，没有编辑、发送、改密、授权、删除业务资源按钮 |
| MAN07 | /support-session 点击“退出 S 会话” | DELETE 返回 204；S Cookie 清除；S 读接口返回 401；M/P 的 me 接口仍返回 200 |
| MAN08 | MAN07 退出 S 后，直接打开 /members | M 会话仍有效，但没有 members.read。页面可打开，必须明确显示“HTTP 403 · FORBIDDEN · 权限不足”及 trace_id；不显示成员数据或邀请/编辑/停用按钮。退出 S 不等于退出 M |
| MAN09 | 新建无痕窗口直接访问 /api/v1/support/members 和 /api/v1/support/organizations | 都返回 401 AUTH_REQUIRED，不返回数据 |

MAN03 表单值：

- 租户 ID：6fb790c0-b50b-4280-9437-1c8cf61ee137
- 申请原因：API03 本地浏览器人工验收
- 请求动作：members.read,organizations.read
- 资源范围 JSON：


    {"member_ids":["a89c72e1-86e1-4ca9-8830-9087a7f39687"],"organization_ids":["36fcfc40-cc29-11f1-a9c2-6e3c217fc116"]}

## 查看和记录结果

浏览器 F12 → Network → Fetch/XHR，保留请求记录。记录编号、实际状态码、trace_id 和页面提示。登录第一次返回 202 是 MFA 挑战；200/201 表示对应读取或创建成功；401 表示缺少或失效会话；403 表示权限不足；409 表示版本或状态冲突。500、502、socket hang up、连接重置都不是通过结果。

数字 HTTP 状态码通常不会直接显示在业务页面或 JSON 中。按 F12 打开 Network（网络），先勾选 Preserve log（保留日志），再执行测试，查看请求行的 Status（状态）列；点击请求 → Headers（标头）→ General（常规）→ Status Code（状态码）。MAN07 应看 DELETE /api/v1/support-sessions/{id} 的 204，MAN08 看 GET /api/v1/members 的 403；地址 /members 的 HTML 为 200 不代表成员数据权限通过。

MAN09 是直接打开 API 地址的导航请求：在 Network 选择 All（全部）或 Doc（文档），不要只选 Fetch/XHR。响应正文的 error.code=AUTH_REQUIRED 是业务错误码，不是数字 HTTP 状态；Network 应显示 401。两条响应各有自己的 trace_id，值不同正常。204 表示成功无正文，JSON 为空是预期。

创建/审批请求应携带对应会话 CSRF 和 Idempotency-Key，审批还应携带 If-Match。不要分享 Cookie 值、登录请求中的密码或 MFA 验证码。

## 当前限制和验收边界

- 此轮账号只覆盖 API03 支持申请/审批。P 没有租户创建/编辑权限；M 没有组织、成员、角色管理权限，不用这两个账号验收其他管理功能。
- F04–F22 业务页面仍是 demo-only，本轮不验收真实消息、联系人、营销、模板发布、分析、套餐或支付。
- 当前支持申请页面没有授权撤销入口；移动视口与独立审批人跨浏览器交接仍未完成验收，不能因桌面正向流程通过改为整体 connected。新标签页恢复 S 已补验通过；有效的旧 S Cookie 同样能从服务器恢复，不再要求返回支持页重新建立。
- 重复批准已批准申请，当前实现优先检查已决状态，返回 409 STATE_CONFLICT；仅对仍 pending 的申请使用旧版本时才是 409 VERSION_CONFLICT。
- 已提供可复制和粘贴的 grant ID 输入；独立操作者跨浏览器交接尚未执行独立浏览器验收，不能据同页流程通过推断通过。

## 本轮已执行的 HTTP 证据

2026-10-19，通过真实 Vite 入口 127.0.0.1:5173 执行了 24 项 HTTP 断言，退出码 0：P/M 密码与 MFA、两套 CSRF、租户列表、M 无权读取成员返回 403、申请 201、待办列表 200、审批 201、重复批准 409、S 签发 201、S CSRF 200、范围内成员/组织数据精确匹配、M Cookie 单独读 S 返回 401、S 退出 204、退出后 S 返回 401、M/P me 保持 200、重新签发 S、M 撤销 grant 204、S 立即返回 401。

执行脚本：/tmp/wa_api03_acceptance.py；机器结果：/tmp/wa-api03-http-results.json。这些是 HTTP 证据，不能代替浏览器点击、布局、刷新恢复或 Cookie UI 的人工检查。API03 继续保持 adapter-ready。

## 2026-10-19 页面缺陷修复后的真实 Chrome 复验

用户发现申请按钮缺失。根因是支持页只读取内存中的平台状态，未恢复 Cookie，也没有本页平台登录入口；审批列表错误未显示，全局横幅又把所有页面标为未接入。已复用 PlatformAuthPanel、初始化 P/M 会话、显示 API 错误和 trace_id、增加刷新列表按钮与明确的 grant ID 输入，并按接入注册表显示横幅。

新增页面回归先执行得到 4 条预期失败，再修复实现。最终 Admin 132 passed；typecheck/lint/build 通过。独立 Chrome 经真实 DOM 表单验证：M 登录、支持页 P 登录、刷新恢复 P/M、申请提交入表、审批填入 grant、建立 S、侧栏导航到 S 并显示圈定成员/组织、退出 S 后 P/M/S 状态分别为 200/200/401。脚本 /tmp/wa_api03_browser_check.py 退出码 0，结果 /tmp/wa-api03-browser-result.json；截图 /tmp/api03-request-approval.png、/tmp/api03-support-session.png。

这是桌面正向流程的浏览器证据；S 强制刷新恢复已在下述回归中补验。移动视口、页面撤销、独立审批人跨浏览器交接尚未全部验收，整体仍为 adapter-ready。

## 2026-10-19 S 页面直接访问与刷新恢复回归

以下为首次修复的历史记录，其中 sessionStorage 恢复方案已被下节服务端恢复替代。

用户反馈创建 S 成功但直接打开页面显示“未建立”。原页面仅在内存已认证时调用 load，刷新后 unknown 状态不会验证 Cookie。现进入页面无条件验证 S Cookie，403 动作拒绝不被误判成身份失效，401 清除旧数据，500 显示错误与 trace_id 并提供重试。已批准动作只读按会话允许集合调用，缓存不参与服务端权限判定。

回归先得到 7 条预期失败；最终 Admin 143 passed、typecheck/lint/build 通过。独立 Chrome 重跑真实表单，创建 S 后使用地址栏打开 /support-session、强制刷新、验证指定成员/组织仍可读且退出按钮可用，退出后 P/M/S 状态为 200/200/401，脚本退出码 0。结果和截图仍保存在 /tmp/wa-api03-browser-result.json、/tmp/api03-support-session.png。未修改 API/DDL 或添加新的恢复端点。

## 2026-10-19 无浏览器缓存的 S 当前会话恢复

用户再次遇到有效 Cookie 能读数据但退出 ID 丢失。根因是前端缓存无法可靠恢复服务端会话，当前已删除此依赖，新增 GET /api/v1/support-auth/me（S Cookie、no-store、既有六字段白名单）。页面加载和退出使用服务器当前 ID；不存 token/CSRF，也不再缓存会话 DTO。缓存为空、损坏或与 Cookie 不一致均不能改变服务端权限。

已通过真实 Chrome：M/P 表单登录、申请/批准/S 创建后清空全部 localStorage/sessionStorage，新开标签页恢复 S 租户/动作和范围数据，无缺失信息警告，强制刷新后退出按钮可用；退出 P/M/S=200/200/401，再刷新仍未认证且无旧数据。独立 MySQL 新增 8 条集成验证 Cookie-only 恢复、DTO 精确六键、no-store、自身退出、原 P 保留、grant 撤销/过期/P 撤销拒绝、错误 audience/无效 Cookie；与浏览器同用的人工数据库没有清表。

完整功能分支回归：494 passed（310.91s），line 96.62%、branch 90.14%，覆盖率门禁通过。API Client 22 passed、Admin 144 passed，typecheck/lint/build、Ruff/mypy 通过；OpenAPI+TS 重生成幂等。当前有效 Cookie 只需刷新 S 页即可恢复，无需重新建立 S。

## MAN07–MAN09 用户反馈与成员页权限回归

用户报告 MAN07 及之前页面结果符合预期，记录为用户确认通过；MAN09 两个无痕端点响应 AUTH_REQUIRED，trace_id 分别为 a59d81ee-f7b4-405e-8f90-d4b67e93db4f、7138a1b1-f377-4073-9276-aeea737b3ea6，业务错误码符合预期，数字状态码需在 Network 查看。MAN08 发现页面没有权限提示，旧页面未恢复 M 且可能自动显示演示成员，或吞掉成员 API 的 403。

已修复成员页直接访问恢复 M、显示 HTTP 状态/业务错误码/trace_id、按权限隐藏写按钮；无会话或 API 失败不自动回退演示，演示仅在明确点击后显示。4 条回归先失败后通过；Admin 148 passed，typecheck/lint/build 通过。真实 Chrome 在退出 S 后进入 /members，实际 GET /api/v1/members=403 FORBIDDEN，页面显示错误且无成员/写按钮。复测结果见 /tmp/wa-api03-browser-result.json，截图 /tmp/api03-members-forbidden.png。
