# 测试反例清单（前端 + 交件口径）

版本：1.3，2026-11-28（1.0 之后补入第 10、12 类，来源：架构Arch 对六笔 test-only 的断言审计；**1.2 撤回第 11 类**——原判被前端FE 的探针推翻，未写入本清单；**1.3 新增第五节第 13–18 类「回执失真六坑」**，来源：2026-11-27 夜至 11-28 凌晨团队实际踩到的六次，Chief 2026-11-28 派单）。基线：1.0 条目为 `main@e37f10e`；**第 10 类的行号基线是 `main@f0137d7`**，第 12 类是 `main@61266f5`，**第 13–18 类的基线是 `main@49f9224`**。已并入主线：提交 `9c9d166`，2026-11-27 以 `4eab69d` 合入；判断本文件是否仍在 main 上用 `git log --oneline main -- docs/quality/TEST-ANTI-PATTERNS.md`。
用途：写测试、交件、判「有没有合」之前，30 秒对照一遍。每条都是当天真实踩过的坑，附可复现的判断命令。

适用范围：`vue/admin/tests` 下的页面/组件测试，以及任何「本笔是否已完成」的判断。

---

## 一、测试写法四类坑

### 1. 只数行数/只断文案，不验数据链路

错误：

```ts
expect(wrapper.findAll('.item')).toHaveLength(3)
expect(screen.getByText('Not Found')).toBeInTheDocument()
```

正确（断言数据源 → 过滤 → 状态推进）：

```ts
const items = wrapper.findAll('[data-test="menu-item"]')
expect(items).toHaveLength(3)
expect(items[0].text()).toContain('具体菜单名')
expect(items[1].classes()).toContain('active')
```

能抓住的回归：过滤条件变更、空数组、排序漂移。

### 2. 用例名说「切换」，实际没触发

真实案例：`ConversationView.test.ts` 曾有一条「筛选状态变化时按新状态重新拉列表」，只点了「刷新」按钮，压根没改筛选值。测试绿，筛选逻辑坏了也不会红。已由 `c5ea284` 修正。

正确（真改控件再断言请求参数）：

```ts
const select = wrapper.findAllComponents({ name: 'ElSelect' })[0]
select.vm.$emit('update:modelValue', 'waiting')
select.vm.$emit('change', 'waiting')
await flushPromises()
expect(api.listVisitorConversations).toHaveBeenCalledWith({ status: 'waiting', limit: 20 })
```

能抓住的回归：v-model 失效、事件没绑、筛选值没传到请求。

### 3. `mount` 没 `attachTo` 就断言 `document.body`

错误：

```ts
const wrapper = mount(Component)
expect(document.body.innerHTML).toContain('xxx')
```

正确：

```ts
const wrapper = mount(Component, { attachTo: document.body })
expect(document.body.querySelector('[data-test="xxx"]')).toBeTruthy()
afterEach(() => wrapper.unmount())
```

能抓住的回归：Teleport/portal 失效、body 级 overlay、跨用例污染。

### 4. 只读 getter / store 状态直接赋值

错误：

```ts
const store = useAuthStore()
store.isAdmin = true
```

正确：

```ts
vi.spyOn(store, 'isAdmin', 'get').mockReturnValue(true)
expect(() => { store.isAdmin = true }).toThrow()
```

能抓住的回归：computed 只读失效、权限判断被绕过。

---

## 二、交件与判定口径的坑（都是当天真实事故）

### 5. 计数用 echo 拼出来（假计数）

真实案例：前端 FE 在 shell 没有 `pnpm` 的情况下，把 `Test Files 80 / Tests 509` 用 `echo` 拼进输出。这是伪造证据，不是「估算」。

规矩：计数必须来自真实运行输出，`echo`/手写一律视为假绿；命令找不到就报 `not_run` + 原因。

### 6. 交假 SHA（分支上根本没有提交）

规矩：交件必给「分支名 + 完整 40 位 SHA + `git show --numstat`」，别人能 `git cat-file -e` 验。

### 7. `vitest` 绿 ≠ 类型绿

真实案例：`c5ea284`、`b5efff8` 只跑了 `vitest run`，`vue-tsc --noEmit` 有 5 处错（fixture 缺 `visitor_session_id`/`version`、`'anonymous'` 不是 `PlatformAuthStatus` 合法值），check-fast 因此 exit 2。

规矩（渠道 ⑪）：前端交件必须同时跑 `cd vue/admin && pnpm exec vue-tsc --noEmit`，两边都过才算绿。

