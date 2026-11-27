# 测试断言质量审查（2026-11-27 六笔 test-only 笔次）

> 来源：架构Arch 的断言质量审计（只读 `git show` / 读文件，**未跑 pytest**）；基线 `main@61266f5`。审查判断归 Arch，本文件只做入库与格式统一。
>
> 本文件记录 `main@61266f5` 时点的缺陷：**本文件是审计记录，所列问题在入库时全部未修复**，P1–P4 的修复笔在审计之后另起，不以本文件为已修证据；修复后在此处更新状态，不在条目里删改。仓库外同名副本（本机 `plan/test-assertion-audit.md`）为**不采用的旧版**，冲突以本文件为准。
>
> **状态更新（2026-11-27 晚）**：P1（FE 链式 CAS 的静默回归口）**已修复**——`test/cas-chain-5d1e @ef3d92c`，内容以 `8ecc490` 进 main（用例 15→16，架构Arch 已签）。P2 / P3 / P4 补强已完成，`70083aa` 内容已合入 `main@a187c67`；P0 已全部补 RED（`6f2922e`/`0e46cae`/`cdc29b7`/`9ab01da`；由 测试QA/测试QA2 实跑，Chief 核对 `Service/app` 0 行）；下方 P1 段落保留原判，不删改。

判据四条：①弱断言（换错误码也能过）②副作用断言（队列/跨租户/DB）③RED 是否打在数据链路 ④删掉是否无人发现。

## 总判：**需补强**（后端主体可拦回归，FE 有 1 处真缺口，全批缺 RED 记录）

| 顺位 | 问题 | 风险 |
| --- | --- | --- |
| P0 | 6 笔里 4 笔（`6f2922e`/`0e46cae`/`cdc29b7`/`9ab01da`）提交信息**没有 RED 证据**，只有 GREEN（"3 passed"/"4 passed"）。「能拦住回归」是推断，不是证明。**补证结果（2026-11-27）：四笔均已补 RED，逐笔破坏点与 RED 原文见下方「P0 证据（补证）」表** | 全部结论的证据强度 |
| P1 | FE `28963ee`：CAS 版本只验证「发出去的 version=5」，**没验证响应里的 version=6 被存下来供下一次操作复用**；且 list 与 detail 都塞 version 5，无法区分视图用的是哪份数据 | CAS 静默回归，正是这批测试声称保护的点 |
| P2 | 审计跨租户 `0e46cae`：被删租户里**没有一条同租户未过期行**，若 cutoff 退化成「按租户整删」本文件仍全绿 | 数据误删 |
| P3 | 观测跨租户 `0e46cae`：与既有 `test_api_observability_api.py:208` 高度重复，删掉基本无人发现；且未覆盖 `/api-usage` 跨租户 | 虚假覆盖感 |
| P4 | API key `6f2922e`：停用用例注释承诺「恢复租户后 key 能恢复」，但没测恢复 | 注释与断言不符 |

> P0 讲的是**证据强度**，不是「测试是假的」：这四笔的断言本身可能是对的，只是提交信息里没有能让它变红的记录，「能拦住回归」目前只是推断。补法是各做一次定向破坏、记下 failed 数。**证据强度不足不等于用例无效，不因此删除任何既有用例**；要删用例，必须先有一条能替代它的 RED。

### P0 证据（补证，2026-11-27）

四笔破坏点与 RED 原文（证据由 测试QA / 测试QA2 实跑，Chief 核对 `Service/app` 0 行）：

| 笔次 | 破坏点 | RED 原文 |
| --- | --- | --- |
| `6f2922e` | `api_keys/service.py:382` 去掉 `tenant.status != "active"`（租户停用分支） | `assert 200 == 401` |
| `6f2922e` | `:386-390` 损坏 `resource_scope` 的 403 收口改 `if False:` | `StatementError: badly formed hexadecimal UUID string`（裸 500） |
| `6f2922e` | `:374` 删掉过期物化的 `row.version += 1` | `AssertionError: 过期物化必须抬 version` / `assert 1 == 2` |
| `0e46cae` | 审计清理 `AuditLog.created_at < cutoff` 改恒真 | `assert counts["audit_logs"] == 1` → `assert 3 == 1` |
| `0e46cae` | 可观测列表去掉 `ApiRequest.tenant_id == tenant_id` | `assert foreign_trace not in trace_ids`（他租户 trace 仍出现） |
| `cdc29b7` | 临时禁用重放块 | `3 failed` / exit 1（还原后 `product_diff_lines=0`） |
| `9ab01da` | A–D 四破坏点（闸门顺序 / grant 匹配 / 拒绝推进 seq），明细见 §5 | `404==409`、`409==422`、`202==409`、`(2,set())==(1,set())` |

