# 负向覆盖：403 缺口清单（按模块 · 四类来源）

- 统计基准：**main `@ 5123b01`**。本文件的格数、来源行号都在该 SHA 上实测；取数时 `git rev-parse HEAD` 前后同一、扫描器连跑两次逐位相同。**表内数字随测试进 main 变化，引用前一律现跑**，并同时标注你跑的那个 main SHA 与脚本 sha。
- 扫描器：`scripts/check_negative_coverage_status.py`，**v8 = `0512cacad50892deaed0b2fcd3c43e122236a5abed94b5cb49409624e0edc669`**（跑之前先 `sha256sum` 核对，抄本文的 sha 不算核对）。
- 取数三步（防读到正在写的树）：`git rev-parse HEAD` → 扫第一次 → 立刻再扫第二次；两次逐位相同才采用，不同就等树静止重做。
- 六行 `@ 5123b01`（`reachable / covered / gap`）：

```
401 189/100/89   403 186/106/80   404 123/64/59
409  87/79/  8   422 182/69/113  428  40/40/ 0
```

- **分母：`403` 缺口 = 80 格 = perm 67 / origin 9 / csrf 2 / biz 2；四类来源都追不到的 = 0 格。** 80 不是「声明数」，也不含不可达格——这 80 格每一格都能在代码里指出一条真实 `raise … status_code=403` 的路径。

## 1. 判据：四类来源，**按「反证怎么造」分类，不按函数名分类**

| 类别 | 403 从哪来 | 反证怎么造（同一 op 必须能拿到非 403） |
| --- | --- | --- |
| `perm` | `_require_permission(...)`；**以及内联权限判断**（例：`workspace/api.py:36-37` 的 `if "tenant.read" not in set(permissions): raise …403`） | 换一个**带该权限码**的 actor，期望 200/201/204 |
| `csrf` | `check_csrf(...)`（`identity/api.py:230`；内含 `same_origin` + `X-CSRF-Token` 比对，两处都是 403） | **同源 Origin 与正确 `X-CSRF-Token` 同时满足**。只给 token 不给同源仍 403；只同源不给 token 也 403 |
| `origin` | 内联 `if not same_origin(request): raise ServiceError(FORBIDDEN, "Origin 校验失败", status_code=403)`，常见于 O 面端点（`login` / `mfa/*` / `password-resets*`） | 用同源 Origin（测试里 `http://testserver`）重发，期望进入正常业务分支 |
| `biz` | 业务/资源规则显式 403（例：`files/downloads.py:381` `DOWNLOAD_SUBJECT_MISMATCH`） | 把触发条件改合法（换成本人会话签发的票据），期望 2xx |

判「不可达」只有一种情况：**上表四类在这一 op 的 handler 闭包里一条都追不到**。`@ 5123b01` 上这样的格是 **0**。只按「缺权限 + 缺 CSRF」两类判定的做法会误标 13 格（`origin 9 + biz 4`）；旧版把 `workspace/api.py` 两格记作 `biz` 也是错的——那是内联权限判断，反证与 `perm` 同形。

注：`dashboard` / `products` 两格**实现上是内联判断**（`workspace/api.py:36-37` 直接判 `tenant.read`，不是 `_require_permission`），
分类按「反证怎么造」归 `perm`——反证是换带 `tenant.read` 的 actor 拿 200。**不要按函数名重新把它算回 `biz`。**

## 2. 模块汇总（80 格）

| 格数 | 模块 | 来源分布 |
| --- | --- | --- |
| 10 | `visitor-conversations` | perm=10 |
| 8 | `auth` | csrf=2 origin=5 perm=1 |
| 6 | `settings` | perm=6 |
| 5 | `campaigns` | perm=5 |
| 5 | `contacts` | perm=5 |
| 5 | `tenants` | perm=5 |
| 4 | `contact-imports` | perm=4 |
| 4 | `platform-auth` | origin=4 |
| 3 | `announcements` | perm=3 |
| 3 | `keyword-rules` | perm=3 |
| 2 | `api-keys` | perm=2 |
| 2 | `dictionaries` | perm=2 |
| 2 | `file-downloads` | biz=2 |
| 2 | `files` | perm=2 |
| 2 | `keyword-scans` | perm=2 |
| 2 | `message-templates` | perm=2 |
| 2 | `notification-logs` | perm=2 |
| 2 | `privacy-requests` | perm=2 |
| 1 | `content-presets` | perm=1 |
| 1 | `conversations` | perm=1 |
| 1 | `dashboard` | perm=1 |
| 1 | `file-uploads` | perm=1 |
| 1 | `keyword-monitor` | perm=1 |
| 1 | `keyword-view-baselines` | perm=1 |
| 1 | `message-attachments` | perm=1 |
| 1 | `messages` | perm=1 |
| 1 | `platform-jobs` | perm=1 |
| 1 | `platform-runtime-logs` | perm=1 |
| 1 | `products` | perm=1 |

