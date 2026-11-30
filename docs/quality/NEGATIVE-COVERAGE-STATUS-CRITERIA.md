# 负向覆盖：状态码「验收可用性」口径

- 统计基准：**v11 判据（有效分母三栏；仓库内脚本 `f5a327d4793902fd…`、1149 行）**，数值在 `fced49c` 树上用仓库内脚本现跑，见 §0.1；**v8 数值（`@ 1eb40f8`：`401 189/189/0`、`404 123/121/2`、`409 87/84/3`）只作「判据修前」的历史从句保留**（见 §0.1 ⑥），不作为现值；§0.2 的版本对照是**同一棵树 `3c13a85`** 上的历史回算（v4 列用 v4 脚本 `682e05d6…` 重算，两列同源，列差可直接相减；`0da164c` 的 v4 值 `70/94/72/75` 只在 §7 作留痕）。契约权威源 `Service/contracts/openapi.lock.json`。
- 脚本 sha256：v3 = `9a1a8388…`；v4 = `682e05d6…`；v5 = `31bc0a1b…`；v6 = `7e2fc22f83234f90949434051a875ab140dcd39a34a9f5d764b74abc0d0f3fbe`（历史）；v7 = `33672daa56cda07fef6839cd89f622040729027fde26e9cc96ba2c09b4362100`（历史）；v8 = `0512cacad50892deaed0b2fcd3c43e122236a5abed94b5cb49409624e0edc669`（**判据修前**；文件 sha 因两次「行为不变」的改动变过：`62cdbfc` 纯 docstring → `f32fa4de…`（AST 等价、输出逐字节 `d2680b0b…`），`ed83363` 才改判据 → v9）。**所以「文件 sha 不同」不等于「行为不同」：认行为要认 v 号，认文件要认 sha。**；v9 = `2591bedd802b109110597febe0f917f149b1d21396cee5b78830d04c32bd54a2`（`ed83363` · 781 行）；v10 = `ea1d3fe068b0f53328993cb70d16734d04b9c93bd00da83e22b910984d73817a`（`e584297` · 885 行）；**v11 = `f5a327d4793902fd00a644a41d41bd76a0ad6df476955cce1a10da1387b5a083`（现行 · `fb29557` · 1149 行；三栏）**。
- **唯一扫描器**：`scripts/check_negative_coverage_status.py`（仓库内，只读）。本文件不维护第二套。
- **口径版本**：v3 = 修复前脚本（`attr_urls` 缺陷，历史）；v4 = 修了 `attr_urls` 但 mark **不按方法匹配**（`682e05d6…`，历史）；v5 = v4 + 422 计数修正与 `--json` 的 `missing`/`covered_by`（`31bc0a1b…`；单独提交 `1583605` 作废）；v6 = v5 + 方法绑定（`METHOD /path`，`7e2fc22f…`，**历史**）；v7 = **字面优先**——字面请求路径只认字面 op，不被参数路由借用计数（`33672daa…`，历史）；**v8 = v7 + `+` 拼接解析不全即不记 + 死 helper 断言不计入 covered（`0512cacad5…`，判据修前）**；v9 = v8 + 递归切到被调方自己的模块上下文 + 按 import 别名跟随再导出 facade（最多 4 跳）（`2591bedd…`，`ed83363`）——分母变大，六行 reachable 全部上升、新翻出 9 格缺口（逐格定性见 §0.4）；**v10 = v9 + 依赖入口判据（decorator 与签名依赖都跟）（`ea1d3fe0…`，`e584297`，现行）——401 `193→199`、403 `186→191`，cbnr 401/403 归零**；**v11 = v10 + **有效分母三栏（hard / qualified / excluded）**+ qualified 台账 JSON 驱动（`f5a327d4…`，`fb29557`，现行）——409 `95→94`（`members/invitations` 落 excluded）、分母改称「有效分母」，其余五码不动**。v3→v4 的 covered 上升是统计口径修正；**v4→v6 的下降同样是口径修正**——同路径下 GET 的断言被记到 POST/DELETE 上。**同树收回：对 v4 基准 53 格，对 v5 基准 55 格**，两者不可混用（§0 表下逐码点名）。
- 目的：区分「契约里声明了某状态码」与「该 operation 运行时真的会返回它」，并固定**门禁分母用哪一个数**。
- **数字会变，引用前必须现场跑**：本文件所有 covered / gap 都是**快照 @ `3c13a85`**，它们随每一批负向用例进 main 而变化（与产品代码无关），抄下来必然过期；**现行 §0.1 是 v11（@ `fced49c`，脚本 `f5a327d4…`），历史对照是 §0.2（@ `3c13a85`），两张都别当现值。**引用前一律现跑：`TMPDIR=/var/tmp python3 scripts/check_negative_coverage_status.py`（**脚本 sha 随版本变，跑之前先 `sha256sum` 一次**；现行 v11 = `f5a327d4…`），并标注你跑的那个 main SHA 与脚本 sha。**只有「声明 op」与「可达」两列可当口径常数。**
- **行号绑定**：本文所有 `file:line` 都是**快照 @ `3c13a85` 上逐行实测**的行号（该快照与现行 main 的 `Service/app` 逐字相同；此后只有测试文件在尾部追加行，被引行未移动）。**引用行号必须带这个 SHA**——离开快照，行号就不可复现。2026-11-28 对本文 48 条引用做过一次审计（37 通过 / 11 错位，均为引用当时就落错行、非 main 漂移），11 条已按下述证据改正；审计原文见 `docs/quality/NEGATIVE-COVERAGE-CITATION-AUDIT.md`（文由文档Docs 出具，合并前以分支为准）。

## 0. 结论（先看这两张表）

### 0.1 现行快照（**v11 判据 · 有效分母三栏** · 仓库内脚本 `f5a327d4…` · 树 `fced49c`）

| 状态 | 声明 op | **有效分母（hard + qualified；excluded 不入）** | 已覆盖 | 缺口 | 可作操作级验收门禁？ |
| --- | --- | --- | --- | --- | --- |
| 428 | 40 | **40** | **40** | 0 | **能**（唯一全部可达的码） |
| 401 | 203 | **199** | **199** | 0 | **能，但只算「认证守卫」一档**（v8 `189/189/0` → v9 `193/193/0` → **v10 `199/199/0`**：`+6` 来自依赖入口判据（签名依赖也跟），属**现跑事实、不作验收**，§298） |
| 403 | 203 | **191** | **191** | 0 | **能，op 级**（权限串各不同）：v9 `186/186/0` → **v10 `191/191/0`**（`+5`，同上，§298） |
| 404 | 203 | **128**（hard 124 + qualified 4） | **124** | **4**（**4 格已登记 qualified、gap 挂账不消**，见 §0.4） | **仅这 128 个能**（含 qualified 4 格） |
| 409 | 203 | **94**（hard 92 + qualified 2） | **91** | **3**（**竞态 1（同步窗口实测 `3/3`、自然并发 `not_run`）/ 产品面不可构造 2**；excluded 1 格不入分母，见 §0.4） | **仅这 94 个能**（含 qualified 2 格）；且须分清版本冲突/业务冲突 |
| 422 | 205 | **182** | **182** | 0 | **能，但只当「请求形状」门禁** |

**这就是当前口径的实际值**：`TMPDIR=/var/tmp python3 scripts/check_negative_coverage_status.py`（**v11**，仓库内脚本 sha `f5a327d4793902fd00a644a41d41bd76a0ad6df476955cce1a10da1387b5a083`、1149 行；qualified 台账 `docs/quality/negative-coverage-qualified.json` sha `3f492a7b7eea993b7bb5b794882fad3ba542c2c919767afde830297c06c69e88`）在 `fced49c` 上现跑（本文作者；六行与 `fced49c` 逐位相同，三栏因 §303 登记 404 四格而变化，EXIT=0）。**三栏：404 `hard 124 / qualified 4`（§303 登记，gap 4 挂账不消）、409 `hard 92 / qualified 2 / excluded 1`，其余四码 qualified=excluded=0。** v10 的 `+6 / +5` 与 v11 的 `95→94` 都只记现跑事实，不作验收结论。**v8 旧值 `401 189/189/0`、`404 123/121/2`、`409 87/84/3`（`@ 1eb40f8`，脚本 `0512cacad5…`）是判据修前的读数，只作历史从句保留，不可与新值混算 gap。** **任何用例合入后本表立刻过期**，要数按 §3.1 现跑并标 SHA。