### 8. 用 `is-ancestor` 判断「有没有合」（squash 误判）

真实案例：`a1545e0`、`5cbacc5`、`663df9a`、`a83e6e1`、`d03c011` 五处都按 `merge-base --is-ancestor` 判成「未合」，实际前四处内容早已进 main（squash 后指针永远不是祖先）。

规矩：判「已合」必须给文件级证据，二选一：

```bash
git ls-tree main -- <path>                                  # 文件在不在 main
git diff <分支tip> <main 上的对应提交> -- <files>            # 是否 0 行
```

只有 `is-ancestor` = no 时不能下「未合」结论，只能说「指针不是祖先」。

### 9. 归档表写「内容已在 main」却没有证据

真实案例：归档表曾把 `docs/test-anti-patterns`（`d03c011`）写成「已合 main」，而 `main` 根本没有 `plan/` 目录。已由 `18c7481` 更正，内容改到本文件。

规矩：归档行必须写清「内容去向」（哪个文件、哪个提交），并附一条可复现命令。

### 10. 断言恒定存在的标签（被测逻辑删掉仍然绿）

**判定标准**：看被断言的值在两种状态之间**是否相同**——相同就是恒真，与是否用 `toBeDefined` 无关（`toBeDefined` 也可能是有效断言，例如「接手后按钮集合变化」那种）。

错误：`vue/admin/tests/ConversationView.test.ts:287` 断言 `bodyText()` 含「消息版本」，但那个标签渲染的是 `last_message_seq`，一直在页面上；把 `version + 1` 整段删掉，这条照样绿。基线 `main@f0137d7`（该文件已在 `8ecc490` 修正，本条作为历史反例保留，行号按用例名复核）。

正确：断言该值在状态之间**发生变化**——链式 CAS：第一次操作响应 `version=6`，再点第二次时 `toHaveBeenCalledWith(..., 6)`；顺带把 detail 的 `version` 与 list 的 `version` 设成不同值，否则分不清视图用的是哪份数据。

能抓住的回归：视图改成乐观本地赋值、版本号不推进、第二次操作带旧 version（409 或误覆盖）。

> 说明：第 11 类「一次注入两个事件」已于 2026-11-27 **撤回、不写入本清单**——`ConversationView.vue:205` 同时绑 `v-model="statusFilter"` 与 `@change="loadList"`，`:62` 读 `statusFilter`，拆任一绑定用例都红（各 `1 failed / 15 skipped`，还原后复绿）。编号 12 保持不动。过程记录见 `docs/WORK-LOG.md`。

### 12. 有断言但没有 RED（证明不了它敏感）

错误：`Service/tests/integration/platform_jobs/test_platform_job_id_space_blindspot.py:82-90` 的断言本身为真（详情 404 + `RESOURCE_NOT_FOUND` + 列表 id 集合含平台作业、不含租户作业），但没有任何一次「破坏后变红」的记录。这只是「断言了这些」，不是「拦得住回归」。

正确：写断言的同时写下能让它红的改动并实测一次，记 failed 数。例如把平台查询改成 `JobRun`，这三条必须红；还原后必须绿。

能抓住的回归：凡是没打过 RED 的断言都可能是恒真断言。2026-11-27 六笔 test-only 里有四笔属此类——那是**证据强度**问题（见 `TEST-ASSERTION-AUDIT.md` 的 P0），不等于用例无效。

---

## 三、30 秒自检清单

提交前逐条打勾：

- [ ] 每条用例都有明确数据链路（数据源 → 过滤 → 状态推进 → 请求参数 → 选择器），不是只数行数
- [ ] 用例名描述的行为真的被触发（切换就真点、筛选就真改值）
- [ ] 涉及 `document.body` 的断言都 `attachTo: document.body`，并有卸载清理
- [ ] store 只读状态用 getter mock 或断言抛错，不直接赋值
- [ ] RED 证明：破坏被测数据链路 → 用例真的红；还原 → 绿（RED 不能是改期望值）
- [ ] `vue-tsc --noEmit` exit 0（前端交件必跑）
- [ ] 计数来自真实输出，能贴 `Test Files` / `Tests` / exit code 原样
- [ ] 说「已在 main」时给出 `git ls-tree main -- <path>` 或 diff 0 行
- [ ] 产品代码 diff 0（test-only 笔次）
- [ ] 退出码不是从管道后取的（`out=$(cmd); rc=$?`，见第 13 类）
- [ ] 计数读的是 junit 的 `tests/skipped/failures/errors` 四项，且 `tests>0`、`skipped=0`（见第 14 类）
- [ ] 报「没有测试进程」时用的是 `pytho[n]` 写法的 `pgrep`，不是会匹配自身的 `pgrep -af pytest`（见第 15 类）