## 3. 逐格表（80 格 · 全 `REACHABLE`）

路径一律省略 `/api/v1` 前缀，`{p}` 表示路径参数段（`{param}`）。来源列的点分路径相对 `Service/app/modules/`。
| 模块 | op | 403 来源（行号） | 判定 |
| --- | --- | --- | --- |
| `announcements` | `GET/announcements/organizations` | `perm announcements/api.py:45` | **COVERED @ 2fa12f8** |
| `announcements` | `DELETE/announcements/{param}` | `perm announcements/api.py:45` | **COVERED @ 2fa12f8** |
| `announcements` | `PATCH/announcements/{param}` | `perm announcements/api.py:45` | **COVERED @ 2fa12f8** |
| `api-keys` | `DELETE/api-keys/{param}` | `perm developer/api.py:49` | 可达 |
| `api-keys` | `POST/api-keys/{param}/rotate` | `perm developer/api.py:49` | 可达 |
| `auth` | `POST/auth/mfa/enrollments` | `origin identity/api.py:436 in start_enrollment()` | 可达 |
| `auth` | `POST/auth/mfa/enrollments/{param}/confirm` | `origin identity/api.py:463 in confirm_enrollment()` | 可达 |
| `auth` | `POST/auth/mfa/step-up` | `csrf identity/api.py:381` | 可达 |
| `auth` | `POST/auth/mfa/verify` | `origin identity/api.py:302 in mfa_verify()` | 可达 |
| `auth` | `POST/auth/password-resets` | `origin identity/api.py:484 in request_password_reset()` | 可达 |
| `auth` | `POST/auth/password-resets/confirm` | `origin identity/api.py:506 in confirm_password_reset()` | 可达 |
| `auth` | `DELETE/auth/sessions/{param}` | `perm identity/api.py:420` | 可达 |
| `auth` | `POST/auth/switch-tenant` | `csrf identity/api.py:363` | 可达 |
| `campaigns` | `GET/campaigns` | `perm campaigns/api.py:44` | 可达 |
| `campaigns` | `POST/campaigns` | `perm campaigns/api.py:44` | 可达 |
| `campaigns` | `GET/campaigns/{param}/validations/{param}` | `perm campaigns/api.py:44` | 可达 |
| `campaigns` | `GET/campaigns/{param}` | `perm campaigns/api.py:44` | 可达 |
| `campaigns` | `PATCH/campaigns/{param}` | `perm campaigns/api.py:44` | 可达 |
| `contact-imports` | `GET/contact-imports/{param}` | `perm contact_imports/api.py:43` | 可达 |
| `contact-imports` | `POST/contact-imports/{param}/confirm` | `perm contact_imports/api.py:43` | 可达 |
| `contact-imports` | `PATCH/contact-imports/{param}/row-resolutions` | `perm contact_imports/api.py:43` | 可达 |
| `contact-imports` | `GET/contact-imports/{param}/rows` | `perm contact_imports/api.py:43` | 可达 |
| `contacts` | `GET/contacts/{param}` | `perm contacts/api.py:36` | **COVERED @ ad06016** |
| `contacts` | `PATCH/contacts/{param}` | `perm contacts/api.py:36` | **COVERED @ ad06016** |
| `contacts` | `GET/contacts/{param}/consents` | `perm contacts/api.py:36` | **COVERED @ ad06016** |
| `contacts` | `POST/contacts/{param}/consents` | `perm contacts/api.py:36` | **COVERED @ ad06016** |
| `contacts` | `POST/contacts/{param}/opt-out` | `perm contacts/api.py:36` | **COVERED @ ad06016** |
| `content-presets` | `GET/content-presets/{param}` | `perm content_presets/api.py:36` | 可达 |
| `conversations` | `GET/conversations/{param}/reply-bases` | `perm conversations/api.py:51` | 可达 |
| `dashboard` | `GET/dashboard` | `perm workspace/api.py:37 (inline _require_tenant_read)` | 可达 |
| `dictionaries` | `GET/dictionaries/{param}` | `perm dictionaries/api.py:45` | 可达 |
| `dictionaries` | `PATCH/dictionaries/{param}` | `perm dictionaries/api.py:45` | 可达 |
| `file-downloads` | `GET/file-downloads/{param}` | `biz files/downloads.py:381 in authorize_private_file_download()` | 可达 |
| `file-downloads` | `HEAD/file-downloads/{param}` | `biz files/downloads.py:381 in authorize_private_file_download()` | 可达 |
| `file-uploads` | `PUT/file-uploads/{param}` | `perm files/api.py:49` | 可达 |
| `files` | `GET/files/{param}` | `perm files/api.py:49` | 可达 |
| `files` | `POST/files/{param}/complete` | `perm files/api.py:49` | 可达 |
| `keyword-monitor` | `GET/keyword-monitor/summary` | `perm keywords/api.py:46` | 可达 |
| `keyword-rules` | `DELETE/keyword-rules/{param}` | `perm keywords/api.py:46` | 可达 |
| `keyword-rules` | `GET/keyword-rules/{param}` | `perm keywords/api.py:46` | 可达 |
| `keyword-rules` | `PATCH/keyword-rules/{param}` | `perm keywords/api.py:46` | 可达 |
| `keyword-scans` | `POST/keyword-scans` | `perm keywords/api.py:46` | 可达 |
| `keyword-scans` | `GET/keyword-scans/{param}` | `perm keywords/api.py:46` | 可达 |
| `keyword-view-baselines` | `POST/keyword-view-baselines` | `perm keywords/api.py:46` | 可达 |
| `message-attachments` | `GET/message-attachments` | `perm files/api.py:49` | 可达 |
| `message-templates` | `GET/message-templates` | `perm message_templates/api.py:42` | 可达 |
| `message-templates` | `GET/message-templates/{param}` | `perm message_templates/api.py:42` | 可达 |
| `messages` | `POST/messages/{param}/attachment-tickets` | `perm conversations/api.py:51` | 可达 |
| `notification-logs` | `GET/notification-logs` | `perm notifications/api.py:65` | 可达 |
| `notification-logs` | `GET/notification-logs/{param}` | `perm notifications/api.py:96` | 可达 |
| `platform-auth` | `POST/platform-auth/login` | `origin identity/platform_api.py:65 in login()` | 可达 |
| `platform-auth` | `POST/platform-auth/mfa/enrollments` | `origin identity/platform_api.py:158 in start_enrollment()` | 可达 |
| `platform-auth` | `POST/platform-auth/mfa/enrollments/{param}/confirm` | `origin identity/platform_api.py:187 in confirm_enrollment()` | 可达 |
| `platform-auth` | `POST/platform-auth/mfa/verify` | `origin identity/platform_api.py:93 in mfa_verify()` | 可达 |
| `platform-jobs` | `GET/platform-jobs/{param}` | `perm platform_jobs/api.py:112` | 可达 |
| `platform-runtime-logs` | `GET/platform-runtime-logs` | `perm runtime_logs/api.py:33` | 可达 |
| `privacy-requests` | `GET/privacy-requests/{param}/export` | `perm privacy/api.py:238` | 可达 |
| `privacy-requests` | `POST/privacy-requests/{param}/reject` | `perm privacy/api.py:172` | 可达 |
| `products` | `GET/products` | `perm workspace/api.py:37 (inline _require_tenant_read)` | 可达 |
| `settings` | `POST/settings/branding/defaults` | `perm settings/api.py:74` | 可达 |
| `settings` | `POST/settings/{param}/activate` | `perm settings/api.py:74` | 可达 |
| `settings` | `GET/settings/{param}/revisions` | `perm settings/api.py:74` | 可达 |
| `settings` | `GET/settings/{param}/revisions/{param}` | `perm settings/api.py:74` | 可达 |
| `settings` | `POST/settings/{param}/rollback` | `perm settings/api.py:74` | 可达 |
| `settings` | `POST/settings/{param}/validate` | `perm settings/api.py:74` | 可达 |
| `tenants` | `GET/tenants` | `perm identity/platform_tenants_api.py:79` | 可达 |
| `tenants` | `GET/tenants/{param}` | `perm identity/platform_tenants_api.py:120` | 可达 |
| `tenants` | `GET/tenants/{param}/domains` | `perm identity/platform_tenants_api.py:182` | 可达 |
| `tenants` | `POST/tenants/{param}/domains` | `perm identity/platform_tenants_api.py:204` | 可达 |
| `tenants` | `POST/tenants/{param}/domains/{param}/verify` | `perm identity/platform_tenants_api.py:228` | 可达 |
| `visitor-conversations` | `GET/visitor-conversations` | `perm web_support/api.py:39` | 可达 |
| `visitor-conversations` | `GET/visitor-conversations/{param}` | `perm web_support/api.py:39` | 可达 |
| `visitor-conversations` | `POST/visitor-conversations/{param}/close` | `perm web_support/api.py:39` | 可达 |
| `visitor-conversations` | `POST/visitor-conversations/{param}/hide-before` | `perm web_support/api.py:39` | 可达 |
| `visitor-conversations` | `GET/visitor-conversations/{param}/messages` | `perm web_support/api.py:39` | 可达 |
| `visitor-conversations` | `POST/visitor-conversations/{param}/messages` | `perm web_support/api.py:39` | 可达 |
| `visitor-conversations` | `POST/visitor-conversations/{param}/read` | `perm web_support/api.py:39` | 可达 |
| `visitor-conversations` | `POST/visitor-conversations/{param}/resolve` | `perm web_support/api.py:39` | 可达 |
| `visitor-conversations` | `POST/visitor-conversations/{param}/transfer` | `perm web_support/api.py:39` | 可达 |
| `visitor-conversations` | `POST/visitor-conversations/{param}/wait` | `perm web_support/api.py:39` | 可达 |