**怎么读这张表（v11 · `@ fced49c`）**：`401`、`403`、`422`、`428` **四个码清零**（`401` 的 3 格由 `fbf8e16`→`8ff39c4` 补齐，§293；`401/403` 在 v10 因依赖入口判据各 `+6/+5`，两者分母与覆盖同增、缺口仍 0）；`404` 缺 4 格、`409` 缺 3 格，**合计 7 格**，每格的可补性必须查 §0.4——否则会把 `7` 读成 7 个待补用例。**409 的三栏必须一起读**：`hard 92 + qualified 2 = 94` 是有效分母，`excluded 1`（`members/invitations` 409，只来自兜底 helper）**不入分母**；原 7 格四档：**交付 3 格（sync / webhooks / platform-confirm 重放）、竞态待独立验证 1 格（conversations）、产品面不可构造 2 格（file-uploads、support-access）、仅直改库可达 1 格 → 现落 excluded**。**404 四格另计、全不可构造**。下面这段是 **v8 旧格**的定性（二格 404 + 三格 409），**仍然有效**；v9 新转入的 9 格（401 三、404 二、409 四）见 §0.4，依据见 `docs/quality/NEGATIVE-COVERAGE-403-BACKLOG.md` §9：404 两格是「会话所属 `tenants` 行被删」——`GET /domains`（`identity/services/tenant_admin.py:344-347`）与 `POST /settings/branding/defaults`（`settings/service.py:613-614`），而产品面租户只有禁用/归档、无删除路径；409 三格必须分开定性，不许合成一句「待写用例」：`PUT /file-uploads/{token}` **产品面不可达**（`store_upload` 只取 `status='pending_upload'` 的行，`files/service.py:574-583`；而 `chk_files_upload_terminal_shape`（`files/models.py:90-104`）对该分支（`:93-96`）要求 `upload_expires_at IS NOT NULL`，因此 `:590-595` 的 409 需先绕过该 CHECK，**常规直改库同样会被拒**）；`POST /conversations` **仅竞态窗口可达**（`ensure_conversation`（`:307`）先查既有行、命中即返回（`:340-341`），409 只在 `IntegrityError` 后回读仍无行时抛（`:354` → `:364-365`）；`POST /tenants/{id}/support-access-requests` **产品面不可构造**：申请表无使两次同类插入冲突的业务唯一约束，且未找到产品面删除被引用租户或平台成员行的路径。并发实测 `not_run`；此前直改库实测为 401 `AUTH_REQUIRED`，不是创建 409 的证据。原列在本节的 `POST /connections/{id}/onboarding`（`connections/service.py:1122-1123`）已由 `9a8283b` 覆盖出队，但构造是直改库（直接 UPDATE 置 `active`、绕过 `_transition`、不写 intent），**产品路径仍不可达**，§9 条目保留、仅改措辞。

**两条口径限定（v9 起，别再按 v8 读法引用本表）**：① 「可达上限」是**按扫描器口径**说的。**注意：v8 那句「ctx 不变、只覆盖入口文件第一跳」从 v9 起已不成立**——v9 递归切到被调方自己的模块上下文并按 import 别名跟随再导出 facade（最多 4 跳），v10 再跟依赖入口（decorator 与签名依赖一起跟）；**残留低估只剩 scheme `auto_error` 一类**。以下是 **v8 时代的例子，只作对照**（当时跨包出口既不计入可达也不计入覆盖）：`POST /messages/{id}/attachment-tickets` 的 409 在 `conversations/api.py:369` 调用的 `files/downloads.py:311`，**当时**该 op 在全份扫描输出里出现 0 次，既非 covered 也非 missing。**v9 起跨包跟随已生效，该 op 现在算不算可达/覆盖必须现跑 §3.1 核实，本句不作现值。**② `covered` 只表示「有该方法的断言命中该 op」，**不表示断言对该 op 的第一道门敏感**——`9a8283b` 的 A 组 RED 里，另两格把 `downloads.py:311` 改成恒假后仍绿，因为策略层还有同 `code`/同 `message` 的第二道 409 兜住；要证明敏感只能改坏第一道门看它红不红。

**「缺 N 格」与「另外几条」不是一回事（v10.1 增补 · 站会标准答法）**

> 表里 404 只缺 2 格、409 缺 3 格；另外那 404 的 3 条 / 409 的 4 条在「**覆盖了但不可达**」一节——用例已经断言了，是扫描器的可达判据只跟到入口文件第一跳（第二跳跨包与再导出 facade 跟不进去），所以 reachable 判否、不计入 gap。**既不是缺口，也不是噪音**。

③ **gap 与 missing 同源、与「覆盖但不可达」不同源**：`gap = reachable − covered`（`check_negative_coverage_status.py:687` 起），输出分两节——`:703-708`「缺口」只列 `gap_ops`，`:726-731`「覆盖了但不可达」列 `covered_but_not_reachable`（`:693` 计算）。**「缺 3 条怎么只算 2 格」的正确回答是把两节分开数，而不是解释缺口为什么少了一条。**

④ **可达判据的实际边界（v8 脚本 `0512cacad5…`，引用行号即可复现）**：`reachable()` `:509-557`——递归上限 `depth > 5`（`:518`），但递归时**传的是同一个 ctx**（`:555`）；`universe`（`:606-611`）只含入口文件自身的 def + 同目录 sibling 的 def；`modules`（`:599`，初始化在 `:586`）只收 `def`，再导出 facade 收不到（`identity/service.py` 28 行、0 个 `def`，`/mfa/*` 两格就是卡在这里）。所以 **reachable 是下界、gap 是上界**，任何「可达/缺口」数字都必须带「按扫描器口径」。

⑤ **现跑两组数（`main = 9bc8548`，v8 脚本）**：404 `reachable 123 / covered 121 / gap 2`，覆盖但不可达 **3**（`POST /contact-imports`、`GET /contact-imports/files/{param}/columns`、`POST /organizations`）；409 `87 / 84 / 3`，覆盖但不可达 **4**（`POST /auth/mfa/enrollments/{param}/confirm`、`POST /auth/mfa/verify`、`GET /contact-imports/files/{param}/columns`、`POST /keyword-rules`）。这 7 条都是**真实产品行为**（每条都有真实 raise 位置），不是共享响应噪音；§275 补的 `columns` HTTP 用例落在 409 那 4 条里，但六行的 gap 不因此变化——该 op 本来就不在可达分母里。

⑥ **v9 换口径的来龙去脉（旧值只作历史从句 · 别混算）**：v8 时判 `reachable()` 不追跨包第二跳、再导出 facade 也只收 `def`（见 ④），所以当时的 reachable 是**下界**、`404 123/121/2`、`409 87/84/3` 是**判据修前**的读数。`ed83363`（v9）把递归切到被调方自己的模块上下文、并按 import 别名跟随 facade（最多 4 跳），分母因此变大：六行 reachable 全部上升，同时**新翻出 9 格缺口（8 个 op，1 个 op 占两格：401 三、404 二、409 四）**。这 9 格已逐格定性，其中 6 格（401 三 + 409 三）**已交付**、其余见 §0.4。**所以本文凡出现 `189/189/0`、`123/121/2`、`87/84/3` 的地方，一律读作「判据修前的 v8 值」；现行值是 §0.1 表里的 `199/199/0`、`191/191/0`、`128/124/4`、`94/91/3`；**v11 起 409 的分母改称「有效分母」（hard + qualified），excluded 不入**。** 两点限定不变：① reachable 仍有**两个方向**的误差（v9 只是把低估那侧收窄，死分支高估仍在，见 §4-2）；② 「可达 ≠ 可构造」，能不能写用例只能逐格人工判（§0.4），工具只报可达。