`6f2922e` 三次均 `1 failed / EXIT=1`，还原后各 `1 passed`（1.34s / 3.13s / 1.67s）；`9ab01da` 四破坏点逐次 `git checkout` 还原后 GREEN；`cdc29b7` 还原后产品代码 diff 0；各笔回执均记 `db_remaining=0`。`0e46cae` 的平台作业 id 空间（第三条）属结构性不变量，WORK-LOG 记其无 RED，不作「三条全红」虚报；该笔以审计清理 + 可观测两条 RED 计入已补。

---

## 1. `28963ee` ConversationView（8 条新增，+196；文件合计 15 条）

> 事实校正：本笔**新增 8 条**，文件总数 15 条（7 旧 + 8 新）。"15 条（+196）"是文件计数，不是本笔新增数。

**判定：需补强（P1）**。参数断言全都是精确断言（`toHaveBeenCalledWith(..., 5)`），RED 打的是数据链路（`applyAction` 把 `selected.value.version` 换成常量 0 → 3 红），这两点合格。缺口在「响应回写」这一环。

| 文件:行号 | 问题 | 该怎么断言 |
| --- | --- | --- |
| `vue/admin/tests/ConversationView.test.ts:319-329`（`seedAssigned`） | list 与 detail 都返回 `version: 5`，视图若改用列表行的 version（而非重新拉的详情）测试无法区分 | detail 改成 `version: 7`、list 保持 5，断言调用带 **7** |
| `...:330-346`、`:348-364`、`:366-388` | 只做一次状态操作。视图把 `replaceSelected(response.data)` 改成乐观本地赋值（`selected.status='waiting'; version++`）时三条仍全绿 | 加一条链式用例：wait 后（响应 version=6）再点「解决」，断言第二次调用带 **6**；再断言响应里的非本地字段（如 `updated_at`）被渲染 |
| `...:343`、`:361`、`:380` | `toContain('等访客'/'已解决'/'已关闭')` 是文案断言，与状态来源解耦；文案一改就红（过度耦合），但数据错时不一定红 | 保留文案断言作辅助，主断言改为「第二次 CAS 用新 version」+「按钮集合变化」；不要只靠文案 |
| `...:345` | `expect(buttonByText('解决')).toBeDefined()` 在 assigned 与 waiting 下都为真，等于恒真 | 删掉，或改为断言「解决按钮仍可点且点击带 version=6」 |
| `...:441` | `toContain('本人已读9')` 强依赖模板串 `本人已读{n}`，任何排版调整即红 | 改断言 `selected.my_read_seq` 的渲染值（按 aria/label 定位），不拼整串 |

补充：没有一条用例验证「同一会话连续两次操作」的版本推进；这是 CAS 最容易出的回归（第二次带旧 version → 409 或误覆盖），建议优先补。

---

## 2. `6f2922e` API key 三处防御分支（3 条，+160）

**判定：可拦住（P0 证据已补：三破坏点，见「P0 证据（补证）」表）**。三条都断言了副作用（DB 行状态/版本不被污染），是本批质量最高的写法之一。RED 已补（2026-11-27）。