## 4. 落地流水（本表之后的变化，引用时按最新 main 现跑）

- `5123b01`：**本表基线，80 格**（本文所有格数与行号以此为准）。
- `39c479a → 2fa12f8`（announcements 三格：`organizations` / `PATCH` / `DELETE`）已合入：`403` covered `106→109`、缺口 `80→77`，`announcements` 三行清空。
- `906c6af → ad06016`（contacts 五格）已合入：`403 186/114/72`（缺口 `77→72`）。该 SHA 上实测两次扫描逐位相同、`git rev-parse HEAD` 前后一致；其余五行逐位未动（`401 189/100/89`、`404 123/64/59`、`409 87/79/8`、`422 182/69/113`、`428 40/40/0`）。
- 因此**当前缺口 72 的逐格清单不在本文**：本文表是 `5123b01` 快照。要引用当前缺口，按第 0 条现跑重取，不要拿 80 减 8 当清单。

### 4.1 已落地（已从缺口移除，判定列标 `COVERED @ <落地 SHA>`）

| 落地 SHA | 格 | 测试文件 |
| --- | --- | --- |
| `2fa12f8` | `announcements` 3 格：`GET /organizations`、`PATCH /{p}`、`DELETE /{p}` | `Service/tests/integration/announcements/test_403_announcements_rbac.py` |
| `ad06016` | `contacts` 5 格：`GET /{p}`、`PATCH /{p}`、`GET /{p}/consents`、`POST /{p}/consents`、`POST /{p}/opt-out` | `Service/tests/integration/validation/contacts/test_contacts_403.py` |