### 0.2 版本对照（历史 · 同树 `3c13a85`）

| 状态 | 声明 op | **可达（门禁分母，各版一致）** | 已覆盖 v3（历史·`9a1a8388…`） | 已覆盖 v4 口径（**同树 `3c13a85` 用 v4 脚本重算**，sha `682e05d6…`） | 已覆盖 **v6（v6 口径快照 · 同树 `3c13a85`）** | 缺口 v6（同树 `3c13a85`） | 可作操作级验收门禁？ |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 428 | 40 | **40** | 40 | 40 | **40** | 0 | **能**（唯一全部可达的码） |
| 401 | 203 | **189** | 50 | 70 | **57** | 132 | **能，但只算「认证守卫」一档** |
| 403 | 203 | **186** | 77 | 97 | **89** | 97 | **能，op 级**（权限串各不同） |
| 404 | 203 | **123** | 57 | 72 | **61** | 62 | **仅这 123 个能** |
| 409 | 203 | **87** | 75 | 79 | **77** | 10 | **仅这 87 个能**；且须分清版本冲突/业务冲突 |
| 422 | 205 | **182** | 54 | 54 | **35** | 147 | **能，但只当「请求形状」门禁** |

**门禁分母 = 「可达」那一列，不是声明数，也不随口径版本变化。** 声明数只圈范围：拿 203 当分母会把 80 个不可达的 404、116 个不可达的 409 算成「待补用例」，写出来只能是假测试。

**§0.2 是 v6 口径在 `3c13a85` 上的历史回算**，只用于解释 v4→v6 的口径差与留痕（v7 字面优先、v8 `+` 拼接与死 helper 断言都会再改 covered）。现行值看 §0.1。

**同树 v4→v6 收回 53 格（虚增，逐码点名）**：`401 −13`、`403 −8`、`404 −11`、`409 −2`、`422 −19`；`428` 未动。**对 v5 基准则是 55 格**（`422 −21`）：v5 在同一棵树上把 422 算 56、比 v4 多 2 格（它把 BE2 的 validation 样板计入），所以「53」和「55」是两个基准，不能混用——本表 v4 列用的是 v4 脚本，列差就是 `−53`。原因：v6 的 mark 带 HTTP 方法（`METHOD /path`），而 v3–v5 只按路径段匹配，会把同路径下 GET 的断言记到 POST/DELETE 上。三个可复现的例子：`POST /api/v1/api-keys` 的 401 全仓只有 `client.get("/api/v1/api-keys")` 断言过（`test_api_key_api.py:66-67`）；`DELETE /api/v1/quick-replies/{param}` 的 422 唯一断言在 `client.patch(...)`（`test_quick_replies_api.py:302`）；`PATCH /api/v1/contacts/{param}` 的 404 断言都在 GET（`test_contacts_api.py:65-67`、`:156`）。**v3–v5 的 covered 一律按上界读，不得当门禁分母；门禁分母只有「可达」列。**

### 0.3 跨包出口清查（v10 新增 · v10.1 按破坏性 RED 重排强度 · 人工清查，不属于扫描器口径）

扫描器只追同包 service/helper（见 §0.1 口径限定 ①），跨包出口必须到扫描器之外单独清。**判据**：从 `status_code=409` 的定义点反向查，而不是从 `api.py` 顶部的 import 出发——`files/handoff.py` 是在 `contact_imports/service.py:41` 于 **service 层**被引用的，从 api 层起查会整处漏掉。定义点 `233` 个（`grep -c 'status_code=409' Service/app` 可复现），AST 归并后落在 `124` 个函数；对每个函数做静态调用分析，调用方与被调方 **import 域不同**即计跨包。

静态可见范围内，跨包出口共 **4 个函数 → 4 个 op**。**这 4 个 op 的强度不是同一档**——「有该 op 的 409 断言」只是文件级判据，v10 初版据此写「全部有用例」并推出「静态可见范围内无新缺口」，已被 `68c3e59` 上的破坏性 RED 推翻。按「改坏第一道门，对应用例红不红」重排：

| 定义点 | 跨包调用方 | 对应 op | 强度（L3 断言是否对第一道门敏感） |
| --- | --- | --- | --- |
| `connections/service.py:854-875`（`create_read_connection_api_test`，raise 在 `:867`） | `developer/api.py::create_api_test`（`:107`） | `POST /api-tests` | **1 级 · 敏感**：两条负向都红（`disabled_connection`、`without_external_business_id`），正控保持绿 |
| `files/downloads.py:290`（`issue_message_attachment_download_ticket`，条件 `:311`、raise 在 `:319`） | `conversations/api.py::create_message_attachment_ticket`（`:374`） | `POST /messages/{id}/attachment-tickets` | **2 级 · 部分敏感**：只有 `without_file_id` 那格红；pending / 非 media 两格在改坏 `:311` 后仍绿——策略层还有同 `code`/同 `message` 的第二道 409 兜住 |
| `files/handoff.py:93`（`open_ready_contact_import_file`，raise 在 `:118`） | `contact_imports/service.py::create_file_import`（`:500`、`:550`） | `POST /contact-imports` | **3 级 · HTTP 不敏感**：只坏第一道门时 HTTP 用例全绿，409 实际由 `contact_imports/service.py:359-369`（`_persist_import` 锁内复检）给出，同 `code`、`message` 不同；**两道门同时改坏才红，实测返回 `202 Accepted`**。第一道门的敏感性只由 service 层 `test_file_handoff.py` 钉住 |
| 同上 | 同上 | `GET /contact-imports/files/{file_id}/columns` | **0 级 · HTTP 层无 409 用例（真缺口）**：该 op 的 HTTP 用例只有 403（`test_file_import_api.py:88-95`）与 404（`:111-118`）；`test_file_import_api.py:180` 那个 `FILE_NOT_READY` 409 属于 `POST /contact-imports`（`_create`），不是本 op。补法：`GET` 未 ready → 409 + 正控，并用破坏性 RED 证明对第一道门敏感 |
| `developer/idempotency.py:26-75` | 12+ 服务的幂等包装（announcements/campaigns/contact_imports/dictionaries/files/keywords/…） | 多 op 共用 | 单列：**工具函数，不是独立出口，不记格** |

**四条边界（引用本表必须一起带）**：

1. **这是静态可见集合，不是产品全貌**：`getattr`、动态派发、字符串注册的调用都看不到；「4 个」只说明静态能看见的跨包 409 出口都查过了。
2. **不许再写「4 个出口全有用例」或「静态可见范围内无新缺口」**：那是文件级判据的产物。现行口径是 **1 级 / 2 级 / 3 级 + 1 个真缺口**。
3. **「改坏第一道门不红」有两种原因，要分开**：①第二道门兜住（`attachment-tickets` 的另两格、`POST /contact-imports`）；②变异没生效到那条路径。区分方法：先只坏第二道门——若仍绿说明第一道门先响（这是 `POST /contact-imports` 的情况，不是矛盾），再同时坏两道门，红的那条才证明 409 来自第二道门。
4. **不能反推 §0.1 的六行数**：这些跨包 op 在扫描器分母里可能根本不存在（`POST /messages/{id}/attachment-tickets` 在全份扫描输出里 0 次命中），所以 §0.1 的 409 六行数不因本节变动（现行值见 §0.1 表；**判据修前是 `87/84/3`，v8 口径**）。