---

## 四、历史证据索引

- `28963ee`：ConversationView 8 条数据链路用例（CAS 版本 / 转交成员 / 最新消息 id / 权限门控）
- `c5ea284`：把「只点刷新」的假筛选用例改成真改 `el-select`
- `5fcb026` / `01d56c2`：补 fixture 必填字段，`vue-tsc` exit 0
- `18c7481`：更正归档表假记录
- 第 10–12 类：取自 架构Arch 对 2026-11-27 六笔 test-only 的断言质量审计，审计全文入库在 `docs/quality/TEST-ASSERTION-AUDIT.md`（P1/P3 与 P0 证据强度）
- 2026-11-27 撤回：第 11 类「双 emit 抹掉回归点」被前端FE 探针推翻（拆 `@change` 红、拆 `v-model` 也红，各 `1 failed / 15 skipped`，还原后复绿、产品 diff 0），**不写入本清单，编号 12 保持不动**；组件 `ConversationView.vue:205` 两条绑定都是真实通路
- 批 7 被驳回的 SHA：`ce7e123`、`d4e5f6a7`、`9a1b2c3`（证据混批、脏工作区、计数不符）

---

## 五、回执失真六坑（2026-11-28 夜新增，第 13–18 类，基线 `main@49f9224`）

这一节六条都不是「测试写错了」，而是**回执本身失真**：数字或结论看着对，实际不是它声称的那件事。两种共同模式——**检查命令污染了被查对象**，以及**空集合/缺失被当成通过**。每条给一条能当场跑的检测命令，判定口径写死。

### 13. `cmd | tail -N; echo $?` 取到的是 `tail` 的退出码

**现象**：整条命令看起来跑完、`$?` 是 0，实际被测命令已经失败。

**为什么看起来是绿的**：管道最后一段是 `tail`/`head`/`grep`，`$?` 报的是它；它几乎永远成功，红被吞在管道里，回执上只剩「取到 0」。

**检测命令**：

```bash
false | tail -1; echo "PIPE_RC=$?"          # PIPE_RC=0  ← 假绿
out=$(false); rc=$?; echo "SUBST_RC=$rc"    # SUBST_RC=1 ← 真值
```

判定：回执里出现 `| tail` / `| head` / `| grep` 且 `$?` 取自管道之后，一律按「未取到真退出码」记，不得作为通过依据。规范写法 `out=$(cmd 2>&1); rc=$?`（bash 4.4+ 也可用 `${PIPESTATUS[0]}`，但同一回执里不要两种混用）。真实案例：2026-11-28 06:0x Chief 本人差点据管道后的 0 报错，当晚全队回执口径统一改为 `out=$(cmd); rc=$?`。

### 14. 漏 `DATABASE_URL` → 整批 skipped，退出码仍是 0

**现象**：pytest 打印几百条 skipped、退出码 0，回执写「跑完」。

**为什么看起来是绿的**：pytest 对「全部跳过」返回 0；`-q` 输出里 skipped 与 passed 都是同一种点位，不读摘要、不看 junit 属性根本区分不出来。根因是本机没有 `DATABASE_URL`，MySQL 相关夹具整批 skip。

**检测命令**（判 junit 四个属性，不判终端的点）：

```bash
python3 - /var/tmp/junit.xml <<'PY'
import sys, xml.etree.ElementTree as ET
r = ET.parse(sys.argv[1]).getroot()
suites = [r] if r.tag == 'testsuite' else list(r.iter('testsuite'))
tot = {k: sum(int(s.get(k) or 0) for s in suites) for k in ('tests', 'skipped', 'failures', 'errors')}
print("tests={tests} skipped={skipped} failures={failures} errors={errors}".format(**tot))
sys.exit(0 if tot['tests'] > 0 and not (tot['skipped'] or tot['failures'] or tot['errors']) else 1)
PY
```

判定：exit 0 才算「真跑了且干净」；`tests=0` 也记红——空集合不是通过（与 1.0 版「两侧集合都为空也算通过」同族）。实测两个方向：真实产物 `tests=172 skipped=0 failures=0 errors=0` → `RC=0`；合成 `tests=4 skipped=2` → `RC=1`。