标了 `COVERED` 的 8 行**不要再写同格用例**；要复核只跑上面两个文件。其余 **72 行仍是 `@ 5123b01` 的缺口快照**，逐格写入前先按第 0 条现跑，确认该格还在缺口里（今晚已出现两次同一格两人各写一遍）。

## 5. 一条口径核销

`6f001ea` 上的旧口径是 **96 格**。差额 16 格不是「漏算」，是 `6961e63 → f73ba23` 那笔「循环 URL 字面化」把**既有断言照进了扫描器**：`connections 9 + conversations 4 + provider-configs 3 = 16`，与 `403 covered 90→106` 逐位相符。**再有人引 96，按旧口径退回。**

## 6. 与其它文档的关系

- 状态码口径总则（分母 = 可达数、版本差异）在 `docs/quality/NEGATIVE-COVERAGE-STATUS-CRITERIA.md`；本文件只承载 `403` 这一码的缺口清单与来源分类，不复制口径表。
- 判据行号绑定 `@ 5123b01`；离开这个 SHA，行号可能漂移，引用须同时给 SHA。


## 7. 判据补充（2026-11-28，403 线收口前定稿）

### 7.1 biz 类 403 必须绑定 `code`（不是只 `message`，也不是只状态码）

实例：`file-downloads` 两格的首版用例只断 `403`。摘掉主体校验后，**HEAD 那格仍然绿**
——请求落到同一函数后面的权限策略门，仍是 403，只是文案从「下载身份与会话不匹配」
变成「下载权限已失效」。也就是这个状态码在同一函数里有两个来源，只断状态码等于
对「主体绑定」这条业务约束没有保护。