**本轮 RED 证据（绑 `68c3e59`，`68c3e59` 在跑期间仍是新的 main 祖先）**：baseline `20 passed / 0 failed`；`red-m1` 3 例 2 失败、`red-m2` 4 例 1 失败、`red-m3` 13 例 1 失败（只 service 层）、`m3c-both-red` 1 例 1 失败（回 202）、`final-all` 20 例全绿；锚点 hits=1、每次改完立即还原、终态 dirty=0，库全 DROP（`DB_REMAINING []`）。产物 `/var/tmp/qa2-409gate-logs/`。**这是作者自测，尚未有第二人独立计数**；`columns` 那条缺口已由计划Plan 用 `git grep`+读文件独立复核（本 op 的 HTTP 用例只有 403/404，`:180` 的 409 属 POST）。

### 0.4 缺口与三栏逐格定性（人工档；分档不进扫描器输出，`qualified` 由 JSON 驱动）

**当前 `@ 2c9da1f`（§303 登记后；原读数 `@ fced49c`，本节行号自 `2c9da1f` 起绑定，两处不得混引）：六行 = `199/199/0 · 191/191/0 · 128/124/4 · 94/91/3 · 182/182/0 · 40/40/0`（一个数没变）；三栏非零的是 404（hard 124 / qualified 4）与 409（hard 92 / qualified 2 / excluded 1）。缺口合计 7 格（404 四 + 409 三）**——把 `7` 读成 7 个待补用例是错的，逐格见下。

**① 404（4 格：已全部登记 `qualified`，`gap 4` 挂账不消）**：按 §303 定案，这 4 格**不改数字、也不消 gap**——`qualified` 的语义是「保留在分母、人工认定产品面构造不出」，所以 404 仍是 `128/124/4`（`hard 124 + qualified 4`）。**把 gap 4 改小只有一种办法：把格移出分母，那等于把「契约声明了该码、产品面却到不了」这个事实藏起来，不做。** 四格是**产品请求面不可构造**，但机制**三类互不相同**，文档里不许合成一句「不可达」或「字面量 + 自读两类」带过（行号绑定 `2c9da1f`，与代码同树）：

- **机制一 · 会话租户不变量（无删除路径）×2**：租户身份只从**已验真的 M 会话**取，请求体/query 不能指定租户；而全仓没有删除租户的产品路径，所以「会话仍有效、所属租户却消失」造不出来。
  - `GET /domains`：handler `identity/platform_tenants_api.py:343` `get_my_domains` → `_tenant_id(session_id)`（`identity/api.py:111-120`，按会话行取租户；取不到是 **401** 不是 404）→ `identity/services/tenant_admin.py:335` `list_domains`，在 `:341-347` 查 `Tenant` 为空才抛 **404**（`:346`）。
  - `POST /settings/branding/defaults`：handler `settings/api.py:270` → `_context`（`settings/api.py:66-82`，`tenant_id = _tenant_id(session_id)`）→ `settings/service.py:603` `restore_defaults`，`:611-614` `session.get(Tenant, tenant_id)` 为 `None` 才抛 **404**（`:614`）。
  - 依据：`Service/app` 全仓 `delete(Tenant)` 与 `delete(JobRun)` 命中均为 **0**（`grep -rn` 现查）。会话表 `AuthSession`（`identity/models.py:418` 起）对租户有外键：`identity/models.py:451` `ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_auth_sessions_tenant")`，即租户行被删会先撞会话外键——所以「租户没了、会话还活着」这个前置状态本身在库里就立不住。
  - 边界（不许写成「已覆盖」）：P 面 `GET /platform/tenants/...` 那格**已另有用例**（`Service/tests/integration/identity/test_404_platform_tenants.py:86-95`），是**另一个 op**，不重复计数，也不改本格结论。
- **机制二 · 提交后另开会话自读**：`POST /contact-imports/manual`——`contact_imports/service.py:450` 先 `commit()`，`:470` 再调 `identity/services/jobs.py:132` `get_job`，后者**另开一个 `db.session()`** 按 `(tenant_id, job_id)` 回读，为空才抛 **404**（`jobs.py:139`）。刚提交的行必命中，除非两次操作之间该行被删；全仓无 `JobRun` 删除路径（同机制一的 grep）。**注意这里是「提交后另开会话自读」，不是「同事务自读」**——旧措辞已由 `2c9da1f` 修正，引用时别再退回旧说法。
- **机制三 · 字面量实参恒命中固定注册表**：`POST /tenants`——`identity/services/tenant_admin.py:222-229` `create_tenant` 调 `initialize_namespace_defaults`；`settings/service.py:156` 传的是代码字面量 `"branding"`，不是客户端输入；`settings/registry.py:129` `namespace_spec` 在 `:130-132` 只有 `NAMESPACES.get()` 返回 `None` 才抛 **404**，而 `NAMESPACES`（`registry.py:126`）恒含 `branding`。所以 `spec is None` **静态不可达**，只能靠改代码、篡改注册表或 mock 内部函数触发。

**四格定性口径**：只写「产品请求面不可构造 + 机制 + 行号」，**不写「已覆盖」**、不改 `124` / `4`、不消 `gap 4`。哪一格若将来产品面真出现了删除路径或可变实参，本格随代码失效，须重跑扫描器并重新登记。

**写不出用例；只能 mock 内部实现，禁止硬造。** 404 的 `excluded` 判据（污点分析那类）**不做**——静态误判会造出假覆盖，比留着 gap 更糟；本节的登记走人工 + JSON + fail-closed，不新增静态规则。

**② 409 原 7 格四档**（SHAb / RED 锚点 / 还原值来自测试QA 与计划Plan 回执；**本文作者未重跑任何一条 RED**）：

| 档 | 格 | 证据 / 状态 |
| --- | --- | --- |
| **交付 3 格** | `POST /message-templates/sync` | `ed452db` → merge `385503e`；RED 锚点在共享幂等层 `developer/idempotency.py:72-73`，还原 `20e5ef94…` |
| | `POST /webhooks/provider/{p}` | `957ec7c` → merge `80ab6d1`；RED 锚点 `conversations/service.py:803`（写锁被占；释放后 200 正控），RED 由测试QA 独立做 |
| | `POST /platform-auth/mfa/enrollments/{p}/confirm`（重放同一 challenge） | `879dc10` → merge `4a4ae9d`；RED 锚点 `identity/services/challenges.py:94-99`（consumed 分支 409→400），还原 `e71885c5…` |
| **竞态 1 格**（同步窗口实测 `3/3`、自然并发 `not_run`） | `POST /conversations` | `conversations/service.py:353-365`：`commit` 撞唯一键（`uq_conversations_tenant_connection_contact`，`conversations/models.py:102-107`）→ 回滚 → 按同三键**回读胜出行**，读不到才抛 409（`:364-365`）。**正常重复创建会回读到胜出行并返回，不产生 409**。同步窗口实验验证了**胜出行被擦除这一条路径**：隐私擦除 `privacy/erase_database.py:125-131` 会 `delete(Conversation)`（绑定 `ef3dc25`）。代码只捕获 `IntegrityError`、回滚后回读为空即 409，不校约束名、也不证明胜出行存在。所以定性是**竞态可达、非不可构造**；**该同步实验只验证了胜出行在回读前被擦除这一条路径**，自然并发命中率未知，**不许写成「不可构造」**。**两项测量分开记，不许合成一个数**：① **同步窗口实测 `3/3`**（测试QA2 `2026-11-30`，实验基线 `02d5f41`；三次 JUnit 均 `tests=1 failures=0 errors=0 skipped=0`、exit 0，每次一个真实 HTTP 创建 `201`、另一请求在真实隐私擦除后返回 `409 STATE_CONFLICT`）——**窗口是测试内同步造的**：在 `ensure_conversation` 实际执行线程暂停「唯一键裁决后、回读前」，删除侧走真实流程（`POST /privacy-requests` 201 → approve 202），不是测试自己伪造 409；② **自然并发命中率 `not_run`**——没有做过不注入暂停的并发压测，**日常的重复创建通常会在回读时命中胜出行并返回；自然并发命中率未知（`not_run`），别把 3/3 当成常态命中率**。**证据形态注意**：该实验用例未入库、实验树已按脚本删除（`RM_EXIT=0`，ref 保留），证据只有 `/var/tmp/qa2-conv409-logs/` 的 JUnit 与日志，属**一次性实验、不可从仓库复跑**，**不是回归用例**。**分支判定方法学提醒**：`201 + 200` 不构成走过 `IntegrityError` 分支的证据——直接命中已有会话与冲突回滚后回读都会返回 200；要认定该分支，需能归因到 `409 STATE_CONFLICT` 或该请求的唯一键冲突回滚日志。原「未独立复跑 ⇒ `not_run`」表述自本条起由 ①② 取代 |
| **产品面不可构造 2 格** | `POST /tenants/{p}/support-access-requests` | `identity/services/support_access.py:182-190`：`session.add` 后 `commit`，`except IntegrityError`（`:185`）→ 回滚 → `STATE_CONFLICT` 409（`:189`）。**注意 `:184` 只是 `commit()` 本身、`:185` 是 `except`，409 兜底区间是 `:186-190`**。表 `SupportAccessRequest`（`identity/models.py:674-725`）**只有 CHECK / FK / Index，无 `UniqueConstraint`**——所以两次同类插入**本身不冲突**；但在预检后由第二连接删除本轮测试租户、再让 INSERT 提交，**理论上**可构造外键失败（MySQL 1452）。**这条目前没有可用证据，本格记 `not_run`（可构造性待证）**：测试QA2 报告 3/3，但现存 JUnit （`/var/tmp/chief-support409-audit/support409.xml`）是 **1 例 1 失败**的运行、日志结尾 `1 failed, 3 warnings in 6.19s`，无 1452／`STATE_CONFLICT` 命中记录；3/3 那次的 JUnit 与日志未交，测试QA 的第二人独立复现为 `not_run`（0/3 轮）。作者报告的对照（保留租户 `201` 且写入 1 条、请求前已删租户 `404`）同样待证据。因此**自然请求面仍不可构造（表无唯一约束）**；继续记 `qualified`、不升 `hard`，待补出逐次 JUnit 或第二人复现后再定「注入窗口可构造」。 |
| | `PUT /file-uploads/{token}` | `files/service.py:590-595`：要求 `upload_expires_at IS NULL`，而两个创建点 `:422`/`:489` 都写 expires ⇒ **连直改库都撞 CHECK**（`files/models.py:94-97`）
| **excluded 1 格**（**不入分母**） | `POST /members/invitations` 409 | 只来自兜底 helper：`identity/services/invitations.py:70/72/78`（扫描器打印的 `sources`）。原定性「仅直改库可达、`not_run`」**保留为历史从句**；v11 起这格按 excluded 处理、不进有效分母。**另记归因错位**：该 op 的 create 路径 HTTP 面实测是 **202**，真 409 出现在 **accept** op |

