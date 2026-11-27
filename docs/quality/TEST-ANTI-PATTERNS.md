# 测试反例清单（前端 + 交件口径）

版本：1.2，2026-11-27（1.0 之后补入第 10、12 类，来源：架构Arch 对六笔 test-only 的断言审计；**1.2 撤回第 11 类**——原判被前端FE 的探针推翻，未写入本清单）。基线：1.0 条目为 `main@e37f10e`；**第 10 类的行号基线是 `main@f0137d7`**，第 12 类是 `main@61266f5`。已并入主线：提交 `9c9d166`，2026-11-27 以 `4eab69d` 合入；判断本文件是否仍在 main 上用 `git log --oneline main -- docs/quality/TEST-ANTI-PATTERNS.md`。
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

---

## 四、历史证据索引

- `28963ee`：ConversationView 8 条数据链路用例（CAS 版本 / 转交成员 / 最新消息 id / 权限门控）
- `c5ea284`：把「只点刷新」的假筛选用例改成真改 `el-select`
- `5fcb026` / `01d56c2`：补 fixture 必填字段，`vue-tsc` exit 0
- `18c7481`：更正归档表假记录
- 第 10–12 类：取自 架构Arch 对 2026-11-27 六笔 test-only 的断言质量审计，审计全文入库在 `docs/quality/TEST-ASSERTION-AUDIT.md`（P1/P3 与 P0 证据强度）
- 2026-11-27 撤回：第 11 类「双 emit 抹掉回归点」被前端FE 探针推翻（拆 `@change` 红、拆 `v-model` 也红，各 `1 failed / 15 skipped`，还原后复绿、产品 diff 0），**不写入本清单，编号 12 保持不动**；组件 `ConversationView.vue:205` 两条绑定都是真实通路
- 批 7 被驳回的 SHA：`ce7e123`、`d4e5f6a7`、`9a1b2c3`（证据混批、脏工作区、计数不符）