为什么不能只断 `message`：`settings` 里同一句「配置项不存在」出现两次、对应两个码
（`registry.py:57` 404 与 `:138` 422）。**同一句文案可以对应两个码**，所以判据落到
`code` 上，`message` 只作辅助。

perm 类 403 例外可以只断状态码：它的替代解释已被「同租户、只差一个权限码的 actor」
构造排除。

`HEAD` 响应不带实体，该类格只能断「状态码 + 空体」；这是方法本身的限制，
要在用例里写明，不能当成等价保护。

### 7.2 URL 不落变量

动态票据等路径必须写成**字面前缀 + f-string**：

```python
client.get(f"/api/v1/file-downloads/{ticket}")   # 扫描器记 2 格
url = f"/api/v1/file-downloads/{ticket}"
client.get(url)                                  # 扫描器记 0 格
```

同一棵树、同一份断言，只差写法。前几批「工具看不见」是事后发现的；这一条是
**写的时候就能避开**的，应作为新用例的第一条自检。

### 7.3 “404 缺口 N”指端点级，不是出口级

六行统计的是「端点 × 码」的可达性。一个端点可以有多个 404 出口、甚至同层两种码
（`Service/app` 下 404 抛点共 137 处，按四层分布：路径/命名空间解析、资源取行、
关联归属、租户与域层）。因此「404 缺口 22」只表示**22 个端点还没有任何 404 断言**，
不表示「已有断言的端点把所有 404 出口都覆盖了」。引用该数时必须带这句限定。

实例：`PUT /settings/{ns}/{key}` 用「已知命名空间 + 未知 key」打得到 422
（`registry.py:138` 同文案不同码），该端点的 404 只在命名空间层可达。
「这个端点有 404」不等于「随便给个不存在的子资源就得 404」。

### 7.4 写负向用例前先列“门清单”

一个 handler 在目标门前后往往还有别的门。负向请求只要先撞上其中任何一道，就拿不到
目标码——**此时用例看起来是红的，但测的不是你要测的东西**。要求：

1. 动手前把该 handler 从 `_actor` 读到写路径，逐道列出会响应的门：认证 401、
   Origin/CSRF 403、`_require_permission` 403、`If-Match` 428/400、FastAPI 请求校验
   422、以及目标门之后**业务层**的 403/404/409。
2. 为每道门准备绕开条件（合法 body、带 CSRF 头、给 `If-Match`、同租户真实对象等）。
3. 门清单写进用例文件头，回执里点名“我绕开了哪几道、为什么绕得开”。列不出清单，
   就说明这个 handler 还没读明白，不要动手写。

已发生的实例（同一个代价：参数带错，测不到目标门）：

- `disposition`：400 在 `_guard` 之前，负向先被 400 拦下，认证门根本没跑到。
- `keyword-hits`：`content_query` 的 403 在权限门**之后**（缺 `messages.read`），只落
  第二道 403，会被误读成目标门已覆盖。
- `content-presets` / `keyword-rules`：`PATCH` 的 `minProperties: 1` 先给 422，空 body
  的负向到不了权限门。