**③ qualified 6 格（2 格 privacy 409 + 4 格 404；不计缺口，但计入有效分母）**：数据源是 `docs/quality/negative-coverage-qualified.json`，扫描器**只读它**、并打印 `ledger_ref`；代码里不写声明表。**qualified 只保分母**：它不改变 `covered`，也不消 `gap`——404 登记后仍 `128/124/4`，`gap 4` 照挂。

| op | evidence（JSON 内的 `file:line`） | review_date | reviewer | ledger_ref | recheck_days |
| --- | --- | --- | --- | --- | --- |
| `GET /privacy-requests/{p}/erase` 409 | `privacy/service.py:558` / `:560` / `:563` | 2026-11-28 | 架构Arch | §295③ | 30 |
| `GET /privacy-requests/{p}/export` 409 | `privacy/service.py:456` / `:458` / `:468` | 2026-11-28 | 架构Arch | §295③ | 30 |
| `GET /domains` 404 | `identity/services/tenant_admin.py:346` / `identity/platform_tenants_api.py:343` | 2026-11-28 | 测试QA2 | §303 | 30 |
| `POST /settings/branding/defaults` 404 | `settings/service.py:614` / `settings/api.py:270` | 2026-11-28 | 测试QA2 | §303 | 30 |
| `POST /contact-imports/manual` 404 | `identity/services/jobs.py:139` / `contact_imports/service.py:450` / `:470` | 2026-11-28 | 测试QA2 | §303 | 30 |
| `POST /tenants` 404 | `settings/registry.py:132` / `:126` / `settings/service.py:156` | 2026-11-28 | 测试QA2 | §303 | 30 |

**复查义务**：`recheck_days=30` ⇒ 2026-12-28 前必须复核；过期、evidence 行号越界、或该 op 已不在可达集，扫描器一律 `EXIT=2`（见 §4-5）。**qualified ⊆ hard** 是扫描器的硬约束（口径①）：登记一个不在可达集的 op 会直接 exit 2。

**三条判据（引用本节必须一起带）**：

1. **「内部不变量」** = 抛点落在「同一事务内刚写入的行再查询」或「以代码常量作键的注册表查表」。产品面不可构造，写用例只能 mock 内部实现 ⇒ **一律不补，禁止硬造**（① 的 404 四格）。
2. **竞态 ≠ 不可构造，但也 ≠ 可补**：`webhooks/provider` 也是竞态，但已用「测试侧先占锁」确定性构造成功，所以归「交付」；只有 `conversations` 是竞态：**同步窗口已实测 `3/3`**（见 §0.4），但**自然并发命中率仍 `not_run`**，且可命中性靠测试注入暂停，**仍不排进补测批**。`support-access` 的注入窗口**尚无可用证据**（作者报 `3/3`，但 JUnit 与日志未交；现存一次运行为 `1 failed`，第二人独立复现 `not_run`）；自然请求面不可构造（表无唯一约束），因此继续记 `qualified`、不升 `hard`。
3. **excluded ≠ 不可构造**：excluded 只由「该格 409 的 sources 全部落在兜底 helper」产生（如 `invitations.py:70/72/78`），意思是「这格的可达来自兜底路径、不入门禁」，**不是「产品面构造不出」**。两类必须分开写，混用会把可补的格子提前判死。

**`covered_but_not_reachable`（v11 现跑）**：**全 0**（「覆盖了但不可达」一节为空）。历史：v9 时 401=6 / 403=5，v10 起归零——本行只在历史对照时需要。

## 1. 三级证据模型

| 级 | 含义 | 判据来源 |
| --- | --- | --- |
| **L1 声明** | lock 里该 operation 的 `responses` 含该码 | `openapi.lock.json` |
| **L2 可达** | 该 operation 的运行路径真的会返回该码 | §4 的可达判据 |
| **L3 断言** | 某测试函数里**同一函数**用该 op 的 URL 字面量 + 精确状态断言 | AST 扫描；`status_code == N` 才算，`in {…}` 不算 |

**覆盖 = L2 ∩ L3。** L1 只是范围：`AUTH_ERROR_RESPONSES`（`identity/api.py:50-56`）把 `400/401/403/404/409/500/503/429` 整套挂给所有引用它的路由，`428` 被 G10 注释（`:66-73`）刻意排除——所以只有 428 的声明数与可达数相等（40/40）。

## 2. 逐码判据

### 2.1 428 `PRECONDITION_REQUIRED`（40 可达 / 40 已覆盖 / 0 缺口；v3=v4=v6，**40 @ `3c13a85`**；**v8 现 40/0 @ `1eb40f8`**）
- 可达：唯一 raise 点 `identity/api.py:129`，被 19 个模块、38 处调用。
- 门禁：有效会话 + 写权限 + **不带** `If-Match` → 428；带正确版本 → 非 428（对照）。
- 误判：重复/畸形 `If-Match` → **400** 不是 428；`PATCH` 用例必须用合法 body（否则先吃 422）。