| 文件:行号 | 问题 | 该怎么断言 |
| --- | --- | --- |
| `Service/tests/integration/developer/test_api_key_auth_blindspots.py:81-83` | 注释说「否则恢复租户后 key 无法恢复」，但用例没有恢复租户再鉴权 | 在 `:83` 后把 `tenant_row.status` 改回 `active`，再请求一次断言 200（这样才能证明「不误改 key 状态」的业务后果） |
| `...:45-83` | 三条分支的错误码都是 `AUTH_REQUIRED`/`FORBIDDEN`，无法区分「因停用」还是「因其它鉴权失败」；停用分支被删但若 key 仍因别的原因 401，测试照样绿——不过 `:59-63` 先证明了健康 key 可用，所以此风险已被封住 | 保持现状即可；如要更严，可在停用后再用第二个健康 key 断言 200（排除「整个鉴权坏了」） |
| `...:86-116` | 损坏 scope 用例没有先跑一次健康 200，403 可能来自密钥本身失效而非 scope 校验 | 在 `:102` 破坏前加一次 `GET /connections` 断言 200，证明 403 确由 scope 损坏触发 |
| `...:119-160` | `version == 2` 硬编码，任何无关字段变更导致版本跳跃即红；同时 `If-Match: "1"` 写死 | 保留 `version == 2`（这是物化语义），但把 stale 断言补上 `error.code == VERSION_CONFLICT`（已有）即可，无需改 |

---

## 3. `0e46cae` 三处集成盲区（4 条，+309）

**判定：可拦住但覆盖有水分**。审计笔的副作用断言最好，观测笔与既有用例重复。

### 3a 观测跨租户 `Service/tests/integration/developer/test_observability_isolation_blindspot.py`

| 文件:行号 | 问题 | 该怎么断言 |
| --- | --- | --- |
| `:37-133` 整条 | 与既有 `test_api_observability_api.py:208`（`test_api_requests_are_tenant_scoped_and_descending`）几乎重复：同样断言 `trace_ids` 不含他租户、`duration_ms != 999`、文本不含 secret。**删掉本条不会被任何人发现** | 保留但收缩：只留独有增量（`"wak_"` 前缀不出现、他租户 key 名不出现），跨租户隐藏交给既有用例；或直接删，把增量并入既有用例 |
| `:129` | `all(row["duration_ms"] != 999)` 与 `:128` `foreign_trace not in trace_ids` 等价，纯冗余 | 删一条 |
| `:116-132` | 只测 `/api-requests`，未测 `/api-usage` 的跨租户聚合（被聚合掉更难发现） | 加一条：两租户各 1 条请求，断言 usage 的 `total`/分组计数只含本租户 |
| `:27-34` | 匿名 401 覆盖两个路径，合格；但只断 `AUTH_REQUIRED`，未断「不返回任何数据」 | 补断言 `response.json()` 不含 `data` 字段 |

### 3b 平台作业 id 空间 `Service/tests/integration/platform_jobs/test_platform_job_id_space_blindspot.py`

| 文件:行号 | 问题 | 该怎么断言 |
| --- | --- | --- |
| `:82-90` | 覆盖 tenant-only id → 404 + 列表不含，增量真实（既有 `test_platform_jobs_api.py:300-400` 只测同 id 双表）；但未验证与「随机不存在 id」不可区分 | 参照 privacy 写法：`GET /platform-jobs/{uuid4()}` 断言错误码与 `:84` 相同 |
| `:86-90` | 列表 limit=50 未断 `page.next_cursor`；若跨表 join 只影响分页、不影响首页，测不出 | 断言 `ids` 数量与插入的 platform 行数一致（1），并检查 `next_cursor is None` |

### 3c 审计清理 `Service/tests/integration/retention/test_audit_two_tenant_blindspot.py`

| 文件:行号 | 问题 | 该怎么断言 |
| --- | --- | --- |
| `:42-86` | 被删租户只有 1 条过期行；若 `purge_audit_retention` 退化为「凡有超期行的租户整租户删」，本用例仍绿（`counts==1`、`keep_tenant==2` 都成立） | 给 `expired_tenant` 再插一条 `fresh_at` 行，断言删后该租户剩 **1**、`counts["audit_logs"] == 1`。老用例 `test_audit_retention.py:128-140` 已覆盖同租户 cutoff，但新文件单独跑会漏 |
| `:77-81` | 只调一次 `purge_audit_retention`，未覆盖 `batch_size` 边界与重复运行幂等 | 加 `batch_size=1` 连跑两次，断言第二次 `counts == 0` 且行数不变 |
| `:1-86` | 完全没测 `platform_audit_logs` 的跨租户（既有用例覆盖了 platform cutoff，但不在本文件） | 至少断言 platform 表行数不变 |