- `keyword-scans`：`to_at > from_at` 的窗口校验在 handler 内，必须构造合法窗口。
- `privacy-requests/{id}/reject`（本线实测，`Service/app/modules/privacy/api.py:171-179`）：
  `_actor(401) → _require_permission(privacy.approve, 403) → check_csrf(403) →
  _if_match_version(428/400) → service`。因此零权限成员即使不带 CSRF 头、不带
  `If-Match`，也只会落目标 403——**门序本身就是一条要写进用例的断言**，不是运气。

反过来说：门序一旦被写进文件头，用例的 403 就带上了“为什么不是别的门”的解释；
将来有人把查找提到权限门之前，这条例句会先红在那句解释上。

### 7.5 造 actor 之前先确认它的登录路径：权限面决定 200 还是 202+MFA

这是 7.4 的**准备动作**，比门清单更早一步：actor 还没登录成功，谈不上“绕门”。
机制（P1 冻结的管理员语义，`identity/security.py:78-95`）：

* 成员的有效权限**不含**任何 `ADMIN_PERMISSIONS`（`security.py:81`）
  → `POST /auth/login` 直接 **200** 发会话，随后 `GET /auth/csrf` 取 token。
* 含任一管理类权限（`roles.update`、`members.update`、`api_keys.rotate`、
  `organizations.update` 等）→ 登录返回 **202 + challenge**
  （判定在 `identity/services/authentication.py:137`，响应在 `identity/api.py:288`），
  必须先 `POST /auth/mfa/verify`（TOTP）才拿到会话；MFA 未绑定时只给 enrollment 流程。

**后果**：helper 只断言 `200` 时，用管理员 actor 会直接死在“拿不到会话”，后续请求全 401。
症状看起来像「权限门没生效」或「这个 actor 没权限」，**实际是登录路径没走完**——
排查方向会被带偏一整轮。

做法：

1. 写用例前先列 actor 的权限码，判断它是否与 `ADMIN_PERMISSIONS` 相交。
2. login helper **两个分支都要接住**：`202 → challenge_id + TOTP → /auth/mfa/verify → 200`；
   `200` 直接用。只接一支，换 actor 就会假红/假绿。
3. 负向 actor **优先用缺码或零权限成员**（登录 200 直发）：既省掉 TOTP，也让 403
   只可能来自权限门——替代解释在准备阶段就被排除。
4. 正向对照才用持码 actor，并且必须走完 MFA；回执里点名「负向 actor 走的是哪条登录路径」。

实例（两端都有实证）：

* `roles` 两格（`99b6adb`）：`roles.update ∈ ADMIN_PERMISSIONS`，所以 PATCH 的正向对照
  必须 `202 → TOTP → verify`，否则只拿到 202、没有会话；负向用缺码成员 200 直发。
* `contact-imports` 两格（`4c0aed4`）：负向 actor `no_permission` 零权限，登录 200 直发，
  403 只可能来自 `contacts.import` 门。
* `privacy-requests` 两格（`f68a308`）：同一批里 `requester`（持码）走 202+MFA、
  `reader`（零权限）走 200——helper 两个分支都在同一次运行里被走到。

### 7.6 文件大小 / sha256 必须绑它落地的那笔 SHA（三版并列，不许只留最新）

同一个文件会被后续笔次继续改，所以「这个脚本 4982 B / sha256 `88f68f76…`」这种句子，
**离开落地的 merge SHA 就没有意义**。`merge_one.sh` 一个文件同时存在三套数，
各自都对、各自绑不同的笔：

| 版本 | 大小 / sha256 | 落地 |
| --- | --- | --- |
| 初版（装闸门） | 4802 B / `2a0315a3…` | `b0fbf9f` |
| 根校验补丁 | 4982 B / `88f68f76…` | `5ff60ca` |
| flock 补丁 | 5668 B / `9d90538e…` | `2ae4249` |

写法要求：

1. 任何大小 / sha256 / 行数出现在回执或台账，必须能指到「哪笔落地 + 哪个 SHA」；
   指不到就写 `not_available`，不许写估计值。
2. 同一对象迭代过，**三版并列保留**；只留最新会让下一个人把旧引用当错数追查。
3. 引用别人回执里的大小/sha256 时，先 `git ls-tree main -- <path>` 取当前 blob 再比，
   别拿旧回执的数对当前 main。