### 2.2 401 `AUTH_REQUIRED`（189 可达 / v3 50 / v4 70（虚增）/ **v6 57 @ `3c13a85`** / 缺口 132；**v8 现 189/0 @ `1eb40f8`**）
- **可达判据（v4 引入，v6 沿用）**：绑 **`_actor` / `_member_context` / `_guard` / `m_actor` / `p_actor` 的调用点**，**不绑** `Depends(M_SESSION)` 声明。
- **v6 收回 13 格**：判定 401 覆盖时方法也必须一致，同路径只有 GET 断言过的 op 不再算 POST/DELETE 的覆盖（例见 §0 表下）。
- 依据：`M_SESSION = APIKeyCookie(..., auto_error=False)`（`identity/api.py:49`）只负责取 cookie，**不抛 401**；真正抛的是 `_actor`（`:242`，`:245`/`:248`）。2026-11-28 QA 实测：摘掉 5 处 `Depends(M_SESSION)` 后 8 条 401 用例**仍然全绿**（假 RED）；把 `_actor` 改成返回假 actor 后 8 条全红（`assert 403 == 401`）。绑依赖声明会被这条假 RED 误导。
- 门禁：不带有效会话。
- **口径**：这是共享依赖，按 op 断言可以，但**不许按 op 数累加计分**——一次摘掉 `_actor` 会全组一起红，说明是同一证据的多次采样。

### 2.3 403 `FORBIDDEN`（186 可达 / v3 77 / v4 97（同树）/ **v6 89 @ `3c13a85`** / 缺口 97；**v8 现 186/0 @ `1eb40f8`**）
- **v6 收回 8 格**：方法绑定后，仅 GET 断言过的同路径 op 不再算 403 覆盖。
- 可达：`_require_permission` / `_guard` / `_member_context` 的权限串。
- 门禁：有效会话 + **缺该 op 所需的那个权限**（不能用未登录，那是 401）。
- **口径**：op 级有效，每条配 `404` 正向对照——守卫退化时 403 会先变 404（QA 实测原文 `assert 403 == 404`），只断 403 会被 404 掩盖。

### 2.4 404 `NOT_FOUND`（123 可达 / v3 57 / v4 72（虚增）/ **v6 61 @ `3c13a85`** / 缺口 62；**v8 现 121/2 @ `1eb40f8`（余 2 格为可达上限，见 §0.1 注）**）
- **v6 收回 11 格**：例 `PATCH /api/v1/contacts/{param}` 的 404 断言其实都在 GET（`test_contacts_api.py:65-67`、`:156`）。
- 可达：handler 调用链里存在 `status_code=404`。
- 门禁：按 id 读/改/删类 op + 不存在的 id。
- **不可达的 80 个**（203 − 123）在共享样板里声明了 404 但代码没有 404 分支——**不许为它们写用例**。

### 2.5 409 `CONFLICT` / `VERSION_CONFLICT`（**v11 有效分母 `94 / 91 / 3 @ fced49c`**，三栏 `hard 92 / qualified 2 / excluded 1`；**三段演进别混算**：v9 判据 `95 / 88 / 7` → v10 机械增量 `95 / 91 / 4` → **v11 分母重构 `94 / 91 / 3`**（`members/invitations` 落 excluded，分母改称有效分母）；更早 v8 `87/84/3 @ 466acac`、v6 同树 `77/10 @ 3c13a85`、v4 同树 79/8——**旧值只作历史从句**。原 7 格四档：**已交付 3 格**（`message-templates/sync`→`385503e`、`webhooks/provider/{p}`→`80ab6d1`、`platform-auth/mfa/…/confirm` 重放→`4a4ae9d`）、**竞态 1 格**（`POST /conversations`；同步窗口实测 `3/3`、自然并发 `not_run`）、**产品面不可构造 2 格**（`file-uploads`、`support-access`）、**excluded 1 格**（`members/invitations`，不入分母）——逐格见 §0.4）
- **10 个缺口里有 2 个是 v6 方法绑定后从「已覆盖」打回的真缺口**：`DELETE /api/v1/announcements/{id}`（`announcements/service.py:551`，`stop_announcement` 里 `row.version != expected_version` → 409；现有 409 只在 PATCH `test_announcements_api.py:190`，DELETE 只跑过正确版本（`:193-196`，断言 `:197`））、`DELETE /api/v1/keyword-rules/{id}`（`keywords/service.py:1095`，`disable_keyword_rule` 同形态；现有 409 在 PATCH `test_keyword_api.py:327`，DELETE 用 `version=2` 直接 204）。两条都用「过期 `If-Match` + DELETE」构造，**已由后端BE 补齐（现 84/3 @ `466acac`，这两格已覆盖；余 3 格按可达上限处理，逐格定性见 §0.1 注与 §9）**。
- 可达：handler 调用链里存在 `status_code=409`。
- 门禁：写清是哪一类——**版本冲突**（过期 `If-Match` → `VERSION_CONFLICT`，先有 428 前置）或**业务冲突**（唯一键/状态机/解密失败等）。
- **不可达的 116 个**（203 − 87）禁止拿声明当门禁。

### 2.6 422 `VALIDATION_FAILED`（182 可达 / **v6 35 已覆盖 / 147 缺口 @ `3c13a85`**；v4 同树为 54/128，收回 19 格；v5 同树 56/126，收回 21 格；**v8 现 182/0 @ `1eb40f8`**）
- **v6 收回 19 格（对 v4 基准；对 v5 基准 21 格）**：例 `DELETE /api/v1/quick-replies/{param}` 的 422 唯一断言在 `client.patch(...)`（`test_quick_replies_api.py:302`）。
- 可达：FastAPI 请求模型校验（受约束参数或 Pydantic body）；纯 `str` 路径参数不算。
- 门禁：合法会话 + 合法权限 + 非法请求形状。
- **口径**：只证明请求形状被校验，不证明业务规则。

## 3. 可执行命令

### 3.1 唯一数字来源（L1/L2/L3）
```bash
cd <repo> && TMPDIR=/var/tmp python3 scripts/check_negative_coverage_status.py
```
**回归校验（v6，`7e2fc22f…`，@ `3c13a85`）**：
- `428` 行 = `40 40 0`——方法绑定后唯一不变的一行，纯度已确认（`PATCH /quick-replies/{id}` 的 428 归到 `test_patch_uses_current_version…`，`DELETE` 归到 `test_delete_soft_disables…` / `test_disable_…_is_428`，两方法归属分开）；
- 六行 = `401 189/57/132`、`403 186/89/97`、`404 123/61/62`、`409 87/77/10`、`422 182/35/147`、`428 40/40/0`。
- 同树三版（全部 @ `3c13a85`，一条命令可复现）：v4 `401 70 / 403 97 / 404 72 / 409 79 / 422 54 / 428 40`；v5 `70 / 97 / 72 / 79 / 56 / 40`；v6 `57 / 89 / 61 / 77 / 35 / 40`。
- 同树收回：对 v4 是 `−53`（13+8+11+2+19），对 v5 是 `−55`（13+8+11+2+21）。
- 历史 v4（`682e05d6…`，@`0da164c`）：`401 70/119`、`403 94/92`、`404 72/51`、`409 75/12`、`422 54/128`、`428 40/40/0`——那是 403 首批与 BE 两批 409 进 main **之前**的快照，只作留痕。
- `0da164c → 3c13a85` 的列差同时含「收回」和「期间新增」，不能只按收回解释（**四项全部按 v4 基准的同树值算**）：`401 70−13=57`、`403 94−8+3=89`（+3 = 403 首批）、`409 75−2+4=77`（+4 = BE 两批各 2 op，所以列上是 +2 不是 −2）、`422 54−19=35`（−19 是 v4 基准的收回；**不能写 `54−21+2`**——21 是 v5 基准，v5 在同树把 422 记 56、比 v4 多 2 格，那 2 格已被 21 包含，再当「期间新增」就重复计一次）；净差 `46 = 收回 53（v4 基准）− 期间新增 7`，且期间新增只落在两码：`403 +3`、`409 +4`（实测 `v4 同树 − v4 旧快照` 逐码 = `[0,3,0,4,0,0]`）。**同树列差 = −收回（期间新增恒 0）；跨快照列差 = 期间新增 − 收回，两者别混。**
- v3→v4 的 covered 增量为 `401 +20 / 403 +17 / 404 +15`（共 +52），来源是 v3 漏统计了已存在的断言，**不是新增用例**。
数字随 main 前进，引用时必须带版本号与 SHA。