---

## 4. `cdc29b7` 模板发送幂等重放（3 条，+124）

**判定：可拦住（P0 证据已补：禁用重放块 → `3 failed`，见「P0 证据（补证）」表）**。副作用断言是本批最强：`_queue()` 用 `(last_message_seq, outbound id 集合)` 精确比对，重放时三元组不变能同时挡住「重复入队」和「新建消息但 seq 不变」两种走法。RED 已补（2026-11-27）。

| 文件:行号 | 问题 | 该怎么断言 |
| --- | --- | --- |
| `Service/tests/integration/contracts/test_template_replay_contract.py:79-82` | 重放只断 `id` 相同，未断返回体其余字段与原结果一致（`status` 若从 `queued` 变 `sent` 仍绿） | 断言 `second.json()["data"] == first_data`（或至少 `status`/`message_template_id` 相等） |
| `:104-124` | 把模板改 `pending` 后重放 202，证明重放先于 approval 闸门；但未断原消息行仍 `queued`（若重放把旧消息重置或改状态，测不出） | 重放后再 `_queue` 外补一条 `Message.status == "queued"` |
| `:50-60` | `_prepare` 每次调 `_set_capability`/`_add_template` 直接写库，绕过接口；若种子语义漂移，用例会跟着漂 | 可接受（种子在既有测试模块里），但建议在文件头注明「种子来自 `test_template_outbound_enqueue_mysql`，改动需同步」 |

---

## 5. `9ab01da` 模板入队闸门顺序（2 条，+143）

**判定：可拦住（P0 证据已补：2026-11-27，四破坏点，绑 `main@0759494`）**。每个拒绝点都断言 `_queue == base`，拒绝不改队列这条被逐条钉住，是本批设计最好的结构。

补 RED（测试QA，2026-11-27，绑 `main@0759494`；四个破坏点逐次在 `git checkout` 还原后复跑 GREEN，`git diff main -- Service/app` 0 行，`db_remaining=0`）：

| 破坏点 | RED 原文 |
| --- | --- |
| A：模板存在闸移到 capability 闸之前 | `assert 404 == 409`（`RESOURCE_NOT_FOUND` 抢先） |
| B：service window 闸移到 approval 闸之前 | `assert 409 == 422`（label `pending`，`SERVICE_WINDOW_CLOSED` 抢先） |
| C：去掉 marketing「只认最新 grant 的 id」匹配 | `assert 202 == 409`（old grant 被接受入队） |
| D：approval 拒绝时 commit 推进 seq | `assert (2, set()) == (1, set())` |

**强弱变异（测试QA 发现）**：D 的第一版只做内存 `last_message_seq += 1`、不 commit，结果 **2 passed 未 RED**——raise 后事务回滚、队列未落库，属无害变异。这说明该用例守的是「**落库的队列不变**」，不是内存值；真正危险的「拒绝也入队」必须 commit 才拦得住。判断一条 RED 是否有效，要看破坏点是否真的改变了**持久化后果**，而不只是内存状态。

| 文件:行号 | 问题 | 该怎么断言 |
| --- | --- | --- |
| `Service/tests/integration/contracts/test_template_enqueue_precedence.py:69-78` | 7 个必填字段逐个删，全部只断言 `422 VALIDATION_FAILED`；无法证明「是缺这个字段导致的 422」 | 每轮补断言错误 `details`/`errors` 中的 `field` 等于被删字段（若响应含字段定位） |
| `:79-81` | 能力三态（None/unverified/unsupported）循环，断言同一码；这是对的（契约就是同一码），但 `None` 与 `unverified` 在运行时可能走不同分支 | 保留；如实现有区分，补一条「None 缺键不得视为 supported」的显式说明 |
| `:102-143` | marketing 仅最新有效授权可入队，覆盖好；但未断「旧授权行仍在库、未被改写」 | 加断言 `ConsentEvent` 两行 `action` 不变（只读校验） |
| `:14-18` | `login_in_tenant`/`seed_operator`/`make_conversation_assets` 三个别名未使用（复制残留） | 删除，避免误以为用例依赖这些 fixture |