## 8. 剩余 10 格的可达性定性（快照 @ `96eb346`，403 `186/176/10`）

判定方法：逐格读 handler 的第一句 guard，确认它**无条件执行**（不是共享样板
`ERROR_RESPONSES` 声明出来的）。结论：**10 格全部可达，没有一格需要退回
「不可达 / 共享样板」**。所以这 10 格可以直接派单写用例，不必再用“盲区”这个词。

共性：

* 期望一律 `403 + code == "FORBIDDEN"`；权限门文案 `权限不足`
  （`identity/api.py:175-179`；workspace 同码同文案的 `_require_tenant_read` 在
  `workspace/api.py:35-39`），Origin 门文案 `Origin 校验失败`（`identity/api.py:203-217`）。
* 负向 actor：M 面用同租户「零权限成员」或「只持一个无关码的成员」，登录直接 200（§7.5）；
  P 面用 `platform_actor_factory(permissions=(...))`（`platform_jobs/conftest.py:25`，
  自带 `202 → MFA verify`），CSRF 走 `GET /platform-auth/csrf`。
* RED 写法：**不要删 guard 行**（会把依赖解包一起弄坏）；把该格的权限码改成负向 actor
  恰好持有的那个码，门放行后只让这一格红。落点是门后的下一道门（多为 404/500），不是放行。

| # | 端点 | 门（文件:行） | 构造 | RED 锚点（count=1） |
| --- | --- | --- | --- | --- |
| 1 | `GET /conversations/{id}/reply-bases` | `conversations/api.py:289` `_guard(…, "messages.read")` | 同租户零权限成员；id 合法 UUID | 码改 `files.read`，锚点带 `row = outbound.list_reply_bases(` |
| 2 | `GET /dashboard` | `workspace/api.py:42` `_require_tenant_read(_actor(request))` | 零权限成员（缺 tenant.read） | 整行改 `_actor(request)`，锚点带 `# T10` |
| 3 | `GET /products` | `workspace/api.py:64` 同门 | 同上 | 锚点带 `return SingleEnvelope(data=list(PRODUCT_CATALOG)` |
| 4 | `PUT /file-uploads/{token}` | `files/api.py:176` `_guard(…, "files.write", mutation=True)` | 持 `files.read` 的成员；带 Origin+CSRF（权限门在 check_csrf 之前） | 码改 `files.read`，锚点带 `raw_length` 两行 |
| 5 | `POST /files/{id}/complete` | `files/api.py:203` 同码 | body `{"sha256": <64 hex>}` 合法 | 码改 `files.read`，锚点带 `data = service.complete_file(` |
| 6 | `GET /message-attachments` | `files/api.py:341` `_guard(…, "messages.send")` | 持 `files.read` 的成员 | 码改 `files.read` |
| 7 | `POST /messages/{id}/attachment-tickets` | `conversations/api.py:379` `_guard(…, "messages.read", mutation=True)` | 持 `files.read` 的成员；带 Origin+CSRF | 码改 `files.read`；**同文件 `:242` 有同串一处**，锚点必须带 `data = issue_message_attachment_download_ticket(` 才 count=1 |
| 8 | `GET /platform-jobs/{id}` | `platform_jobs/api.py:111` `_require_permission(…, "platform.jobs.read")` | P 面持 `platform.tenant.update` 的成员 | 码改 `platform.tenant.update`，锚点带 `data=service.get_platform_job(` |
| 9 | `GET /platform-runtime-logs` | `runtime_logs/api.py:28` `_require_permission(…, "platform.runtime_logs.read")` | 同 P 面缺码成员 | 码改 `platform.tenant.update` |
| 10 | `POST /auth/password-resets/confirm` | `identity/api.py:507` `if not same_origin(request)` | 无需会话（`security: []`）；body `{"token": 1..256 字符, "new_password": 1..128 字符}` 合法；`Origin: https://evil.example` | `if not same_origin(request):` → `if False:`，锚点带 `reset_svc.confirm_reset(body.token, body.new_password)` |

两处易错点，单独记：

* 第 10 格**不能**用 `authorization/test_403_auth_origin.py` 里 `/auth/password-resets`
  的既有覆盖顶替——扫描器按「方法 + 路径」精确匹配，`/confirm` 是另一个端点。
  它是这 10 格里唯一由 Origin 门（而非权限门）给出的 403。