**v11 三栏（现行）**：同一条命令还会打印 `三栏（有效分母 = hard + qualified；excluded 不入门禁）` 一节（六行 `hard / qualified / excluded`），随后是 `qualified 明细`（读 `docs/quality/negative-coverage-qualified.json`，每行带 `evidence` 与 `ledger_ref`）与 `excluded 明细`（打印兜底 helper 的 `sources` 文件:行）。

```bash
cd <repo> && TMPDIR=/var/tmp python3 scripts/check_negative_coverage_status.py
# v11 @ fced49c 现跑：六行 199/199/0 · 191/191/0 · 128/124/4 · 94/91/3 · 182/182/0 · 40/40/0
#                  三栏 404 hard 124 / qualified 4；409 hard 92 / qualified 2 / excluded 1；其余四码全 0
# qualified 数据：docs/quality/negative-coverage-qualified.json（sha 3f492a7b…，2 条 privacy）
```

**合格判据**：① 两遍 stdout 逐字节相同（v11 三路独立复跑同 sha `85cc91e6…`）；② `qualified 明细` 与 JSON 逐条一致；③ JSON 被改坏时必须 `EXIT=2`（七类见 §4-5），空 `entries: []` 必须 `EXIT=0` 且显式打印 `qualified=0`。

### 3.2 断言有效性（L3）
同一测试函数内：URL 字面量匹配该 op 路径，且**精确** `status_code == N`。
- `status_code in {400, 428}` **不算**（反例：合并前 `files/test_file_delete_api.py:198`）。
- 动态拼出的 URL 静态扫不到；静态的「未覆盖」是**上界**，只能实跑或 `--junitxml` 补证。
- v3 扫描器的已知缺陷：`attr_urls` 把段列表重复包了一层，导致 `assert client.get(...).status_code == N` 与 helper 返回值断言被丢弃（v4 修复，影响 401/403/404 的 covered）。
- v5/v6 的已修复缺陷：mark 必须带 HTTP 方法（`METHOD /path`），否则同路径跨方法记成覆盖（对 v4 同树收回 53 格、对 v5 收回 55 格）；`--json` 现在六个码都输出 `missing` 与 `covered_by`（op → nodeid 列表），但 `covered_by` 含 `covered_but_not_reachable`，取用时须与 `covered` 取交集。

### 3.3 有效性复核（RED）
每条负向用例必须能通过「关掉产生该状态的分支」变红，且破坏点落在该分支上；还原后产品面 0 行。
```bash
git diff --stat -- Service/app   # 必须为空
```
破坏点打在别的分支上（GET 侧、前置 404、依赖声明而非真实 raise 点）不算 RED。

## 4. L2 口径裁定：跳数、跨包、分母

**可达判据（唯一）**：从 handler 出发，按 **import 别名解析**后的调用关系向下 **≤3 跳**，**允许跨文件/跨包**；命中 `status_code=N`（`ServiceError` / `HTTPException` / `Response`）即算可达。
守卫另算：**401 绑 `_actor`/`_member_context` 等真实 raise 调用点（不绑 `Depends(M_SESSION)`）**；`check_csrf`/`_require_permission`/`_guard` → 403；`_if_match_version` → 428/400。422 按受约束参数或 Pydantic body 判定。

**为什么早期给过 59/49（404/409）——作废**：那版只看 handler + **一跳** `service.X`，且只认字面量 `service.` 前缀，漏了：
1. **import 别名**：`job_svc.get_job`、`member_svc.patch_member`、`role_svc.update_role`、`tenant_admin.list_domains`、`connection_service.*`；
2. **≥2 跳**：如 announcements 的 404 在 `handler → service.stop_announcement → _locked_row` 第 2 跳。

**10 条人工链证据**（行号为快照 @ `3c13a85` 上逐行实测；与 `2448147` 同值——相对它的差异只有 announcements/keywords 两个测试文件尾部的追加行）。

**追到 raise 的判据（补严）**：每个 op 必须追到**真正返回该码的那一行**——`raise ServiceError(..., status_code=N)` / `raise HTTPException(status_code=N)` / `return Response(status_code=N)`。**停在调用点不算**：调用点只说明「会进去」，不说明「会返回这个码」。本文此前就有两条链栽在这里（`GET /file-downloads/{ticket}` 停在 `authorize_private_file_download(...)`、`PATCH /members/{member_id}` 停在 `member_svc` 调用），审核时都曾按「可达」放行；现已补到 `downloads.py:65` 与 `_require_version:132`。下表的跳数按「handler → … → raise 行」计。

| 状态 | operation | 链（文件:行） | 跳数 / 跨包 |
| --- | --- | --- | --- |
| 404 | `DELETE /announcements/{id}` | `announcements/api.py:235` → `service.py:540` → `_locked_row:299` → `:312-313`（`if row is None:` → `raise`) | 2 跳 / 同包 |
| 404 | `GET /domains` | `identity/platform_tenants_api.py:352`（handler `:343`）→ `tenant_admin.list_domains:335` → `:346`（`raise … 404`） | 1 跳 / 别名 |
| 404 | `GET /jobs/{job_id}` | `identity/api.py:964` → `job_svc.get_job:132` → `:139` | 1 跳 / 别名 |
| 404 | `GET /file-downloads/{ticket}` | `files/api.py:88`（handler）→ `_download_private_file:58` → `:63` 调 `authorize_private_file_download` → `downloads.py:65`（`status_code=404`） | 2 跳 / 跨文件 |
| 404 | `DELETE /resource-grants/{grant_id}` | `identity/api.py:1182`（handler `:1176`）→ `role_svc.delete_resource_grant:553` → `:563` | 1 跳 / 别名 |
| 409 | `GET /contact-imports/{id}/rows` | `contact_imports/api.py:196` → `service.list_import_rows:673` → `_row_view:638` → `:656` | 2 跳 / 同包 |
| 409 | `PATCH /members/{member_id}` | `identity/api.py:695` → `member_svc.patch_member:225` → `_require_version:126` → `:132`（`status_code=409`） | 2 跳 / 别名 |
| 409 | `PATCH /roles/{role_id}` | `identity/api.py:1077` → `role_svc.update_role:227` → `:254-259` | 1 跳 / 别名 |
| 409 | `POST /api-tests` | `developer/api.py:111`（handler `:107`）→ `connection_service.create_read_connection_api_test:854` → `:867`（`raise … 409`） | 1 跳 / 别名 |
| 409 | `POST /auth/password-resets/confirm` | `reset_svc.confirm_reset:107` → `:132-134`（`status_code=409` 在 `:133`） | 1 跳 / 别名 |

**10/10 真实可达**（`GET /contact-imports/{id}/rows` 的 409 来自 `_row_view` 号码快照解密失败，非误报）。结论：123/87 对，59/49 是漏报。