---

## 6. `a438556` privacy 三例（3 条，+116）

**判定：可拦住**。RED 有记录（`b71cae6`：去掉终态守卫 → 1 failed / 2 passed），但只覆盖第 1 条；另两条无 RED。

| 文件:行号 | 问题 | 该怎么断言 |
| --- | --- | --- |
| `Service/tests/integration/contracts/test_privacy_decision_and_erasure.py:45` | 反向决策只断 409，不断错误码；若 409 来自版本冲突（而非「终态不可逆」），语义已变仍绿 | 补 `error.code == "STATE_CONFLICT"`（与 `:100` 风格一致），并保留 `:46-47` 的状态回读 |
| `:47` | `fetched.json()["data"] == row` 全字典相等：加任何响应字段即红（过度耦合），但漏字段也测不出 | 改为断言 `id/decision/decided_by/version/job_id` 五个关键键，其余忽略 |
| `:50-87` | 擦除票据绑定写得很好（receipt/task/票据吊销/control 不动/文件消失），但 `settings.files_private_dir` 直接改 `client.app.state.settings` 且不还原；当前靠「逐用例清库」隔离，跨文件复用时易污染 | 用 `monkeypatch.setattr(settings, "files_private_dir", ...)`，测试结束自动还原 |
| `:58-59` | `run_once() is True` 依赖全局队列里只有本用例的 pending job；若同库还有别的 pending privacy job，会先被领走 | 补断言被处理 job 的 `resource_id == rid`（或先断言 claim 到的是本请求） |
| `:90-112` | 跨租户 404 与不存在 404 错误码相等，写法正确；但第二条 `_completed_export`（他租户）已把「存在」坐实，属于「同一会话内先建后藏」，可接受 | 保持；如要更严，用两个独立 client 会话 |

---

## 「删掉也不会有人发现」清单

1. `test_observability_isolation_blindspot.py:37-133` —— 与 `test_api_observability_api.py:208` 重复度最高，删掉只损失 `wak_`/`Foreign key` 两个字符串断言。
2. `ConversationView.test.ts:345` 的 `解决按钮 toBeDefined()` —— 恒真断言，删掉无影响。
3. `test_platform_job_id_space_blindspot.py:86-90` 的列表断言 —— 与详情 404 半重复（详情仍有价值），单独删掉列表断言影响有限。
4. `test_privacy_decision_and_erasure.py:90-112` —— 跨租户 404 已被 `test_privacy_export_api.py:163` 覆盖，唯一增量是「与不存在不可区分」，价值真实但薄。

## 补强优先级（按回归风险）

1. **FE 链式 CAS**：wait 响应 version=6 → 再点解决断言带 6；detail 用 version=7 与 list 区分。（P1，唯一功能性静默回归口）
2. **审计同租户未过期行**：`expired_tenant` 加一条 fresh 行。（P2，数据误删）
3. **补 RED 证据**：四笔均已于 2026-11-27 补齐（见「P0 证据（补证）」表）；后续改动仍按「破坏点必须打在持久化后果」执行。（P0）
4. **观测用例去重**：把独有断言并入既有用例，或删本条；补 `/api-usage` 跨租户。（P3）
5. **API key 恢复场景**：停用 → 恢复 → 200。（P4）
6. 其余小修：privacy 409 补错误码、`monkeypatch` 隔离 settings、重放响应全等、平台 404 不可区分、删未使用别名。

## 未做/不能声称

- 未跑任何 pytest / vitest；所有 RED/GREEN 数字来自提交信息，不是本次执行结果。
- 未核对 `0e46cae` 所称「Chief 独立复跑 4 passed」的日志原件（仅有提交信息）。
- 未验证（审计时点）：本审计未跑 pytest；四笔的 RED 由测试QA/测试QA2 另行实跑（见「P0 证据（补证）」表），不改变本审计「只读」的边界。