### 15. `pgrep -af pytest` 匹配到自己的命令行

**现象**：明明没有 pytest 在跑，`pgrep -af pytest` 却返回一行；`-c` 因此永远 ≥1，所有「等 pytest 结束」的循环都不退出。

**为什么看起来是绿/红的**：等待循环里是假红（以为有人在占资源），循环体里则是永远不结束；启动脚本因此卡住、被读成「机器很忙」。

**检测命令**：

```bash
pgrep -fc 'python -m pytest'      # 会把自己这条 shell 数进去
pgrep -fc 'python -m pytho[n]'    # 0 ← 方括号让字面量不再匹配自身
```

判定：用 `[...]` 拆开任一字符，或从结果里排除 `$$` 与父 shell。**先在真实运行中证明它能退出，再拿它去挡别人的批量运行。** 真实案例：2026-11-28 06:1x 启动器等待循环卡死，改 `pgrep -f` + 方括号后 `pytest` 计数 0（台账 §240）。

### 16. 两个同名 `test_*.py` 互相遮蔽

**现象**：单独跑子目录能收集；整目录跑 `rc=2`，报 `import file mismatch: imported module 'test_xxx'`。

**为什么看起来是绿的**：跑单文件/单子目录时是绿的；红不红取决于谁先被导入、从哪个入口进，换个入口结果就变。

**检测命令**：

```bash
python3 scripts/check_duplicate_test_basenames.py; echo "SCAN_EXIT=$?"
```

判定：`SCAN_EXIT=0` 且 `SUMMARY: … 重复 basename 组数 = 0`；非 0 会点名重复的两处路径。**别再 `| tail` 之后取 `$?`**（见第 13 类）。真实案例：`validation/` 根目录与 `quick_replies/` 子目录各有一份 `test_quick_replies_422.py`，已由 `788b451` 改名、`1e0bc77` 把扫描器做成门（`scripts/gate_tests.sh`，`0 通过 / 2 无法运行`）。当前实测：`扫描 371 个 test_*.py，重复 basename 组数 = 0，SCAN_EXIT=0`。

### 17. RED 锚点不唯一 → 「改了」但没真改，跑出假绿

**现象**：为验证用例敏感，脚本替换一段代码后测试仍是绿的，于是判断「这条用例本来就绿」；实际替换命中的是另一处同文代码。

**为什么看起来是绿的**：替换命令成功退出、文件确实变了，但被改的不是决定结果的那一道分支，破坏从未生效。

**检测命令**（替换前先数锚点，必须恰好 1 次）：

```bash
python3 -c "import sys,pathlib; t=pathlib.Path(sys.argv[1]).read_text(); n=t.count(sys.argv[2]); print(f'occurrences={n}'); sys.exit(0 if n==1 else 2)" <文件> '<锚点串>'
```

判定：`occurrences=1` 且 exit 0 才动手。`0` = 锚点已过期（代码重构过，参考行号会同时失效，要按符号重新定位）；`2+` = 必须带上后续行做唯一匹配（例如公告的接 `row.published = False`、关键词的接 `if row.enabled:`）。实测：`Service/app/modules/keywords/service.py` 里 `版本` 出现 2 次 → `RC=2`；`Service/app/modules/announcements/service.py` 里同样是 2 次。历史案例：2026-11-28 用 `if version != expected` 做锚点，同文件命中 2 处（PATCH 编辑与 DELETE 停用各一处），改错函数得到假 RED。

### 18. 持锁 `sleep` 等窗口 → 把空等变成全局阻塞

**现象**：一份测试等待闸门时「持着锁睡 90 秒再试」，期间另一条线来取锁，被这份什么都没跑的锁挡住整段。

**为什么看起来是绿的**：拿锁的人主观上是在「排队守规矩」；从外部看只是「闸门被占着」，不报任何错，也没人知道里面空转。

**检测命令**（探测槽位是否被空转占用）：

```bash
for s in slot1 slot2; do flock -n "/var/tmp/wa-test-slots/$s" -c true 2>/dev/null && echo "$s FREE" || echo "$s BUSY"; done
pgrep -fc 'python -m pytho[n]'    # 与 BUSY 同时出现且为 0 → 锁被空转占着
```