**分母与人工确认（写死）**：
1. **门禁分母 = 有效分母 = hard + qualified（v11 现行）**：v11（脚本 `f5a327d4…`，`@ fced49c`）实测 404=128、409=94（hard 92 + qualified 2）、401=199、403=191、422=182、428=40；**excluded 不入分母**（409 excluded 1 = `members/invitations`）。历史：v10 为 409=95（无三栏）、v9 为 401=193/403=186、v8 及以前 404=123/409=87/401=189——**旧值一律作历史从句**。注意与下一条不矛盾：reachable 仍有**两个方向**的误差——低估（跨包/facade/依赖入口收不到，v9、v10 已逐步收窄）与高估（死分支被算进分母，即下一条），两者不能相互抵消；所以「分母更接近真实」不等于「它是精确值」：门禁按有效分母 + 逐条人工链确认，**「能不能写用例」另按 §0.4 逐格判**。
2. reachable 是**上界**（文本调用图会把死分支算进去）：每个要当门禁的 gap op 必须附一条人工链确认（handler → … → raise 的文件:行）；确认不可达的从名单剔除并记台账，不动扫描器。
3. 扫描器的 `covered_but_not_reachable` **不进分母、也不抵扣**（@`79153c2`：404=8、409=32、401=2、403=2）：可能是动态 URL 的扫描盲区（保留），也可能是假覆盖（剔除），逐条人工判。注意旧副本 `/var/tmp/chief-covst-db03dad1.py` 对同一棵树给的是 404=49/409=80，**那是另一个计数口径，已作废**；以仓库脚本为准。
4. **qualified 的准入与失效**：条目只能来自 `docs/quality/negative-coverage-qualified.json`（字段 `op` / `status` / `evidence` / `review_date` / `reviewer` / `ledger_ref` / `recheck_days`），每格必须有 `evidence` 的 `file:line` 与 `ledger_ref` 台账编号，超过 `recheck_days` 视为过期。扫描器**只读该文件**、打印台账编号，代码里不写声明表；这样三栏能机器复算。**qualified 只保分母**：它不改变 `covered`、也不消 `gap`——404 四格登记后仍是 `128/124/4`（`hard 124 + qualified 4`），gap 4 照挂；要让 gap 变小只能把格移出分母，那等于把事实藏起来，不做。
5. **fail-closed（七类全部 `EXIT=2`）**：缺文件 / 缺字段 / `evidence` 行号越界 / 复查过期 / 该 op 不在 lock / 不在可达集 / 与 excluded 冲突。**`entries: []` 是合法状态（`EXIT=0`）**，扫描器会显式打印 `qualified=0（entries: [] 合法状态；fail-closed 检查已执行、未静默跳过）`——「空」与「没跑」必须能分辨，所以空集不许静默。

## 5. 现有批次怎么判

- **后端BE 的 409 批**：有效当且仅当每条都满足「该 op 在 87 个可达名单里」+「RED 打在 409 raise 分支」。
- **测试QA2/测试QA 的 401 批**：有效，但按「共享守卫」计一档，不按 op 累加；可达性绑 `_actor`/`_member_context` 调用点。
- **403 批**：op 级有效，每条配 404 对照。
- **428 批**：40/40/0 已对账，唯一可当「操作级门禁」的状态。

## 6. 已知噪音与反例

1. `GET /api/v1/announcements` 声明 404/409，list 端点两者都不可达——样板继承样本。
2. `AUTH_ERROR_RESPONSES` 含 `400/401/403/404/409/500/503/429`；428 被 G10 排除，所以只有 428 干净。
3. `files` 的 `status_code in {400, 428}` 曾被当覆盖，实际既没锁 428 也没断言错误码。
4. 静态扫描的「未覆盖」永远是上界（动态 URL）；covered 是下界（同函数配对 + 精确断言）。
5. 数字必须重跑，不许手改；换 main 或换口径版本都要重取。

## 7. 记账：口径版本

| 版本 | 扫描器 | covered（401/403/404/409） | 状态 |
| --- | --- | --- | --- |
| 早期 | handler + 一跳 `service.X` | 59/49（404/409）可达 | **作废**（别名盲 + 1 跳） |
| v3 | 旧口径（`attr_urls` 缺陷；数值快照 @ `79153c2`） | 50/77/57/75 @ `79153c2` | 历史值，引用须标 v3 |
| v4 | 修 `attr_urls`，mark 方法无关（`682e05d6…`） | 同树 `3c13a85`：70/97/72/79（+422 54、428 40）；`0da164c` 那天是 70/94/72/75 | **历史**（方法无关 → 同树虚增 53 格，留痕） |
| v5 | v4 + 422 计数修正与 `--json` 输出（`31bc0a1b…`；单独提交 `1583605` 作废） | 同树 `3c13a85`：70/97/72/79/56/40 | 历史（已被 v6 含入；对 v6 虚增 55 格） |
| v6 | v5 + 方法绑定（`7e2fc22f…`） | 57/89/61/77（+422 35、428 40）@ `3c13a85` | 历史（本文件 §0 表即此版快照） |
| v7 | v6 + 字面优先（`33672daa…`） | 须现跑，不抄 | 历史 |
| **v8** | v7 + `+` 拼接不全即不记、死 helper 断言不计入（`0512cacad5…`） | 同 §0.1（`@ 1eb40f8`：`189/186/121/83/182/40`）；之后须现跑 | 判据修前 |
| v9 | v8 + 递归切被调方 ctx + 跟随再导出 facade（最多 4 跳）（`2591bedd…`） | `@ 0eb73cb`：`193/193/0 · 186/186/0 · 128/124/4 · 95/91/4 · 182/182/0 · 40/40/0` | 历史（翻出 9 格缺口，逐格定性见 §0.4） |
| v10 | v9 + 依赖入口判据（decorator 与签名依赖都跟）（`ea1d3fe0…`） | `@ 3e7f89b`：`199/199/0 · 191/191/0 · 128/124/4 · 95/91/4 · 182/182/0 · 40/40/0`；cbnr 401/403 归零 | 历史 |
| **v11** | v10 + **有效分母三栏** + qualified 台账 JSON（`f5a327d4…`/1149 行）。**注**：后续 `03ca444`（merge `c3a9b6b`）只把三句口径说明写进输出、**不动任何数字**，脚本 sha 由 `f9623775…`/1146 变为 `f5a327d4…`/1149；同一笔之后 JSON 加入 404 四格（§303），sha 由 `152c103c…` 变为 `ca54fbba…` | `@ fced49c`：`199/199/0 · 191/191/0 · 128/124/4 · 94/91/3 · 182/182/0 · 40/40/0`；三栏 404 `hard 124 / qualified 4`、409 `hard 92 / qualified 2 / excluded 1` | **现行** |

- v4 在 `0da164c` 上是 `401 70 / 403 94 / 404 72 / 409 75 / 422 54 / 428 40`（与 `010fb11`、`69cbdd6` 同值，Service 面 0 行）；**同一棵树 `3c13a85` 上用 v4 脚本重算则是 `70/97/72/79/54/40`**——两组不同源，不得相减。早期副本的 67/70 只作历史记录。
- v6 已在 `3c13a85` 上复现六行（见 §3.1）；v5 单独版 `1583605` 作废，其修复已被 v6 含入。v6 的 mark 键形是 `METHOD /path`，值 nodeid 集合。
- **v8 的历史快照是 §0.1 的上一版（`@ 1eb40f8`：`401 189 / 403 186 / 404 121 / 409 83 / 422 182 / 428 40`，其中 404/409 已到可达上限）**；它与 §0.2 的 v6 快照不是同一棵树，别相减——两张表各自只看「可达 vs 已覆盖」。
- **v7/v8 的数值本文件不逐版抄**：v7 改字面 op 归属、v8 改 `+` 拼接与死 helper 断言，都会动 covered，抄下来第二天就对不上——按 §3.1 命令现跑并标脚本 sha。
- 门禁分母（reachable）各版一致，v3→v8 只改 covered/gap，不改分母。
- **本表即过期**：任何负向用例合入 main 后，上表 covered/gap 立刻作废；要数就重跑 `TMPDIR=/var/tmp python3 scripts/check_negative_coverage_status.py`（并标你跑的 main SHA）。本表只作快照存档，**不作门禁分母**。
- 早前口头报过的 `covered_but_not_reachable` 404=49/409=80 来自旧扫描器副本，与仓库脚本（8/32）不是同一口径；**以仓库脚本为准**。

**行号绑定（v10.2 增补）**：本文档里所有 `:NNN` 绑的都是**本文件此刻**（`62cdbfc` 之后），不是历史版。`62cdbfc` 那次补 docstring 插了 10 行，把 `:508→:518`、`:545→:555`、`:589→:599`、`:596-601→:606-611` 整体推后，而同一份文档里先写下的引用因此过期过一次——**引用行号前先 `grep -n` 一次，或直接写函数名/判定式**（如 `reachable()` 的 `depth > 5`）。