* 第 7 格的 RED 锚点若不延长，会命中 `conversations/api.py:242` 与 `:379` 两处；
  只红一格不代表锚点唯一，必须先打印 `count` 再动手（§7.4 的自检要求）。

派单分批（按 actor 复用，最省构造）：

1. `workspace` 两格（同一 `_require_tenant_read`，一个零权限 actor 覆盖）；
2. `files` 三格 + `conversations` 两格（M 面，一个持 `files.read` 的 actor 覆盖 4/5/6/7）；
3. `platform_jobs` + `runtime_logs` 两格（P 面，一个持 `platform.tenant.update` 的成员）；
4. `password-resets/confirm` 单独一格（不需要 actor，最快出货）。

## 9. 仅直改库可达（防御分支）—— 不写用例，只列清单

2026-11-28 定类（快照 `main @ d3e2d0b`）。判据：handler 里的这个码只有在「某行 DB 状态被产品路径绕过」「该行由产品面不可能出现」时才可达；产品 API 造不出前置条件，只能直改库。

**此类一律不写用例**（写了等于自己造被测逻辑），也**不用 mock 竞态凑数**；但必须逐条列清楚，否则下一轮会被当成「待攻坚」。

| 码 | 端点 | 抛点（`@ d3e2d0b`） | 唯一可达前提 | 为什么产品面走不到 |
| --- | --- | --- | --- | --- |
| 409 | `POST /connections/{id}/onboarding` | `connections/service.py:1122-1123` | 连接行 `status='active'` 但 `onboarding_intents` 无记录 | active 只由两条路径产生：onboarding（intent 与 external id 同事务写）、或 `_apply_provider_check`（`service.py:766`，仅在 connection_check 作业 `succeeded` 时调用）把 `pending_authorization/verifying` 转 active。无 `external_business_id` 的连接，作业 claim 出的 instance 是空串（`service.py:599`），provider 取状态不可能成功，因此走不到那次转换；intent 全仓无删除路径 → active ⇒ intent 存在。**2026-11-28 增注**：已有用例覆盖（`9a8283b`），但构造是直改库（直接 UPDATE 置 `active`、绕过 `_transition`、不写 intent）——**产品路径仍不可达，本行保留** |
| 409 | `PUT /file-uploads/{token}` | `files/service.py:590-595` | intent 行 `upload_expires_at IS NULL` | 迁移 `23da8a5dc250` 的当前定义 `_NEW_TERMINAL`（`chk_files_upload_terminal_shape`）：`status='pending_upload'` 时要求 `purpose IN ('contact_import','message_attachment')` 且 `upload_expires_at IS NOT NULL`。alembic `ScriptDirectory` 实测顺序：`a8d10e3f5b72`（第 22，首次建立）→ `c52a8e0f3d21`（第 24）→ `f0602b1c3d4e`（第 46）→ `23da8a5dc250`（第 51，当前生效）。`store_upload` 取行条件正是 `status='pending_upload'`（`files/service.py:574-583`），过期走 410（已有覆盖） |
| 404 | `GET /domains` | `identity/services/tenant_admin.py:344-347`（`list_domains`） | 会话所属 `tenants` 行被删 | 产品面租户只有禁用/归档、无删除路径；会话又绑定该租户 |
| 404 | `POST /settings/branding/defaults` | `settings/service.py:613-614`（`restore_defaults`） | 会话所属 `tenants` 行被删 | 同上 |

本清单只收 4 条：409 两条（③⑦）+ 404 两条。其中 ③ `POST /connections/{id}/onboarding` 已由 `9a8283b` 用直改库构造的用例覆盖（覆盖数 +1），本行保留作为「产品路径仍不可达」的依据；未覆盖的只剩 ⑦ `PUT /file-uploads/{token}`。409 的另外两格按 §230 单独记账、不并入本类，避免混成「直改库能补的缺口」：`POST /conversations` 为**竞态不可达**；`POST /tenants/{id}/support-access-requests` 为**仅并发窗口可达**——直改库实测 401 `AUTH_REQUIRED`、产品面无删除平台成员接口（`support_access.py:189` `create_request`、同形兜底 `:412` `approve_request`，均为 `IntegrityError` 分支）。