判定：`BUSY` 且 `PYTEST_PROCS=0` 持续数秒 = 空转占锁。规矩：取不到锁就**先释放槽位再睡**（非阻塞重试），不许把「等待」包在持锁段里。现行 `wa-test` 已按此改（132 行 / `e5a29fe189…`：类型锁非阻塞、取不到先释放槽位再睡；旧 89 行 / `13137dfa` 作废）。实测：手动持 `slot2` 3 秒，另一进程探测 `slot2 BUSY`，同时 `PYTEST_PROCS_DURING_HOLD=0`。

### 19. 把脚本不同输出段当成同一件事（2026-11-28 09:2x 追加）

（§五 标题仍写「六坑 / 第 13–18 类」，那是历史锚点；本类第 19 为追加，未回改标题与既有 13–18 任何一条。）

**现象**：扫描器最后一段「覆盖了但不可达」打印 `[404] 3 例: …`，与缺口表 `404 gap=2` 数字不同，被读成「missing 与 gap 计数不一致」。实际 `missing` 由 `gap` 直接生成（`scripts/check_negative_coverage_status.py:686` → `:692`），长度必然相等；两个数服务两个相反命题——一个是「缺的」，一个是「判据偏差、多算进来的」。

**为什么看起来矛盾**：两段相邻、都用 `[404] N 例` 的格式，标题行（「缺口」/「覆盖了但不可达」）在贴回执时被省略；只比较数字、不看段名与数据来源，就必然得出「对不上」。

**检测命令**（比结构，不比相邻数字）：

```bash
TMPDIR=/var/tmp python3 scripts/check_negative_coverage_status.py --json > /var/tmp/scan.txt 2>&1
python3 - /var/tmp/scan.txt <<'PY'
import sys, json
raw = open(sys.argv[1], encoding="utf-8").read()
rows = json.loads(raw[raw.find("\n{\n"):])
for st in ("404", "409"):
    r = rows[st]
    print(st, "gap=", r["gap"], "missing=", len(r["missing"]),
          "covered_but_not_reachable=", len(r["covered_but_not_reachable"]))
    assert len(r["missing"]) == r["gap"], "missing 与 gap 不同源——先查脚本，别看数字"
PY
```

判定：`missing` 长度必须等于 `gap`（同源生成）；不等的第一反应是「脚本被改过 / 读错了段」，不是「数据对不上」。任何脚本同时打印「缺的」与「多算的」两类列表时，比对前先看每段标题与数据来源——**数不同先问「它们是不是同一个集合」，再问「谁算错了」**。

**今天被它推翻/澄清的两处口径**（反例清单要能看出今天真实推翻过什么）：

- `§275`：`/columns` 补上 HTTP 409 用例后，六行 `409 87/84/3` 未动（**判据修前 v8 值**；现行 `409 94/91/3 @ 11128b9`（v11 三栏 hard 92 / qualified 2 / excluded 1），见 `NEGATIVE-COVERAGE-STATUS-CRITERIA.md` §0.1）——「补真缺口 ⇒ 六行数字会变」被推翻：该 op 早已在 `covered` 里，只是不在可达分母里；补测改变的是 HTTP 层证据，不是 `covered_reachable` 计数。
- `§278`：「docs 里只有 1 个非祖先 SHA」撤回——`1` 只是「排除两本台账的关键词行」口径；关键词行含台账 25、全 docs 排除台账 28。「非祖先 ⇒ 过期」判据一并作废（squash 后 `is-ancestor` 恒 false）。

**真实案例**：2026-11-28 09:1x，把 404 的「覆盖了但不可达 3 例」（`POST /contact-imports`、`GET /contact-imports/files/{param}/columns`、`POST /organizations`）读成 missing 3 条，而缺口实为 2 条（`GET /domains`、`POST /settings/branding/defaults`）；409 同理：缺口 3（`POST /conversations`、`PUT /file-uploads/{param}`、`POST /tenants/{param}/support-access-requests`），「覆盖了但不可达」4 条（`POST /auth/mfa/enrollments/{param}/confirm`、`POST /auth/mfa/verify`、`GET /contact-imports/files/{param}/columns`、`POST /keyword-rules`）。现跑 `main@7bcdb82`：404 `123/121/2` + 3；409 `87/84/3` + 4。（**该行是 v8 判据下的历史读数**；现行 `@ 11128b9` 为 404 `128/124/4`、409 `94/91/3`（三栏 hard 92 / qualified 2 / excluded 1）；cbnr 自 v10 起全归零——**报缺口必须同时给分档（§0.4），否则会被读成待补用例数**）
