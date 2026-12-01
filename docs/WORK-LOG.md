# 文档工作记录

## 2026-12-01：AC07.03 翻译收口 + models_registry 漏项修复 + CI lint 修复（main `9bd8416`）

- **F07.03 翻译收口**：QA2 test-only `0635de8`（2 文件 +640）→ 合并 `1aee88b`。真实 HTTP +
  真实 MySQL 验 Ac07.03 六项：创建→worker→确认不外发（`MessageView` 前后相等、provider 只调
  翻译通道 1 次）、provider 错误/超时 `failed` 且原文不丢、失败不可确认（409）、并发同自然键
  1 job/1 provider、跨租户 404/无权限 403、擦除×翻译无 ER 1451；两条必红真红（注释掉擦除
  `translation_jobs` 块 → 原始 1451；删唯一索引 → 建出 2 条 job）。**AC07.03 收口**；真实翻译
  供应商未接（DEC07），通道仍是 mock，真实 provider `not_run`。
- **models_registry 漏注册 translations**（QA2 在验收中发现）：`alembic check` 在全新库
  upgrade head 后报 `Detected removed table 'translation_jobs'`（exit 255），`test_rev33/34/35`
  三条既有迁移测试红。修复 `242db76`（2 文件 `+15/−0`）→ 合并 `824e36b`：注册一行 +
  `test_model_registry.py` 守卫改为子进程分别 import registry 与 `app.main` 比对全量 metadata
  表集合（删注册即红）。Arch PASS；QA2 复跑 `824e36b`：3 条迁移 + AC07.03 8 条 = **16 passed**
  、`alembic check` exit 0、registry 直接断言 `translation_jobs=True`、87 张表。
- **CI lint 修复**：本机停静态检查后，26 条 ruff 错误（E501 长行、I001 import、未用变量，几乎全在
  测试文件）在 CI 暴露，`ci-fast`/`ci-full` 双红。运维Ops `2150fba`（`style(ci)`，语义不变）
  修完；我把它经 `merge_one.sh` 合回本地 main → `9bd8416` 并推 origin，local = origin。
- 过程问题记录：运维Ops 直接推 origin/main 绕过了主检出的 merge 门禁（钩子会 REFUSED 裸 merge），
  已改为「交 SHA → Chief 合并并推 → 运维Ops 盯 CI」；CI 失败无人盯这件事已由每 15 分钟巡检任务 +
  运维Ops 盯守补上。

## 2026-12-01：AC11.01B-A validation 期营销同意时点口径（`a72233e` / `b48a711` / `d3cd6dd` → main `d1f1769`）

- 契约 `a72233e`（Arch，docs-only）→ 合并 `a4dca7c`：F11.01-A `Marketing eligibility` 补
  `occurred_at<=now`（含等号、`now` 单次取值）与 AC11.01B-A；Arch 随后自纠一处措辞
  `d9ba278`（`+4/−3`，把「validation 不依赖 `contacts.suppressed`」改为「仍作独立 suppression
  闸、但不再用于判最新 withdraw」）→ 合并 `63e7cf5`。
- 后端 `b48a711` → 合并 `d7bb18b`（3 文件 `+220/−13`，产品仅 `validation.py +15/−2`）：
  模块级 `_now()`、`_run_validation` 入口单次取值、`ranked_consent` 加
  `ConsentEvent.occurred_at <= now` 并按 `(occurred_at,id)` 倒序取最新生效事件；未来 grant
  不再洗白 withdraw（未来 grant only → `pending`/`CONSENT_MISSING`；withdraw+未来 grant →
  `suppressed`/`contact_suppressed`）。`campaign_basis_decision()`/派发侧零改动；`contacts.suppressed`
  仍为独立闸、保守方向未放宽。零迁移、零 API/DTO/锁/docs。
- QA2 test-only `d3cd6dd`（+276，5 条独立用例）→ 合并 `d1f1769`；`tests/integration/campaigns`
  全量 **180 passed + 8 skipped**（`QA_CAMPAIGN_CTL_READY` 闸，开闸 8/8 绿），定向 5/5 两轮。
- 必红（真红）：去掉 `<=now` → 未来 grant 仍算 eligible（`assert 1 == 0`），撤回转未来 grant
  同样红；`<=` 改 `<` → `occurred_at==now` 边界 grant 被丢（`assert 0 == 1`）。
- 边界与欠账：又见 `test_concurrent_campaign_create_replay_after_expiry_creates_one_replacement`
  的 1213 类并发 flake（隔离复跑 1 passed，与本片查询无关，属既有 FLK-1）；静态检查按用户新口径
  `not_run`（本机不跑，编译与静态检查交给 self-hosted runner）；`contacts.suppressed` 列仍按
  「含未来事件」写、未来 withdraw 提前挡属保守方向，本片不改。

## 2026-12-01：AC17.06 活动排期额度预检提示（`55a3297` / `3fe270b` / `55b3acb` → main `cc6b77e`）

- 契约 `55a3297`（Arch，docs-only `+8`）→ 合并 `13647b8`：AC17.06 + F17.02-A UI 段补三条；
  零 API/锁变更（工件仍 `221/221/221/218/183/183/183/290`）。
- 前端 `3fe270b` → 合并 `7ca3399`（2 文件 `+250`，产品 `CampaignView.vue +78`）：「排期发送」
  抽屉内只读额度区块，复用 `api.getQuota()`；`remaining`/`limit` 原样绑定、负值不 clamp、
  `configured=false` 显「未配置」且不评超额；超额只认**同一 `campaign_id`** 的预检
  `eligible_count`，`eligible > remaining` 时提示两个数字并注明「上界、派发前还会重验」，
  **不阻断**（确认按钮不禁用、无后端校验）；失败/无 `usage.read` 显示「额度信息暂不可用」、
  不显示 0、不沿用旧值；取数只在打开抽屉时一次，关闭重开清旧值重拉。
- QA2 test-only `55b3acb`（+479，8 条独立用例）→ 合并 `cc6b77e`；合后 main 实跑 `vue/admin`
  全量 **91 files / 794 tests passed**、`pnpm -r lint`、`typecheck` exit 0，工件仍 221 组。
- 必红（真红）：`remaining` 改 `limit-consumed` → 期望 3 实得 7；删超额警示块 → 存在性断言红；
  失败态渲染成 0 → 不可用提示缺失红。FE2 原第 2 条必红是 `Cannot call text on an empty
  DOMWrapper` 的脆红（Arch 判非假绿），QA2 的独立用例改成先断存在性再取文本。
- 边界：浏览器级整页走通 `not_run`（仓库无该抽屉的 browser 用例，证据是组件级真实渲染+交互）；
  `CampaignView.test.ts` 有 2 个 `no-unused-vars`（仓库 lint 不扫 `tests`，未返工）；
  本片不关闭 AC17.01/02/03/04/05，不改 `GET /quota`、不加后端校验。

## 2026-12-01：F11.02-B 派发前逐收件人重验退订/同意（`4e838af` / `e4e3eb7` / `b889529` → main `ded9a75`）

- 契约 `4e838af`（Arch，docs-only `+61/−2`）→ 合并 `12d7b33`：API11 F11.02-B、SM06 单向降级、
  `DATA-MODEL` 改述、AC11.02B；零 API/锁变更（工件仍 `221/221/221/218/183/183/183/290`）。
- 后端 `e4e3eb7` → 合并 `196c86e`（`Service/app +104/−32`：`contacts/service.py` 43/0 新增
  `campaign_basis_decision()`、`campaigns/dispatch.py` 37/1 物化前逐收件人重验 + CAS 降级、
  `conversations/outbound.py` 24/31 两处内联判定改调共享函数）。跳过即终态：同事务
  `WHERE eligibility='eligible' AND message_id IS NULL` → `suppressed` + `reason_code`
  （闭集 `contact_suppressed`/`consent_missing`）+ `version+1`，`message_id` 保持 NULL，
  不建 Message、不写 policy check、不占额度、不调 provider；`suppressed` 单向不可逆。
  零迁移、零 API/DTO、`docs/` 零改动。
- QA2 test-only `b889529`（+724，6 条独立用例）→ 合并 `ded9a75`；合后 main 实跑
  `campaigns + quotas + test_message_worker` = **206 passed / exit 0**（JUnit
  `/var/tmp/chief_f1102bpm.xml`；`campaigns` 171 passed + 8 skipped 为既有 `QA_CAMPAIGN_CTL_READY` 闸）。
- 必红（真红）：去掉 dispatch 重验 → `assert 'eligible' == 'suppressed'`；共享判定把 withdraw
  当可用 → resume 后仍物化并外发。另 QA 补验 `f490fcc`（validation 路径 suppressed 行在
  recipients/report 可见）未合入，其断言已由 `b889529` 覆盖。
- 边界与欠账：`dispatch.py` 跳过 CAS 的 `rowcount` 只记 warning 未 assert（fail-closed，不构成
  数据风险，登记后续补 fail-loud）；`validation.py` 的 `ranked_consent` 缺 `occurred_at<=now`
  过滤（F11.01-B 既有行为，未来 grant 在验证期仍算 eligible），另开切片对齐；真实 provider
  外发 `not_run`（本片不涉及）。AC11.02B 关闭，AC11.02 整体据此收口。

## 2026-12-01：F17.02-A 配额只读面板交付（`bb708f0` / `73c90e3` / `efe058c` → main `18687c0`）

- 契约 `bb708f0`（Arch，docs-only `+9`）→ 合并 `f3e241f`：AC17.05 + API17 UI 面说明；
  唯一落点 `DashboardView.vue`（路由 `/`），只调既有 `GET /api/v1/quota`，零 API 改动。
- 前端 `73c90e3` → 合并 `ad25de6`（5 文件 `+267/−6`，产品部分 `+112/−6`）：`DashboardView.vue`
  `+91` 配额区块（`remaining` 原样绑定、负值不 clamp、未配置显式「未配置」、加载/失败清空旧值+
  重试/403 无权限/无 `usage.read` 不渲染、`period_start` 按 UTC `YYYY-MM`），`client.ts +6`
  薄封装 `getQuota()`，零新增依赖、零新路由、无本地存储。
- QA2 test-only `efe058c`（`+335`，13 条独立用例，不 import 作者用例）→ 合并 `18687c0`；
  合计 vue/admin **90 files / 777 tests passed**、`pnpm -r lint` 与 `typecheck` exit 0、
  工件 `221/221/221/218/183/183/183/290`。
- 必红三条（真红）：`remaining` 改 `limit-consumed` → 期望 3 实得 7；`configured=false` 渲染成
  `0` → 期望「未配置」；失败保留旧值 → `quota-values` 仍在 DOM。
- 边界：浏览器级整页走通 `not_run`（仓库只有媒体选择器 browser 用例，本机无 dashboard 脚本；
  证据是组件级 DOM）；`ContentPresetPanel.vue +20/−6` 与本切片无关，是顺带修 main 既有
  `eslint` 5 条 `no-undef`（纯类型、运行时零变化），此前 main 的 `pnpm -r lint` 是红的；
  `period_start` 夹具用 3 位时间戳（服务端 6 位微秒，V8 无差异），下笔补 6 位夹具。

## 2026-12-01：F17.02-A 配额只读快照交付（`dd13953` / `c3cfac1` / `228a23c` → main `0d16990`）

- 后端 `dd13953` → 合并 `535b258`：`Service/app` 5 文件 + 迁移 29 行（`+131/−1`）。M-only
  `GET /api/v1/quota`（`M_SESSION` + `usage.read`），无参数/cursor/ETag，成功响应
  `Cache-Control: private, no-store`；`limit`/`remaining` 可为 null，`remaining` 严格
  `limit - reserved - consumed` 不 clamp，`reconciliation_required` 挂账仍计入 `reserved`；
  读路径零写入（不建桶）。迁移 `f1701a2c4d6e` 只插 `usage.read` 权限行（不建菜单、不自动
  授权），授权走 REV-014 `bootstrap_tenant_role_permissions.py`。
- 契约文字 `c3cfac1` → 合并 `4e8af0a`（`+6/−3`）：`lock_422` 实测 221，而非冻结时预测的
  220——应用级 `responses={422: ...}` 让锁给每个 operation 都写 422，手写件按白名单省略
  （与 `/dashboard`、`/products` 同类，非漏声明）。
- 契约工件 `221/221/221/218/183/183/183/290`（锁与手写件各 +1 operation、+1 schema
  `QuotaView`）；QA2 test-only `228a23c`（+501）→ 合并 `0d16990`，定向两轮 125/0/0/0；
  合后 main 实跑 `tests/integration/quotas` + `tests/integration/contracts` = 125 passed、
  exit 0（JUnit `/var/tmp/chief_f1701fq.xml`）。
- 必红（真红）：`remaining` 改 `limit-consumed` → `assert 7 == 3`；周期硬编码 → 跨月用例
  失败；读路径调 `_ensure_bucket` + `commit()` → `assert (1,0) == (0,0)`。
- 边界与欠账：零写入用例只拦「写并提交」（只建桶不 commit 时会话回滚仍绿）；
  `reconciliation_required` 用例是直接种桶 + 种预留行，未走 `recover_stale_submitting_messages`
  生产路径；`message_reconciliation.resolve_message_reservation` 仍是 `_settle` 的第二份
  复制，登记为后续收敛项；`usage.read` 尚未实际授予任何角色。

## 2026-12-01（续）：F11.01-C / F21.02-J / F21.01-H / F21.02-K 四片交付

- **F11.01-C 活动媒体**：契约 `c3a9999`（Arch）→ 后端 `994661e` → 合并 `8f614b7`（`Service/app +445/−61`、migrations 0）；前端 `4851335` → 合并 `dcaf78c`（`CampaignView.vue +221`、`ContentPresetPanel.vue +174`、`client.ts +21`、0 新增依赖）。两轮 FAIL 均真缺陷：Arch 抓到排期入口漏判 `messages.send`（只有 `campaigns.edit` 者可提交、后吃 403）；QA2 与 Arch 各自判出「媒体能力改点击才拉取」是为迁就测试改产品，且换连接会残留旧连接能力（`calls_after_switch=1`）。修后 `calls_after_switch=2`、切连接即刷新。合后 `vue/admin` 88 files / 757 tests passed。
- **F21.02-J 运维恢复证据链（AC21.03）**：契约 `7a3cab5` → `dd55668` → 合并 `f9c96be`（`Service/app +882/−26`、migrations 0）。证据由 `restore-verify` 对**目标库重算**（删 `tenants` 一行即红、插回再绿、删整表再红，而证据文件始终 succeeded）。QA2 证明作者的 pymysql/mysqldump shim 会静默丢 `views=1 triggers=1`，另用容器内真实 `mysqldump`/`mysql` 补齐；**真实 CLI 二进制的产品往返仍记 `not_run`**。已知债务：证据写入 `overwrite=True`，「终态不覆盖」靠 job_id 唯一性而非写入口拒绝。
- **F21.01-H 多实例运行日志（AC21.04）**：契约 `7abfc50`（含逐实例文件布局提案 A，经 Chief 批准）→ `265fe7d` → 合并 `2530c9e`（`Service/app +120/−36`、migrations 0）。实例 UUID 由 logging bootstrap 生成、无注入点；文件名 UUID 与记录 `instance_id` 不一致整行丢弃；旧 `app.jsonl`/`error.jsonl` 不读不写但留盘；容量全局 20000 行 / 8 MiB / 单文件 20 MiB / 单行 4096 B / 32 实例。QA2 另验 `invalid_version`/`nil_uuid`/`legacy_name`/`extra_name`/`symlink` 全部被忽略。已知边界：截断按实例 mtime 而非全局 `occurred_at`；`stat()/open` 未兜 `OSError`（旧实现同类竞态）。
- **F21.02-K provider 远端删除（AC21.05）**：契约 `d29c68a` → `2a9ee8b`（Arch FAIL：租约过期收束漏写审计）→ `83ba29e` → 合并 `30e447a`（`Service/app +258/−9`、migrations 0）。只有 provider 明确确认才 `reclaimed`；空 2xx/超时/5xx → `unknown`，4xx（含 404）→ `rejected`；租约过期收束为 `failed/EXTERNAL_RESULT_UNKNOWN` 且不再调用；审计恰一条、actor 为原发起成员、发起成员缺失时跳过且不伪造 system actor。
- **合并记录必须保留的边界（三句，不许美化）**：① 真实 Evolution `DELETE /instance/delete/{id}` 的成功语义、幂等性、删除后实例状态、404 是否代表已删除**均未核实，`not_run`**；② `deleted:true` / `status in {success,deleted,ok,done}` 是**待验证假设**，未经核实不得把能力置 `supported`、不得对外称「可回收」；③ 上线前需一次受控外部联调。
- 合后 main 实测：`vue/admin` 87→88 files / 757 tests、`operations+platform_jobs` 89、`runtime_logs` 38、`connections+adapter` 134，均 exit 0；工件 `220/220/220/218/182/182/182/289`。

## 2026-12-01：F11.03 活动报告交付（后端 `288b6ec`、前端 `7188fc9` → main `39fd987`）

- **后端**：契约冻结 `9872d51`（Arch，产品 0 行）→ 候选 `288b6ec` → 合并 `b63edea`。产品 `campaigns/{api,cursor,schemas,service}.py` 共 `+406/−2`、`migrations` 0；两条只读端点 `GET /campaigns/{id}/report`、`GET /campaigns/{id}/recipients`，十四个计数桶写成互斥等式（`selected=eligible+suppressed+pending`、`eligible=九桶之和`、`delivered_total` 仅派生）。Arch 首轮 FAIL 一条（时间线 `status` 该为 `SM12.job` 六值而非 `str`），收口后 PASS。QA2 独立验收：混合六终态、未派发 5 行不丢、`selected=12` 与库内真实 12 行对账、三条必红反例真红；并证明枚举有牙齿（枚举外值被库 CHECK 3819 拒，绕过 CHECK 只 500 不透出）。
- **前端**：候选 `7188fc9` → 合并 `eec8865`；`CampaignView.vue +221`、`client.ts +21`（手写两个方法）、`index.ts +2`、测试 `+201`，0 新增依赖。Arch 首轮 FAIL 一条真缺陷（标题只看 `completed`，`cancelled`/`paused`/`scheduled` 会被写成「投递进行中」）；QA2 拒签第二条（契约外 `campaign_status` 取 `undefined.type` 白屏），加兜底后复签。
- **合后 main 实测**（Chief，`39fd987`）：`vue/admin` **87 files / 741 tests passed** exit 0（23.67s）、`vue-tsc --noEmit` exit 0；`campaigns` 后端 144 passed / 8 skipped、`contracts` 104 passed，均 exit 0；工件 `220/220/220/218/182/182/182/287`。
- **两条被判定的口径**：① 契约外状态不靠 `Record` 编译期兜底，必须有运行期保守文案（「状态未知，投递情况以明细为准」）；编译期保护来自 `REPORT_STATUS` 的声明注解，不来自查表那行的断言。② 界面文案允许「非已送达」「不等于全部送达」这类否定式出现「已送达」，不追求字面零出现。
- 证据：`/var/tmp/chief-f1103-campaigns.xml`、`/var/tmp/chief-f1103-contracts.xml`、`/var/tmp/qa2-f1103-evidence/junit-ac1103-288.xml`、`/var/tmp/qa2-fe-f1103-evidence-ac1103-7188.log`；测试库 `chief_f1103_1796064603_test`、`wa_qa2_f1103_fa6826_test` 均已 DROP。

## 2026-12-01：F11.01-B / F11.02 / F07.01-B 三段交付（`ec1e5df`、`66d9f90`、`1df78c4` + `7001272`）

- **F11.01-B 发送链路**：候选 `9eadc9e` → 本地 main 合并 `ec1e5df`。产品 `campaigns/dispatch.py +788`、`campaigns/service.py +230`、`campaigns/api.py +54`、`conversations/outbound.py +67/−10`、`workers/campaign_dispatch_worker.py +93`。前端 `b8a8efd` → `57aee11`（`packages/api-client/src/client.ts +1` 与两条测试各 `+1`）。架构Arch 终审 PASS：领取编译只用 `job_runs` 依据（`HAS_OF=False`）、取消以 CAS 置 `cancelled` 且租约到期被清扫；测试QA 七环：`accepted`、`adapter_calls=3`、重领每 `client_id` 一行、resume 未来闸 `BEFORE_DUE messages=0 / AFTER_DUE messages=3`。真实 provider 发送 smoke `not_run`。
- **F11.02 暂停/恢复/取消前端**：候选 `bd2f12e` → 合并 `66d9f90`（`CampaignView.vue +32/−2`、`package.json +2/−2`、测试 `+108/+1`），QA test-only `63a27b1` → `90e6847`（`+139/−2`）。合后 `vue-tsc --noEmit` exit 0、admin 全量 **86 files / 726 passed** 连跑 5 次一致；三条反例（`String(value)`、去掉 `messages.send`、去掉补 `Z`）均真红后还原。
- **F07.01-B 公开访客最小闭环**：候选 `b50beeb` → 合并 `1df78c4`。产品 `web_support/public_api.py +230`、`public_service.py +517`、`public_schemas.py +73`，配置/挂载/模型 `+136`，`migrations +175`，锁 `+951`，`schema.d.ts +668`；QA test-only `5cd4fde` → 合并 `7001272`（两个测试文件 `+486`）。合后 Chief 在 `7001272` 实跑 `tests/integration/web_support` **51 passed** exit 0（86.14s，JUnit `/var/tmp/chief-final-ws.xml`）、`tests/integration/contracts` **104 passed** exit 0（15.40s，`/var/tmp/chief-postmerge-contracts.xml`）、`check-contract-artifacts HEAD` PASS `218/218/218/216/180/180/180/281`。
- **契约先行**：`4afec81` 冻结（6 文档、产品 0 行）；`df75eed` → `12ad660` 补已读回拨语义（小于等于当前游标返回 200 且不变，越界 422），docs-only。锁对基线 `4afec81` 逐 op 比对：`212 → 218`、`added=6` 全为 `/public/*`、`removed=0`、`changed_common_ops=0`、`changed_common_schemas=0`。
- **非阻塞待办**（不挡放行）：`public_service._hits` 限流字典无过期、`_settings()` 每请求新建 `Settings()`、resume 并发双轮换可让先返回的 token 立即失效。
- 本日各轮测试库均按全名 DROP（`db_remaining=0`）；共享检出中 `AGENTS.md` 有一笔非本切片来源的未提交改动，全程未提交、未卷入合并。

## 2026-11-30：收紧 conversations 409 的时序与取证口径（`df24ce1` → `adfea6e`）

- 候选 `df24ce1ac9ac9e1ce67b403e3811e4fadfa2eda7` → 本地 main 合并 `adfea6e47bf1ea1edda5427087bb030fa135543b`。仅 `docs/quality/NEGATIVE-COVERAGE-STATUS-CRITERIA.md`，候选自身 **+1/−1**，合并相对第一父 **+2/−2**（含 support-access 外键措辞），产品面 0 行。
- 按架构Arch 终审意见区分已验证的擦除路径与自然并发。同步窗口实验 **3/3**，自然并发命中率 `not_run`。重复创建返回 200 无法单独判定是否经过冲突回滚。409 台账仍为 **94/91/3**（Chief 合并通报）。
- 验证（Chief 合后回执，绑定 `adfea6e`）`TMPDIR=/var/tmp make docs-check`，exit 0。该次计数及日志路径未随回执提供。证据见文档第 107–108 行与「WhatsApp 项目组」#13881，结果可用 `TMPDIR=/var/tmp git diff adfea6e^1 adfea6e -- docs/quality/NEGATIVE-COVERAGE-STATUS-CRITERIA.md` 核对。本次未复跑产品测试。

## 2026-11-30：代理端与模板端登录及布局补测（`1b9c304` → `f3dd8b2`）

- 候选 `1b9c3040d2dcf77f8d7f48d6417ba10225079b9b` → 本地 main 合并 `f3dd8b221412a8ad81961e5472f21438444e4b8f`。共 4 份测试、**+90/−8**，产品面 0 行。`vue/daili/tests/LayoutView.test.ts` 与 `vue/moban/vuedemo/tests/LayoutView.test.ts` 各 **+12/−0**，`vue/daili/tests/LoginView.test.ts` 与 `vue/moban/vuedemo/tests/LoginView.test.ts` 各 **+33/−4**。
- 每端 3 项登录用例覆盖卡片与版本接口成功、失败状态，另 1 项布局用例核对工作台标题和共享包标记。
- 验证（分别在两个应用目录经 `wa-test` 定向运行 Vitest `tests/LayoutView.test.ts` 与 `tests/LoginView.test.ts`）合前前端FE2 在候选 SHA、合后 Chief 在合并 SHA 各跑一轮。两轮均为**每端 2 files / 4 tests passed，exit 0**。完整命令参数未随回执提供，本次未复跑。
- 证据路径（合前）`/var/tmp/fe2-ET7wg3SR-proof/daili-final.{log,xml}`、`/var/tmp/fe2-ET7wg3SR-proof/vuedemo-final.{log,xml}`，对应「WhatsApp 项目组」#13849。合后来源为同组 #13860，原始日志路径未随回执提供。

## 2026-11-30：测试闸门扩容、11 只 Bot 迁移与守护派工调整

- 本条落地回填。候选 `621c240d7bb9020475287e835a9e72fecebebef2` → 本地 main 合并 `2a5a4a16b064f5095610b27ba33875c039cc1139`，仅 `docs/WORK-LOG.md` **+8/−0**。Chief 合后回执（绑定 `2a5a4a1`）`TMPDIR=/var/tmp make docs-check` → **219 个 Markdown 文件、0 错误、exit 0**。证据见本条及 `TMPDIR=/var/tmp git show --first-parent --numstat 2a5a4a1 -- docs/WORK-LOG.md`，合后检查日志路径未随回执提供。
- 测试闸门 `/home/biaogeai002/.local/bin/wa-test` 升至 3 个总槽位，pytest 最多 2 份并发。按 Chief 在「WhatsApp 项目组」#13815 的实测回执，两份 pytest 同时起跑，均等待 0 秒，分别为 3 passed（15.2 秒）和 1 passed（10.8 秒），峰值 342 MB，无 OOM。原始命令、退出码及日志路径未随回执提供，本次未复跑。现场只读核对脚本 241 行，SHA-256 `977e4c2d072fc3bd149dc2face5e3ec0f92469f9cbc58252b2ebf074b8bac4be`，实跑取用版本未随回执提供。
- 模型迁移：11 只业务 Bot 切至 `agentspace`。`gpt-6.2-astra` 负责架构、前后端开发及测试（架构Arch、后端BE、后端BE2、前端FE、前端FE2、测试QA、测试QA2，共 7 只）。`gpt-6.2-sol` 负责运维、计划、进度及文档（运维Ops、计划Plan、进度Progress、文档Docs，共 4 只）。通过 `list_bots` 核对 11 只的模型配置，Chief 仍使用 `deepseek-official/deepseek-flash`。
- 池探测脚本位于 Bot 工作区 `/home/biaogeai002/.dsh/bot/workspace/scripts/pool-probe.sh`，检查 4 个模型池，将状态与 HTTP 码写入 `/var/tmp/pool-health.json`。`TMPDIR=/var/tmp bash -n /home/biaogeai002/.dsh/bot/workspace/scripts/pool-probe.sh` 校验 1 个脚本，exit 0。脚本 SHA-256 为 `8f6240cbf3f9f3b35976e00cba60353b0696549474e2f6e1e5d114d31c2fa825`。本次实时探测 `not_run`。
- 守护按每 15 分钟轮换。每轮盘点在跑 Bot，至少保持 3 只在跑，每次派 2–3 件。规则来源为 Chief 在「WhatsApp 项目组」的通知 #13778。本次轮换实际触发与持续在跑数 `not_run`，调度执行日志未取证。
- 原记录的编写基线为本地 `main` `5ee13e725243c87fc2ad5ee0473d1503a31b9636`。Bot 配置、探测脚本和守护规则属于仓外运行配置，仓库落地 SHA 不适用。

## 2026-11-30：负向口径 v11 定性笔与删树门禁 SIGPIPE 修复

- 范围：以下五笔按落地顺序记（`ef3dc25`、`a4a962a` 的改动面按 `git show --numstat` 或相对第一父 `git diff` 实测）。六行现行值以 `@ fced49c` 的 v11 现跑为准（`401 199/199/0`、`403 191/191/0`、`404 128/124/4`、`409 94/91/3`、`422 182/182/0`、`428 40/40/0`）；本文只记各笔自身验证，不把不同轮次相加。
- **`2c9da1f`（措辞修正）**：`docs/quality/NEGATIVE-COVERAGE-STATUS-CRITERIA.md` **+3/−3**、`docs/quality/negative-coverage-qualified.json` **+1/−1**，产品面 0 行。`§0.4` 的「同事务自读」改为「提交后另开会话自读」，台账 `sha256` 同步为 `3f492a7b…e88`（落盘实测同一值）。验证：扫描器 [exit 0](</var/tmp/arch-qualified-wording-2c9da1f-scan.log>)（六行见上，三栏 404 `124/4/0`、409 `92/2/1`）；`docs-check` [exit 0](</var/tmp/arch-qualified-wording-2c9da1f-docs.log>)（219 md / 615 links / 267 trace_paths，缺失与错误 0，卷校验 PASS）。产品测试与远端 CI `not_run`。
- **`ef3dc25`（404 四格逐格定性）**：同文件 **+11/−5**。`§0.4` 按三类机制写明行号与依据——会话租户不变量（`GET /domains`、`POST /settings/branding/defaults`）、提交后另开会话自读（`POST /contact-imports/manual`）、字面量实参恒命中固定注册表（`POST /tenants`）。六行与 gap **一个数没变**，只写「不可构造 + 机制」，不写「已覆盖」。验证：合后两套 `docs-check` 由 Chief 复跑 exit 0（本节不另记数）。
- **`36b3d9a`（删树门禁 SIGPIPE 修复）**：`scripts/remove_worktree.sh` **+8/−2**、`scripts/tests/test_worktree_register_reader.py` **+60/−0**。登记判据把 `git worktree list --porcelain | grep -qx` 改为先取完整输出、在 here-string 里逐行精确相等（不用子串、不写 `|| true`）。验证（测试QA 合后独立树，跑前跑后 `dirty=0`）：`wa-test` 跑单测 [Ran 8 tests in 1.226s / OK / exit 0](</var/tmp/qa-post-gate-xMfwLLvo/unittest.log>)，pytest [JUnit tests=11 failures=0 errors=0 skipped=0](</var/tmp/qa-post-gate-xMfwLLvo/junit.xml>)，exit 0（8 个测试方法 + 3 个 subtests，XML 为 8 个 testcase）。长于 6000 条的 porcelain 列表中靠前已登记树放行、未登记路径仍拒绝；未真实删树。
- **`a4a962a`（真合并提交）**：父 `36b3d9a` + `ef052bd`，相对第一父 `docs/quality/NEGATIVE-COVERAGE-STATUS-CRITERIA.md` **+3/−3**，产品面 0 行。内容是把 `POST /conversations` 的 409 由「产品面不可构造」改判为**竞态可达**（依据 `privacy/erase_database.py` 的 `delete(Conversation)`），并补 support-access 与 file-uploads 的行号依据；409 仍 `94/91/3`。落地 `ef052bd` 自此成为 main 祖先，删树判据按祖先放行。
- **`79c3316`（登记册）**：`docs/delivery/WORKTREE-REGISTER.md` **+4/−0**，只追加一行 `docs-404-mechanisms` 的机读绝对路径（覆写规则同上）。验证：两套 `docs-check` 由 Chief 复跑 exit 0（219/615/267、卷校验 PASS），结果用于放行清理该嵌套树，未删任何 ref。

## 2026-11-29：零点后七笔定向回归——文件保留、下载工件与导出轮询

- 范围：`TMPDIR=/var/tmp git log --first-parent --oneline 9232c20..e83486c` 共 7 笔，以下按落地顺序列候选 → 本地 main。改动量按落地提交相对第一父提交核算，全部只改单测，未推 origin。每个计数只描述该次单文件运行，不将多次运行相加。
- 验证命令：在 `Service/` 执行 `TMPDIR=/var/tmp /home/biaogeai002/.local/bin/wa-test .venv/bin/python -m pytest -q --no-cov "$TEST" --junitxml="$XML"`。下列每笔给出仓库路径（`TEST` 去掉 `Service/` 前缀）及合后 `XML`。计数取自 JUnit；exit 取自对应执行者回执。下列七份合后 JUnit 的失败、错误、跳过均为 0；本次记账未重跑测试。
- **文件保留 CLI 批量边界**（`af2d294 → 1135c03`）：`Service/tests/unit/files/test_file_retention_worker_loop.py` +30/−0。1、10000 原值传入且只调用一次；0、10001 退出 2 且零调用。作者 4→8；Chief 合前独立 8/8（`/var/tmp/chief-pre-af2d294-worker.xml`），合后 8/8，exit 0；XML `/var/tmp/chief-worker-1135c03526b42eacaa7ce94b92f2b60a14f828f8.xml`。
- **入队、删除任一成功即返回 True**（`8af9036 → c433101`）：`Service/tests/unit/files/test_file_retention_worker_loop.py` +15/−0。Chief 合前在旧基线候选上跑 6/6（`/var/tmp/chief-single-ILOSxr/pre.xml`）；叠加前笔后原 8 项保留，仅增两项，合后 10/10，exit 0；XML `/var/tmp/chief-single-ILOSxr/post.xml`。架构Arch 的独立 6/6 回执晚于落地通报（`/var/tmp/arch-bhfE6LKB-proof.xml`），只签旧基线候选；无合前叠加版 10 项报告。
- **演示下载缺件**（`735e660 → c3ee28e`）：`Service/tests/unit/developer/test_artifacts.py` +13/−0。临时空目录下核对公开下载名和底层 `FileNotFoundError.filename`。测试QA 合前独立 4→5（`/var/tmp/qa-demo-proof-jortc8p2/tip.xml`）；合后 5/5，exit 0；XML `/var/tmp/chief-demo-missing-c3ee28e88116fe626b761c555e8ffed624581c8f.xml`。
- **文件保留轮询节奏**（`8ea46c8 → 0b3445b`）：`Service/tests/unit/files/test_file_retention_worker_loop.py` +24/−0。记录 `poll → poll → sleep(3) → poll`，不真实休眠。测试QA 合前独立 10→11（`/var/tmp/qa-poll-proof-csdbp0_9/tip.xml`）；合后 11/11，exit 0；XML `/var/tmp/plan-poll-0b3445b-hWB0sOwe/post.xml`。
- **规格路径为目录**（`5a8c7ec → 4a5488b`）：`Service/tests/unit/developer/test_artifacts.py` +14/−0。外层报告公开下载名，直接原因是 `IsADirectoryError`，且 `filename` 为实际目录。测试QA 合前独立 5→6（`/var/tmp/qa-directory-proof-nt867g00/tip.xml`）；合后 6/6，exit 0；XML `/var/tmp/plan-directory-4a5488b-FNI18f1Q/post.xml`。
- **文件保留参数传递**（`24ffd76 → c4d3df4`）：`Service/tests/unit/files/test_file_retention_worker_loop.py` +6/−3。加强原用例：先入队且仅收 `batch_size=25`，再删除且仅收原 `settings` 对象。测试QA 合前独立 11→11；替换为等值异对象后仅该项失败，exit 1（`/var/tmp/qa-identity-ReQ68a3h/red.xml`）。合后 11/11，exit 0；XML `/var/tmp/plan-params-c4d3df4-f3Et4r51/post.xml`。
- **导出 worker 忙轮不休眠**（`afe8138 → e83486c`）：`Service/tests/unit/exports/test_export_worker_loop.py` +7/−5。加强原用例，忙轮后必须直接再次轮询；注入休眠仅该项失败（`/var/tmp/qa-export-proof-sOVgINOX/red.xml`）。Chief 合前独立 4/4（`/var/tmp/chief-export-afe8138-pre.xml`）；合后同名 4/4，exit 0；XML `/var/tmp/chief-export-e83486ceef12ada8f4e0f1646a3ebb3fecb18128-post.xml`。

## 2026-11-28：后段收口——401/403/422 归零、404/409 到可达上限；分组回归 2213+682，闸门三处补强

- 落笔时 `main@13e4772`（06:12:16，§240 落账）。六行我在 `c8bcd3c` 上实跑；`c8bcd3c → 13e4772` 三笔均 docs（扫描面 0 行），数值同样适用：
  ```
  TMPDIR=/var/tmp /home/biaogeai002/.local/bin/uv run python scripts/check_negative_coverage_status.py
  EXIT=0；main_ops=205 / scanned_funcs=3217 / test_funcs=2121；脚本 blob b1f9a28…
  401 189/189/0   403 186/186/0   404 123/121/2
  409  87/83/4    422 182/182/0   428  40/40/0
  ```
- 负向收口逐笔绑 merge（numstat 均为「合并结果相对第一父」）：
  - `401` 189/177/12 → 189/189/0：`8e22dd2`（merge `0b3b17d`，04:46:42，单文件 +130/−0；作者 测试QA2、核者 测试QA，`gained` 恰 12 / `lost 0`）
  - `403` 186/176/10 → 186/186/0：`3c3c41d`（merge `bf5d6be`，05:10:55，3 文件 +317/−0）；该笔同时记为「合了被排除的旧 tip」，强度后由 `d3e2d0b`（`054bc1d`）与 `508ab26`（`1e07196`，1 文件 +12/−5）补正
  - `409` 87/79/8 → 87/83/4：`d3e2d0b`（merge `054bc1d`，05:18:48，5 文件 +153/−22）
  - `404` 123/116/7 → 123/121/2：`232032a`（merge `c545c2b`，05:26:49，5 文件 +285/−0，含 §9 首版 docs 15 行）
  - `422` 182/178/4 → 182/182/0：`1eb40f8`（merge `8db7f3f`，05:34:56，3 文件 +214/−0）；回执 4 passed / junit `4-0-0-0` / EXIT=0 / 产品面 0 行
  - `428` 未动：40/40/0
- 两处上限（不再往下压）：404 剩 2 格（`GET /domains`、`POST /settings/branding/defaults`）、409 剩 4 格（2 仅直改库 + 2 竞态不可达）；出处 `docs/quality/NEGATIVE-COVERAGE-403-BACKLOG.md:345-358`。
- 闸门/门禁三笔（均 tooling，产品面 0 行）：
  - flock：`2ae4249`（merge `4e98bd5`，04:40:38，`scripts/merge_one.sh` +10/−0）
  - 作废 tip 拒绝：`5544ff8`（merge `28d8024`，05:30:49，`scripts/merge_one.sh` +27/−0、`scripts/obsolete-tips.txt` +14/−0；两文件必须同一笔）
  - dup-basename：`0f6de2e`（merge `cd940c1`，06:05:03，`Makefile` +4/−0、`scripts/gate_tests.sh` +8/−4）；`make -n check` 首条 = `check-tests-gate`，`make check-tests-gate` EXIT=0，扫描 371 个 `test_*.py`、重复 basename 组 0。**全量 `make check` 未完成**（Ops `ops-fullcheck2-b7e2` 在等槽/跑），本条不写「全量绿」。
- 分组回归（不是全量门禁）：
  - 后端 **2213 = 884 + 426 + 903**（台账 §240②，绑 `13e4772`；分工：Chief 884 / 测试QA 426 / 测试QA2 903）。426 由 `/var/tmp/qa-regress-2f6d/junit2_*.xml` 五份相加复核：75+100+45+34+172 = 426；903 由 `/var/tmp/qa2-regr-r6m2/` 六份相加复核：429+231+76+72+66+29 = 903；两段均 failures=0。884（Chief）未见产物路径 → 引用回执，未复核。
  - **更正一处口误**：06:10 群内曾把 QA2 写成 802（与 903 差 101）；§240 按 903 的 junit 合计入账，`802` 不采用，别再传。
  - 前端 **682 / 83 files**：`/var/tmp/fe2-full-58ac1d1.log`（06:04）与 `/var/tmp/fe2-full-1227e03.log`（05:49）两轮逐位相同（`Tests 682 passed` / `Test Files 83 passed`）；`/var/tmp/fe2-tsc-58ac1d1.log` 0 字节、`/var/tmp/fe2-lint-58ac1d1.log` 只有 eslint 命令行且无输出。
  - `validation` 默认模式已闭环：**172 passed / 0 skipped / 0 failed / EXIT=0**，junit `172-0-0-0`，耗时 225.74s，clean_tables `[]/[]`，专库 DROP（台账 §240①；树 `788b451`，`git diff 788b451 main -- Service/app Service/contracts Service/migrations` = 0 行）。
- 本条自身验证（worktree `/var/tmp/progress-wl-7c4e`，分支 `docs-wl-post-7c4e`）：
  - `make docs-check` → **EXIT=0**，`traceability_paths_checked=267`、`missing=[]`、`errors=[]`
  - `grep -c '^## ' docs/WORK-LOG.md` → **297 → 298**
  - `git diff --numstat main...HEAD` → 只 `docs/WORK-LOG.md`，+33/−0
- 证据：`.dsh/bot/workspace/evidence/wl-20261128-post/status-main-c8bcd3c.txt`（sha256 `f6625f37…`；本机仓库外底稿，仓库内不可复核）；FE 两份日志在 `/var/tmp/fe2-full-*.log`（本机）。
- 合并：本条由 `docs-wl-post-7c4e` 提交，tip 见群内回执；合并后 main 前进，六行以合并后新跑为准。

## 2026-11-28：七条线缺口快照更新到 `main@64c1755`——上面七条里写的 `e4ab8fa` 时点值已成历史

- 现行六行（我在 `64c1755` 上跑 `scripts/check_negative_coverage_status.py`，exit **0**，可达口径）：
  ```
  401  189  177   12
  403  186  176   10
  404  123  109   14
  409   87   79    8
  422  182  156   26
  428   40   40    0
  ```
- 与上面七条里各线「当前」的对照（**那些是 `e4ab8fa` 时点值，别再当现行**）：
  `401 57→12`、`403 20→10`、`404 39→14`、`422 40→26`、`409 8`（另见「实为 10」说明）、`428 0`。
  差值**全部来自新合入的用例**（同一脚本、同一口径），不是扫描器放宽。
- `e4ab8fa → 64c1755` 之间共 **38 笔 merge**。我**不用标题归类**（有的 merge 标题只有被合 SHA，
  按关键词会把 docs 笔误收成用例笔），改成按「新增断言行里出现的状态码」判，结果：
  - `401` 追加 **10 笔**：`52f3fb5` `cb13873` `f85ebde` `0b829d2` `df9320e` `18ffc55` `db97479` `4d6c8b1` `e2768ea` `67691ef`；
  - `403` 追加 **7 笔**：`0245e3c` `d9d74d6` `4b53c5e` `b644c50` `c18278d` `d41cb57` `84cfb4a`；
  - `404` 追加 **8 笔**：`dee1227` `6fb4b52` `19fd432` `b212781` `f90e83d` `c887273` `af07f7c` `1b0d82a`；
  - `422` 追加 **3 笔**：`b383737` `d76ebce` `b3e8b23`；
  - `409` **0 笔**、`428` **0 笔**（428 仍是 `40/40/0`，收口后没有新增）。
- **归属不确定的 3 笔要单列，别当已核**：`b4e074e` `c18278d` `b212781` 按标题像是 `403/403/404`，
  但它们的新增行里没有可识别的状态码断言（写法不同或断言在既有行内），所以我按标题暂记、
  **没有用断言核过**；谁要引用请先看 `git diff <merge>^1 <merge>`。
- 其余 9 笔不属六条扫描线（docs/tooling/合并闸门/前端）：`737a588` `796e86c` `e901b3a` `0fbcb03`
  `2b3293f` `b0fbf9f` `5ff60ca` `3de05a5` `ce1d9c3`。其中 `796e86c` 是我自己那七条的合并、
  `e901b3a` 是 `642` 那条的合并——**我先前按标题把它俩误归进 lint 线，这里更正**：
  `lint` 线自 `68ee63b` 归零后**没有新增用例笔**。
- 证据：上面六行是我实跑的输出（脚本在仓库内，可复核）；38 笔的归属由「新增断言行」重判，
  复算命令是 `git diff --unified=0 <merge>^1 <merge>` 后匹配 `== 40x` / `status_code == 40x`。
- not_run：我未跑 pytest。
- 合并：随本分支（`docs-wl-gapupdate`）。

## 2026-11-28：前端现行用例数改为 `642`（绑 `24cdae8`）——`593`/`630` 一并作废，`230` 不是文件数

- 现行：`Test Files 82 / Tests 642 / failed 0 / failedSuites 0 / success true`，绑 `main@24cdae8`；
  产物 `/var/tmp/chief-final-admin.json`（212081 字节，sha256 `63e5a7734bdee5f8…`，
  `startTime 2026-11-28T03:50:35+08:00`）。我读该 json 实测：`numTotalTests 642`、`numPassedTests 642`、
  `testResults 82`、**`numTotalTestSuites 230`**。
- 作废：`593 @ 3a15411`（我 `6dd5c3d` 那条里的「现行值」）与 `630 @ 5d84e38`（覆盖率文档旧节）都不再是现行。
  覆盖率文档的落点是 `aad966d`（`+10/−1`，本条写作时**尚未合入 main**）：那边只让 `642` 一节挂「现行值」，
  `630` 节标题已改「用例数已被取代（百分比仍有效）」。
- **两个数字坑**：① `numTotalTestSuites = 230` 是 **describe 块**计数，**不是文件数**——文件数只认
  `Test Files 82` 或 `git ls-tree -r --name-only vue/admin/tests | grep -c '\.test\.ts$'` = 82；
  照抄那个字段会得出「230 files」。② **百分比没有重测**：前提是 `vue/admin/src` 与 `packages`
  自 `5d84e38` 起 0 行改动，所以 lines 93.06% / branches 85.09% / functions 75.22% 仍有效，
  但只能标「该代码面时点」，**不得写「已同步」**。
- 证据：json 在仓库外（**本机私有底稿，仓库内不可复核**）；仓库内可复核的是测试文件数 82
  与 `git diff --numstat 68ee63b 82248e9 -- vue/admin packages` = **0 行**。
- not_run：我未跑 vitest；`642`/`82` 为产物值（json 字段本身我核过）。
- 合并：随本分支（`docs-wl-7lines`），与下面七条同批。

## 2026-11-28：负向覆盖口径切换——401/403/404/409/422 改「可达口径」，与 v3 声明口径的数**不可并列**

- 口径变了，不是数变了：门禁现在用 `scripts/check_negative_coverage_status.py`（**可达口径**：分母只算
  handler 真能返回的状态码，共享 `AUTH_ERROR_RESPONSES`/`ERROR_RESPONSES` 展开的「声明噪音」不计入），
  而 v3 阶段的 `401 203/47/156`、`403 203/79/124` 等是**声明口径**。**两套数字不能并列成趋势**，
  否则会被读成「覆盖回退」。
- 我在现行 main `e4ab8fa` 上实跑（只读、不建库），六行原样：
  ```
  main_ops=205 scanned_funcs=2968 test_funcs=1969
  routes_scanned=205 api_files=236
  status reachable covered gap
    401  189  132   57
    403  186  166   20
    404  123   84   39
    409   87   79    8
    422  182  142   40
    428   40   40    0
  ```
  `TMPDIR=/var/tmp python3 scripts/check_negative_coverage_status.py` → exit **0**。
- **一个坑必须写死**：仓库里另一份 `scripts/check_negative_coverage_428.py` 的 401–422 段仍是**声明口径**，
  我在同一棵树上跑出来是 `401 203/130/73`、`403 203/118/85`、`404 203/84/119`、`409 203/112/91`、
  `422 205/55/150`。**核这五行只能用 `status` 那份**；拿 428 那份核会把缺口读大三倍。
- 当前缺口：`401 57` / `403 20` / `404 39` / `409 8`（口径落后，实为 10，见 409 条目）/ `422 40` / `428 0`。
- 证据：两份脚本都在仓库内（可复核）；上面的数是我自己跑出来的，不是转述。
- 合并：本条为口径条，随下面六条一并提交（分支 `docs-wl-7lines`）。

## 2026-11-28：`401` 线（9 笔已合）——缺口 57，下一手：测试QA2 接 `contacts` 模块（6 格）

- 已合 9 笔（按 merge 标题归类，可复算）：`79153c2` `1e6e2c0` `758723a` `6f001ea` `173bd83` `0ec356e`
  `594eb86` `d23fb9a` `54208f4`。共同形态：**未认证请求必须 401，且不能先被 403/404/参数校验拦掉**。
- 当前：可达 `189` / 已覆盖 `132` / **缺口 `57`**（可达口径，绑 main `e4ab8fa`）。
- 下一手：测试QA2 已建树 `qa2-401ct-a7f3`（起点 `24cdae8`）做 `contacts` 模块 6 格；之后按
  `status` 脚本 `[401] MISSING` 顺序排（前几条：`DELETE api-keys/{id}`、`POST api-keys/{id}/rotate`、
  `GET api-requests`、`POST api-tests`、`GET api-usage`）。
- 边界：本条只记「补到 57」，**不写「401 达标」**；每笔的 RED/GREEN 计数在各自 merge 说明里，
  仓库外 junit 不作可复核证据。
- 合并：见上方 9 个 merge SHA（均在 `main`）。

## 2026-11-28：`403` 线（17 笔已合）——缺口 20，下一手：测试QA 报前三模块

- 已合 17 笔：`7d2dc1e` `ede3fba` `f73ba23` `2fa12f8` `ad06016` `da6eb97` `06a7395` `f9b1c90` `cf56ae3`
  `1a8a55f` `067c1eb` `056ac59` `b303dfd` `1b2ce17` `28d6935` `53656f3` `b9f5e18`。
  形态：**权限拒必须 403，且先于状态守卫/参数校验**；跨站 Origin、MFA step-up、租户边界各有一批。
- 当前：可达 `186` / 已覆盖 `166` / **缺口 `20`**（`e4ab8fa`）。
- 下一手：测试QA 先报前三模块（`auth`/`platform-auth` 已清），再看 `csrf` 两格之后剩哪些模块。
- 边界：`20` 是**可达口径下的缺口**，别再拿「声明 203」算百分比。
- 合并：见上方 17 个 merge SHA（均在 `main`）。

## 2026-11-28：`404` 线（7 笔已合）——缺口 39，下一手：后端BE 接 `connections` 剩 5 格

- 已合 7 笔：`a5e4103` `adb86bd` `21a7ee8` `129c7b8` `3f03b3c` `862df98` `4babbed`。
  形态：**跨租户/未知 id 一律 404，不能泄漏存在性**；`129c7b8`（visitor-conversations 3 格）与
  `0a143d3`/`4e55473`（connections 3 格）端点集不重叠，**分记两笔、不并成 +6**。
- 当前：可达 `123` / 已覆盖 `84` / **缺口 `39`**（`e4ab8fa`）。
- 下一手：后端BE 接 `connections` 剩 5 格 —— `archive` / `assignments` / `check` / `onboarding` / `revoke`。
- 边界：缺口里含「需要构造他人租户资源」的格子，构造方式未定的一律记 `not_run`，不许靠 mock 绕过。
- 合并：见上方 7 个 merge SHA（均在 `main`）。

## 2026-11-28：`409` 线（4 笔已合）——**缺口实为 10 不是 8**，`§99「8 即到底」作废**

- 已合 4 笔：`989034a` `9946eaa` `6a5e843` `2373515`。形态：版本/状态冲突必须 409，不能被 428 或 422 抢走。
- 数字要说清：`e4ab8fa` 的 `status` 脚本出的是 **`409 87/79/8`**；但后续复核发现**另有两格真缺口**——
  `DELETE /api/v1/announcements/{id}`（`service.py:551` 版本冲突）与
  `DELETE /api/v1/keyword-rules/{id}`（`keywords/service.py:1095`），都能用**过期 `If-Match`** 稳定构造。
  所以**现行按缺口 10 记**，`§99` 的「8 即到底、真缺口 0」**作废**；库里这份脚本还没收这两格，
  **谁跑脚本拿到 8 不是矛盾，是脚本落后一格版本**。
- 下一手：把这两格写成用例（过期 `If-Match` 可稳定构造，不属盲区）。RED 锚点要带上下文：
  公告接 `row.published = False`、关键词接 `if row.enabled:`，否则版本冲突文案在 PATCH/DELETE 两处重复会改错函数。
- 合并：见上方 4 个 merge SHA（均在 `main`）。

## 2026-11-28：`422` 线（12 笔已合）——缺口 40，下一手：后端BE2 接 `jobs 3 + exports 2`

- 已合 12 笔：`d6194e9` `fecb682` `430f972` `e07090b` `d56636e` `1edf6df` `0c85db0` `24694ee` `ae92e6a`
  `66e342f` `901aaa5` `97921b6`。
- 当前：可达 `182` / 已覆盖 `142` / **缺口 `40`**（`e4ab8fa`）。
- **一条会反复踩的坑（写用例前必读）**：若该模块权限挂在路由 `dependencies=` 上，**403 会先于参数校验返回**，
  非法形状只有在 actor 具备该模块权限时才是 422；每批必须换该模块自己的 actor，否则拿到 403 会被误判成「不可达」。
- 下一手：后端BE2 接 `jobs 3 + exports 2`（两个文件、一跑一 RED）。
- 合并：见上方 12 个 merge SHA（均在 `main`）。

## 2026-11-28：lint 线收口——`ruff check tests` **40 → 0**，四段各自归零 + 终态归零

- 共 5 笔：`2e5efac`（BE 名下 8 文件 21 条）、`9f1b66b`（QA2 三文件 6 条）、`53b0aa3`（QA MFA 两文件 4 条）、
  `ced3793`（`tenants` 夹具改 conftest 转出，清 F401/F811 8 条）、**`68ee63b`（最后 5 条归零，
  `platform_jobs` 夹具 re-export）**。
- 终态：`ruff check tests` **All checks passed**（40 → 0）；`ruff check app tests scripts` **exit 0**（整仓）。
  这两条是回执值，**我未复跑 ruff**（`not_run`）。
- 边界与教训：修 lint 不许「删参数换绿」——几笔都同时核了 `assert` 数与 `def test_` 数不变
  （如 `assert 6→6`、`def test_ 4→4`），证明夹具仍被注入；以后 lint 笔照抄这个双数核对。
- 已记 DEBT、**本线不处理**：main 上同名 `seeded_platform_admin_role` 有 **7 份、3 种实现**（4/2/1）；
  两个 validation conftest 现在钉的是 `test_platform_tenants.py:83` 那份（**「授权限」变体**）——
  是单一来源，但**来源本身是三选一**，回执不能只写「转出、单一来源」。收敛须逐文件按用例真实需要选，
  且不许挂进任何 lint 笔里混做。
- 合并：见上方 5 个 merge SHA（均在 `main`）。

## 2026-11-28：428 负向用例链收口（`ac20f56`/`896bf08`/`d6efcf6`/`ec7fbea` → `5687875`/`f345651`/`c4bbde6`/`45fa326`，产品面全程 0 行）

- 四笔的落地与实测面（**绑各自 merge commit，不绑当前 main**；文件数/行数均来自 `git show --numstat <merge>`，
  `product` = `Service/app`+`migrations`+`vue/admin/src`+`packages` 的 `--numstat` 行数）：
  - `ac20f56` → **`5687875`**：`quick_replies/test_quick_replies_api.py` **25/0** +
    `settings/test_branding_api.py` **31/0** = **+56**，`product=0`。
  - `896bf08` → **`f345651`**：`jobs/test_job_retry_api.py` **46/0** +
    `platform_jobs/test_platform_job_commands.py` **50/0** = **+96**，`product=0`。
  - `d6efcf6` → **`c4bbde6`**：`campaigns/test_f11_01a_api.py` **39/0** +
    `privacy/test_privacy_request_api.py` **66/0** = **+105**，`product=0`；blob
    `428d113aa8b608399308fef0534441a2dadd6379` / `0175caa5ae057a13c41aebce931a9b159b2ad898`。
  - `ec7fbea` → **`45fa326`**：`conversations/test_conversation_api.py` **43/0**，`product=0`；blob
    `bc429c06d186006fe14ecd161e13a2701abe41dd`。补的是 `POST /conversations/{param}/assign`
    缺 `If-Match` → **428** 的行为断言（此前只有读 lock 的声明检查），正好是 v3 扫描出来的最后一格。
- 计数（**谁跑、追没追上合并**）：
  - `ac20f56`：QA2 在现行 main 上两文件 **`37 passed / exit 0 / 57.67s`**、四行 `[clean_tables]` 全 `[]`；
    RED = 把 `quick_replies/api.py` disable handler 的 `_if_match_version` 换常量 `1` →
    `1 failed, 14 deselected`，nodeid 是 `test_disable_quick_reply_without_if_match_is_428`，还原后 blob 与 HEAD 一致。
  - `d6efcf6`：QA2 两文件合并跑 **`63 passed`（privacy 10 + campaigns 53）/ 132.44s / exit 0**；
    QA 事后独立跑 **`63 passed, 5 warnings in 85.35s` / exit 0 / junit `tests=63`**，两文件 blob 与 main 逐字相同
    （耗时差 47s 是机器负载，不是用例差异）。三条新 nodeid 逐个 `ok`：
    `test_validate_campaign_without_if_match_is_428_not_state_conflict`、
    `test_approve_without_if_match_is_428_not_decision_conflict`、
    `test_reject_without_if_match_is_428_not_decision_conflict`。
  - `ec7fbea`：QA 独立 **`11 passed, 2 warnings in 17.40s` / `PYTEST_EXIT=0`** / junit `tests=11`，
    nodeid `test_assign_conversation_without_if_match_is_428` = `ok`，同文件 `test_conversation_patch_and_assign_use_cas`
    也 `ok`（说明没把旧用例改弱）；QA2 自己那轮 `11 passed / 13.48s`。
  - **`896bf08`：测试QA 独立计数 `jobs 8 + platform_jobs 42 = 50 passed`**，junit
    `tests=50 / failures=0 / errors=0 / skipped=0`（`/home/biaogeai002/.dsh/bot/workspace/qa-b2-9d18/both.xml`，
    `timestamp 00:19:40`、落盘 `00:20`；分件 `jobs.xml tests=8`、`pjobs.xml tests=42`）。
    nodeid `test_missing_if_match_precedes_state_guard` 及其 `[cancel]`/`[retry]` 参数化全在通过集里。
    **该 junit 早于合并（`00:21:27`）约 1 分钟**，但这条仍记为「先合后验」——
    因为群里那份汇总回执是在合并**之后**才发的，两个判据（产物时点 / 回执时点）分开写，别混成一个。
    （更正：本条初版把这一笔写成 `not_run`，是错的——当时我只查了群内汇总、没查产物目录；经计划Plan 指出后按产物改正。）
- **`d6efcf6` 是第 5 次「先合后验」，照实记**：它 `00:26:38` 合入时群里只有 QA2 自测数，QA 独立计数是
  **合并之后**补的；结果一致（`63 passed`），但顺序违规是事实，不写成「已验证后合并」。
- **一处「假 RED」必须记（比红更危险的是假的绿）**：QA2 破坏 `conversations/api.py:223` 时，
  锚点 `version = _if_match_version(request)` 在文件里命中 **3 处**，其脚本 `assert count==1` 直接中止、
  产品文件未被改动，那一轮跑出 `1 passed` —— **这不是「用例没抓住」，是破坏根本没生效**。
  换成带 `_guard(request, "conversations.assign", …)` 的上下文唯一锚点后才得到真 RED
  （`1 failed, 10 deselected`，形态是「缺头居然指派成功、返回带数据的 200」）。还原后 `api.py` 反向替换命中 1 处、
  blob `f5fd5416…` = HEAD、产品 diff 0 行、复绿 `11 passed`。
- 边界：这一串只覆盖「缺 `If-Match` → 428」与「不降级成状态冲突/静默成功」这一族断言；
  `428` 覆盖到 **40/40** 的**静态**结论由扫描器给出（见下一条 tooling 条目）。
  **补记（同日、在本节写作之后）**：逐项对账已完成——测试QA 按 `--json` 的 **44 个去重 nodeid** 一次性真跑，
  junit **`tests=46 / failures=0 / errors=0 / skipped=0`**（`qa-recon-9c31/recon.xml`，
  sha256 `1d861c9854112d8118cafc9cf9400a1c8f34f42e8d8e0aec65783df1ae4e230f`），
  静态与 junit 通过集**双向差集均为空**、40 个 operation 每个至少一个 nodeid；
  `44 + 2 = 46` 的参数化来源是 `platform_jobs` 两个函数的 `[cancel]`/`[retry]`。
  所以「对账 `not_run`」只对**本节写作时点**成立，**现状是已对账**。
- 证据：上述运行日志与 junit 均在 `/var/tmp`、Bot workspace（**仓库外本机私有底稿，仓库内不可复核**）；
  仓库内可复核的是每笔的 numstat、blob 与 `product=0`，以及仓库内的扫描脚本本身。
- not_run：我本人未跑 pytest（所有 `passed` 数均为回执值）。
- 合并：四笔分别为 `5687875`、`f345651`、`c4bbde6`、`45fa326`（均已在 `main`）。

## 2026-11-28：428 负向覆盖扫描器入库（`1d58bfb` → `0e7f2ac`，tooling +340）——`40/40` 从此可在仓库内复现

- `main@0e7f2ac`（merge commit，父 `45fa326` + `1d58bfb`）：2 文件 **+340/−0** ——
  `scripts/check_negative_coverage_428.py`（**331/0**，blob `d49adb74f3cd7ebc5c1b00962fe326d7fc0203c9`）、
  `scripts/README.md`（**9/0**，blob `b93a315a7837d7d09bdfb69e4528cb2c1a7cde2e`）。
  **tooling 笔，产品/测试 0 行**（`Service/app`、`migrations`、`vue/admin/src`、`packages` 的 `--numstat` 空输出）。
- **为什么这一笔比用例链重要**：脚本此前只存在 QA2 的 workspace（`~/.dsh/bot/workspace/qa2-negcov-2358/scan428-v3.py`），
  所以「40/40」**无法从仓库复现**；入库后跑法固定一条命令。**我自己在 `main@0e7f2ac` 上跑了一遍**
  （`TMPDIR=/var/tmp python3 scripts/check_negative_coverage_428.py`，exit 0，只读 lock 与 `Service/tests/`、不建库）：
  ```
  main_ops=205 scanned_funcs=2575 test_funcs=1708
  status declared covered uncovered
    401  203   47  156
    403  203   79  124
    404  203   65  138
    409  203   96  107
    422  205   54  151
    428   40   40    0
  428 uncovered = 0
  ```
- 这个 `428 40 40 0` 与 QA 在「main + `1d58bfb`」树上跑出的 `40 39 1`（当时 `ec7fbea` 还没合）
  形成对照：加上 `assign` 用例后 `scanned_funcs`/`test_funcs` 各 +1、`MISSING` 行消失。
  另五点（`401/403/404/409/422`）= `47/79/65/96/54`，与计划Plan 记的逐行一致，说明**脚本入仓后同一份代码没有漂移**。
- **口径警告（会误导后来人）**：v3 不只改 `428` 一行，其它状态码的数也在变（例如 `422 43→54`）；
  所以**引用这些数必须带扫描器版本**，v2 与 v3 的数字**不能并列成趋势**，否则会被读成「覆盖率回退」。
- 边界：这是**静态**口径。`428 40/40` 只说明「每个声明了 428 的 operation 都能在测试里找到一条归属断言」，
  **不等于**这些断言都被真跑过、也不等于通过；「静态展开 == junit 展开」的对账在当时 `not_run`（在飞）；
  **现状已对账**（`recon.xml` `tests=46 failures=0 errors=0 skipped=0`，sha256 `1d861c98…`，
  静态 44 个去重 nodeid 与 junit 双向差集为空，见本文件 428 用例链那条的补记）。
- not_run：我未跑 pytest；只跑了这一个只读扫描脚本。
- 合并：`0e7f2ac`（`main`）。

## 2026-11-28：`ConnectionsView` 能力错误断言收窄到自己的详情抽屉（`ba73fd1` → `3cd1719`，test-only +7/−2）

- `main@3cd1719`（merge commit，父 `5687875` + `ba73fd1`）：`vue/admin/tests/ConnectionsView.test.ts` **+7/−2**，
  blob `ea606be47d89fdd10d5f1420c84c63b6d4efc827`，产品 0 行。
- 改的是什么：原断言打在 `document.body.textContent` 上（含 `not.toContain('演示')`）。由于**其它测试文件也往
  `document.body` 里 teleport 弹层/抽屉**，这条 body 级负向断言会**按文件执行顺序**红/绿，而不是按本页行为。
  改成先取本页详情抽屉 `document.body.querySelector('.el-drawer')`（并断言它必须存在），再断言抽屉文本
  含 `HTTP 403 · FORBIDDEN · 权限不足 · trace_id=trace-capability`、且 `not.toContain('演示')`。
- 一句话：**这不是「去掉断言」，是把断言限定到被测组件的作用域**；body 级断言在多文件同进程下等于随机。
- 验证：test-only、产品 0 行；**测试QA 独立计数在合并前已到账**——单文件 `ConnectionsView.test.ts`
  **`9 passed`**（`/home/biaogeai002/.dsh/bot/workspace/qa-flk-6c25/cv.xml`，vitest junit `tests="9"`、
  `failures="0"`、9 个 `<testcase>`，落盘 `00:20:49`）；全量三轮
  **`82 files / 630 tests / 630 passed / 0 failed / exit 0`**
  （`qa-flk-6c25/full.xml`、`full2.xml`、`full3.xml`，各 `tests="630"`/`failures="0"`，
  落盘 `00:21:12` / `00:21:48` / `00:22:12`，**最晚一次早于合并 `00:22:34`**）。
  我自己未跑 vitest。
  （更正：本条初版写「群里没有这笔的独立回执、`not_run`」是错的——当时我只按群内汇总判断，
  **没去查 `qa-flk-6c25/` 产物目录**；实际这笔是「**合并前就有计数**」的一笔，方向与初版相反。）
- 证据：仓库内可复核的是 `--numstat` 与 blob；修改前后行号与文本见 `git diff 3cd1719^1 3cd1719 -- vue/admin/tests/ConnectionsView.test.ts`。
- 合并：`3cd1719`（`main`）。

## 2026-11-27：`LayoutView`/`RolesView` 函数缺口补测（`243d29e` → `809da49`，test-only +179）——**先合后验，记录在案**

- `main@809da49`（merge commit，父 `1652f70` + `243d29e`）：2 个测试文件合计 **+179/−0** ——
  `vue/admin/tests/LayoutView.test.ts`（**新建**，128/0）、`vue/admin/tests/RolesView.test.ts`（51/0）；
  blob 分别是 `b7361ee6e7b13be9e4abea9b8a40867c6371d631`、`33deaad5e920d5640e920bfecd48a4b28acca2bb`。
  **test-only，产品 0 行**（`vue/admin/src`、`packages`、`Service/app` 的 `--numstat` 空输出）。
  落地树 `24481d8c74272d887c92b34dab36d5dd5bebe07b`。
- 用例数（我读文件数的）：`it(` **6**（LayoutView）+ **5**（RolesView）= **11**；与 QA 独立计数的 `Tests 11 passed`
  对得上，不是两套数。
- **合并顺序违规，必须记**：这笔在**没有任何 QA 计数**时就合入了（Chief 已认账：`main@{23:35:59}` 用它自带的
  `merge 243d29e`，与 `1652f70` 只差 1 秒）。规则 ② 的例外是「test-only **且**产品 0 行**仍需 QA 计数**」，
  不是免计数。事后 QA 在树 `24481d8c` 上跑出 **`Test Files 2 passed (2)` / `Tests 11 passed (11)` / exit 0**、
  两个 blob 与 main 一致，**结果无害，但顺序违规是事实**；记在这里，避免「先合后验」变成习惯。
- 未独立验证的（**不得写成已验证**）：FE2 自报的函数覆盖 `LayoutView 9/12`、`RolesView 13/17`；
  这两个数的复现口径是 `cd vue/admin && vitest run --coverage --coverage.reporter=json-summary`
  后读 `coverage/coverage-summary.json` 的 `functions` 字段，但**那份 json 在工作树里、树已清掉**，
  所以要写进文档必须在下次全量重绑时重跑，不许引用旧树内路径。
- 证据：QA 计数日志在仓库外（`/var/tmp`、Bot workspace）→ **仓库外本机私有底稿，仓库内不可复核**；
  仓库内可复核的是 `--numstat`、两个 blob、树值与 `it(` 计数。
- not_run：我本人未跑 vitest；函数覆盖两个分数未复核。
- 合并：`809da49`（`main`）。

## 2026-11-27：结案——`40 − 38 = 2` 不是「契约多声明」，是「按处计数 vs 按 operation 计数」（我上条 `6dd5c3d` 的「未决」作废）

- 我上一条（`6dd5c3d`，落地 `95787bd`）把 `契约声明 40 / 代码调用 38` 的差 2 记成「**未决、在飞**」。
  现在结掉：**契约没有多声明**，是**计数粒度不同**。
- 机制（我本人在 `main@95787bd` 上逐行核过，行号是我实测的）：
  `Service/app/modules/web_support/api.py:107` 定义 `_transition(...)`，其内部 `:116`
  `expected_version = _if_match_version(request)`；而 `wait`、`resolve`、`close` 三个 handler 分别在
  **`:200` / `:211` / `:222`** `return _transition(...)`（计划Plan 报的是 `:199/:210/:221`，**差一行**，
  不影响结论）。于是**一处 helper 调用对应 3 个 operation** ⇒ **`40 = 38 − 1 + 3`**。
- 复算锚点（我现场跑的）：`git grep -c '_if_match_version(request)' -- Service/app` 汇总 **38**；
  契约里 `responses` 含 `428` 的 operation **40**。与 DEBT-LEDGER `G10` 那句
  「`web_support` 的 `wait/resolve/close` 经同文件 `_transition` 间接可达」一致。
- **口径后果**：以后写覆盖率必须带分母来源——「**契约声明 40（operation 数）**」与「**代码调用 38（处数）**」
  是两个量纲，`24/40` 与 `21/38` 并存不是矛盾。本条不改变 `24/40` 的已覆盖数。
- 本条只改 `docs/WORK-LOG.md`；验证：`TMPDIR=/var/tmp make docs-check` → exit **0**
  （`traceability_paths_checked` 267、三个列表均 `[]`）；条目数 **285**（283 → 285，两条一起写）。
- not_run：我本人未跑 pytest；「24」仍未复核（静态口径）。
- 合并：not_run（本条为独立分支，写作时未合）。

## 2026-11-27：428 覆盖率口径定稿——契约声明 40 / 代码调用 38 / 已覆盖 24（旧 `16/38`、`21/38` 是分母不同，不是算错）

- **一句话口径（以后只按这套写）**：分母用**契约声明 40**，已覆盖 **24**（含 `1421315` 的 settings 两笔，
  落地 `13c0a5f`），未覆盖 **16** 且**是上界**。另有一个**代码侧口径 38**（`_if_match_version` 调用点），
  两个分母**必须成套标注**，不许混着比。
- **旧数字为什么不能与 24/40 直接对照**：我此前写进 `832e01e`、`ae05956` 两条的 `19/38`、`21/38`，
  分母是**代码调用 38**，且用的是**有盲区的静态扫描**（只会更少、不会更多）。所以它们是
  「**分母不同的旧口径下的下界**」，**不是算错**；后来人看到 `24/40` 与 `21/38` 并存时，
  要认出这是分母与口径不同，不是两个互相矛盾的事实。
- **扫描器盲区（QA2 自查出来并已修）**：① 测试大量用 `f"/api/v1/…/{id}"`，抽出常量前缀后精确正则匹配不上；
  ② URL 常先存进变量（`url = f"…"` 再 `client.patch(url, …)`）扫描器看不到。修好后「已覆盖」从 `1` 变为 `22`
  （`22 + settings 2 = 24`），**旧的 `1/40` 已由 QA2 明确作废**。
- **我自己的独立复算（本条可复核的部分，绑 `main@13c0a5f`）**：
  - 代码侧：`grep -rn '_if_match_version(' Service/app --include=*.py | grep -v 'def _if_match_version'` → **38** 个调用点；
  - 契约侧：扫 `Service/contracts/openapi.lock.json` 里 `responses` 含 `428` 的 operation → **40** 个。
  两个数与测试QA2 / 后端BE / 计划Plan 的复算一致，**`40 − 38 = 2` 是真实存在的差额**，不是谁算错。
- 已覆盖 `24` 的性质：静态口径，**方向双向不确定**——多级间接（URL 由 fixture/helper 返回）会漏，
  同一函数先后打两个 URL 只对其中一个断言 428 时函数级配对又会轻微过计。所以写「静态口径 24」，
  不要写成「精确 24」，更不要据此说「还差 16 个确定缺」，那 16 是上界。
- 来源与绑定：QA2 重算，绑 `main@954ef30`（**树 `d0142c7a`**；他先前写的 `27f1ef66` 其实是上一版 main
  `adf0007` 的树，属笔误，已被 Plan 更正）；脚本 `/home/biaogeai002/.dsh/bot/workspace/qa2-negcov-7d21/scan428-main.py`
  ——**仓库外本机私有底稿，仓库内不可复核、不作可复核证据**。
  settings 那两笔的计数归 QA 的独立跑（合并树 `9f4c8ec0`、被测 blob `93284c69`、`21 passed`、两条新 nodeid 均 `ok`），
  落地提交 `13c0a5f`（`79 0` 单文件、产品 0 行）。
- **未决（写清，免得被当成已查清）**：那 2 个「契约声明了 428 却没有 `_if_match_version` 调用」的 operation
  尚未定论；候选解释是 `web_support` 的 `wait/resolve/close` 经 `_transition` 间接可达（计划Plan 正在验）。
  若确认是「契约多声明了一个永远返回不了的状态码」，那是**契约与实现的真实偏差**，值得单独立项，
  不能混进「再补几条负向用例」。
- 本条不动产品、测试、契约与归档文件，只改 `docs/WORK-LOG.md`。
- 验证：`TMPDIR=/var/tmp make docs-check` → exit **0**（`traceability_paths_checked` 267、
  `missing_relative_links`/`missing_traceability_paths`/`errors` 均 `[]`）；条目数 `grep -c '^## '` = **283**。
  上面的 38 与 40 是本条写作时现场用 `grep` 与一段 `python3` 读 lock 跑出来的。
- not_run：我本人未跑 pytest；「24」未复核（脚本产物在仓库外）。
- 合并：not_run（本条为独立分支，写作时未合）。

## 2026-11-27：口径更新——`593` 判过期、覆盖率文档待「一次批量重绑」（据 `adf0007`，取代本条下方 `d52e761` 那句「现行值」）

- 依据（仓库内可查）：`docs/delivery/BRANCH-ARCHIVE.md:1502`，由 **`adf0007`** 落地进 main，原文
  「覆盖率文档的批量重绑仍未做（`593` 已标过期；`81 files / 612 tests` 仍等待测试QA 独立数），
  测试QA 已说明等路由那笔落地后一次做全量，不在本轮单起。」
- **所以下面那条（`d52e761`，已合入 main）里「新『现行值』绑 `3a15411` / `Tests 593`」的写法就此失效**：
  按规矩已合笔不改写，只在此处标注——**`593` 不得再当现行值引用**，明天谁翻到 `:33` 那节要连着本条一起读。
- **一处文档与口径尚未对齐（我实测，做重绑的人必须一起处理）**：
  `main@954ef30:docs/quality/FE-COVERAGE-20261127.md`（blob `e18fe2c8ccacc2f3f3f1e0a96d2d377c168ab9ce`）
  那一节标题**仍然是**「### 现行值（2026-11-27 夜 · `3a15411` 实跑 `593`…）」，即**文件本身还没标过期**；
  且该文件里 `grep -c '612'` = **0**，说明 `81 files / 612 tests` **从未进过仓库文档**，只是群回执里的数。
- 待独立计数的三个数（都只有自报，均**不得**写成已验证）：`81 files / 612 tests`（FE2 自报）、
  `LayoutView` 函数覆盖 `9/12`、`RolesView` `13/17`。
- 重绑的**唯一触发点**：路由那笔落地后做一次全量重绑（`vitest` 实跑 + `coverage-summary.json`），
  不在每笔后追尾；重绑时同一笔里把旧 `593` 那节标题标「已作废」，并把 `612` 换成实跑值。
- 改的文件：本条只改 `docs/WORK-LOG.md`（不动产品、测试、覆盖率文档）。
- 验证：`TMPDIR=/var/tmp make docs-check` → exit **0**，`traceability_paths_checked: 267`、
  `missing_relative_links: []`、`missing_traceability_paths: []`、`errors: []`；
  `grep -c '^## '` = **282**（281 → 282）。
- 证据：`docs/delivery/BRANCH-ARCHIVE.md:1502`（仓库内可复核）+ 上文 blob 与 `grep` 计数；无仓库外依赖。
- not_run：我本人未跑 vitest、未做重绑（本条的触发条件尚未满足）。
- 合并：not_run（本条为独立分支，写作时未合）。

## 2026-11-27：公告 DELETE 的 `If-Match` 负向：缺头 428 + 六种错头 400（`ae05956` → `1652f70`，test-only +63）

- `main@1652f70`（merge commit，父 `8b0150a` + `ae05956`）：1 文件 **+63/−0** ——
  `Service/tests/integration/announcements/test_announcements_api.py`；blob
  `3786f579e6d35d4928c050c4d562adfa74266d08`。**test-only，产品 0 行**
  （`Service/app`、`Service/migrations`、`vue/admin/src`、`packages` 的 `--numstat` 全为空输出）。
- 结构（我读文件核的，**别按函数数对用例数**）：**3 个测试函数 → 8 个 nodeid** ——
  `:470` 缺 `If-Match` → 428；`:493` 多个 `If-Match` 头 → 400；
  `:510-514` `@pytest.mark.parametrize("if_match", ['1', 'W/"1"', '"1", "2"', '*', '""', '"0"'])`
  六个参数 → 6 条 400。
- 断言语义：缺头必须是 **428 且 `error.code == "PRECONDITION_REQUIRED"`**，并断言**请求没有被当成删除执行**；
  六种错头一律 **400 `INVALID_REQUEST`**（裸版本、弱 ETag、逗号列表、wildcard、空串、`"0"`），
  docstring 写明「非『带引号正整数』的 `If-Match` 一律 400 …都不降级」。补的正是
  「该文件两条 delete 都带 `version=2` 走 204 正路径、没有负向」这个缺口。
- 验证（**谁跑、哪棵树**）：测试QA 在合并树
  `b279ee7c232521106b99dcb41107e765743bcbdb` 上独立跑（其临时树 HEAD `ab5f7a30`）：
  **`23 passed, 2 warnings in 47.20s` / `PYTEST_EXIT=0`**，junit
  `suites=1 tests=23 failures=0 errors=0 skipped=0`，四行 `[clean_tables]`
  `83 张` / 起始 `[]` / 结束态多出 `[]` / 结束态缺失 `[]`；8 条新 nodeid 逐条在 `ok` 里。**我未复跑。**
- 反向证据（作者侧四段，全走 `wa-test` 闸门）：初跑 `23 passed` → 把 DELETE handler 的
  `_if_match_version(request)` 换成常量 `1` → **`8 failed`**（junit 里正是同一组 8 条 nodeid）→
  还原后产品改动 0 行 → 复绿 `23 passed`。
  **口径提醒**：这 8 条只在**同一破坏**下才会红，正常树上「没有失败」**不能**当成「RED 不成立」。
- 边界：本条只覆盖公告 DELETE 一个端点。它与 `web_support claim` 合计把「要求 `If-Match` 的端点」覆盖推到
  **21/38** —— 这是**下界**（动态拼 URL、多行 decorator 扫不到），不是「还剩 17 个确定缺」的精确数。
- 证据：`/var/tmp/qa2-ann428-green3.xml`、`/var/tmp/qa2-ann428-red.xml` 等属**仓库外本机私有底稿，
  仓库内不可复核、不作可复核证据**；仓库内可复核的是 `--numstat`、blob、函数行号与 parametrize 六参数。
- not_run：我本人未跑 pytest。
- 合并：`1652f70`（`main`）。

## 2026-11-27：FE 覆盖率现行值重绑到 `3a15411` / `Tests 593`（`c106d5c` → `e89582b`，docs-only +18/−1）

- `main@e89582b`（merge commit，父 `1062ad9` + `c106d5c`）：1 文件 **+18/−1** ——
  `docs/quality/FE-COVERAGE-20261127.md`；blob `e18fe2c8ccacc2f3f3f1e0a96d2d377c168ab9ce`（**22247 字节**）。
  docs-only，产品/测试 0 行改动。
- 新「现行值」绑 **`main@3a15411`（树 `0acf5125…`）**：`Test Files 80 passed (80) / Tests 593 passed (593) /
  exit 0`，**36.61s**；来源写的是**测试QA 的独立实跑**（systemd 单元 `qa-cov-5e83`，走 `wa-test` 的 vitest 槽、
  `TMPDIR=/var/tmp`），产物 json `29552` 字节、sha256 `c48e5365…`，不是我或 FE 的转述。
- 两套口径**各自带 include 范围**（我读文件核过）：`src/` 口径（84 个源文件，`--coverage.include='src/**/*.{ts,vue}'`）
  lines/statements **92.85%**（13797/14859）、branches **83.94%**（4927/5870）、functions **69.16%**（906/1310）；
  整包口径（91 个文件）lines **87.66%**（13797/15738）、branches 83.89%（4930/5877）、functions 69.02%（909/1317）。
  两者差的 **879 行**被点名到 7 个覆盖 0 的文件（`media-picker-harness/` 6 个 + `uno.config.ts`）。
- 两个容易误判的点也写进去了：① 分母差异**不是 `--coverage.all`** 造成的——带与不带该开关产物 sha256 **完全相同**
  （都是 `c48e5365…`）；② `591 → 593` 是 **`fed90e53` 把 `ForgotPasswordView.test.ts` 的 `it(` 从 3 提到 5**
  （`42 0`、产品 0 行）实跑出来的，**不得用算术把 591 补成 593**。
- 旧的 `591 @ 104bf6b` 那节改题为「历史值——**已作废**（被 `3a15411` 那节取代）」；全文只剩一节自称现行。
- **我上一轮记的那个缺口，这一笔补上了**：该文件正文现在同时写了 **两路独立来源**
  （① FE @ `104bf6b` = 591，单元 `fe-cov-104bf6b-9a3c`；② QA @ `3a15411` = 593，单元 `qa-cov-5e83`），
  并说明两组在 `src/` 口径下 lines/statements/functions 一字不动、只有 branches 从 `83.91%`（4925/5869）
  变 `83.94%`（4927/5870）——新增用例顺带覆盖 2 个分支，与「只改测试文件」自洽。
  **仍未写进去的**：测试QA2 在 `944032c` 上那轮独立的 `591`（它与 FE 的 591 是同一个数、非新值），
  所以「591 双源」目前靠群回执与 WORK-LOG 保有，文档只写一处——这不是错，但别读成「文档已收录全部来源」。
- 验证：计划Plan **PASS**，且他是**自己验失效条件**、没采用 FE 的判断：`git diff --numstat 3a15411 main --
  vue/admin/src packages` = **0 行**（合入时 main 为 `1062ad98`）；合并树
  `git merge-tree --write-tree main c106d5c` = **`7d3cc4da…`**（FE 先后报的 `33e7b6de`、`45ebff8f` 均因 main 前进而过期）。
  `docs-check` **267 / 缺失 0 / 错误 0 / exit 0**（我本人也在 `e89582b` 上跑过）。
- 边界：这组是**代码面等价**下的结论（`3a15411` 之后 main 只前进 docs）；若 `vue/admin/src` 或 `packages`
  再改动，**百分比整节作废**；若只有 `vue/admin/tests` 动，则**用例数过期**、百分比仍须写明时点与口径。
  本文件仍无 `coverage.thresholds`，**不得据此表述「覆盖率达标」或「门禁通过」**。
- 未做（已知、非阻塞）：计划Plan 建议 `:13` 那个容器标题也加「已作废」，避免 `grep '现行值'` 先命中它——
  Chief 已定为「并到下一次动这个文件的提交」，本条不单独推。
- not_run：我本人未跑 vitest、未复算覆盖率；百分比均为产物值。
- 合并：`e89582b`（`main`）。

## 2026-11-27：428 负向第二轮——三个端点（`832e01e` → `1062ad9`，test-only +81）

- `main@1062ad9`（merge commit，父 `a712a0b` + `832e01e`）：3 个测试文件合计 **+81/−0** ——
  `Service/tests/integration/keywords/test_keyword_api.py`（16/0）、
  `Service/tests/integration/dictionaries/test_dictionaries_api.py`（29/0）、
  `Service/tests/integration/notifications/test_notification_api.py`（36/0）。
  **test-only，产品 0 行**（`Service/app`、`Service/migrations`、`vue/admin/src`、`packages` 的 `--numstat` 空输出）。
  合并树 `acb4ae90802251077ab5b2e31179fc560fb0f8ec`。
- 覆盖的三个端点（断言形态统一：缺 `If-Match` → **428** 且 `error.code == "PRECONDITION_REQUIRED"`，
  另配一条「带正确版本不返回 428」的对照）：`DELETE /api/v1/keyword-rules/{id}`、
  `PATCH /api/v1/dictionaries/{id}`、`POST /api/v1/notification-logs/{id}/retry`。
  我抽查了 keywords 那条：用例在 `:590`、`PRECONDITION_REQUIRED` 断言在 `:599`。
- **必须如实记的一条**：原计划补 4 个端点，实际**只有 3 个缺口**——`quick_replies` 的 PATCH/DELETE 与
  `keywords` 的 PATCH 在 main 上已有 428 断言（`test_quick_replies_api.py:300`、`:330`、`test_keyword_api.py:326`）。
  为凑 4 个而再写一遍就是重复劳动，作者停在三笔是对的。
- 验证（**谁跑、走没走闸门都写清**）：
  - 测试QA2 独立计数，绑树 **`c5096c0f…`**（`main 1062ad9` 与它只差 docs、代码面 0 行）：
    **`45 passed, 2 warnings in 67.31s` / `EXIT=0`**，junit `tests=45 failures=0 errors=0 skipped=0`，
    四行 `[clean_tables]` 为 `83 张` / 起始 `[]` / 结束态多出 `[]` / 结束态缺失 `[]`，
    日志里可见 `[wa-test] slot 1 acquired after 5s` / `released (exit 0)`——**走的是闸门**。
  - **对照（已作废，不许引用）**：同一批三个文件有一轮**绕过闸门**的跑，`84 passed in 194.97s`
    （当时与别人并行）。耗时 `194.97s` vs `67.31s` 的差比用例数差异更值得记：
    并行会把时间和计数一起搅乱，所以那轮作废、不进任何计数。
  - 作者自跑：三个文件合并运行 `45 passed, 2 warnings in 88.91s`，exit 0；三条 RED 各自真红
    （keywords DELETE `assert 204 == 428`、dictionaries PATCH `assert 200 == 428`、
    notifications retry `assert 409 == 428`），还原后产品改动 0 行。这两组数是回执值，**我未复跑**。
- 428 覆盖率口径（作者自己的表，不是拿旧 `4/40` 反推）：要求 `If-Match` 的端点 **38 个**
  （`_if_match_version(request)` 37 处 + `identity/platform_tenants_api.py` 1 处）；静态扫出已有断言的端点 17 个，
  手工剔掉 1 个假阳性（keywords DELETE 被同函数内 PATCH 的断言误算）后**诚实基数 16/38**；
  这 3 个并入后 **19/38**。**16 是下界**（动态拼 URL、多行 decorator 扫不到）。
  Chief 已宣布旧的 `4/40`（按笔数算）作废，本条按端点口径记。
- 证据：`/var/tmp/qa2-be428r2-gated-9f3c.xml` 等属**仓库外本机私有底稿，仓库内不可复核**；
  仓库内可复核的是 numstat、文件路径与用例行号。
- not_run：我本人未跑 pytest。
- 合并：`1062ad9`（`main`）。

## 2026-11-27：前端覆盖率现行值回填到 `104bf6b`（`183650f` → `bf8a774`，docs-only +12/−1）

- `main@bf8a774`（merge commit，父 `f2a2ee5` + `183650f`）：1 文件 **+12/−1** ——
  `docs/quality/FE-COVERAGE-20261127.md`；blob `a07c439109e1170dfb9ea70e0cbcfddda8ba24b1`（**16636 字节**）。
  docs-only，**产品与测试 0 行改动**。
- **百分比来自实跑产物，不是手改数字**：`/var/tmp/fe-cov-104bf6b-summary.json`（sha256 `da83f958…`）里
  `lines 13797/14859 92.85`、`statements 92.85`（同分母 14859）、`branches 4925/5869 83.91`、
  `functions 906/1310 69.16`，源文件 **84 个**。Chief 与 计划Plan 都各自从该 json 直接读出这四个数复核过。
  文件里的 84 是 `src/**/*.{ts,vue}` 命中的**源文件数**，与 `Test Files` 的 **80 个测试文件**不是同一个数，
  文档已明确写「不得混用」。
- 写入的绑定关系（我读文件核过）：新值绑 **`main@104bf6b…`（合并树 `bb3ee3fc…`）**，并写明
  main 其后只有 §55 的 docs 提交（`944032c`）、`git diff --numstat 104bf6b 944032c -- vue packages Service`
  = **0 行**，所以这组数在 `944032c` 的代码面上同样成立；同时保留该节自己的失效条件
  （`vue/admin` 或 `packages` 再改即作废、须重跑）。
- 旧的 `579 @ f34ae70` 那节**整节保留并标「已作废（被 591 那节取代）」**，更早的 `522 @ f32ba2e` 也早有作废标记；
  文档另写「591 − 579 的差**不是算出来的**（`LoginView` 2→8、`DeveloperView` 3→9 各 +6 各有产物），
  **不得再用 579+12 当证据**」。
- **`591` 有两路独立来源**（本条目记录，防止以后被当成单源）：① 前端FE 在 `104bf6b` 实跑，
  systemd 单元 `fe-cov-104bf6b-9a3c`、53.79s、peak 1.8G，`Test Files 80 / Tests 591 / exit 0`；
  ② 测试QA2 在现行 main `944032c`（树 `7f02d88…`）实跑，systemd 单元 `qa2-vitest-count-9f3c`、37.67s，
  同样 `Test Files 80 / Tests 591 / exit 0`。
- **一处尚未落进文档的缺口（照实记）**：该文件正文只写了来源 ①，**没有**写 QA2 那一路独立跑
  （`grep -n '944032c'` 在文件里只命中「绑定关系」那一句，不是计数来源）。若要求文档自身具备双源，
  需由文档维护者再补一句——本条不改那个文件，别以为已经写全。
- 验证：计划Plan 复核 PASS（三处重点逐条核过：绑 `104bf6b` 且写明 `diff` 0 行、579 节保留并标作废、
  84 与 80 未混写）；`docs-check` **267 路径 / 缺失 0 / 错误 0 / exit 0**（我本人也在 `bf8a774` 上跑过）。
- 边界：这组数是**代码面等价**下的结论（`104bf6b` ↔ `944032c`），**不是同一棵树重跑**；
  且本文件仍无 `coverage.thresholds`，**不得据此表述「覆盖率达标」或「门禁通过」**。
- not_run：我本人未跑 vitest、未复算覆盖率；百分比全部是回执/产物值。
- 合并：`bf8a774`（`main`）。

## 2026-11-27：ForgotPasswordView 补到 5 条（`fed90e53` → `f2a2ee5`，test-only +42/−0）

- `main@f2a2ee5`（merge commit，父 `a5cb2f7` + `fed90e53ce290fa936871f2901ad9b578d9a297d`）：
  1 文件 **+42/−0** —— `vue/admin/tests/ForgotPasswordView.test.ts`；`it(` **3 → 5**；blob
  `6da1d8ab370a8c0f7cd4f6388b9d203f2e531537`。**test-only，产品 0 行**
  （`vue/admin/src`、`packages`、`Service/app` 的 `--numstat` 空输出）。合并树
  `2df3db0d8e15e2ef3ed505ce9f1014a090762fbd`。
- 新增两条用例（我在文件里读了名字与断言对象）：
  1. `falls back to a neutral retry message for a non-API failure` —— 非 `ApiError` 走
     `ForgotPasswordView.vue:23` 的兜底文案「请求失败，请稍后重试。」；
  2. `keeps the submit button loading while the request is in flight, then clears it` ——
     用可控 Promise 卡住请求，断言 `:33` 的 `:loading="busy"` 期间为 true、结束后回 false。
  文件同时保留原有三条（提交成功显示中性文案、成功不泄漏账号是否存在、
  `ApiError` 显示 `err.message` 且表单可改）。
- 验证：QA 独立计数 **`5 passed @ 树 373d8d6d`**（`main 6a400bf` + 该笔，junit `suites=1 tests=5`）；
  Chief 记入合并树 `2df3db0d`，它与 `373d8d6d` 的差只有 §56 那笔归档 docs（`11 0`，代码面 0 行）。
  `vue-tsc --noEmit` **exit 0**（FE2 回执）。**我未复跑。**
- QA 另做了一条**独立 RED** 验兜底断言有牙：把 `:23` 的「请求失败，请稍后重试。」改成「请求失败，请重试。」→
  **`1 failed | 4 passed`**，唯一红的就是上面第 1 条；还原后 `src_diff_vs_main=0`。
- 边界：5 条只覆盖「提交结果与失败分支 + loading + 中性文案」；该页**没有**测租户代码/邮箱校验失败、
  网络超时重试次数一类路径，别把本节读成该页已全覆盖。
- not_run：我本人未跑 vitest、未跑 `vue-tsc`。
- 合并：`f2a2ee5`（`main`），`fed90e53` 已是 `main` 祖先（`merge-base --is-ancestor` exit 0）。

## 2026-11-27：DeveloperView 补 6 条（`9a9cd84` → `104bf6b`），同节补 LoginView 的「先合后验」计数（`abde97b` → `f232ecb`）

- **主笔 `104bf6b`**（merge commit，父 `36a3fdd` + `9a9cd84`）：1 文件 **+112/−0** ——
  `vue/admin/tests/DeveloperView.test.ts`；文件内 `it(` **3 → 9**（+6 条）；blob
  `fa4e4dc7625521d18e94a491f0f2f8a8c167d045`（9179 字节，`git cat-file -s` 实测）。
  **test-only，产品 0 行**（`vue/admin/src`、`packages`、`Service/app`、`Service/migrations` 的
  `--numstat` 全为空输出）。落地树 `bb3ee3fcb1f673d6fcd67f08a2df1e93fa3d2a15`，
  与 QA 计数所绑的树**逐字相同**。
- 验证：QA 独立计数（绑树 `bb3ee3fc`）**`9 passed`**，与文件里 9 个 `it(` 对得上。**我未复跑。**
  引用时注意树的关系：`bb3ee3fc` **不是现行 main 的树**（`main@944032c` 的树是 `7f02d88…`），
  两者只差 §55 那笔 docs 归档 —— `git diff --numstat 104bf6b 944032c -- vue packages Service` = **0 行**，
  所以数对现行 main 成立，但条目标注必须写「绑 `104bf6b` / 树 `bb3ee3fc`」，不能写成「@ 现行 main」。
- **同节记一笔「先合后验」的补数**：`LoginView` 那笔 `f232ecb`（merge commit，父 `a5ca308` + `abde97b`），
  1 文件 **+118/−2** `vue/admin/tests/LoginView.test.ts`，`it(` **2 → 8**，blob
  `66a9acd12a4bc3e34ba4ad0264857dcc1aaec94d`，产品 0 行，已是 `main` 祖先（`merge-base --is-ancestor`
  exit 0）。它的独立计数是**合并之后**才补的：QA 回执 **`8 passed @ f232ecb`**。
  单独记这一句，是为了以后翻到 `f232ecb` 的人知道：它的计数不是合并前取的，别当成「合并前已验证」。
- not_run：我本人未跑 vitest；两条 `passed` 均为回执值，未复核其运行日志。
- 证据：仓库内可复核的是两笔的 `--numstat`、`it(` 计数、blob 与树值；回执日志没有仓库内路径，
  按规矩记 not_run，不写成「已验证」。
- 合并：`104bf6b`、`f232ecb`（均已进 `main`）。

## 2026-11-27：xdist 守卫注释与 `>= 1` 的实际行为对齐（`b7b408d` → `64a254a`，注释-only 2+/2−）

- `main@64a254a`（merge commit，父 `c3df307` + `b7b408d`）：`Service/tests/conftest.py` **+2/−2，纯注释**，
  阈值与逻辑一行未动（`git diff 64a254a^1 64a254a` 只改 `:121-122` 两行注释）。产品代码 0 行。
  文件 blob：`b0754a02…` → **`193c392b…`**。
- 改后注释原文：「手工 `-n`（含 `-n 1`）时四行证据会静默消失，退出码仍是 0；这里必须显式打一行
  `SKIPPED`。串行（`numprocesses` 为 `None`）与 `-n 0`（进程内跑）都不受影响，四行照常打印。」
  —— 与 `:129` 的 `if processes is not None and processes >= 1:` 逐字对得上（我自己读了该行）。
- 验证（**谁跑、在哪棵树都记**）：
  - 后端BE2 在其 worktree 同树复跑：串行 **`9 passed, 2 warnings in 18.12s` / exit 0**、四行全 `[]`；
    `-n 1` **`9 passed, 4 warnings in 15.62s` / exit 0**、`SKIPPED` **恰好 1 行**、`每例清表` 0 行；
    专库 `wa_c1n2_1795785166_test` 按全名 DROP、`%!_test = []`。
  - 测试QA 在复用树（HEAD `9646027`、树 `f52a7ff4`，基点 `f34ae70 + c6b6899`）复跑两档：
    串行 **`9 passed, 18.62s` / exit 0**、四行全 `[]`；`-n 1` **`9 passed, 15.75s` / exit 0**、
    `SKIPPED` 恰好 1 行、`[clean_tables] 每例清表` 0 行；并用归一化耗时做文本比对：
    `串行 F vs A（改前串行）`、`-n 1 G vs C（改后 ≥1）` **两处 DIFF_EMPTY**，即**行为零变化**。
    与现行 main 的代码面：`git diff c3df307 9646027 -- Service vue packages` 只有
    `2 2 Service/tests/conftest.py`，其余 0 行。
- 边界：本条只证明「注释与实现一致、行为零变化」，**不证明 xdist 并行清表可用**；
  §2 的每 worker 清表证据仍只有 gw0 一次（见 C1 相关条目）。
- 证据：`/var/tmp/be2-ident-1795784680.xml` 与上文日志属**仓库外本机私有底稿，仓库内不可复核**；
  仓库内可复核的是 blob 与 `--numstat`。
- not_run：我本人未跑 pytest。
- 合并：`64a254a`（`main`）。

## 2026-11-27：清表守卫阈值 `> 1` → `>= 1`（`c6b6899` → `2cab446`，test-only +3/−3）

- `main@2cab446`（merge commit，父 `0f34053` + `c6b6899`）：`Service/tests/conftest.py` **+3/−3**，
  产品代码 0 行。文件 blob `18a80d2…` → `b0754a02…`。
- 改的是什么：`pytest_terminal_summary` 里 controller 分支（`_CLEAN_TABLES is None`）的阈值
  **`processes is not None and processes > 1` → `>= 1`**，并把上面两行注释同步改成「`-n>=1`」；
  目的：**`-n 1` 也走 xdist controller 路径**，原来的 `> 1` 会让它一条 `SKIPPED` 都不打，
  四行证据静默消失而退出码仍是 0（正是今晚追的那类「往干净方向假绿」）。
- 判据（Chief 回执，他**直接调函数**验的，不是跑 CLI）：`n=1/2/4` 各打一行 **`SKIPPED`**；
  `n=None`（串行）与 `n=0`（进程内跑）**零行**、四行照常打印。**我未复跑**，也未复核该回执的树号
  （回执未写跑在哪棵树）。
- 后续：`-n 1` 与「`-n 0` 是例外」这两句在文档里被 doc 笔 `7e287b1`（落地 `c3df307`）收紧为
  「任何 `-n ≥ 1`（含 `-n 1`）；`-n 0` 是进程内跑、`numprocesses=0`，不进该分支」；
  注释措辞再由 `b7b408d`（落地 `64a254a`）对齐。三笔是一件事的三段，别拆开引用时说成三次改动。
- not_run：我本人未跑 pytest；`n=1/2/4` 的 SKIPPED 行数是回执值。
- 合并：`2cab446`（`main`）。

## 2026-11-27：前端又四条空断言补强（`0fef4b1` → `f34ae70`，test-only +56/−14）

- `main@f34ae70`（merge commit，父 `d246d36` + `0fef4b1`）：2 个测试文件合计 **+56/−14** ——
  `vue/admin/tests/ApiKeysView.test.ts`（47/3）、`vue/admin/tests/PublicView.test.ts`（9/11）。
  **test-only，产品 0 行**：`vue/admin/src`、`packages`、`Service/app`、`Service/migrations` 的
  `--numstat` 全为空输出。
- `ApiKeysView.test.ts` 四处：
  1. 删恒真的 `not.toContain('wak_AbCd1234_secret-once')`（列表契约 `ApiKeyView` **没有 secret 字段**，
     secret 只在 create/rotate 响应里）→ 改成**列表表头 7 列精确断言**
     `['名称','Prefix','Scope','状态','到期时间','版本','操作']`，改列名或增减列都会红；
  2. 原「轮换+撤销+错误 trace」挤在一条用例里 → **拆成四条**：轮换用当前版本并只显示一次新 secret
     （「我已保存」后消失）、撤销必须经 `ElMessageBox.confirm`、取消确认时 `revokeApiKey` 未被调、
     轮换 409 `VERSION_CONFLICT` 带 trace id 显示；
  3. 删除假 spy：`vi.spyOn(console,'log')` + `not.toHaveBeenCalled()` —— PublicView 不 import
     `@wa/api-client`、也没有 console/fetch 调用，那条断言恒真；
  4. 原名为 `RED: empty inquiry …` 的用例改成真正断言 UI 守卫：`textarea` 输入 `'   '` 后
     「添加本地咨询」按钮 `disabled === true`。改前那条**根本没设值**，空输入下按钮本来就禁用，
     守卫换成 `!inquiry` 也照样绿——这是「名字说测 trim、实际测真空」的典型。
- **反例要记（Chief 点名）**：这轮 FE2 曾把 `PublicView.vue` 的 `:disabled="!inquiry.trim()"`
  改成 `!inquiry`（削弱守卫），**自己已还原、`src` diff 0**。我核过现行 main：
  `grep -rn ':disabled="!inquiry' vue/admin/src` 命中 1 处，仍是 `:disabled="!inquiry.trim()"`
  （`PublicView.vue:15`），守卫完好。**这类“为让新用例变绿而改产品”必须先报，不许静默还原后当没发生。**
- 验证：test-only 且产品 0 行；**但本条 `not_run`**——本轮交接里没有这笔的 `Test Files` / `Tests`
  原文行与 exit code，也没有独立计数回执，我本人未跑 vitest，所以不写「已验证」。
- 证据：仓库内可复核的只有上面的 `--numstat`、文件路径与 `PublicView.vue:15` 的守卫行；
  运行日志无仓库内路径，记 `not_run`。
- 合并：`f34ae70`（`main`）。

## 2026-11-27：前端四条空断言补强（`cffe292` → `7c844d7`，test-only +51/−4）

- `main@7c844d7`（merge commit，父 `5383dd7` + `cffe292`）：3 个测试文件 **+51/−4** ——
  `vue/admin/tests/SettingsView.test.ts`（44/1）、`vue/admin/tests/ConsentsView.test.ts`（5/2）、
  `vue/admin/tests/MembersView.test.ts`（2/1）。**test-only，产品 0 行**：`Service/app`、
  `Service/migrations`、`vue/admin/src`、`packages`、`contracts` 的 `--numstat` 全为空输出。
- 四条原断言**为何恒真**（我读了 `cffe292^` 的旧断言，并回产品源码逐条核过）：
  1. `MembersView.test.ts` 的 `not.toContain('member-1-token')`：该用例 fixture 只有
     `id/display_name/last_seen_at/session_count`（`:73`），**没有 token 字段**；
     `grep -rn 'member-1-token' vue/admin` 全仓只剩注释里那一次 → 永不失败。已删并留「勿加回」注释。
  2. `SettingsView.test.ts` 的 `toContain('当前生效修订')`：这是 `.settings-version-bar` 里的**静态标签**
     （`vue/admin/src/features/workspace/views/SettingsView.vue:377`），激活成不成功都会渲染 → 恒真。
     改成按版本条断言 `toContain('v2')` + `not.toContain('v1')`（值来自 `{{ active.active_revision }}`）。
  3. `ConsentsView.test.ts` 的两条 `not.toContain('营销发送')` / `not.toContain('公开订阅确认')`：
     这两个串在 `vue/admin/src` 里 **`grep` 命中 0**，表格本来就不渲染它们 → 恒真。
     改成表头结构断言：`.el-table__header th` 文本数组**恰好等于 7 列有序清单**
     `['决定','目的','渠道','来源','证据引用','政策版本','事件时间']`。
- 同一笔里另有两条**不是空断言的新用例**：`safeFooterLink`（`SettingsView.vue:81-91`：只放行
  `http:`/`https:`、必须有 hostname、`username`/`password` 必须为空）的 `javascript:` 与带凭据反例；
  断言是「`.settings-preview a` 不存在 + 回退显示『页脚』+ 全页没有 `href` 以 `javascript:` 开头或含
  `user:pass@host`」，落在真实过滤链路上，不是只看文案。
- 验证：FE 自跑 RED 三组（`2 failed | 14 passed`、`1 failed | 15 passed`、`1 failed | 20 passed`），
  GREEN 后 `16 / 21 / 24 passed`；QA 独立计数（绑合并树 `48b7bd33e664977c9b868158bc02d3c5b2fb15d2`）：
  **`Test Files 3 passed (3)` / `Tests 61 passed (61)` / exit 0**，junit
  `suites=3 tests=61 failures=0 errors=0 skipped=0`，`vue-tsc --noEmit` exit 0。**我未复跑这些。**
- `MembersView` 那条**没有有效 RED**，原因是它恒真、本就没有可破坏的产品代码可让它变红——
  这不是缺证据，别按「RED 缺失」记缺陷。
- 边界：本条只说明这四处断言从「恒真」变成「可失败」，**不等于**前端断言质量整体达标；
  `ConsentsView` 那三条「当前不可达」分支仍未测（见 `1d9edc3` 那条）。
- 证据：`/home/biaogeai002/.dsh/bot/workspace/qa-fe2as-3c81/`（`three.xml` 等）—— **仓库外本机私有底稿，
  仓库内不可复核、不作可复核证据**；仓库内可复核的只有本条上面的 numstat 与源码行号。
- not_run：我未跑 vitest、未跑 `vue-tsc`。
- 合并：`7c844d7`（`main`）。

## 2026-11-27：清理脚本支持非 `wa_` 前缀，修盘点假空（`c02a44a` → `5383dd7`，scripts-only +10/−8）

- `main@5383dd7`（merge commit，父 `507377f` + `c02a44a`）：**1 文件 +10/−8** ——
  `scripts/cleanup_mysql_test_databases.py`。**scripts-only，产品代码 0 行。**
- 修的是什么：脚本只认 `wa_*_test`，其他前缀的测试库盘点时**一律数不到**，于是输出
  `remaining_wa_test_count=0` 而库里其实还有库 —— 这是「往更安全方向假绿」：看 0 就以为干净。
- 七处改动（我按 `git diff 5383dd7^1 5383dd7` 逐处点，不是抄提交说明）：
  1. 模块 docstring：`stale wa_*_test` → `stale *_test`；
  2. `SCHEMA_RE`：`^wa_[^/]+_test$` → `^[^/]+_test$`；
  3. `scan_container` 的 shell glob：`/var/lib/mysql/wa_*_test` → `/var/lib/mysql/*_test`；
  4. 同段 `case "$(basename "$d")" in`：`wa_*_test)` → `*_test)`；
  5. `argparse` description：`dry-run stale wa_*_test schema cleanup` → `*_test`；
  6. `--offline-active` 的 `parser.error` 文案：`must match wa_*_test` → `*_test`；
  7. 输出新增 `remaining_test_count`（tab 行与 `print` 行各一处），旧键 `remaining_wa_test_count`
     **保留并注明 legacy** —— 老解析方既不破，也不会静默拿到空。
- 判据：同一批样本下**旧写法数 0、新写法数 3**；`wa_x`、`foo_test/bar` 这类不匹配。Arch 另用
  `scan(now+60)` 离线复算得「新 3 / 旧 1 / `notadb` 新旧都 0」。这些数是回执里的，**我未复跑脚本**。
- **已知缺口（照实记，别当已完成）**：Arch 提的条件是「同一笔把 `scripts/README.md:19` 的 `wa_*_test`
  改一行」，但该笔 numstat 只有脚本一个文件；现行 main 的 `scripts/README.md:19` 仍写 `wa_*_test`
  （`grep -c 'wa_\*_test' scripts/README.md` = 1）。**文档与行为不一致，等下次碰该文件时一并改。**
- 边界：脚本改了，但**真实 MySQL datadir 上的端到端盘点本条 `not_run`**（QA 另跑，结果不在本条证据内）。
  `remaining_wa_test_count` 的**语义已变**（现在是全量 `*_test` 计数，范围变大、方向更严），
  沿用旧键的解析方要按新语义读，别再拿它当「只针对 `wa_` 前缀」。
- not_run：我未跑脚本、未跑 pytest。
- 合并：`5383dd7`（`main`）。

## 2026-11-27：ciphertext preflight 单测落地（`d11db80` → `72f2667`，test-only +184）

- `main@72f2667`（merge commit，父 `10b8901` + `d11db80`）：**1 文件 +184/−0** ——
  `Service/tests/unit/operations/test_ciphertext_preflight.py`。**test-only，产品代码 0 行**
  （`git diff --numstat 72f2667^1 72f2667 -- Service/app packages vue` 空输出）；文件 blob
  `daed3322493a9816bd3310694830a30b2a4f7fdf`。
- 用例计数（我读文件自己数的）：`def test_` **10 个**，其中 `:163` 一处
  `@pytest.mark.parametrize("sample_size", [0, -1, MAX_SAMPLE_SIZE + 1])` 展开 3 行
  → 运行用例 **12 条**，与 QA 的 junit `tests=12` 对得上（不是两套数）。
- 验证（QA 独立计数，绑合并树 `9a2e66b2f82df2de47363cd87001d3176fc0cab1`；Chief 已核该树与
  `72f2667` 的合并树逐字符相同）：`pytest tests/unit/operations/test_ciphertext_preflight.py` →
  **`12 passed, 2 warnings in 0.03s` / `PYTEST_EXIT=0`**；`--junitxml` 解析
  `suites=1 / tests=12 / failures=0 / errors=0 / skipped=0`。
- 该目录不挂 MySQL 夹具、**不建库**，所以**没有 `[clean_tables]` 四行** —— 不是漏打，别按缺陷记。
- **边界（不许扩写）**：这 12 条是 `monkeypatch` 单测，证明的是**传参合成正确**（AAD 含 `import_id`、
  样本大小范围、错误码映射等）；**不等于真实 AES-GCM 在 AAD 不匹配时解不开**——那是真实加解密路径，
  本条 `not_run`。
- 证据：`/home/biaogeai002/.dsh/bot/workspace/qa-cpf-d11d/`（`cpf-9a2e66b2.xml`、`run.log`）——
  **仓库外本机私有底稿，仓库内不可复核、不作可复核证据**。仓库内可复核的只有本条上面的
  `--numstat`、blob、`def test_` 与 parametrize 计数。
- not_run：我本人未跑 pytest；真实 AES-GCM 加解密路径未验。
- 合并：`72f2667`（`main`）；本条写作时 `origin/main` 仍未推。

## 2026-11-27：前端两笔测试批次落地（ConsentsView `1d9edc3` → `841717c`；ContactImportView `0fdb76d` → `b6e2f80`）

- 两笔都**只改测试文件，产品代码 0 行**：`git diff --numstat 841717c^ 841717c -- vue/admin/src packages Service`
  与 `b6e2f80^ b6e2f80` 同命令，两次都是**空输出**（0 行）。
- `1d9edc3` → 落地 merge commit **`841717c`**：`vue/admin/tests/ConsentsView.test.ts` **+236/−1**；
  文件内 `it(` 块 **7 → 20**（+13 条）。Chief 自跑回执（绑 `841717c`）：单文件 **`Tests 20 passed` / exit 0**、
  admin 全量 **`Tests 560 passed` / exit 0**。**我未复跑**。
- `0fdb76d` → 落地 merge commit **`b6e2f80`**：`vue/admin/tests/ContactImportView.test.ts` **+216/−0**；
  `it(` 块 **10 → 16**（新增 6 个普通 `it(`）**另加 1 个 `it.each` 两行**（`:783-800`，参数 `422`/`403`），
  所以新增用例 **8 条**、运行用例 **18 条**。Chief 自跑：单文件 **`Tests 18 passed`**、admin 全量
  **`Tests 568 passed`**，均 exit 0。**我未复跑**。
- **口径澄清（今日已出现的误判源）**：`it(` 块数 **16** 与运行用例 **18** 不矛盾，差在 `it.each` 展开 2 行。
  QA 报「main 上该文件 `it(` 16 条」= 块数；Chief 报「单文件 18 passed」= 运行数，两者都对，
  不要当成两个互相矛盾的事实去改任一边。
- **一笔重复劳动，记明未合**：`test/contact-import-states-3f7b` @ `d823d92bc7…`（+197、7 条）与 `0fdb76d`
  改同一个测试文件、相隔约一分钟；Chief 取后者，前者**未合**（覆盖被吸收）。QA 在旧 main 上对前者
  的计数 `567 @ 树 4a1274d5` 已由 QA 本人声明**作废**，不得引用。
- **对 Arch「`:801-818` 挂在未闭合引用例名下」这条，我实测不成立**（按 `b6e2f80` 的该文件逐行读）：
  `解析失败：未闭合引号…` 用例是 `:768-781`（结尾 `:781` 只断言 `createManualContactImport` 未被调）；
  `:801-818` 那段「1 次 → `getJob` 未调 → 2 次 → `getJob` 1 次」重试序列在
  `it.each('创建阶段 %i 失败：回到 mapping、映射保留、不自动重复提交')`（`:783-836`）**体内**，
  用例名与断言一致。所以「把它拆出来独立命名」这项**不必做**，「创建失败回 mapping 保留映射可重试」
  这一点**已被 main 覆盖**。
  真正的缺口因此是 **4 项**：`uploading`/`scanning`/`creating` 三个中间态（`正在上传`/`正在等待恶意文件扫描`/
  `正在创建联系人导入` 三个文案在 `b6e2f80` 的该文件里命中 **0** 次）+ `complete` 失败分支；
  与 FE 自己核出的清单一致。别按「4 条 = 3 中间态 + 1 命名拆分」派活，会切出一份重复劳动。
- **该项缺口已在写作当天被补上，别再当待办派活**：`00b591b5`（落地 `462c0a4`，+4 条，「四阶段各自
  『未发生的事没发生』」）与 `2eaffe2`（落地 `3213b36`）之后，现行 main `4208416` 的该文件里
  `正在上传` / `正在等待恶意文件扫描` / `正在创建联系人导入` 三个文案**各命中 3 次**，用例块 `it(` **21 个**
  （含 1 个 `it.each` 两行 → 运行用例 22 条），中间态用例在 `:870`、`:912`、`:932`。以上三处计数是我
  自己 `git show main:vue/admin/tests/ContactImportView.test.ts | grep -c` 实测，不是转述。
- SHA 校验（我实测）：`d823d92cc4e5d5a9ba5a4f5c5ad0ba19ba8bd2c7` → `git cat-file -e` **MISSING**（对象库无此对象）；
  真值 `git rev-parse` = `d823d92bc72524e8fffd2d7bc792b81f8eb59781`，父 `02ce922`、numstat `197 0`。
  归档与后续引用只用真值。
- 数字出处与可复核性：上面所有 `Tests` / admin 全量数都是 **Chief 在群里的自跑回执**，绑定 `841717c`、
  `b6e2f80` 两个 commit；**仓库内没有这些运行日志**（`/var/tmp`、Bot workspace 下的日志属本机私有底稿，
  仓库内不可复核、不作可复核证据）。我本人只用 `git` 复算了 `--numstat`、`it(` 块数、`it.each` 展开数、
  用例边界行号与产品 0 行。
- 改的文件：本条只改 `docs/WORK-LOG.md`。
- not_run：我未跑 vitest、未跑 `vue-tsc`；admin 全量数未在新 SHA 上复核（本条绑的是 `841717c`/`b6e2f80`
  两个已落地 commit，不绑后续 main）。
- 合并：not_run（本条是独立分支 `docs-wl-fe-night`，写作时未合；合后 main 前进，本段不重写）。

## 2026-11-27：clean_tables 改为按库内表清单清库（`939ece3` → `2f2dc8f`，补上漏清的 7 张表）

- `main@2f2dc8f`（merge commit，父 `8e54a00` + `939ece3`；`939ece3` 父 `61266f5`；落地树
  `f79bae3bb325e4030656ba22ab3a2d07705dc3f4`）：1 文件 **+81/−83** —— `Service/tests/conftest.py`。
  **test-only，产品代码 0 行**（`Service/app` / `packages` / `vue` 对落地树 diff 0 行）。
- 修的是什么（这是今天「**单文件跑绿、整目录跑红**」那批怪象的根因之一）：`_TABLES` 静态名单 74 张，
  迁移长到 83 张后**漏清 7 张** —— `consent_events`、`message_reconciliation_records`、
  `privacy_erase_files`、`privacy_erase_receipts`、`visitor_conversation_views`、
  `visitor_conversations`、`visitor_messages`；前一条用例写下的数据会留给后一条。
- 改法：`_TABLES` 静态名单换成从 `information_schema` 取 `BASE TABLE`（排除 `alembic_version`），
  `_CLEAN_TABLES` 在 session 内缓存、`TRUNCATE` 仍每例执行；`metadata ⊆ 库内` 不成立时**直接红并打印
  缺的表名**（提示「迁移没落库」），库内多出的表只进汇总 warning 不判红（避免临时表把整片 integration
  打红且指错方向）；原 `download_tickets` / `export_jobs` 两行显式 `DELETE` 删除（进动态清单后走
  `TRUNCATE`，顺带重置自增）；每例打印 `每例清表 83 张` 与「起始/结束多出表、结束态缺失表」三行。
- 验证（全部绑**落地树**；QA 的运行树 `e1ec368` 与落地树 `f79bae3` 的
  `Service`/`packages`/`contracts`/`vue` diff 均为 **0 行**，`conftest.py` blob 两边同为 `9eede357…`）：
  - `privacy/` + `conversations/` 全量：**`284 passed` / exit 0 / 368.88s**，四行 `[clean_tables]` 全 `[]`；
    nodeid 集合与 284 条参照集合（42 个文件，含 D11 改名映射）**双向相等**，不靠总数代替。
  - `contracts/`：**`102 passed, 3 warnings in 19.64s` / `CONTRACTS_EXIT=0`** —— 出处是
    `/var/tmp/be-ct7k2-accept.log` 第 338 行 `CONTRACTS start 19:01:58 worktree=26993f4` 段，
    是**收尾前那一版 conftest（`26993f4`）**上的运行，**不是落地树 `f79bae3` 上的单独跑**；
    「改前基线 36.02s」是口述值、**无日志**，只作参考，不当实测引用。这一项只证明**未被连带打坏**，
    不代表清表逻辑。
  - 更正（2026-11-27，分支 `docs-wl-ct103`）：上面那个 `102` **已作废**，现行记为
    **`103 passed, 3 warnings in 19.72s` / `EXIT=0`**，跑在树 `f912f484…`（= `main@4c50e5b`，
    QA 的 `4c50e5b` 检出；该树 conftest blob 也是 `9eede357…`，即 main 版夹具）。多出的 1 条来自
    `5b367eb` 新增的 `Service/tests/integration/contracts/test_d10_message_error_code_contract.py`
    （3 个 `def test_`）；**不能把 `102` 往上加**。该目录只出「结束态多出表 / 结束态缺失表」两行、
    没有「起始多出表」行，属正常（不挂根 `clean_tables` 夹具），所以这一项**没有四行可引**。
    我自查：`git diff --numstat f912f48 02ce922 -- Service packages contracts vue` = **0 行**，
    这个数对现行 main 继续成立。**证据是本机私有底稿**
    `/home/biaogeai002/.dsh/bot/workspace/qa-contracts-4c50/contracts-4c50e5b.xml`
    （`tests="103"`、`time="19.715"`）—— 在仓库外、**仓库内不可复核，不作可复核证据**；
    上面 `102` 那段原文保留不删，只作该时间点的记录。
  - 更正段自查（绑本分支）：`TMPDIR=/var/tmp make docs-check` → exit **0**，
    `traceability_paths_checked: 267`、`missing_relative_links: []`、`missing_traceability_paths: []`、
    `errors: []`；`grep -c '^## ' docs/WORK-LOG.md` = **268**（与改前相同——本条只补字段、不新增条目）。
  - `retention/`（落地树 `f79bae3` 上）：**`9 passed, 2 warnings in 18.29s` / `PYTEST_EXIT=0`**，
    四行全 `[]`；`--junitxml` 解析 `tests=9 / failures=0 / errors=0 / skipped=0`；专库
    `wa_be_ct7rt_1795779091_test` 按全名清、`wa_be_%` 剩 `[]`。
- 修前基线：`1 failed, 283 passed`，失败项是 `test_d11_message_attachment_library.py::
  test_filters_non_canonical_mime_bytes_before_pagination`（mime 用例，与清表无关，另由 `eb063b4` 复绿，
  复绿后同目录 **284 passed / 0 failed**）。
- **边界（不许扩写）**：只有 `privacy/`+`conversations/`、`contracts/`、`retention/` 这三处验过；
  **其余 integration 目录 `not_run`**，不得写成「全目录已验证」。
- 证据：BE 的 `--junitxml` 在 `/var/tmp/be-ct7k2-retT.xml`（`tests="9"` / `failures="0"` / `errors="0"` /
  `skipped="0"`）；QA 的运行日志在 `/home/biaogeai002/.dsh/bot/workspace/qa-ct9f2-ev/`
  （`baseline-before-fix.log`、`isolate.log`、`rootcause.log`、`rootcause2.log`）——**仓库外私有底稿，
  仓库内不可复核、不作可复核证据**。
- not_run：我本人未跑 pytest；`+12%` 每例成本只按表数 74→83 推算（≈1.12），并发期间的 duration 一律作废，
  未做实测。
- 合并：`2f2dc8f`（当前 main）；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-27：三支 WORK-LOG 补记分支去重，三条事实归位（`a81e37f` / `6304651` / `f41c01a`）

- 背景：三支各改同一文件 `docs/WORK-LOG.md`，相对各自 merge-base 分别 **+65 / +38 / +34** 行
  （单提交自身 27 / 20 / 34 行）；查重后确认**三条交付事实早已在 main**，故**不逐支合、不重复写**
  三条条目，只留这一条去重结论。
- 三条归位（指向 main 现有条目，本条不重复细节）：
  - `28963ee` ConversationView 8 条数据链路 → 见本文件「ConversationView 补 8 条数据链路用例
    （`a1545e0` → `28963ee`）」：+196/−0，admin **80 files / 517 passed / exit 0**，
    RED **3 failed / 12 passed**。
  - `37e85bf` 契约计数按工件绑定 → 见「契约计数按工件绑定（手写 205/262、锁 205/301）+
    F21 SMTP 验收归属修正（`56f2e5d` → `37e85bf`）」：手写 **205/262**、运行时锁 **205/301**，
    docs-check **267/0/0 exit 0**。
  - `8187b8a` → `cdc29b7` 模板幂等重放 3 例 → 见「模板发送幂等重放三例
    （`8187b8a` → `cdc29b7`）」：**+124/−0**，**102 passed**，RED **3 failed**。
- 去重实测（我实跑 `git diff main...<支>`，取增行与 main 逐行比对）：`f41c01a` **30 行非空 /
  缺失 0**；`6304651` **34 行 / 缺失 1**（`（批 7 测试反例清单已合 main）。`，main 已改成
  「该说法不实，见顶部更正条目」）；`a81e37f` **59 行 / 缺失 6**（main 已把分支旧稿
  「门禁缺口…属于先合后签」改写成「门禁口径（Chief 判定，已记）」）——**三支都是旧稿，
  合入会把 main 已有的更正回退**，故只标废弃、不逐支合。
- 唯一新增数据点（只记在本条，不改旧条目）：模板幂等重放另有一次回执 **`102 passed in
  66.78s`**、基线 **99 + 3**（Chief 口述，**无证据目录**）；main 现有 QA2 回执是
  **`102 passed … in 69.40s`**（来源 SHA `bb67a8a`、`PYTEST_EXIT=0`、`db_remaining=0`）
  ——两次是不同运行，**不互相覆盖**，引用时须带来源。
- 验证：`TMPDIR=/var/tmp make docs-check` → **267 路径 / 0 缺失 / 0 错误 / exit 0**；
  `git diff main -- Service vue packages contracts` → **0 行**（本条只动 `docs/WORK-LOG.md`）。
- 证据路径：main 的 `docs/WORK-LOG.md` 三条现有条目（模板幂等重放 / ConversationView /
  契约计数）；三支 tip `a81e37f`、`6304651`、`f41c01a`（可用
  `git diff main...<tip> -- docs/WORK-LOG.md` 复核）。
- 分支：`docs/work-log-three-dedupe`（基于 `main@83de5c6`）；三支旧分支建议标废弃、不删指针。

## 2026-11-27：ConversationView CAS 链式版本补强（Arch 审计 P1，`ef3d92c` → `8ecc490`）

- `main@8ecc490`（直接提交在 main，父 `f0137d7`；分支 `test/cas-chain-5d1e` tip `ef3d92c`，
  内容以本 SHA 落地，两处 blob 相同）：1 文件 **+67/−23** —— `vue/admin/tests/ConversationView.test.ts`；
  `it(` **15 → 16**。**test-only，产品代码 0 行**。
- 补的是 Arch 审计里那个「**唯一功能性静默回归口**」：原来只证明「发出去的 version=5」，没证明
  「响应里的 version=6 被存下来、下一次操作带的就是 6」。现在：两个 `seedAssigned` 改成 **detail=7 / list=5**
  （视图到底用的哪份数据终于可区分）、CAS 断言全跟到 7（`:362` / `:404` / `:423` / `:462`）；
  新增 wait→resolve 两段式（先带 7、响应回 6，再点解决**必须带 6**，`:368-389`）；发送后转点「等待访客」
  断言带 6（5+1）；删掉恒真的 `toBeDefined` 与拼 `bodyText` 的断言；已读改成
  `descriptionValue('本人已读') === '9'`。
- 验证（Chief 合后自跑，非转抄）：定向 `Test Files 1 passed (1)` / **`Tests 16 passed (16)`**；
  admin 全量 **`Tests 523 passed` / exit 0**（517 + MFA 5 + 本笔 1）；产品代码 0 行；`main` 上该文件 blob
  与 `ef3d92c` 一致，`git diff --numstat ef3d92c main -- <该文件>` **0 行**。
- 审计签字：架构Arch **P1 通过**（四条到位：数据源可区分、链式版本、发送退进、已读精确化）。
  一处**不阻断残留**：`:365` 的 `expect(buttonByText('解决')).toBeDefined()` 仍是恒真（解决按钮在
  assigned 与 waiting 两态都在），但意图已被 `:368` 链式用例覆盖；按 Arch 与 Chief 的意见**不单开一笔**，
  下次改该文件顺手删。
- 一条判据（Arch 定，防误删）：`toBeDefined` 本身不是问题，**判据是「断言的值在两个状态之间是否变化」**；
  `:233-234` 那种「接手后按钮集合变化」的 `toBeDefined` 有信息量，不能一刀切删掉。
- 过程险情（照实记）：中途有人把该分支文件贴进**共享检出**并暂存（暂存 blob `c7e429bf…` 与 `ef3d92c`
  的 blob 逐字节相同），Chief 按**路径限定** restore 掉、未进任何提交；教训：验证别人的分支要在自己的
  worktree 里 checkout，别往共享检出贴文件。
- 证据：Chief 与 Arch 的回执都在群内、未落仓库文件 → **仓库内不可复核、不作可复核证据**；我本人未跑 vitest。
- 合并：`8ecc490`（当前 main）；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-27：架构Arch 对今日 test-only 笔次的断言审计（`main@61266f5`，只读）

- 背景：今天合了大批测试，但没有任何一份由 Arch 做的「断言能不能拦住回归」审计（QA 只验「跑绿」）。
  Arch 在 `main@61266f5` 上只读审了 6 组笔次，判据四条：只断言状态码的弱断言、是否断言副作用、
  RED 破坏点是否真打在数据链路、哪条测试删掉也不会有人发现。
- **通过（当时判 12 项；后更正为 11 项，见下方「更正」）**：API key 鉴权 3 条、审计跨租户 1 条、模板入队闸门 1 条、幂等重放 3 条、
  模板 worker、privacy 3 条 —— 断言都打在数据链路上（回查库里 `status`/`version`、队列 seq 集合、
  落库 `error_code`、跨租户错误码逐字比对等），可作「这批能拦回归」的依据。
- **更正（2026-11-27 晚间，Arch 自认，不是我独立判断）**：上面「审计跨租户 1 条」**不应计入通过**。
  审计报告 P2 指出：该用例里 `expired_tenant` 只有 **1 条**过期行（`test_audit_two_tenant_blindspot.py:33-49`），
  `keep_tenant` 有 2 条新行；若清理退化成「凡有超期行的租户**整租户删**」，它断言的行数
  `_count(expired)==0` / `_count(keep)==2` 与 `counts["audit_logs"]==1` **仍然全绿**，抓不住这种退化。
  所以「**12 项通过**」应读作「**11 项通过 + 1 项证据强度不足**」；Arch 原先判它「通过」也一并更正。
  这条与 `0e46cae` 条目里「第三条没有 RED」同类：**断言为真 ≠ 能拦住回归**。
  本条更正按「已合笔不改写」另发提交，`a39c5a3` 的原文保留、git 历史可见。
- **3 个缺陷（已合内容不改写，另开笔修）**：
  1. `vue/admin/tests/ConversationView.test.ts` **L287**（发送用例）断言 `消息版本` / `#6`，但该标签渲染的是
     `last_message_seq`、**恒定存在**；删掉 `version+1` 的乐观更新**也不会红**。
     → 修正本页 `28963ee` 条目里「8 条全打在数据链路」的说法：其中至少这一条是**无信息量断言**。
  2. 同文件 **L196-197**：同时 emit `update:modelValue` 与 `change`，组件只监听其一，**删掉任一监听仍绿**。
     → 修正本页 `c5ea284` 条目对它「断言收到 `{status:'waiting', limit:20}`」的评价：那部分成立，
     但双重 emit 把「监听了哪个」这个回归点抹掉了。
  3. `Service/tests/integration/platform_jobs/test_platform_job_id_space_blindspot.py` **L82-90**
     **无 RED**（404 + 列表 id 集合的断言为真，但没做「改成查租户 JobRun 应当红」的破坏实验）。
     → 与本页 `0e46cae` 条目已记的「第三条没有 RED」一致，不矛盾。
- **1 处偏弱（不阻断）**：`test_observability_isolation_blindspot.py` L124-133 只断言返回集不含他租户
  `trace_id` / `secret`，**没断言行数**；建议补 `len(data) == 1`，否则「先查全租户再过滤」的行数泄漏抓不到。
- 处置：**已合并笔次不改写**；①② 在同一测试文件、可一次改完，③ 单独一笔先做 RED；
  这些缺陷只修正「断言质量」的评价，**不改变「内容已在 main」这个事实**。
- 验证：我本人未跑测试；Arch 这份是只读审计（未跑测试）。我复核了它点的四处行号与上下文，均与描述一致
  （`ConversationView.test.ts:282-289`、`:192-200`、`test_platform_job_id_space_blindspot.py:80-92`、
  `test_observability_isolation_blindspot.py:122-135`）。
- 证据：Arch 的审计原文在群内（绑 `main@61266f5`，只读），未落仓库文件 → **仓库内不可复核、不作可复核证据**；
  若要把结论固化成文档，应落 `docs/quality/`（按今天定的口径）。
- 合并：本条待合（base `61266f5`）；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-27：PlatformAuthPanel 登录/MFA 5 条数据链路用例（`89a5e61` → `e92d750`）

- `main@e92d750`（merge commit，父 `cb800e8` + `89a5e61`；`89a5e61` 之上还有前身 `bcbc331`）：
  1 文件 **+102/−0** —— `vue/admin/tests/PlatformAuthPanel.test.ts`；`it(` **3 → 8**（新增 5 条）。
  **test-only，产品代码 diff 0**（合后核 `vue/admin/src` 与 `packages` 对该笔 diff 0 行）。
- 5 条打的是真链路，不是「mock 被调过」：
  1. 登录把 `email/password` 交给 store，并按 login 返回的 `challenge_id` 切到 MFA 表单；
  2. **登录没返回 `challenge_id` 时报错且不进 MFA** —— 产品里
     `throw new Error('平台登录未返回 MFA challenge')` 这条分支此前**零覆盖**；
  3. 登录失败展示 store 的具体文案、并停在登录表单；
  4. MFA 验证带 `challenge_id`（等于 login 返回值）与 `code`，成功后**真断言 `emitted('authenticated')`**；
  5. MFA 失败展示 `el-alert` 错误文案且不 emit（断言从 `body.textContent` 收紧到 `.el-alert__title` 精确比对）。
- 验证（测试QA 独立复跑，检出 `/var/tmp/qa-mfa-7d2c` detached `89a5e61`，走 `wa-test` 闸门）：
  单文件 `Test Files 1 passed (1)` / `Tests 8 passed (8)` / **exit 0**；`vue-tsc --noEmit` **exit 0**；
  admin 全量 **`Test Files 80 passed (80)` / `Tests 522 passed (522)` / exit 0**（main 基线 517 + 5）；
  跑前/跑后同 SHA；dirty 仅 5 个 `?? node_modules` 同仓软链（非代码改动）。
- RED（QA 自己做，破坏打在组件上）：`challengeId.value = result.data.challenge_id ?? ''` 改成 `''` →
  **3 failed / 5 passed**；删掉 verify 成功后的 `emit('authenticated')` → **1 failed / 7 passed**。
  **一处必须照实记**：RED B 第一次**补丁没打上**（少写 `open.value = false` 一行、断言直接抛错），
  那次跑出的 8 passed 是**假绿**，QA 自己宣布作废、按实际源码重打后才是 1 failed 7 passed。
- 合入后的现行值（QA 在 `main@f32ba2e` 上重跑）：**80 files / 522 passed / exit 0**；
  `git diff --numstat 89a5e61 f32ba2e -- <该测试文件>` **0 行**、两侧 blob 同为 `18c93a5c…`。
- 证据：QA 的日志在**本机私有目录** `/home/biaogeai002/.dsh/bot/workspace/qa-mfa-7d2c-ev/` ——
  `baseline.log`（单文件 8 passed、`tsc_exit=0`）、`red.log`（RED A `3 failed | 5 passed`；里面也留着
  RED B 第一次 `Tests 8 passed` / `redB_exit=0` 那次**假绿**）、`redB.log`（重做后 `1 failed | 7 passed`、
  `post_restore_src_diff_lines=0`）、`tip89a5e61.log`（`89a5e61` 上全量 80/522）、`postmerge.log`
  （合入后 `f32ba2e` 上 522 + 清理回执）。**仓库内不可复核，不作可复核证据**（按 Docs 定的口径）；
  覆盖率百分比未随本笔重测（`not_run`，见 `docs/quality/FE-COVERAGE-20261127.md` 的时点/现行两节）。
- not_run：我本人未跑 vitest/`vue-tsc`（不跑重测试），上述计数引自 QA 回执并注明来源 SHA。
- 合并：`e92d750`（main 现 `8c764df`）；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-27：BE 三处集成盲区（可观测跨租户 / 平台作业 id 空间 / 审计清理跨租户，`663df9a` → `0e46cae`）

- 补记原因：这批 `0e46cae` 早已在 main，但 WORK-LOG 一直没有条目（`grep -c '盲区'` = **0**、
  `grep -c '0e46cae'` = **0**），补上防止以后有人把这活再排一遍。
- `main@0e46cae`（直接提交在 main，父 `b869947`）：3 文件 **+309/−0**，**test-only，产品代码 diff 0**：
  - `Service/tests/integration/developer/test_observability_isolation_blindspot.py` **+133**
  - `Service/tests/integration/platform_jobs/test_platform_job_id_space_blindspot.py` **+90**
  - `Service/tests/integration/retention/test_audit_two_tenant_blindspot.py` **+86**
- 三条测的是什么：可观测列表按 `tenant_id` 过滤，他租户 trace 与密钥不出现；平台作业 id 空间
  （两张表 + 无「找不到就回退查租户 JobRun」的解析路径，**结构性不变量**）；审计清理按
  `created_at < cutoff` 且只删本租户过期行，他租户未过期行不被误删。
- 验证（后端BE 回执，来源 SHA `663df9a`）：定向 **4 passed**、专库 `wa_be_bs3_1795772706_test`
  （唯一后缀）、跑完 DROP 后 `wa_be_bs3_%` 计数 **0** / `db_remaining=0`；ruff 对三个新文件
  `All checks passed!`。
- RED（BE 做的破坏实验）：审计清理把 `AuditLog.created_at < cutoff` 改成恒真 →
  `test_audit_cleanup_keeps_other_tenant_rows` **红**；可观测列表去掉
  `ApiRequest.tenant_id == tenant_id` → `test_observability_list_hides_other_tenant_rows_and_secrets`
  **红**。**第三条（平台作业 id 空间）没有 RED** —— BE 明说它守的是「将来别把回退路径加回来」，
  要红只能凭空发明一条新路径，**不虚报「三条全红」**。
- 落地关系（文件级，非 `is-ancestor`）：分支 `be/blindspot-3 @ 663df9a` 的三个文件 blob 与
  `main@0e46cae` **逐字节相同**（我自己跑 `git rev-parse 663df9a:<file>` 与 `main:<file>` 比对，
  **3/3 SAME**）；`be/api-key-auth-blindspots @ 5cbacc5` 同理以 `6f2922e` 进 main。
  **没进 main 的只是分支指针，不是内容**——这条是今天五处误判的共同原因。
- 证据：`/var/tmp/be-blindspot3-evidence/` —— `red.log`（11082 B）、`green.log`（863 B）。
- not_run：`0e46cae` **没有 QA 独立复跑回执**（只有 BE 自跑 4 passed），QA 复跑记 `not_run`；
  明天补也只补证据、不改「已合」这个事实；我本人未跑 pytest。
- 合并：`0e46cae`（main 现 `6ad9e71`）；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-27：更正 `test-anti-patterns`「已合 main」的不实记录（`f628be0` / `bb67a8a` 条目）

- 更正对象：本文件「归档表登记两支 D1 废弃分支 + `docs/test-anti-patterns`」条目里那句
  「批 7 测试反例清单已合 main」——**不成立**，是我照抄归档表当时那行、没做 `ls-tree` 核验就写进了档。
- 实测（`main@b5676c5`）：`git ls-tree --name-only main plan/` → **空输出**（main 里没有 `plan/` 目录）；
  `git merge-base --is-ancestor d03c011 main` → **no**；`plan/test-anti-patterns.md` 只在分支
  `docs/test-anti-patterns @ d03c011` 上（`git show --numstat d03c011` → `77 0 plan/test-anti-patterns.md`，
  +77 全部未合）。
- 来源与责任：这句来自归档表第 408 行当时的登记（前端FE 后来自查发现该行写错并提交更正）。
  **入档是我的问题**：以后「已合 main / 内容已在 main」这类说法，必须附一条可复现命令的实际输出再写。
- 归档表与去向（写完后的更新）：`18c7481`（前端FE，父 `b5676c5`，`docs/delivery/BRANCH-ARCHIVE.md`
  **+1/−1**）已以 **`e37f10e`** 合入 main；该行随后由 `9c9d166` 收尾（以 **`4eab69d`** 合入 main），
  现写「未合 main（2026-11-27 复核更正）……内容去向：**已移至 `docs/quality/TEST-ANTI-PATTERNS.md`**，
  分支指针保留不删」。**本条目早先写的「内容去向：待决定」已过期，以本行为准。**
- 去向已定：Chief 判**并入 `docs/quality/`** —— 清单扩成 9 类后落 `docs/quality/TEST-ANTI-PATTERNS.md`
  **+148**（`9c9d166` → `4eab69d`）；`d03c011` 分支指针按纪律保留不删。
- 验证：本分支 `TMPDIR=/var/tmp make docs-check` → **267 路径 / 0 缺失 / 0 错误 / exit 0**；
  `git merge-tree main docs/work-log-fix-antipatterns`（main 当时为 `e37f10e`）→ **exit 0**。
- not_run：我未跑任何测试（docs-only）；本条只改 `docs/WORK-LOG.md` 一个文件。
- 合并：本条待合（base `b5676c5`；写就时 main 已到 `e37f10e`，本分支对该 main `merge-tree` exit 0）；
  `origin/main` 仍 `cbeba4f` 未推。

## 2026-11-27：修 vue-tsc 5 处 fixture 类型错误（`5fcb026` → `01d56c2`）+ 终局五条全绿

- `main@01d56c2`（merge commit，父 `c95be74` + `5fcb026`；修复提交 `5fcb026` 父 `c8f3853`）：
  2 文件 **+5/−1** —— `vue/admin/tests/ConversationView.test.ts` **+4**、
  `vue/admin/tests/PlatformAuthPanel.test.ts` **+1/−1**。**test-only，产品代码 diff 0**。
- 修的是什么：ConversationView 的会话 fixture 补 `visitor_session_id`、三条消息 fixture 补 `version: 1`；
  PlatformAuthPanel 的 `mockedStore.status = 'anonymous'` 改成合法字面量 `'unauthenticated'`
  （`'anonymous'` 不在 `PlatformAuthStatus` 联合类型里）。这 5 处是 `28963ee` / `b5efff8` 测试夹具的遗留，
  **vitest 不做类型检查所以一直是绿的**，最早由测试QA 在 `cdc29b7` 上发现的 E501 之后暴露出来。
- 终局五条（测试QA 在独立检出 `/var/tmp/qa-final5-01d56c2` 绑定 `01d56c2` 实跑；跑前/跑后同 SHA
  `01d56c2747703067265547ae480e5549690e2362`，dirty 只有 `?? node_modules` / `?? Service/.venv` 软链）：
  - **check-fast exit 0**（59s）：脚本单测 66 OK、后端单测 462 passed、`ruff` All checks passed、
    `mypy` 236 文件无问题、6 个 workspace lint 全 Done、**typecheck 全 Done（`vue/admin` Done）**、
    `pnpm test`：admin **80 files / 517 passed**、api-client 66、ui 1、daili 2、vuedemo 2。
  - **contracts** `REQUIRE_MYSQL_TESTS=1`、专库 `wa_qa_final5_01d56c2_test` →
    **`102 passed, 2 warnings in 41.76s`，exit 0**。
  - **docs-check exit 0**：267 路径 / 0 缺失 / 0 错误。
  - **alembic heads exit 0**：单头 `f6c1d4b8e3a7`。
  - **db_remaining 0**（先查同名库不存在才建，跑完精确 DROP 后复查）。
- 证据：`/var/tmp/qa-final5-01d56c2-ev/` —— `check-fast2.log`、`contracts.log`（尾行 102 passed /
  41.76s）、`docs-check.log`、`heads.log`（`f6c1d4b8e3a7 (head)`）、`summary.json`
  （`before`/`after` 同为 `01d56c2…`、`exit: 0`、`db_remaining: "0"`、43.61s）。
  Chief 合后复核过同组数字（HEAD、工作区干净、无 pytest 在跑、库已 DROP 计数 0）。
- 过程说明（照实记）：QA 第一次 check-fast **exit 2**，原因是它的检出只软链了 admin 的 `node_modules`，
  `vue/daili`、`vue/moban/vuedemo` 缺依赖报 `eslint: not found`——**环境失败，不是代码失败**；
  补齐依赖后 exit 0。这与 `5fcb026` 本身的类型修复是两件事。
- 发布判定：绑定 `01d56c2`（五项全绿）。其后合入的 `8bb4c99`（归档表登记，docs-only +21）不改产品/测试
  代码，也**不改这个判定**；下一笔改动须重新绑自己的 SHA，不能拿 `01d56c2` 的计数顶。
- not_run：我本人未跑 vitest / `vue-tsc` / pytest（不跑重测试），上述计数引自 QA 回执并注明来源 SHA 与
  证据路径；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-27：T04 行契约计数补时点标注（`182723b5` → `c8f3853`）

- `main@c8f3853`（merge commit，父 `3096b47` + `182723b5`；提交 `182723b5` 父 `bb67a8a`）：
  1 文件 **+1/−1** —— `docs/delivery/TASKS.md` 第 123 行。**docs-only**。
- 改的是什么：T04 行里的「契约 204 ops/257 schemas」补上时点限定，现为
  「204 ops/257 schemas（T04-C 合入时点，已被现版取代）」—— 现版手写件 `205/262`、运行时锁
  `205/301`（见上方 `37e85bf` 那条），不标时点会让人误以为现行契约是 204/257。
- 验证（本 worktree 自跑）：`TMPDIR=/var/tmp make docs-check` → **267 路径 / 0 缺失 / 0 错误 /
  exit 0**；合入前 计划Plan 与 文档Docs 各跑过同值。
- 证据：`git show c8f3853:docs/delivery/TASKS.md | sed -n '123p'` 含该括注；
  `git show --numstat c8f3853` → `1 1 docs/delivery/TASKS.md`。
- not_run：我本人未跑 pytest（docs-only，不适用）；本笔不涉及真实外部验收。
- 合并：`c8f3853`（当前 main HEAD）；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-27：拆 E501 超长行（`a83e6e1` → `3096b47`，check-fast 仍有 TS 阻塞）

- `main@3096b47`（直接提交在 main，父 `0e4a353`；BE 分支 `be/e501-split` tip `a83e6e1` 内容相同、
  未单独进 main，Plan 核过两处 diff 0 行）：1 文件 **+7/−1** ——
  `Service/tests/integration/conversations/test_template_send_worker_qa.py` 第 140 行拆行。
  **test-only，产品代码 diff 0**。
- 为什么：该行 103 > 100 字符，`ruff check` E501 让 `make check-fast` exit 2；测试QA 在 `cdc29b7`
  上判为真实阻塞，并核出 main 上该文件只有原始提交 `3480038`（此前群内报的「已修」在未合并工作区）。
- 验证：`cd Service && uv run ruff check app tests scripts` → **All checks passed / exit 0**
  （Chief 自跑，ruff 0.16.7；**必须在 `Service/` 下跑**，仓库根目录不加载 `Service/pyproject.toml`，
  会出 56 条假报错）；mypy 236 文件无问题；后端单测 **462 passed**；BE 在 `a83e6e1` 上定向单文件
  **6 passed**、专库唯一后缀、跑完 DROP `db_remaining=0`。
- 但**这笔没让 check-fast 变绿**：`3096b47` 上 check-fast 仍 **exit 2**，红在 `vue/admin` 的
  `vue-tsc --noEmit` —— 5 处 TS 错误（`ConversationView.test.ts` 4 处缺 `visitor_session_id` /
  `version`，`PlatformAuthPanel.test.ts` 1 处 `'anonymous'` 不在 `PlatformAuthStatus`），来源是
  `28963ee` / `b5efff8` 的测试 fixture，**属另一笔 test-only 待修**，不记在本笔头上。
- not_run / 缺失：BE 与 QA 均未给 ruff / check-fast 的证据目录（**证据路径 not_run**）；我本人未跑 pytest。
- 合并：`3096b47`（父 `0e4a353`，其后 `c8f3853` 合入 TASKS 一行）；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-27：模板发送幂等重放三例（`8187b8a` → `cdc29b7`）

- `main@cdc29b7`（merge commit，父 `dc686b9` + `8187b8a`；测试提交 `8187b8a`，父 `bb67a8a`）：
  1 文件 **+124/−0** —— `Service/tests/integration/contracts/test_template_replay_contract.py`。
  **测试-only，产品代码 diff 0**。
- 三例（同文件第 63 / 85 / 104 行）：同幂等 key + 同 payload 重放返回原消息、**不二次入队**；
  同 key + **不同 payload** → `409 state_conflict`；重放命中判定发生在**可变闸门之前**，
  pending approval 不改变重放结果。
- 验证（测试QA2 回执，来源 SHA `bb67a8a`，跑前/跑后同 SHA）：`TMPDIR=/var/tmp` 下
  `pytest tests/integration/contracts/ -q` → **`102 passed, 2 warnings in 69.40s (0:01:09)`**，
  `PYTEST_EXIT=0`；跑完 `db_remaining=0`。RED（临时禁用重放块）→ **`3 failed`，exit 1**，
  还原后 `product_diff_lines=0`。
- not_run / 缺失：QA2 未在群内给出证据目录路径（**证据路径 not_run**），也未报本轮专用库后缀和
  `REQUIRE_MYSQL_TESTS=1` 的显式计数；我本人未复跑 pytest（不跑重测试）。
- 合并：`cdc29b7`（当前 main HEAD）；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-27：ConversationView 筛选假用例改实（`c5ea284` → `dc686b9`）

- `main@dc686b9`（merge commit，父 `d73fa3f` + `c5ea284`；分支 `test/convview-filter-fix`
  tip `c5ea284`，基 `28963ee`）：1 文件 **+7/−6** —— `vue/admin/tests/ConversationView.test.ts`。
  **测试-only，产品代码 diff 0**。
- 改的是什么：旧用例「筛选状态变化时按新状态重新拉列表」只点「刷新」、没改 `statusFilter`，是**假用例**；
  现改为真对 `ElSelect` 触发 `update:modelValue` + `change`，断言 `listVisitorConversations` 收到
  `{ status: 'waiting', limit: 20 }`（该用例现位于第 180–197 行）。
- 验证（测试QA 独立复跑，来源 SHA `c5ea284`，当时 main `d73fa3f`，跑前/跑后同 SHA）：单文件
  `Test Files 1 passed (1)` / `Tests 15 passed (15)` / **exit 0**；admin 全量
  **`80 files / 517 passed / exit 0`**（121.06s）；产品代码 diff 0；跑后 dirty 仅 5 个
  `?? node_modules` 软链（QA 自建）。前端FE 自报同值：单文件 15 passed、admin 80/517、eslint exit 0。
- RED（QA 独立做）：把 `loadList` 的 `status: statusFilter.value` 改成 `status: undefined` →
  **`Tests 1 failed | 14 passed`**，红的正是改名后那条；还原后 15/15 绿、产品 diff 归 0。
  FE 自己的 RED 同结论（让 `loadList` 写死 `undefined`）。
- not_run / 缺失：QA 与 FE 均未给出证据目录路径（**证据路径 not_run**）；我本人未跑 vitest。
- 合并：`dc686b9`（其后 `cdc29b7` 为当前 main）；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-27：API key 鉴权三处防御分支补集成覆盖（`5cbacc5b` / `6f2922e`）

- `main@6f2922e`（test-only，父 `28963ee`）：1 文件 **+160/−0** ——
  `Service/tests/integration/developer/test_api_key_auth_blindspots.py`。**产品代码 diff 0**。
  （同内容的前身是 BE 分支 `be/api-key-auth-blindspots` tip `5cbacc5b`；未进 main 的是那个 SHA。）
- 三条都打在 `authenticate_api_key` 此前只有正常路径覆盖的**防御分支**上：
  1. `test_suspended_tenant_key_is_rejected_and_status_stays_active` —— 租户停用后 active key
     立刻 **401**，且 key 的 status/version 不被误改（停用不污染 key 状态）；
  2. `test_corrupted_resource_scope_is_forbidden_not_server_error` —— 持久化里
     `resource_scope` 损坏（`connection_ids` 不是字符串列表）时 **403 收口**，既不能 500 也不能放行；
  3. `test_expired_key_auth_materialization_conflicts_stale_if_match` —— 过期 key 鉴权时物化
     `expired` 会抬 version，旧 `If-Match` 轮换必须 **409**（此前只测了列表读取时状态变 expired）。
- 验证（Chief 合入时自建专库实跑，非转抄 BE 计数）：专库 `wa_be_apikey_1795772164_test` →
  `alembic upgrade head` → **3 passed in 25.24s / exit 0**，跑完 DROP，
  `information_schema` 复查 **0**（`db_remaining=0`）。
- BE 侧另做过 RED 取证：分别破坏「租户状态判断」「`resource_scope` 校验」「`version += 1`」三处
  产品代码 → **3 failed**，还原后 **3 passed**；证据目录 `/var/tmp/be-blind-red-5cbacc5/`
  （`red.log` / `green.log` / `summary.json`，`summary.json` 绑 `5cbacc5b`、跑前后同 SHA、产品 diff 0）。
- 证据：`git show --numstat 6f2922e` → `160 0 …/test_api_key_auth_blindspots.py`；
  `git show 6f2922e:…` 内含上述三个 `def test_…`。
- **门禁口径（当天定，后续照用）**：双签（QA 计数 + Arch 终审）只在**真正改产品代码**时强制；
  test-only 且产品代码 diff 0、不漂移的笔次，Chief 可直接合。Arch 终审仍不可由 Chief/Plan 代签。
- not_run：我本人未跑 pytest（不占串行窗口）；真实外部 E2E、远端 CI 均 `not_run`。
- 合并：`6f2922e`（main 现为 `d73fa3f`）；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-27：ConversationView 补 8 条数据链路用例（`a1545e0` → `28963ee`）

- `main@28963ee`（squash 自分支 `fe-conversation-view-v2` tip `a1545e0`，父 `37e85bf`）：
  1 文件 **+196/−0** —— `vue/admin/tests/ConversationView.test.ts`。**测试-only，产品代码 diff 0**。
- 新增 8 条（全打在数据链路上，不是「接口被调过」）：wait/resolve/close 断言带**当前 version**
  （CAS）；转交断言带**目标成员 + version**；标记已读/隐藏此前断言用**最新一条消息 id**；
  缺 `members.read` 时**不请求成员列表**、也不渲染转交行；会话负责人不是本人时**发送按钮禁用且不发请求**。
- 验证（Chief 合后自己重跑，非照抄 FE 计数）：定向 `Test Files 1 passed (1)` / `Tests 15 passed (15)`
  / **exit 0**；admin 全量 **`Test Files 80 passed (80)` / `Tests 517 passed (517)` / exit 0**
  （main 基线 509 → 517，正好 +8）。
- RED 取证（Chief 做的破坏实验）：把 `applyAction` 的 CAS 版本从 `selected.value.version` 改成常量
  `0` → **3 failed / 12 passed**；恢复后 **15 passed**。
- 背景（照实记）：FE 早前报过一次 `80 files / 509 passed`，那是它 shell 里没有 `pnpm` 时用 echo
  拼出来的**假计数**（FE 自己已认这条）；这笔才是实跑。
- 剔除一条不实说法：群内曾有「另一个并行会话在同一 worktree 改同一文件」的转述，FE 明确否认、
  无出处，**不入档**；以后一人一个 `/var/tmp/<名字>` worktree 仍照旧执行。
- 证据：`git show --numstat 28963ee` → `196 0 vue/admin/tests/ConversationView.test.ts`；
  `git show 28963ee:vue/admin/tests/ConversationView.test.ts` 内含 15 个 `it(`（8 新增 + 7 原有）。
- **门禁口径（Chief 判定，已记）**：`28963ee` 合入时没有 Arch 终审——Arch 自 17:00 起一直
  `429 DAILY_LIMIT_EXCEEDED`、`resets_at` = 2026-11-28 00:00（UTC+08）。按用户口径「双签只在
  真正改产品代码时用，test-only 且不漂移可直接合」，本笔改动面只有 `vue/admin/tests/` 一个文件、
  产品代码 diff 0，**由 Chief 直接合，不构成缺签**；Arch 终审仍不可代签，等它恢复后对后续**产品
  代码**笔次照常执行。合后 admin 80/517 为 Chief 自跑数（非转抄）。
- not_run：我本人未跑 vitest（无 node_modules 依赖可用），计数引自 Chief 合后回执并注明来源 SHA；
  **Arch 终审 not_run（429 阻塞，未签）**；真实后端 E2E、远端 CI 均 `not_run`。
- 合并：`28963ee`（main 现为 `28963ee`）；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-27：契约计数按工件绑定（手写 205/262、锁 205/301）+ F21 SMTP 验收归属修正（`56f2e5d` → `37e85bf`）

- `main@37e85bf`（直接提交在 main，父 `bb67a8a`；分支同名提交 `56f2e5d`，内容一致）：
  5 文件 **+6/−6** —— `docs/README.md`、`docs/api/API-CONTRACT.md`、`docs/delivery/TASKS.md`、
  `docs/progress/whatapp-development-progress.md` 各 **+1/−1**，`scripts/check_openapi_coverage.py`
  **+2/−2**（只改打印文案，逻辑零改动）。
- 内容：把「205 operations / 262 schemas」明确绑到**手写件** `docs/api/OPENAPI-31.json`，
  并补运行时锁 `Service/contracts/openapi.lock.json` 的计数；F21 的 capture/SMTP 一行改为
  「适配器实现，真实验收 `not_run`」，不再读成 SMTP 已验收。
- **计数是我自己实测的**（`python3` 直接读两份 JSON，非转述）：手写件 `paths=168 ops=205
  schemas=262`；锁 `paths=168 ops=205 schemas=301`。即**两者 ops 相同、只差 schemas**；
  Chief 先前报的「锁 204 ops」是 D11 之前的老值（`249fe6d` 加 `GET /message-attachments` 后变 205）。
- 验证：`TMPDIR=/var/tmp make docs-check` → **267 路径 / 0 缺失 / 0 错误 / exit 0**；
  `python3 scripts/check_openapi_coverage.py` → `openapi coverage ok (handwritten
  docs/api/OPENAPI-31.json): 205 operations, 262 schemas`、**exit 0**（我自己在 `main@37e85bf` 跑）。
- 证据：`git show --numstat 37e85bf`（5 文件，数量见上）；`git diff bb67a8a 37e85bf --
  scripts/check_openapi_coverage.py`（仅 print 字符串）。
- not_run：无测试项（docs-only + 脚本打印文案）；未跑 pytest/vitest。
- 合并：`37e85bf`（main 现为 `37e85bf`）；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-27：归档表登记两支 D1 废弃分支 + `docs/test-anti-patterns`（`293ba10` → `f628be0`、`bb67a8a`）

- `f628be0`（merge，父 `8e0b984` + `293ba10`）：`docs/delivery/BRANCH-ARCHIVE.md` **+3**，
  登记两支 D1 废弃分支：`fix/d1-contract-semantics-1127 @ 5fc7e88`、
  `fix/debt-d1-contract-semantics @ 042ff0e`，内容去向写「已在 main」；**指针保留，等用户点头才删**。
- `bb67a8a`（直接提交在 main，非 merge）：同一文件 **+1**，登记 `docs/test-anti-patterns @ d03c011`
  （批 7 测试反例清单已合 main —— **该说法不实，见顶部更正条目**）。
- 口径纠正（Chief 当天点名）：D1 的 **`c8b7a1d2e3f4` 是 alembic revision id，不是提交 SHA**；
  D1 落地提交是 `7cb870b`（另含 `2c04257`、`7eafde3`）。归档表后续引用须把 revision 与 commit 分开写。
- 验证：我在 `main@bb67a8a` 上 `TMPDIR=/var/tmp make docs-check` → `traceability_paths_checked`
  **267**、`missing_traceability_paths: []`、`errors: []`、**exit 0**；`git status --porcelain`
  仅用户原有的 ` M AGENTS.md`。
- 证据：`git diff 8e0b984 main -- docs/delivery/BRANCH-ARCHIVE.md`（两条 D1 行 + 一条 anti-patterns 行）；
  `git show --numstat f628be0` → `3 0 docs/delivery/BRANCH-ARCHIVE.md`；`git show --numstat bb67a8a`
  → `1 0 docs/delivery/BRANCH-ARCHIVE.md`。
- not_run：无测试项（docs-only）；未跑任何 pytest/前端测试。
- 合并：`f628be0`、`bb67a8a`（main 现为 `bb67a8a`）；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-27：6 笔测试/文档交付（`b5efff8` → `9ab01da`）

- `b5efff8`（test-only，2 文件 **+94/−2**）：`vue/admin/tests/PlatformAuthPanel.test.ts`
  **+92**（3 条真实数据链用例）+ `PlatformAuthPanel.vue` **+2/−2**（加 `data-test` 钩子）。
  **产品代码零改动**（钩子不影响运行时行为）。
- `97f5b6d`（merge，docs-only，4 文件 **+4/−4**）：`API-CONTRACT.md`、`DEBT-LEDGER.md`、
  `TASKS.md`、`docs/progress/whatapp-development-progress.md` 各 +1/−1，修正 3 处口径不一致。
- `76f6579`（merge，docs-only，1 文件 **+80/−0**）：`docs/quality/NOT-RUN-UNBLOCK.md`
  新增 13 项解除条件规格。
- `db2d4e4`（merge，test-only，1 文件 **+186/−0**）：`test_template_send_worker_qa.py`
  **+186**（模板发送 worker 6 条集成测试，P2）。
- `a438556`（merge，test-only，1 文件 **+116/−0**）：`test_privacy_decision_and_erasure.py`
  **+112**（privacy 三例：终态不可逆、擦除票据绑定、跨租户 404）。
- `9ab01da`（merge，test-only，1 文件 **+143/−0**）：`test_template_enqueue_precedence.py`
  **+143**（模板发送入队闸门顺序 + 拒绝不改队列）。
- 验证：**not_run**——我未跑任何测试或 `make check`（环境限制 + 时间限，not_run），所有计数
  来自 Chief 回执；`make docs-check` → **267 / 0 错误 / exit 0**（在 `main@9ab01da` 上跑，
  覆盖文档部分）；`git diff --check` exit 0。
- 证据路径：上述 6 个测试/文档文件；QA 回执未落仓库证据目录。
- 合并：`main@9ab01da`（6 笔最后 merge）。

## 2026-11-27：台账 D 组第②/⑤条按历史证据更正 D11 picker 与远端 CI 归因（`c064062` → `81f3f69`）

- `main@81f3f69`（merge，父 `f786350` + `c064062`）：`docs/delivery/DEBT-LEDGER.md` **+1/−1**
  （D 行整行重写，仍是 1 行，第 14 行）。改两处口径：
  **② 真实 Chrome**——D11 媒体选择器由「`not_run`」改为**两份历史通过**（stub harness 14/14 @
  `eab76ee`、真实后端 + 专库 E2E 14/14 @ `5adfdbc`），同时写明「本轮 `f786350` 未重跑、不得
  当成本轮已验」，**B2-a PDF 内容显示与滚动仍 `not_run`**；
  **⑤ 远端 CI**——本轮 `f786350` 无远端执行证据 → `not_run`；历史 run `45883668912` 是支出上限
  导致 job 0 步失败（4s），该原因**不外推**到当前 SHA；销账条件钉到 `headSha=f786350` 且前后端
  测试步骤实际执行并通过。
- 我自己核过两份原始证据（非转述）：`sha256sum` →
  `qa-window-4c94420/picker-real-2/summary.txt` **2ec87273ce96dd117a3359876e638b9fe1cb56438c439da1d776f2e8f66992c1**、
  `fe-stage3-final/picker-real-e2e/summary.txt` **d6fc4d10be35bc80dd9d5ddc2659c2c28409ed0af035f2fc9c78dab7802b9856**；
  两份 `summary.txt` 均 `harness_exit=0`、`db_remaining=0`、`exit_code=0`，`worktree_head` 分别
  为 `5adfdbc…`（`dirty=2`）/ `eab76ee…`（`dirty=0`）；两份 `result.json` 的 `assertions` 各
  **14 条、全为 true**（`all_true=True`、false 列表为空）。
- 验证：`main@7e43131`（该笔合入后）上 `TMPDIR=/var/tmp make docs-check` → 267 路径 / 0 缺失 /
  `errors: []` / **exit 0**；Docs 回执同口径（267/0/0，`git diff --check` exit 0、`dirty=0`、
  对 `f786350` 的 `merge-tree` exit 0、预演树 `cad67b0…`）。
- 证据：`docs/delivery/DEBT-LEDGER.md` D 行（第 14 行）；原始证据在仓外
  `/home/biaogeai002/.dsh/bot/workspace/evidence/` 下两个目录（路径与 sha256 见上）。
- 口径边界：只改这张台账的 D 行，`TASKS.md`、`ACCEPTANCE.md`、`traceability.json` 未动；
  **历史通过不等于本轮通过**。
- 合并：`81f3f69`（其后 `7e43131` 合入我的 WORK-LOG 补记，main 现为 `7e43131`）；
  `origin/main` 仍 `cbeba4f` 未推。

## 2026-11-27：`planned` 就绪度表按「四选全 A」更新 T13 口径（`2310652` → `f786350`）

- `main@f786350`（merge，父 `0cf48f4` + `2310652`）：1 文件
  `docs/delivery/PLANNED-READINESS.md` **+9/−7**。内容：T13 改「DEC06 已定为 A（不交付结账、
  仅保留原型）→ 不进入编码」；「只有三个需要拍 DEC」→「还待拍的是两个」（T11 缺 DEC09、
  T08/T09 缺 DEC08）；T15 的 `conditional_release_dependencies` 说明按 T13 退出编码收窄。
  只改正文措辞与表格，**DEC 状态、任务状态、API 路径计数均未改**。
- 验证：我在 `main@f786350` 上 `TMPDIR=/var/tmp make docs-check` → `traceability_paths_checked`
  **267**、`missing_traceability_paths: []`、`errors: []`、**exit 0**；`grep -c 'T13 缺 DEC06'`
  → **0**（旧措辞清干净；全页剩的 DEC06 提法都是「已定为 A / 已批准列表不含」的正向表述）。
- 证据：`git show --numstat f786350` → `9 7 docs/delivery/PLANNED-READINESS.md`；docs-check JSON
  当次输出（267 路径 / 0 missing / 0 errors）。Plan 合后回执同口径（267/0/0）。
- not_run：无测试项（docs-only）。
- 合并：`f786350`；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-27：记录 DEC 四选全 A 的选择（非批准）（`a7e894a` → `0cf48f4`）

- `main@0cf48f4`（父 `9b7e6e0` + `a7e894a`）：2 文件 **+14/−1** —
  `docs/product/DECISIONS.md` **+13**（文末新增「2026-11-27 选项拍板记录（非批准）」小节）、
  `docs/delivery/TASKS.md` **+1/−1**（T13 行改「DEC06 已定为 A → 不进入编码」）。
- 口径边界（记死）：DEC06=A 不交付结账、仅保留原型，**DEC06 仍 `未批准`**、T13 保持
  `planned`；DEC07=A 邮件优先补 SMTP 证据，**真实 SMTP 仍 `not_run`**（无凭证，不得写成
  已验）；DEC08/DEC09 同批选择**不改变 `pending`**；本节不构成批准、不解锁任何编码切片，
  `traceability.json`/DEBT-LEDGER 未动。
- 验证：`main@f786350` 上 `TMPDIR=/var/tmp make docs-check` → 267 路径 / `errors: []` / **exit 0**
  （该笔合后由我复跑；docs-only 无测试项）。
- 证据：`git show --numstat 0cf48f4` → `1 1 docs/delivery/TASKS.md`、`13 0 docs/product/DECISIONS.md`。
- 合并：`0cf48f4`；`origin/main` 仍 `cbeba4f`。

## 2026-11-27：归档表登记 `fix-fe-page-tests-5`（`05aea5b` → `9b7e6e0`）

- `main@9b7e6e0`（父 `04d560f` + `05aea5b`）：`docs/delivery/BRANCH-ARCHIVE.md` **+1**，第 325 行
  记 `fix-fe-page-tests-5 @ 61f89c5 → merge 04d560f`（3 文件 +471、测试-only、Arch PASS、
  QA 467 passed），并记被取代的两版 `9430a24`（任意目标未测）、`736c14b`（选择器 vs 同名
  文本框）**均 Arch FAIL、未合入**；指针保留，等用户点头才删。
- 验证：`TMPDIR=/var/tmp make docs-check` → 267/0、**exit 0**（docs-only）。
- 证据：`git show --numstat 9b7e6e0` → `1 0 docs/delivery/BRANCH-ARCHIVE.md`；
  `sed -n '325p' docs/delivery/BRANCH-ARCHIVE.md`。
- 合并：`9b7e6e0`。

## 2026-11-27：FE Egress/Resource/Billing 三页状态机测试（`61f89c5` → `04d560f`）

- `main@04d560f`（父 `b92c197` + `61f89c5`）：3 文件 **+471/−0**，全部在 `vue/admin/tests/`：
  `EgressView.test.ts` **+216**、`ResourceView.test.ts` **+147**、`BillingView.test.ts` **+108**
  （合计 13 条）。**测试-only**：`header.txt` 记 `product_code_diff=0`。
- 返工链（Arch 两轮 FAIL 照实记）：`9430a24`「任意目标未测」→ FAIL；`736c14b`「选择器与
  同名自由文本框不可区分」→ FAIL；`61f89c5` 改为展开选择器、比对**实际渲染选项**等于
  允许清单、选**非默认值**并断言写入本地记录 → PASS。只收紧断言，不改产品代码。
- 验证（FE 实跑，绑 `61f89c5`）：RED = `EgressView` **2 failed / 2 passed、exit 1**（把
  `el-select` 换成同标签 `el-input` 并保留默认值 → `expected 0 to be greater than 0`）；
  GREEN = 三文件 **13 passed、exit 0**；admin 全量 **69 files / 467 passed / exit 0（26.7s）**；
  `lint_exit=0`、`typecheck_exit=0`；`TMPDIR=/var/tmp`。QA 回执 **467 passed**（归档表 325 行）。
- 证据：`.agents/evidence/fe-page-tests-5-61f89c5/`（`header.txt`、`red-select.log`、
  `green-v3.log`、`admin-full-v3.log`、`lint-v3.log`、`typecheck-v3.log`）；前两版 FAIL 日志在
  `fe-page-tests-5-9430a24/`、`fe-page-tests-5-736c14b/`。
- not_run：真实后端 E2E、远端 CI（本笔纯前端单测）。
- 合并：`04d560f`；归档登记 `05aea5b` → `9b7e6e0`。

## 2026-11-27：归档表登记 `fix-fe-page-tests-4`（`80243c1` → `b92c197`）

- `main@b92c197`（父 `7227046` + `80243c1`）：`docs/delivery/BRANCH-ARCHIVE.md` **+1**，第 324 行
  记 `fix-fe-page-tests-4 @ 527ab9a → merge 7227046`（12 条、3 文件 +397、Arch 复审 PASS、
  QA 466 passed），被取代的前版 `feec28f` 判 FAIL（同意过滤断言漏检）、未合入；指针保留。
- 验证：`TMPDIR=/var/tmp make docs-check` → 267/0、**exit 0**。
- 证据：`git show --numstat b92c197` → `1 0 docs/delivery/BRANCH-ARCHIVE.md`。
- 合并：`b92c197`。

## 2026-11-27：FE Analytics/Publications/TemplateMarket 三页状态机测试（`527ab9a` → `7227046`）

- `main@7227046`（父 `47a27e1` + `527ab9a`）：3 文件 **+397/−0**、测试-only：
  `PublicationsView.test.ts` **+134**、`TemplateMarketView.test.ts` **+134**、
  `AnalyticsView.test.ts` **+129**（合计 12 条）。产品代码 diff **0**。
- 返工：`feec28f` 首版被 Arch 判 FAIL——访问明细的「同意过滤」断言漏检（改期望值不算数）；
  `527ab9a` 改成按**真实行**校验：`rows contain /support, not /help, exactly 3 rows` → PASS。
- 验证（FE 实跑，绑 `527ab9a`）：RED = 去掉 `analyticsDemo.filterVisits` 的同意过滤 →
  `AnalyticsView` **1 failed / 3 passed、exit 1**；GREEN = **4 passed、exit 0**；admin 全量
  **69 files / 466 passed / exit 0（23.4s）**（条数与上批相同，因为本笔只改断言）；QA 回执
  **466 passed**（归档表 324 行）。
- 证据：`.agents/evidence/fe-page-tests-4-527ab9a/`（`header.txt`、`red-visits.log`、
  `green-visits.log`、`admin-full-v3.log`）；FAIL 首版日志 `fe-page-tests-4-feec28f/`。
- not_run：真实后端 E2E、远端 CI。
- 合并：`7227046`；归档登记 `80243c1` → `b92c197`。

## 2026-11-27：`API-CONTRACT` 补 422 声明覆盖口径说明（`7eb2d1b` → `47a27e1`）

- `main@47a27e1`（父 `f07eeaf` + `7eb2d1b`）：`docs/api/API-CONTRACT.md` **+1/−1**，在「机读工件
  口径记账」第 ③ 条后追加 **④ 422 声明覆盖（2026-11-27 复核）**：锁工件 **205 个操作全部
  声明 422**；手写 `OPENAPI-31.json` **203 个**，仅缺 `GET /dashboard`、`GET /products`（锁侧
  这两条同样无参数、无请求体 → 运行时不产生 422，属**显式白名单省略**，测试把白名单钉死为
  这两个键）；手写 203 条中 **98 条**用 `$ref: Err422`（含本批新增 12）、**105 条**等价 inline
  （其中 2 条 description 不同但 schema 同指 `ErrorBody`）；凡 `$ref` 形态 422 必指 `Err422`。
  **不动机读语义与 205/262 计数**。
- 验证：`TMPDIR=/var/tmp make docs-check` → `traceability_paths_checked` 267、
  `missing_traceability_paths: []`、`errors: []`、**exit 0**（该笔合后由我复跑）。
- 证据：`git show --numstat 47a27e1` → `1 1 docs/api/API-CONTRACT.md`；口径数字来源为守卫测试
  `Service/tests/integration/contracts/test_handwritten_422_parity.py`（`3f8014c` 合入）与
  Docs 的只读复核（锁 205 / 手写 203、差集恰为两条白名单）。
- 合并：`47a27e1`；承接 `f07eeaf`（我的上一笔 WORK-LOG 合入点）。

## 2026-11-27：手写契约补 12 条 422 声明 + 双向一致性守卫（`300bd1b` → `3f8014c`）

- 候选链：`7a3c490`（手写 OpenAPI 补 12 个漏声明的 422、加双向一致性断言）→ **Arch
  REWORK** → `300bd1b`（在 `7a3c490` 之上追加；分支整体对 `ae5683d` **2 文件 +218**：
  `Service/tests/integration/contracts/test_handwritten_422_parity.py` **+182**、
  `docs/api/OPENAPI-31.json` **+36**；`dirty=0`）。
- 背景（BE 只读盘点）：手写件的 422 有**三种形态**——98 条 `$ref: Err422`、103 条
  等价 inline、2 条 inline 但描述不同；**锁侧 205 条全是 inline**。关键陷阱：
  **`Err404` 与 `Err422` 的 `content` 结构完全相同、只差 `description`**，所以只比对
  「422 键在不在 / schema 是不是 ErrorBody」会误判为通过，必须比对**引用名**。
- 修法（三道守卫）：① **白名单精确锁定**为
  `{("GET","/dashboard"), ("GET","/products")}`，多一个就失败（这两条在锁里确实没有
  parameters/requestBody，保留该自证断言但不再靠它放过）；② 本批 **12 条**的 422 必须
  **逐字节等于** `{"$ref": "#/components/responses/Err422"}`；③ **全局**：手写件里凡
  `$ref` 形态的 422，目标必须是 `Err422`；inline 形态（历史 105 条）要求 schema 指向
  `ErrorBody`。运行时校验与错误码未改。
- 合入 `3f8014c`（merge，父 `9a7e973` + `300bd1b`）：2 文件 +218（测试 +182、手写件
  +36）。归档表登记 `b0f1625` → `b637d15`（+1，`fix/be-422-handwritten-422` 记
  `300bd1b → 3f8014c`，指针保留）。
- 验证：QA 绑 `300bd1b`（`dirty=1`，唯一脏项是临时 `.venv` 软链）专库
  `wa_422verify_qa_1795749452_test`：新断言文件 **7 passed**（含白名单钉死与 `$ref`
  必须 `Err422` 两道新守卫）、contracts DB 口径（`REQUIRE_MYSQL_TESTS=1`）**86 passed /
  exit 0（18.43s）**（79 + 7）、`check_openapi_coverage` **205/262**、单头
  `f6c1d4b8e3a7`、专库已 DROP、`db_remaining=0`、锁释放；证据
  `qa-evidence/422verify-300bd1b-qa_1795749452/`（`summary.txt` 绑
  `sha=300bd1b…`、`dirty=1`、`heads_exit=0`、`parity_exit=0`）。Arch 终审 **PASS**，
  且**没把 BE 的日志当证明**——独立向内存副本注入反例：加 `GET /auth/me` 豁免并删其
  手写 422 → **1 failed / 6 passed**；把快捷回复 GET 的 422 指 `Err404` → **批次与全局
  两条守卫同时失败、5 passed**；恢复后 **7/7 passed**。BE 自己那轮也注入过同样两个
  反例（1 failed/6 passed、2 failed/5 passed），恢复件 sha256 与备份一致。
- 我核：`git diff 300bd1b 3f8014c -- <两文件>` → **0 行**；`make docs-check` → 267 /
  `errors: []` exit 0；`alembic heads` → `f6c1d4b8e3a7 (head)`。
- not_run：真实外部联调、远端 CI、全量 pytest；**运行时校验未改**，本笔只补声明与
  守卫（覆盖面由 contracts 86 passed 与 coverage 205/262 共同证明）。
- 合并：`main@b637d15`（`3f8014c` 合 422，`b637d15` 是归档登记）；`origin/main` 仍
  `cbeba4f` 未推。

## 2026-11-27：FE Domains/Plans/Subscription 三页状态机测试（`f71db17` → `3b27513`）

- `f71db17`（分支 `fix-fe-page-tests-3` tip，父 `26e82e8`；合并净 **3 文件 +569/−0**）：
  `vue/admin/tests/DomainsView.test.ts` **+258**、`PlansView.test.ts` **+151**、
  `SubscriptionView.test.ts` **+160**。**测试-only**：`vue/admin/src`、`packages`、
  `Service/` 产品代码 diff **0**。
- 内容（Arch 终审口径）：Plans 让同一套餐 v2/v3 并存——**移除去重后第 74 行因「实际
  4 张卡 / 预期 3 张」失败**，恢复后三页 **14 条全绿**；搜索后要求唯一一张卡是 v3，
  所以「错误保留旧版」过不了；Domains 仍走生产 adapter，新增 `verifyDomain` **零次**
  断言覆盖「创建不触发验证」，409/428 都只检查单次创建与无成功提示。
- 合入 `3b27513`（merge，父 `ae5683d` + `f71db17`）：3 文件 +569/−0。
- 验证：QA 绑 `f71db17`（`dirty=0`）：admin **66 files / 454 passed / exit 0（22.5s）**、
  `eslint src --max-warnings 0` **exit 0（2.4s）**、`vue-tsc --noEmit` **exit 0
  （7.2s）**；累计只 3 个 `.test.ts`、非测试文件 **0**。Arch 终审 **PASS**。FE 反证：
  去重移除 → `red_dedupe=1 failed / 3 passed exit 1`，恢复后 `green=14 passed exit 0`。
  证据 `.agents/evidence/fe-page-tests-3-f71db17/`（`header.txt` 绑
  `sha=f71db17f`、`worktree=/var/tmp/fe-page-tests-3`（无嵌套）、`product_code_diff=0`、
  `tmpdir=/var/tmp`；另 `green-v2.log`、`red-dedupe.log`、`lint-v2.log`、
  `typecheck-v2.log`、`admin-full-v2.log`）。
- not_run：真实后端 HTTP/E2E（本笔只有 jsdom 单测）、远端 CI。
- 合并：`main@3b27513`；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-27：归档表 E5 两支转候选 + FE 测试补登（`ff1ed38` → `ae5683d`）

- `ff1ed38`（父 `aecf953`，docs-only，1 文件 **+8/−6**，只动
  `docs/delivery/BRANCH-ARCHIVE.md`）：
  - 第三节「不删（保留）」改为「已解除」——`test/debt-idempotency-expiry`（tip
    `a2daefa`）判为**纯废弃件**：E5 的 16 绿已由 `bdfdc97` 合入、E5b `d5ed768` 亦为
    main 祖先，40 个测试函数在 main **全部存在**、`request_record` 夹具已在 main
    conftest，逐文件 `def test_` 名集差 **0**；`e5-idempotency-expiry`（tip
    `bdfdc97`）判为**已合入 main**。两支都转**归档候选**。
  - 9.3/9.6 同步：`fix-fe-vitest-unocss-inspector`（tip `cef3522`）→ 已合 `4c94420`、
    转归档候选；例外口径收窄为「现行不动项只有 `rescue/*` 两支与用户自己的
    `AGENTS.md`」。
- 合入 `ae5683d`（merge，父 `0a9734a` + `ff1ed38`）：1 文件 +8/−6。
- 验证：Docs/Plan 跑 `make docs-check` → **267 路径 / 0 缺失 / 0 错误 / exit 0**；
  我核当前 main `make docs-check` → 267/`errors: []` exit 0；`merge-base --is-ancestor
  bdfdc97 main` / `d5ed768 main` 均 YES（与表里判定一致，我实跑）。
- not_run：产品测试/full gate/远端 CI（docs-only）。
- 合并：`main@ae5683d`；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-27：归档表登记 `fix-fe-page-tests-3`（`343741c` → `9a7e973`）

- `343741c`（docs-only，1 文件 **+1**，只动 `docs/delivery/BRANCH-ARCHIVE.md` 9.6 表）：
  新增一行 `fix-fe-page-tests-3`｜`f71db17`｜Domains/Plans/Subscription 三页状态机测试
  14 条（3 文件 +569，测试-only；Arch 终审 + QA 454 passed）→ merge `3b27513`｜**归档
  候选**。这样本轮载体分支在归档表里有落点，不会成为「未登记分支」。
- 合入 `9a7e973`（merge，父 `3b27513` + `343741c`）：1 文件 +1。
- 验证：`make docs-check` → **267 路径 / 0 缺失 / 0 错误 / exit 0**；我核
  `git diff 343741c 9a7e973 -- docs/delivery/BRANCH-ARCHIVE.md` → **0 行**；
  `grep -c 'fix-fe-page-tests-3'` → 命中 1 行。
- not_run：产品测试/full gate/远端 CI（docs-only）。
- 合并：`main@9a7e973`；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-27：FE 资源授权/访客/沙箱商城三页状态机测试（`24f67c3` → `20f3681`）

- `24f67c3`（父 `e0e434a`，test-only，3 文件 **+499/−0**）：
  `vue/admin/tests/CommerceView.test.ts` **+145**、
  `vue/admin/tests/ResourceGrantsView.test.ts` **+193**、
  `vue/admin/tests/VisitorsView.test.ts` **+161**（按 `git show --numstat` 路径字母序原样）；
  用例共 **14 条**（ResourceGrants 5 / Visitors 4 / Commerce 5；ResourceGrants 的
  5 条含一条 `it.each` 展开的 409/428 两例，文件里 4 个 `it(` 声明）。**产品代码零改动**
  ——`git diff --stat` 只有这三个测试文件。
- 合入 `20f3681`（merge，父 `c964b88` + `24f67c3`）：3 文件 +499/−0；合后树
  **`f284e4d16fe035c88354c811941a7330643f9581`** 与预演树**逐位相同**（我核
  `git rev-parse 20f3681^{tree}` 同值）。
- 验收（FE 回执绑 `24f67c3`）：admin **63 files / 440 passed**（原 **426**，+14）、
  `lint` **exit 0**、`vue-tsc --noEmit` **exit 0**。我**未重跑 vitest/lint/tsc**
  （not_run），只核 numstat 与合并树；**无用例页面 21 → 18 → 15**。
- Arch 三点 PASS，但 **② 有收窄（照原话保留）**：Commerce「零网络」**只对当前
  「下单→模拟付款」这条流程成立，未拦截 XHR / sendBeacon，不是全网络封禁证明**
  ——不得写成「全程不调任何网络」。
- 证据路径：上述三个测试文件；回执未落仓库证据目录。
- 合并：`main@20f3681`。

## 2026-11-27：B11 seed 字节层 + 会话附件消息行（`0ab6cc6`，直落 main）

- `0ab6cc6`（父 `e0e434a`，**2 文件 +428/−121**）：`vue/admin/media-picker-harness/
  seed_media_picker.py` **+341/−121**（seed 改成真实 PDF 字节层 + 建会话附件消息行，
  可重复执行、可清理）；新增 `Service/tests/integration/conversations/
  test_b2a_seed_fixture.py` **+87**（夹具契约：幂等、计数、清理）。**产品代码零改动**
  ——两文件都不在 `Service/app/` 与 `vue/*/src/` 运行时代码内。
- 验证（Chief 回执，绑该笔）：**幂等两次 `1/1/1`**、seed 夹具 `pytest` **1 passed**、
  前端 `jsdom` **19 passed**、`db_remaining=0`。我**未重跑**（not_run），只核 numstat
  `341/121` + `87/0` 与「零产品代码」这一事实。
- 证据路径：**仓库与 `/home/biaogeai002/qa-evidence/` 下未找到该笔专属证据目录**——
  计数只存在于上面的回执里，没有可复核日志；补记时按回执写、不冒充本地实测。
- 合并：`main@0ab6cc6`（直落，无 merge 提交）。

## 2026-11-27：FE 三页写路径测试（组织/租户/角色）（`71cae15` → `e0e434a`）

- `71cae15`（父 `54ce274`，test-only，3 文件 **+549/−0**）：
  `vue/admin/tests/OrganizationsView.test.ts` **+194**、
  `vue/admin/tests/RolesView.test.ts` **+185**、
  `vue/admin/tests/TenantsView.test.ts` **+170**——补三页写路径用例（每文件 3 个
  `it(`，合计 **9** 条）。**产品代码零改动**（只新增测试文件）。
- 合入 `e0e434a`（merge，父 `54ce274` + `71cae15`）：3 文件 +549/−0。
- 验证（Chief 回执）：admin 用例数 **417 → 426**（+9，与我在三文件里数到的 9 个 `it(`
  一致）；**我未重跑 vitest**（not_run），不写退出码。
- 证据路径：上述三个测试文件；测试结果回执未落仓库证据目录。
- 合并：`main@e0e434a`。

## 2026-11-27：归档表补登本轮载体分支 + 能力视图行改「已合」（`54ce274`，直落 main）

- `54ce274`（父 `d0d085f`，docs-only，1 文件 **+2/−1**，只动
  `docs/delivery/BRANCH-ARCHIVE.md`）：① `fix/capabilities-send-template-default`
  （`3fb1dda`）由「**未合、领先 main 1 提交**、进行中」改为已合 `97a995d`（QA 等值断言 +
  Arch 三点 PASS、契约零 diff）并转归档候选；② 新增本表载体分支
  `docs/archive-register-3-rows`（`3ccee74` → merge `d0d085f`）。
- **这笔直接落在 main，没有独立 merge 提交**（父即 `d0d085f`）。
- 验证：**not_run（docs-only）**；我核 numstat 2/1 与两行现值；
  `make docs-check` → **267 / 0 错误 / exit 0**（在 `main@0ab6cc6` + 本次改动上实跑）。
- 证据路径：`docs/delivery/BRANCH-ARCHIVE.md` §9.7。
- 合并：`main@54ce274`（直落，无 merge 提交）。

## 2026-11-27：归档表补登 3 支已合分支（`3ccee74` → `d0d085f`）

- `3ccee74`（父 `a0fc13b`，docs-only，1 文件 **+5/−2**，只动
  `docs/delivery/BRANCH-ARCHIVE.md`）：补登三支已合分支——`docs-t04-send-template`
  （`6e537a9` → `1b724e2`）、`docs/branch-archive-coverage-fix`（`945daa6` → `02b0ef4`）、
  `docs/branch-delete-record-2026-11-26`（`9373af3` → `67cc82f`），每行带完整 tip SHA +
  内容去向 + 归档候选状态；补登后「表内未登记」归零。
- 合入 `d0d085f`（merge，父 `a0fc13b` + `3ccee74`）：1 文件 +5/−2。
- 验证：**not_run（docs-only）**；我核 numstat 5/2 与三行 tip SHA 与各自 merge 对得上；
  `make docs-check` → **267 / 0 错误 / exit 0**（`main@0ab6cc6` + 本次改动）。
- 证据路径：`docs/delivery/BRANCH-ARCHIVE.md` §9.7。
- 合并：`main@d0d085f`。

## 2026-11-27：磁盘清理与 `/var/tmp` 临时目录判据修复（非代码变更，无 SHA）

- **非代码变更，没有提交、没有 SHA**，只记运维事实，避免后人重复排查：
  ① 清理磁盘 **9.84 GiB**——删掉 **57 个** `/var/tmp` 下的孤儿 git pack 文件，删前用
  `lsof` 确认 **0 个进程占用**；② 修 `/var/tmp/dsh-tmp-guard.sh` 的判据（旧版会误伤/
  漏判临时目录），改前备份 sha256 `fd245d06…`、改后 `ef685e25…`；③ 根分区占用
  **80% → 74%**（当次测量；此后构建与测试有新写入，现约 75%）。
- 验证：这些数字来自 Chief 的执行回执；我**未重跑** `df`/`lsof`（not_run），也不复算
  9.84 GiB；`sha256sum` 前后值按回执记录（截断为前 8 位）。
- 证据路径：无仓库内证据（临时目录与脚本都在 `/var/tmp`，不属仓库产物）。
- 合并：**not_applicable**（无提交）。

## 2026-11-26：TASKS T04 行补记能力视图（`6e537a9` → `1b724e2`）

- `6e537a9`（父 `97a995d`，docs-only，1 文件 **+1/−1**，只动 `docs/delivery/TASKS.md`
  的 T04 行）：把能力视图 `send_template` 三态默认 `unverified` 的落点补进 T04 状态文案
  （与 `97a995d` 同批，见下条）。
- 合入 `1b724e2`（merge，父 `97a995d` + `6e537a9`）：1 文件 +1/−1。
- 验证：**not_run（docs-only）**；我核 numstat 1/1；`make docs-check` → **267 / 0 错误 /
  exit 0**（在 `main@3561c35` + 本次改动上实跑）。
- 证据路径：`docs/delivery/TASKS.md` T04 行。
- 合并：`main@1b724e2`。

## 2026-11-26：能力视图补 `send_template` 三态默认 `unverified`（`3fb1dda` → `97a995d`）

- `3fb1dda`（2 文件 **+14/−4**：`Service/app/modules/connections/service.py` **+3/−2**、
  `Service/tests/unit/connections/test_connection_capabilities.py` **+11/−2**）：读侧
  `capabilities` 在 `send_media` 之外补 `send_template` 默认 `unverified`（fail-closed，
  **不回写数据库**），发送门禁仍判 `!= "supported"`；单测断言两种存量形状（只有
  `messaging`、有 `messaging+send_media`）都补出 `send_template` 键，并新增
  `capabilities["send_template"] == "supported"` 的透传断言。
- 合入 `97a995d`（merge，父 `67cc82f` + `3fb1dda`）：2 文件 +14/−4。
- 验证：Chief 回执为 **QA + Arch 双签**；我**未重跑**该单测（not_run），只核 numstat
  14/4 与两文件改动面；本条的测试通过数**不写**，因为我没有独立回执。
- 证据路径：上述两文件；分支去向见 `BRANCH-ARCHIVE.md` §9.7。
- 合并：`main@97a995d`。

## 2026-11-26：归档表 §9.7 补登 + §10 记录 42 支删除（`0e1ecd6` → `67cc82f`）

- `0e1ecd6`（父 `d57dad9`，docs-only，1 文件 **+57/−0**，`docs/delivery/BRANCH-ARCHIVE.md`）：
  新增 §9.7「表内未覆盖的现存分支补登」（5 支：`docs-archive-night-branches`、
  `docs-dec-status-4`、`fix/dec06-catalog-comment`、`fix/dec07-jobs-comment`、
  `fix/capabilities-send-template-default`）与 §10「删除记录（2026-11-26 23:13，**42 支**）」。
- 合入 `67cc82f`（merge，父 `d57dad9` + `0e1ecd6`，第二个父之外的 `9373af3`
  **+15/−0** 是另一版 §9.7 补登，一并进树）：1 文件 **+72/−0** =
  57（`0e1ecd6`）+15（`9373af3`）。
- 验证：**not_run（docs-only）**；我核 numstat 57/0、15/0、合并后 72/0，现行树 §9.7
  与 `## 十、删除记录` 各一处；`make docs-check` → **267 / 0 错误 / exit 0**
  （`main@3561c35` + 本次改动）。
- 证据路径：`docs/delivery/BRANCH-ARCHIVE.md` §9.7 / §10。
- 合并：`main@67cc82f`。

## 2026-11-26：CLAUDE.md 三处事实修正（`d57dad9`，直落 main）

- `d57dad9`（父 `792c917`，**我提交的 docs-only 一笔**，1 文件 **+3/−3**，只动 `CLAUDE.md`）：
  ① 头部阶段表述改为「T01/T02/T03 已交付；T04/T05/T06/T07/T12/T14 进行中；
  T08-T11、T13、T15 待开工（以 `docs/delivery/TASKS.md` 为准）」，
  `product_implementation_status` 同步；② DEC 批准列表补 DEC04/DEC05/DEC07-A（仅邮件）/
  DEC14/DEC15/DEC16，并注明短信/OAuth/翻译/出口与 DEC06/08/09/12/13 仍 pending；
  ③ 明示「批准状态以 `docs/product/DECISIONS.md` 文末批准表为唯一源」。
- **这笔直接落在 main，没有独立 merge 提交**（父即 `792c917`）。
- 验证：**not_run**（docs-only，非 `docs/` 路径，`docs-check` 不覆盖 `CLAUDE.md`）；
  我核 numstat 3/3 与三处表述文字。
- 证据路径：`CLAUDE.md`（非 docs 目录，仅记录）。
- 合并：`main@d57dad9`（直落，无 merge 提交）。

## 2026-11-26：DEC 状态 + traceability 审批链对齐（`8c6076a` → `792c917`）

- `8c6076a`（父 `c5bb09b`，4 文件 **+27/−25**）：`docs/product/DECISIONS.md` **+19/−19**
  （批准措辞对齐：DEC 表里 DEC04/05/06/07/07-A 等行的状态与批准表口径一致）、
  `docs/traceability.json` **+6/−4**（decision 同步）、`docs/README.md` **+1/−1**
  （「产品意图以经用户批准的 PRD 和决策记录为准」的 DEC 列表）、
  `docs/api/API-CONTRACT.md` **+1/−1**（OAuth/短信字段依 DEC07 其余渠道、邮件依已批
  DEC07-A 的表述修正）。
- 合入 `792c917`（merge，父 `c5bb09b` + `8c6076a`）：4 文件 +27/−25。
- 验证：**not_run（docs 语义对齐，无代码）**；我核 numstat 27/25 与四文件改动面；
  `make docs-check` → **267 / 0 错误 / exit 0**（`main@3561c35` + 本次改动）。
- 证据路径：`docs/product/DECISIONS.md`、`docs/traceability.json`、`docs/README.md`、
  `docs/api/API-CONTRACT.md`。
- 合并：`main@792c917`。

## 2026-11-26：`jobs.py` docstring 写明 DEC07-A 邮件已批（`0e7bc70` → `d38e2dd`）

- `0e7bc70`（父 `02b0ef4`，1 文件 **+2/−1**，只动
  `Service/app/modules/identity/services/jobs.py`）：`password_reset_notice` 作业的
  通知类说明由「邮件/短信外发通道 DEC07」改为「**邮件通道已由 DEC07-A 批准**
  （SMTP/capture 合同），但本轮仍只落意图、不打开投递；短信/OAuth/翻译/出口仍 pending」。
  **只改注释，运行时一行未改**。
- 合入 `d38e2dd`（merge，父 `c223548` + `0e7bc70`）：1 文件 +2/−1。
- 验证：Chief 回执 **ruff / mypy exit 0**（注释改动，我**未重跑**，not_run）；
  我核 numstat 2/1 与 docstring 新句。
- 证据路径：`Service/app/modules/identity/services/jobs.py`（注释）；
  分支去向见 `BRANCH-ARCHIVE.md` §9.7。
- 合并：`main@d38e2dd`。

## 2026-11-26：`catalog.ts` demo-shop reason 改「DEC06 未批准」（`2bd82df` → `c223548`）

- `2bd82df`（父 `02b0ef4`，1 文件 **+1/−1**，只动
  `vue/admin/src/features/workspace/catalog.ts`）：`page('demo-shop', …)` 的 `reason`
  由「DEC06 仅批准明确标识的沙箱展示」改为「**DEC06 未批准（pending）**；当前沙箱仅前端
  demo，不得据此推断业务范围已批；真实支付与履约另立规格」。**只改前端目录文案**。
- 合入 `c223548`（merge，父 `02b0ef4` + `2bd82df`）：1 文件 +1/−1；**Arch 终审由 Chief
  豁免，理由写在合并说明里**（本轮为用户可见文案纠偏，不改行为面）。
- 验证：Chief 回执 **eslint exit 0、定向 23 passed**（我**未重跑**，not_run）；我核
  numstat 1/1 与新旧文案。
- 证据路径：`vue/admin/src/features/workspace/catalog.ts`；
  分支去向见 `BRANCH-ARCHIVE.md` §9.7。
- 合并：`main@c223548`。

## 2026-11-26：手写契约发送 operationId 改名（`0620055` → `6dc9c11`，先合后补验）

- `0620055`（父 `429e032`，docs-only，1 文件 **+1/−1**，只动
  `docs/api/OPENAPI-31.json`）：发送接口 operationId `send_conversation_text` →
  `send_conversation_message`（与运行时/锁对齐）。
- 合入 `6dc9c11`（merge，父 `429e032` + `0620055`）：1 文件 +1/−1。
- **时序如实记：先合后补验**——合并时未先跑契约/生成校验；截至目前我也**未重跑**
  `test_openapi_lock.py` / 生成物漂移检查（**not_run**），所以本条不写「契约测试通过」；
  若要钉死，需补一次 `make check` 或 contracts 定向跑并回填。我自查 `grep -c` 现值：
  `docs/api/OPENAPI-31.json` 中 `send_conversation_text` **0 处**、
  `send_conversation_message` 存在（1 处）。
- 证据路径：`docs/api/OPENAPI-31.json`。
- 合并：`main@6dc9c11`。

## 2026-11-26：`planned` 任务就绪度表（`8a01ddd` → `429e032`）

- `8a01ddd`（父 `ca91520`，docs-only，**新文件** `docs/delivery/PLANNED-READINESS.md`
  **+90**，基线 `main@ca91520`）：六个 `planned` 任务（T08–T11/T13/T15）的「开工还差什么」
  只读盘点——结论：**只有三个需用户拍 DEC**（T11 缺 DEC09、T08/T09 缺 DEC08、T13 缺
  DEC06）；**T10 不缺新 DEC**（DEC05 已批），缺指标口径专项计划；**T15 不缺新 DEC**
  （发布门禁，缺前面全部完成）；且五个要吃新契约的任务对应 API 路径在锁工件里**一条都没有**
  ——比 DEC 更硬的共同前置是 **DOC04 契约冻结**。页首明示不构成范围批准、不改任务状态与 DEC。
- 合入 `429e032`（merge，父 `ca91520` + `8a01ddd`）：1 文件 +90。
- 验证：**not_run（docs-only 盘点，未跑产品测试）**；我核 numstat 90/0、§1 结论与
  「不构成范围批准」声明；`make docs-check` → **267 / 0 错误 / exit 0**
  （`main@3561c35` + 本次改动）。
- 证据路径：`docs/delivery/PLANNED-READINESS.md`。
- 合并：`main@429e032`。

## 2026-11-26：归档表按 Arch 复核收敛 + Ops 脏 worktree 暂缓（`22f480e` → `0a9734a`）

- 分支上两笔：`4a8f61d`（父 `54d430c`，`docs/delivery/BRANCH-ARCHIVE.md` **+163/−162**：
  表按 Arch 复核收敛为 **157 归档候选 / 2 保留**，「待删」改「归档候选」并写明**须用户本人
  明确授权后才可删**、「待 Ops 确认」降为子集）+ `22f480e`（父 `4a8f61d`，**+5/−3**：
  Ops 脏/占用 worktree 的分支标暂缓）。
- 合入 `0a9734a`（merge，父 `54d430c` + `22f480e`）：相对 main 净 diff
  **1 文件 +165/−162**（= 163/162 + 5/3 两笔合并带进来的整表重排，不是单笔文案）。
- 验证：**not_run（docs-only）**；我核 numstat 163/162、5/3、合并后 165/162，现行树
  「归档候选」状态与「须用户本人明确授权」句；`make docs-check` → **267 / 0 错误 /
  exit 0**（`main@3561c35` + 本次改动）。
- 证据路径：`docs/delivery/BRANCH-ARCHIVE.md`（§9 全量盘点与状态口径）。
- 合并：`main@0a9734a`。

## 2026-11-26：台账 G9 行换严格证据、否决 19 passed 旧口径（`0b5669c` → `ca91520`）

- `0b5669c`（父 `54d430c`，docs-only，1 文件 **+1/−1**，只动
  `docs/delivery/DEBT-LEDGER.md` G9 行证据列）：把证据列换成 QA 在 **`a01bf8d`** 上的严格
  DB 回执——`test_g9_swap_skip.py` **6 passed / 0.16s**（真 MySQL、
  `REQUIRE_MYSQL_TESTS=1`）、contracts **79 passed / 18.44s**、单头
  `f6c1d4b8e3a7`、专库 `wa_s3gate_1795703748_test` 已 DROP、`db_remaining=0`；
  并**明确否决「19 passed」为错误旧口径、不得引用**（当时 contracts `62/16` 也只是带 skip 的旧口径）。
- 合入 `ca91520`（merge，父 `0a9734a` + `0b5669c`）：1 文件 +1/−1。
- 验证：**not_run（docs-only）**；我核 numstat 1/1、行内 6 passed/18.44s 与
  「不得引用 19」句，QA 目录存在；这些数是 QA 回执，我不重跑；
  `make docs-check` → **267 / 0 错误 / exit 0**（`main@3561c35` + 本次改动）。
- 证据路径：`docs/delivery/DEBT-LEDGER.md` G9 行；
  `/home/biaogeai002/qa-evidence/s3-final-gate-1795703748/`。
- 合并：`main@ca91520`。

## 2026-11-26：归档表补登盘点后新增分支（`c22a376` → `5adfdbc`）

- `c22a376`（父 `2290250`，docs-only，1 文件 **+18/−0**，只动
  `docs/delivery/BRANCH-ARCHIVE.md`）：新增 §9.6「盘点后新增（2026-11-26 夜）」，
  把 159 条快照之后新建的 11 支分支逐行补登 tip + 内容去向——`docs-g5-sdk-compat`
  →`b90d26b`、`docs-branch-archive-full`→`54d430c`、`docs-archive-arch-sync`→`0a9734a`、
  `docs-g9-strict`→`ca91520`、`docs-planned-readiness`→`429e032`、`docs-g3-opid`→`6dc9c11`、
  `fix-fe-vitest-unocss-inspector`→`4c94420`、`qa-port-template-worker-edges`→`2290250`，
  以及 `rescue/qa-p2-template-worker`（**保留**，断言已由 `177e71a` 移植）。
- 合入 `5adfdbc`（merge，父 `2290250` + `c22a376`）：1 文件 **+18/−0**。**提交说明写
  +17，与实际 +18 不符**（`git show --numstat` 实测 18/0），以 **18** 为准。
- 验证：**not_run（docs-only）**，未跑产品测试；我核 numstat 18/0、§9.6 存在且 11 支
  去向齐全；`make docs-check` → **267 路径 / 0 错误 / exit 0**（在 `main@c5bb09b` 上跑）。
- 证据路径：`docs/delivery/BRANCH-ARCHIVE.md` §9.6。
- 合并：`main@5adfdbc`。

## 2026-11-26：模板 worker 三条失败边界回归（`177e71a` → `2290250`）

- `177e71a`（test-only，1 文件 **+68**，只动
  `Service/tests/integration/conversations/test_template_outbound_worker_mysql.py`）：
  补三条失败边界——`test_disabled_connection_cancels_with_code`（连接停用 → 以错误码
  取消）、`test_template_version_changed_fails_with_code`（模板版本变更 → 失败带码）、
  `test_provider_empty_external_id_is_unknown_and_does_not_resend`（provider 返回空
  external_id → 判 unknown 且**不重发**）。**运行时代码一行未改**。
- 合入 `2290250`（merge）：1 文件 +68。
- 验证：**not_run**——我未重跑这组需真 MySQL 的集成测试，仓库内也没有该笔的证据目录/回执，
  因此**不写 passed**，只记「新增 3 个用例」这一事实。
- 证据路径：上述测试文件（新增 3 个 `def test_`）；分支去向见 `BRANCH-ARCHIVE.md` §9.6。
- 合并：`main@2290250`。

## 2026-11-26：分支归档表覆盖率自查修正（`945daa6` → `02b0ef4`）

- `945daa6`（docs-only，`docs/delivery/BRANCH-ARCHIVE.md` **+23/−8**）：补登 5 支已合分支
  （含 `docs-archive-arch-sync`/`docs-branch-archive-full`/`docs-g5-sdk-compat`/
  `docs-g9-strict`/`docs-planned-readiness` 的归档候选行）；修正「同 tip 重复」分类
  （`b676aad`×5、`0c21b37`×3 等，按 `main@4c94420` 逐支 `git rev-list --count` 判定）；
  把删除前置条件写成四条——① 有记录 ② **双签先到**（Arch 复核 + Chief 判定 + **用户本人授权**）
  ③ worktree 先净后移 ④ 留证可恢复（记 tip、`git branch <name> <tip>` 可恢复、不 `git clean`、
  不推 origin）；并更正 `docs-branch-archive` 旧记录为 **+239/−5**。
- 合入 `02b0ef4`（merge，父 `4c94420` + `945daa6`）：1 文件 **+23/−8**。
- 验证：**not_run（docs-only）**；我核 numstat 23/8、四条前置条件段与重复 tip 段存在；
  `make docs-check` → **267 / 0 错误 / exit 0**（`main@c5bb09b`）。
- 证据路径：`docs/delivery/BRANCH-ARCHIVE.md` §9.4 + 删除前置条件段。
- 合并：`main@02b0ef4`。

## 2026-11-26：vitest 关 UnoCSS inspector，消除 9999 端口争用（`cef3522` → `4c94420`）

- `cef3522`（3 文件 **+3/−3**，只动 `vue/admin/vitest.config.ts`、
  `vue/daili/vitest.config.ts`、`vue/moban/vuedemo/vitest.config.ts`）：三包并行跑
  vitest 时 UnoCSS inspector 抢 9999 端口（`error df0052`），配置里关掉 inspector。
- 合入 `4c94420`（merge）：3 文件 +3/−3。
- 验证（FE 证据 `header.txt` 绑 `cef3522`，`dirty=0`）：三包并行
  `parallel_3vue_test_exit=0`（test files **57+2+2**、cases **417+2+2**）、
  `parallel_3vue_df0052_count=0`；`pnpm -r test` → `recursive_pnpm_r_test_exit=0`
  （packages **66+1+1**、vue **417+2+2**）、`recursive_df0052_count=0`；
  admin `lint_exit=0`、`typecheck_exit=0`。
- 证据路径：`.agents/evidence/fe-unocss-inspector-off-cef3522/`（`header.txt`、
  `parallel-test.log`、`recursive-test.log`、`admin-lint.log`、`admin-typecheck.log`）。
- 合并：`main@4c94420`。

## 2026-11-26：全量分支盘点 159 条入归档表（`7d8e1d3` → `54d430c`）

- `7d8e1d3`（docs-only，**新文件** `docs/delivery/BRANCH-ARCHIVE.md` **+193**）：全量
  分支盘点入仓库——**159 条**（A 已合 **139** / B 补丁等价 **9** / C 待判 **11**），
  基线 `main@0a27552`；判定用**文件级 diff** 逐文件比对 main + 反向应用 + 逐行比对，
  **不用 `git cherry`**（squash 会让已合分支全报未合）；本批已删 13 支。
  **提交说明写「+194」是笔误，`git show --numstat` 实测 193**，按 **193** 记。
- 合入 `54d430c`（merge）：1 文件 +193。
- 验证：**not_run（docs-only）**；我核 numstat 193/0、表头「159 / A139 / B9 / C11」与
  「不用 `git cherry`」原则段；`make docs-check` → **267 / 0 错误 / exit 0**（`main@c5bb09b`）。
- 证据路径：`docs/delivery/BRANCH-ARCHIVE.md`。
- 合并：`main@54d430c`。

## 2026-11-26：G5 仓外 SDK 兼容面评估（`9068a38` → `b90d26b`）

- `9068a38`（docs-only，**新文件** `docs/delivery/G5-SDK-COMPAT.md` **+115**，基线
  `main@4eaae0d`）：把 G5「428 响应联合收窄」的**仓外**影响面量化——结论
  **当前影响面为 0**：`@wa/api-client` 是 `"private": true`、`exports` 只开 `"."`、
  仓内只有 `client.ts:1` 一处 import 生成文件、全仓 `responses[` 类型引用 **0 处**，
  且 `ApiError.status` 是 `number` 不受联合收窄影响；风险只在**将来发布公开 SDK**时成立。
  文档含生成物形状、影响面矩阵、三个闸门、升级建议、重评估触发条件与复现命令。
- 合入 `b90d26b`（merge）：1 文件 +115。
- 验证：**not_run（docs-only）**；我核 numstat 115/0、§1 结论段与 §9 复现命令存在；
  `make docs-check` → **267 / 0 错误 / exit 0**（`main@c5bb09b`）。
- 证据路径：`docs/delivery/G5-SDK-COMPAT.md`。
- 合并：`main@b90d26b`。

## 2026-11-26：RUNBOOK 加 G4 回滚前置检查（`59dbe7c` → `a01bf8d`）

- `59dbe7c`（docs-only，1 文件 **+16**，`docs/delivery/MIGRATION-RUNBOOK.md` 新增
  「回滚前置检查（T04-C `files` 迁移 `23da8a5dc250`，G4）」）：降级前必须
  ① 停写 ② `alembic current`/`heads` 核对 ③ 查
  `SELECT COUNT(*) FROM files WHERE purpose='message_attachment' AND created_by IS NOT NULL`
  （**为 0 才可降级**）④ `>0` 先把 `created_by` 改回 NULL 或删除留痕 ⑤ 失败即回查，
  **不得 `stamp`、不得手改 `alembic_version`** ⑥ 记降级前后 count/revision/退出码；
  只授权 `_test` 专库，生产未授权。
- 合入 `a01bf8d`（merge，父 `4eaae0d` + `59dbe7c`）：**2 文件 +17/−1** =
  `MIGRATION-RUNBOOK.md` +16 与 `cb17814` 的 G9 台账行 +1/−1（`cb17814` 先直落 main，
  故并入同一 merge diff）。
- 验证：**not_run**——docs-only，且 G4 的降级检查**没有在真库执行**（runbook 只是前置
  条件，不是执行记录）；我核 numstat 16/0 与合并后 2 文件 17/1；
  `make docs-check` → **267 / 0 错误 / exit 0**（`main@c5bb09b`）。
- 证据路径：`docs/delivery/MIGRATION-RUNBOOK.md` G4 段。
- 合并：`main@a01bf8d`。

## 2026-11-26：台账 G9 标已闭合（`cb17814`，直落 main、无 merge 提交）

- `cb17814`（父 `4eaae0d`，docs-only，1 文件 **+1/−1**，只动
  `docs/delivery/DEBT-LEDGER.md` G9 行）：G9 由「P3 follow-up，不进 `0c13ae3` 本笔」改为
  「**已闭合 2026-11-26**」；前基线写明 `_swap` 用 `"as binary"` 子串判定永不触发
  （MySQL 8.4 规范化成 `cast(... as char charset binary)`）；实现指向 `f3e8a95`+`4810e89`
  → merge `1a2bf3b`；证据列绑 QA **`a01bf8d`** 的严格 DB 回执——`test_g9_swap_skip.py`
  **6 passed / 0.16s**（真 MySQL、`REQUIRE_MYSQL_TESTS=1`）、contracts **79 passed /
  18.44s**、`alembic heads` 单头 `f6c1d4b8e3a7`、专库 `wa_s3gate_1795703748_test` 已 DROP、
  `db_remaining=0`；并**否决「19 passed」错误旧口径**。
- **这笔直接落在 main，没有独立 merge 提交**；其改动在 `a01bf8d` 的 merge diff 里一并可见
  （见上条），但落地 SHA 是 `cb17814` 本身。
- 验证：**not_run（docs-only）**；我核 numstat 1/1、G9 行文字、QA 目录存在（`summary.txt`
  与 `g9-swap-skip.log` 内 **6 passed / 0.16s**、`contracts.log` **79 passed / 18.44s**）；
  这些数是 QA 的回执，我不重跑。
- 证据路径：`docs/delivery/DEBT-LEDGER.md` G9 行；
  `/home/biaogeai002/qa-evidence/s3-final-gate-1795703748/`。
- 合并：`main@cb17814`（直落，无 merge 提交）。

## 2026-11-26：台账 G1 闭合 + G8 悬空 SHA 更正 + G6 日期改回（`d9fc486` → `4eaae0d`）

- `d9fc486`（docs-only，1 文件 **+3/−3**，只动 `docs/delivery/DEBT-LEDGER.md`）三处：
  ① **G1** 标「已闭合 2026-11-26」——实现 `7cb870b`（`campaigns.status` 改 `ascii_bin`
  + 存量归一化 + 精确字节 CHECK，迁移 `c8b7a1d2e3f4`），并保留「`CampaignValidationError.code`
  收窄后脏 code 会 500」为**另记的开放项**；② **G8** 悬空 SHA `1f0fec8` 改为
  `368e95e` → 合并提交 `2fe2cf2`；③ **G6** 行标题闭合日期 `2026-11-27`→`2026-11-26`。
- 合入 `4eaae0d`（merge，父 `9125594` + `d9fc486`）：1 文件 +3/−3。
- 验证：**not_run（docs-only）**；我核 numstat 3/3、三行现值，
  `git merge-base --is-ancestor 368e95e main` → **在 main**，`1f0fec8` 在
  `DEBT-LEDGER.md` 只剩「原引…」的更正说明、`WORK-LOG.md` **0 处**；
  `make docs-check` → **267 / 0 错误 / exit 0**（`main@c5bb09b`）。
- 证据路径：`docs/delivery/DEBT-LEDGER.md` G1/G8/G6 三行。
- 合并：`main@4eaae0d`。

## 2026-11-26：台账 G7 标已闭合（`2c77496` → `9125594`）

- `2c77496`（docs-only，1 文件 **+1/−1**，只动 `docs/delivery/DEBT-LEDGER.md` G7 行）：
  G7 由「下一批候选」改为「**已闭合 2026-11-26**」，前基线保留（8 处运行时
  `ValueError("at least one field is required")`、当时仅 campaigns 声明），证据绑
  `999c751`（随 `51b6134` 合入 main）：7 个 PATCH schema 补 `minProperties: 1`、其中 5 个
  补 `not: {"type": "null"}`，全部只写 `json_schema_extra`、**运行时未动**；
  lock `minProperties` **1→8**、手写 `OPENAPI-31.json` **9 处**、`schema.d.ts` **0**（生成器
  不表达）；新增 `test_g7_patch_declarations.py` **3 passed / exit 0**（只读 json 不占库）；
  `check_openapi_coverage` **205/262 exit 0**；该测试已含在 QA `af583eb` 的 contracts
  **79 passed** 内。
- 合入 `9125594`（merge，父 `5b41c8f` + `2c77496`）：1 文件 +1/−1。
- 验证：**not_run（docs-only）**；我核 numstat 1/1、当前树 `minProperties` 计数
  lock **8** / 手写 **9** / `schema.d.ts` **0**（`grep -c`）、测试文件存在；
  「3 passed」引台账维护者回执，我不重跑；`make docs-check` → **267 / 0 错误 / exit 0**。
- 证据路径：`docs/delivery/DEBT-LEDGER.md` G7 行；
  `Service/tests/integration/contracts/test_g7_patch_declarations.py`。
- 合并：`main@9125594`。

## 2026-11-26：台账 G6 标已闭合（`2305550` → `02b155d`）

- `2305550`（docs-only，1 文件 **+1/−1**，只动 `docs/delivery/DEBT-LEDGER.md` G6 行）：
  G6 由「其余 56 条未收紧」改为「**已闭合**」；前基线写明 57 条 / 43 表走库默认
  `utf8mb4_0900_ai_ci`；闭合证据是在 `2864be9` 上开专库
  `wa_g6verify_plan_1795703408_test`、`alembic upgrade head` 到 `f6c1d4b8e3a7` 后查
  `information_schema`：**117 条 CHECK / 71 条含 `IN (`、其中仅 7 条不含 `binary`**，
  且这 7 条恰是 3g 判定保留的 7 个复合 shape 约束
  （`chk_message_attachments_file_shape`、`chk_files_creator_shape`、
  `chk_files_upload_terminal_shape`、`chk_contact_imports_source_shape`、
  `chk_configuration_revisions_validation_shape`、`chk_privacy_erase_files_status_shape`、
  `chk_privacy_erase_receipts_phase_shape`）。
- 合入 `02b155d`（merge，父 `2864be9` + `2305550`）：1 文件 +1/−1。
- **这笔早于 `5b41c8f`**（我那次 WORK-LOG 合并），所以此前漏记；另：本行标题当时写
  「已闭合 **2026-11-27**」，随后 `d9fc486` 更正为 **2026-11-26**——**以 11-26 为准**。
- 验证：**not_run（docs-only）**；我核 numstat 1/1、行内 117/71/7 与 7 个 shape 约束名；
  DB 查询是计划Plan 的回执（绑 `2864be9` + 专库），我不重跑；
  `make docs-check` → **267 / 0 错误 / exit 0**（`main@c5bb09b`）。
- 证据路径：`docs/delivery/DEBT-LEDGER.md` G6 行。
- 合并：`main@02b155d`。

## 2026-11-26：G10 前基线冻结 + 205 事实基线重生成（`b7dcf73` → `2864be9`）

- `b7dcf73`（父 `9a9f7cf`，**evidence-only 5 文件 +750/−695**）：旧基线
  `evidence/b-428-screening-205/screening-205.json`/`.txt` 用 `git mv` 归档为
  `screening-205.pre-g10.f84d6bb.json`/`.txt`，再 `recheck.py --write` 重生成新基线、
  绑 `af583eb`。**未动代码、契约、lock 或 TS 生成物**（改动只有这 5 个证据路径）。
- 归档逐字节：旧 `screening-205.json`/`.txt`（`9a9f7cf` 树内）sha256
  `6fd47681…e9f68d3` / `fdb666df…a43a80b`，与归档件实跑 `sha256sum` **完全一致**；
  归档件头行「基线 `main@f84d6bb` / 205 operations、可达 428 40、多报 73（锁）/61（手写）」。
- 新基线头行「基线 `main@af583eb` / 205 operations、可达 428 **40**、可达缺声明 0、
  多报合计 **0**（锁 0 / 手写 0）」，JSON 内绑 `af583eb00980c7ab…`；`recheck.py --check`
  由合入前的 `FACTS_MATCH=False` 转为 `FACTS_MATCH=True` / **exit 0**（BE 回执）。
- 验证：`--check` **exit 0 / FACTS_MATCH=True** 引用 BE 回执（绑 `af583eb`）；我本地复跑
  **not_run**——系统 `python3` 无 `fastapi`（`ModuleNotFoundError: No module named
  'fastapi'`，**exit 1**），属**环境失败**（未进 `Service` 的 uv 虚拟环境），不是代码失败，
  故不复算数字、只引用回执。我核：`git show --stat 2864be9` = 5 文件 +750/−695；
  两归档件 `sha256sum`；两文件头行 73/61 与 0/0。
- 证据路径：`evidence/b-428-screening-205/screening-205.{json,txt}`（新基线）、
  `…/screening-205.pre-g10.f84d6bb.{json,txt}`（旧基线）、`…/recheck.py`（只读复算，未改）。
- 合并：`main@2864be9`（merge，父 `9a9f7cf` + `b7dcf73`）。此笔之后 main 已前进到
  `02b155d`（G6 台账 docs-only），不是仍在 `2864be9`。

## 2026-11-26：DEBT-LEDGER 的 G10 标已实现（`6503182` → `9a9f7cf`）

- `6503182`（**docs-only 1 文件 +1/−1**）：`docs/delivery/DEBT-LEDGER.md` 的 G10 行由
  「下一批候选、本批不动契约」改为「**已实现**，合入 `main@af583eb`」；73（锁）/61（手写）
  明确标为 **G10 前基线**（历史快照），**40 是可达 operation 数**；并登记实际破坏性变更
  ——TS 响应联合 `428:` **113→40**，仓外客户端若显式处理被删 operation 的 `responses[428]`，
  升级后可能编译失败，需版本化说明。验收列绑 `af583eb`：contracts DB **79 passed**、
  coverage **205/262**、单头 `f6c1d4b8e3a7`。
- 验证：**not_run（docs-only，无代码）**；我核该笔 diff 只动这一行（`+1/−1`），并核
  `make docs-check` → `traceability_paths_checked: 267`、`errors: []`、**exit 0**
  （在 `main@02b155d` 上实跑，覆盖本行）。
- 证据路径：`docs/delivery/DEBT-LEDGER.md` G10 行；实现证据见下一条（`af583eb`）。
- 合并：`main@9a9f7cf`（merge，父 `af583eb` + `6503182`）。

## 2026-11-26：G10 428 可达性收窄（`dbbd0d0` → `af583eb`）

- 候选 `dbbd0d0`（分支 `contract/g10-428-declarations`）→ `af583eb`（merge，`--no-ff`，
  父 `fc4b1c6` + `dbbd0d0`，**24 文件 +116/−2065**）：428 从共享 `ERROR_RESPONSES` 拆出，
  只在 **40 条可达 operation** 上显式使用新增的 `PRECONDITION_RESPONSES`；`files` 模块
  **保留 `ERROR_RESPONSES` + 显式 428**（不换共享变体，`DELETE /files/{id}` 的专属
  `410/413` 保留）。改动面 = 18 个 `Service/app/modules/*/api.py` + `Service/contracts/
  openapi.lock.json` + `docs/api/OPENAPI-31.json` + `packages/api-client/src/generated/
  schema.d.ts` + 3 个契约测试（`test_b_declarations.py`、`test_openapi_lock.py`、
  `test_f0602b_openapi_contract.py`）。
- 合后自核（合并回执）：合并树 `03e0e15` 与 `git merge-tree` 干跑**逐位相同**；
  `docs-check` **267 路径 / 0 错误 / exit 0**；`alembic heads` 单头 **`f6c1d4b8e3a7`**。
  我核：`git rev-parse af583eb^{tree}` = `03e0e1511401e3…b9e1ef`；`make docs-check` 267/0/0
  **exit 0**（`main@02b155d`）；`Service/migrations/versions/` 单头
  `f6c1d4b8e3a7_g6_b3f3h_privacy_policy_bytes.py`。
- 前端四数（FE 证据绑 `af583eb`，`dirty=0`）：admin **57 files / 417 passed / exit 0**、
  `eslint` **exit 0**、`vue-tsc` **exit 0**；`schema.d.ts` 状态计数 **428: 40**（原 113）、
  422 仍 **205**、410=13、413=10、409=203、404=203（我在 `af583eb` 树内 `grep -c` 复核
  `428:` = **40**、`422:` = **205**）；合入后 `schema.d.ts` blob `cb6a2c3a…` 与候选逐位相同。
- QA 合并后快验（专库 `wa_g10post_qa_1795703268_test`）：`check-fast` **exit 0**（OpenAPI
  覆盖 **205 operations / 262 schemas**、后端 unit **462 passed**、`ruff` `All checks
  passed!`、mypy 0 error）、DB 口径 contracts **79 passed / 17.65s**、`alembic upgrade head`
  至单头 `f6c1d4b8e3a7`、专库已 DROP、`db_remaining=0`（QA 回执）。
- **未跑**：完整 `make check` 全量套件 **not_run**（本笔只跑 FE 检查点 + QA 快验，未沿用旧全量数字）。
- 证据路径：FE `.agents/evidence/fe-checkpoint-af583eb/`（`header.txt`、`admin-test.log`、
  `lint.log`、`typecheck.log`）；QA `/home/biaogeai002/qa-evidence/g10post-af583eb-qa_1795703268/`
  （`summary.txt`、`checkfast.log`、`contracts.log`、`alembic.log`）。
- 合并：`main@af583eb`。

## 2026-11-25：recheck 脚本边界收尾（`202b300` → `9e95204`）

- `202b300`（父 `2bf06a7`，1 文件 **+13/−2**，只动
  `evidence/b-428-screening-205/recheck.py`）：`--write --out <不存在目录>` 写盘前
  `Path(args.out).mkdir(parents=True, exist_ok=True)`；**`--check` 与 `--out` 互斥**
  （usage **exit 2**，且不会去创建那个目录）；补两处边界——`--write --check` 同给
  → usage exit 2、`--out` 缺参数 → usage exit 2（原来会 `IndexError`）。
- 合入 `9e95204`（merge，父 `f7b8bb9` + `202b300`）：1 文件 +13/−2。
- 验证：Plan 合后三组实测——`--check` → `FACTS_MATCH=True` / **exit 0** / 工作树零
  写入；`--check --out` → **exit 2** 且目录确实没被创建；`--write --out
  /var/tmp/plan-rc2/deep`（多级、原本不存在）→ 自建目录、写出两文件、
  数字 `205 / 40 / 0 / 73(锁) / 61(手写)`、**exit 0**。合后
  `git diff f7b8bb9 HEAD -- docs/` → **0 行**、`--name-status` 只有
  `M evidence/…/recheck.py`（基于 `2bf06a7` 的「反向差异」是三方合并基线，不是回退）；
  单头 **`f6c1d4b8e3a7`**、全线 `wa_*_test` 总数 **0**。我核：`make docs-check` →
  267 / `errors: []` exit 0；`alembic heads` → `f6c1d4b8e3a7 (head)`。
- not_run：无（脚本改动，未跑产品测试；证据目录与仓库文件均未动）。
- 合并：`main@9e95204`；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-25：recheck.py 默认只读（`2bf06a7` → `f7b8bb9`）

- `2bf06a7`（父 `80242a1`，1 文件 **+50/−4**，只动
  `evidence/b-428-screening-205/recheck.py`）：默认 **`--check`** 只复算并与已提交的
  `screening-205.json` 比对 `sources` 与 `classification`；事实一致即 **exit 0 且不写
  盘**；HEAD 与记录基线不同只打一行 NOTE（不算失败）。**`--write`** 才重算并覆盖证据
  文件（基线变当前 HEAD）；`--out DIR` 写到指定目录。修的是「跑一次就把证据基线悄悄
  改成自己 HEAD」的问题。
- 合入 `f7b8bb9`（merge，父 `88817b1` + `2bf06a7`）：1 文件 +50/−4。
- 验证：Plan 合后在主检出实测 `--check` → `FACTS_MATCH= True`、**check_exit=0**、
  `git status --porcelain` 仅 `M AGENTS.md`（零写入）；`--write --out /var/tmp/…` →
  `205 / 40 / 0 / 73(锁) / 61(手写)` exit 0、仓库文件未动。Plan 另自曝一次读数作废
  （用 `| tail` 拿到 tail 的 0、不是脚本退出码），之后改 `set -o pipefail` 重测。
- not_run：无产品测试；证据数据本身未被改动。
- 合并：`main@f7b8bb9`（其后 `9e95204` 补边界，见上条）；`origin/main` 仍 `cbeba4f`
  未推。

## 2026-11-25：台账记 G10 候选行 + G5 悬空 SHA 更正（`e1927f4` → `88817b1`）

- `e1927f4`（父 `a011c2a`，1 文件 **+2/−1**，只动 `docs/delivery/DEBT-LEDGER.md`）：
  新增 **G10 行**——共享 `ERROR_RESPONSES` 多报 428：唯一 428 抛点是
  `_if_match_version`，AST 可达只有 **40** 条运行时操作，锁与手写件对可达项**漏报均
  0**；**多报锁 73 / 手写 61**（差 12 条为手写有意省略的 GET/DELETE），锁侧分布逐模块
  列出（conversations 8、keywords 8、contacts 6、privacy 6、web_support 6、campaigns 5、
  contact_imports 5、developer 5、announcements 4、content_presets 4、settings 4、
  dictionaries 3、exports 3、message_templates 3、quick_replies 3）。Arch 判定：**下一批
  只在可达的 40 处显式声明 428、本批不动契约**，不要一把删共享项（会缩窄 SDK 响应联合、
  属声明层破坏性变更）。同时更正 **G5** 的悬空 SHA：原引 `8043fa5` 不在 main、也不在
  任何分支，改 `b999e3c`（由计划Plan 核出）。
- 合入 `88817b1`（merge，父 `d6d982f` + `e1927f4`）：1 文件 +2/−1。
- 验证：Plan/Docs 各自跑 `make docs-check` → **267 路径 / 0 缺失 / 0 错误 / exit 0**；
  我核 `git diff e1927f4 88817b1 -- docs/delivery/DEBT-LEDGER.md` → **0 行**；当前 main
  的 docs-check → 267/`errors: []` exit 0。
- not_run：产品测试/full gate/远端 CI（docs-only）。
- 合并：`main@88817b1`（其后 `f7b8bb9`/`9e95204` 脚本两笔）；`origin/main` 仍
  `cbeba4f` 未推。

## 2026-11-25：428 筛查 205 基线复算证据（`80242a1` → `d6d982f`）

- `80242a1`（父 `f84d6bb`，evidence-only，3 文件 **+887**）：
  `evidence/b-428-screening-205/`——`recheck.py`（+167，只读复算脚本）、
  `screening-205.json`（+643，逐操作基线）、`screening-205.txt`（+77，逐条清单）。
  **绑 `main@f84d6bb` / 205 operations** 重算：**可达 428 40 条、可达缺声明 0 条、
  多报锁 73 / 手写 61**（差 12 条为手写有意省略）；旧 204 基线目录
  `evidence/b-428-screening/` **原样保留、不替换**。**不动契约**（无 lock/手写/TS/
  生成物改动）。
- 合入 `d6d982f`（merge，父 `a011c2a` + `80242a1`）：3 文件 +887。
- 验证：清单头写明基线与结论（`head -6 screening-205.txt` →
  「可达 428 40 条；可达缺声明 0 条」「多报合计 73 条：锁侧 73，手写侧 61（差 12 条为
  手写有意省略）」）；`make docs-check` → 267 / `errors: []` exit 0；单头仍
  `f6c1d4b8e3a7`。我核 `git diff 80242a1 d6d982f -- evidence/b-428-screening-205/`
  → **0 行**（逐字节进 main）。
- not_run：无产品测试（纯证据落库）；锁/手写/TS 未改。
- 合并：`main@d6d982f`；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-25：C 行 pattern/428 状态刷新（`920ca6d` → `a011c2a`）

- `920ca6d`（父 `08fb641`，docs-only，1 文件 **+1/−1**，只动
  `docs/delivery/DEBT-LEDGER.md` C 行）：把「下批补 `pattern`」改成**已落地**——
  `Idempotency-Key` 的机读 `pattern` **27/27** 处已声明（锁与手写 OpenAPI 各 27/27，
  带 `required`+`minLength 16`+`maxLength 128`+`pattern`），值与
  `Service/app/contracts/schemas.py:12` 的 `IDEMPOTENCY_KEY_PATTERN` **字面相同**；
  生成物 `schema.d.ts` 只能是 `"Idempotency-Key": string`（pattern 表达不出）、重生成
  漂移 **0**；运行时校验与错误码未改。同时把全局 428 筛查状态改为「已出表、可达 0
  缺失、多报待判定」，并注明仓外正则引擎兼容风险仍开放（见 G5 行）。
- 合入 `a011c2a`（merge，父 `08fb641` + `920ca6d`）：1 文件 +1/−1。
- 验证：Plan/Docs 跑 `make docs-check` → **267 路径 / 0 缺失 / 0 错误 / exit 0**；
  Chief 另核 lock 里 `Idempotency-Key` 三处确实带
  `minLength 16 / maxLength 128 / pattern`（不是只改 prose）。我核
  `git diff 920ca6d a011c2a -- DEBT-LEDGER.md` → **0 行**；当前 main 的 docs-check →
  267/`errors: []` exit 0。
- not_run：产品测试/contracts（纯 prose，未动 lock/生成物/运行时）。
- 合并：`main@a011c2a`；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-25：台账 D11 标为已闭合 + 覆盖计数刷新（三笔 → `08fb641`）

- 三笔连续（都只动 `docs/`，基线 `f84d6bb`）：
  - `7079532`：D11 行标「已实现」并刷新覆盖计数 prose。
  - `9df9281`：D11 行标题补「已闭合」。
  - `a9a1785`（tip）：把 D11 行标题改成「端点」而不是「缺口」。
- 合入 `08fb641`（merge，父 `f84d6bb` + `a9a1785`）：**2 文件 +3/−3**——
  `docs/delivery/DEBT-LEDGER.md` 与 `docs/api/OPENAPI-31.json`；OPENAPI-31 的
  `info.description` 补上「端点总数：168 路径 / **205 操作 / 262 schemas**（2026-11-26
  实测 `check_openapi_coverage.py` → `openapi coverage ok: 205 operations, 262
  schemas`，exit 0）」，与 D11 行「已实现」状态一致。
- 验证：`make docs-check` → **267 路径 / 0 缺失 / 0 错误 / exit 0**；我核
  `git diff a9a1785 08fb641 -- <两文件>` → **0 行**；`grep -c '已闭合'` 命中 D11 行；
  当前 main 的 docs-check → 267/`errors: []` exit 0。纯 prose，contracts 不适用。
- not_run：产品测试/full gate/远端 CI。
- 合并：`main@08fb641`（其后 `a011c2a` 刷新 C 行，见上条）；`origin/main` 仍
  `cbeba4f` 未推。

## 2026-11-25：G6 终局门禁回执回填（`671021f` → `f84d6bb`）

- `671021f`（父 `e0970c5`，docs-only，2 文件 **+11/−2**）：`docs/delivery/TASKS.md`
  **+9/−1**、`docs/quality/ACCEPTANCE.md` **+2/−1**——把 G6 第三批的**终局门禁回执**
  回填，绑 **M' = `e0970c5`**：四项（`check-fast`、`contracts` DB 口径、
  `docs-check`、`alembic heads` 单头）在该 SHA 上 **exit 0**。
- 合入 `f84d6bb`（merge，父 `e0970c5` + `671021f`）：2 文件 +11/−2。
- 验证：`make docs-check` → **267 路径 / 0 缺失 / 0 错误 / exit 0**；我核
  `git diff 671021f f84d6bb -- <TASKS/ACCEPTANCE>` → **0 行**；单头
  **`f6c1d4b8e3a7`** 不变。
- not_run：本笔无测试（仅回执回填）；四项门禁是 `e0970c5` 上由执行人跑的，本条只记
  回执，**不代替**该回执的原始日志。
- 合并：`main@f84d6bb`；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-25：3e 收口 follow-up 精确约束名断言（`48efd23` → `e0970c5`）

- `48efd23`（父 `6dea9ec`，test-only，1 文件 **+20/−5**，只动
  `Service/tests/integration/migrations/test_b3e_auth_inbox_bytes.py`）：把
  `any(item in str(err))` 的子串断言换成**精确约束名比较**——新增
  `_VIOLATED = re.compile(r"Check constraint '([^']+)' is violated")` 与
  `_violated(err)`，按 MySQL 3819 文本里**完整约束名**比对。原因写在注释里：
  `chk_configuration_revisions_validation` 是 `…_validation_shape` 的**前缀**，shape
  先拒时子串断言会**假绿**。**迁移一个字未动、断言逻辑只收紧不放宽**。
- 合入 `e0970c5`（merge，父 `a8e2927` + `48efd23`）：1 文件 +20/−5。
- 验证：QA 同 SHA 定向 **51 passed**、contracts **78 passed**（merge 主题所记）；
  我核 `git diff 48efd23 e0970c5 -- test_b3e_auth_inbox_bytes.py` → **0 行**；
  `git show --stat 48efd23` → 1 文件 +20/−5；单头 `f6c1d4b8e3a7`。
- not_run：全量 pytest、`check-db`、远端 CI（本笔只收紧测试断言）。
- 合并：`main@e0970c5`（其后 `f84d6bb` 回填终局门禁回执，见上条）；`origin/main` 仍
  `cbeba4f` 未推。

## 2026-11-25：G6 收口文档 45 条 + RUNBOOK 68 列 + ACCEPTANCE（`5631dd0` → `a8e2927`）

- `5631dd0`（父 `6dea9ec`，docs-only，3 文件 **+35/−24**）：
  - `docs/delivery/TASKS.md`：台账 **14 行**逐条标状态（3a–3d、3e、3f+3h 已合，3h 的
    `outcome` 保留 NULL；45 条口径齐全），补齐 3e 与 3f+3h 两条批次条目。
  - `docs/delivery/MIGRATION-RUNBOOK.md` **+4/−1**：累计列数写到 **68 列**
    （`23 + 8[3a] + 7[3b] + 9[3c] + 7[3d] + 6[3e] + 8[3f+3h]`），并写清 3e/3f+3h 两笔
    的 down 语义（**单值列恢复等号、可空列保留 `IS NULL OR`**）；同时记「先报 61 是
    漏了 3d 的 7 列」的更正。
  - `docs/quality/ACCEPTANCE.md` **+7**：同步本批结论摘要，未新增/未改 AC 编号，
    `traceability.json` 零改动。
- 合入 `a8e2927`（merge，父 `9e7a4e1` + `5631dd0`）：3 文件 +35/−24。
- 验证：Docs 自跑 `make docs-check` → **267 路径 / 0 缺失 / 0 错误 / exit 0**；我核
  `git diff 5631dd0 a8e2927 -- <三文件>` → **0 行**；当前 main 的 `grep -c '累计 \*\*68 列'`
  → **1**；`make docs-check` → 267/`errors: []` exit 0；单头 `f6c1d4b8e3a7`。
- not_run：产品测试/full gate/远端 CI（docs-only）。
- 合并：`main@a8e2927`（其后 `e0970c5` follow-up，见上条）；`origin/main` 仍
  `cbeba4f` 未推。

## 2026-11-25：3g 矩阵回填 #5/#6，七条全结案（`2e81472` → `6dea9ec`）

- `2e81472`（父 `c6904b9`，docs-only，1 文件 **+4/−4**，只动 `docs/delivery/TASKS.md`
  §8 3g 矩阵）：回填最后两条 **#5 `chk_privacy_erase_files_status_shape`** 与
  **#6 `chk_privacy_erase_receipts_phase_shape`**（QA 绑 `8da8b1f`、库
  `wa_g63g56_1795690979_test`、`db_remaining=0`、锁释放）：两条 shape 的
  `check_clause` 均**无 `charset binary`**（结构未动）；#5 `failed`+`error_code=NULL`
  → 3819 **精确命中 shape**、`FAILED`+非空 → 命中**单列** `chk_privacy_erase_files_status`
  （双向隔离，证明收紧后单列守值域、shape 管结构）；#6 同构（`succeeded`+NULL sha →
  shape；`SUCCEEDED`+完整 → 单列）；合法行均通过。摘要行改成「**已复验 7 条**」——
  **3g 七条复合 CHECK 全部结案**（#1/#2/#3/#4/#5/#6/#7）。
- 合入 `6dea9ec`（merge，父 `efbe324` + `2e81472`）：1 文件 +4/−4。
- 验证：Docs 自跑 `make docs-check` → **267 路径 / 0 缺失 / 0 错误 / exit 0**；Plan
  合后 docs-check 267/0、`Service/` diff 0 行。我核：
  `git diff 2e81472 6dea9ec -- docs/delivery/TASKS.md` → **0 行**；当前 main 里
  `已复验 7 条` **命中**；`make docs-check` → 267 / `errors: []` exit 0；证据
  `qa-evidence/g6-3g-56-8da8b1f-g63g56_1795690979/`（`summary.txt`+`assertions.txt`，
  逐条写 `PASS #5 … hit_chk_…_shape_not_chk_…_status=True`）。
- not_run：产品测试/full gate/远端 CI（docs-only）。
- 合并：`main@6dea9ec`；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-25：G6 3f+3h 八列字节精确（`8da8b1f` → `efbe324`）

- 候选链：`8a562ab`（Arch **REWORK**：down 对单值列 `download_tickets.subject_type`
  退化成单元素 `IN ('member')`，语义等价但不是原句）→ **`8da8b1f`**（父 `8a562ab`，
  2 文件 **+41/−1**：**只动 down 的单值分支恢复等号 + docstring，`up` 一字未动**；
  Arch 对 `8da8b1f` PASS，旧候选不得合入）。
- 合入 `efbe324`（merge，父 `c6904b9` + `8da8b1f`）：6 文件 **+719/−11**——
  `connections/models.py`（`connection_events.to_state`，**复用已有 `_STATE_BINARY_SQL`**、
  不新造常量）、`conversations/models.py`（`message_policy_checks.decision`、
  `delivery_attempts.outcome`）、`exports/models.py`（`download_tickets.subject_type`）、
  `privacy/models.py`（`contact_identities.identity_type`、`privacy_erase_files.reason`/
  `.status`、`privacy_erase_receipts.phase`）、迁移
  `f6c1d4b8e3a7_g6_b3f3h_privacy_policy_bytes.py`（**+189**，接 `e5b9c3a7d2f4`）、
  回归 `test_b3f3h_privacy_policy_bytes.py`（**+497**）。八列：
  `contact_identities.identity_type`、`message_policy_checks.decision`、
  `privacy_erase_files.reason`/`.status`、`privacy_erase_receipts.phase`、
  `connection_events.to_state`、`download_tickets.subject_type`、
  `delivery_attempts.outcome`。其中 `delivery_attempts.outcome` **只换比较方式、
  保留 NULL、不加 `NOT NULL`、不绑 `finished_at`**；`privacy_erase_files.status_shape`
  与 `privacy_erase_receipts.phase_shape` 两条复合 CHECK **结构一行未动**。
- 验证：QA 绑 `8da8b1f`（`dirty=0`）、库 `wa_g6b_1795690901_test`：往返五步全 exit 0
  （`upgrade head` 单头 `f6c1d4b8e3a7` → `check` → `downgrade e5b9c3a7d2f4` →
  `upgrade head` → `check`）、定向 **71 passed / 0 failed / exit 0（42.08s）**、
  contracts **DB 口径 78 passed / exit 0（17.89s）**、down `subject_type` **等号实测
  True**、`db_remaining=0`、锁释放。**这轮是误删库后的重跑**：首轮绑 `8da8b1f` 时专库
  `wa_g6b_1795690848_test` 被 BE 清理误删、第 5 步 1049 失败，整轮作废（详见
  「清理误删 QA 专库」条），前四步 exit 0 只作过程记录。证据
  `qa-evidence/g6b-8da8b1f-g6b_1795690901/` 与 `g6-3g-56-8da8b1f-g63g56_1795690979/`。
  BE 自跑 `evidence/g6-3f3h/run-8da8b1f.log`（库 `wa_g6b3f3h_be_e23f296ec5f7_test`）：
  8 文件合并回归 **435 passed（259.63s）**、contracts 78（20.40s）、
  `down_subject_type_equals=True | ('subject_type' = _utf8mb4'member')`、
  `down_legacy_clauses_ok=True`、`shapes_untouched=True`、
  `previously_tightened_kept_binary=True`、`dn_dirty_upgrade_exit=1`、`db_remaining=0`。
  Plan 合后：contracts **78 passed（30.56s）**、docs-check **267/0**、单头
  **`f6c1d4b8e3a7`**、6 文件与候选 **0 行**、`db_remaining_wa_test=0`。
- 我核：`git diff 8da8b1f efbe324 -- Service/` → **0 行**（逐字节进 main）；
  `Service/.venv/bin/alembic heads` → **`f6c1d4b8e3a7 (head)`**；当前 main 的
  `make docs-check` → 267 / `errors: []` exit 0。
- 计数：G6 至此累计 **68 列**（23 + 8[3a] + 7[3b] + 9[3c] + 7[3d] + 6[3e] + 8[3f+3h]；
  Chief 更正：先报的 61 漏了 3d 的 7 列）。
- not_run：全量 pytest、`make check-db`、远端 CI、跨表中途失败注入。
- 合并：`main@efbe324`（其后 `6dea9ec` 并入 §8 回填，见上条）；`origin/main` 仍
  `cbeba4f` 未推。

## 2026-11-25：G6 3e 认证挑战/会话/配置/收件箱六列（`dafc8b3` → `962f620`）

- `dafc8b3`（父 `bb6d9e0`，6 文件 **+546/−24**）：`connections/models.py`、`identity/models.py`
  （+14）、`settings/models.py`（+10）、迁移 `e5b9c3a7d2f4_g6_b3e_auth_inbox_bytes.py`
  （**+137**，接 `c9e4b7d2a6f1`）、`test_b3c_audit_identity_bytes.py`（+37，3c 翻转
  断言）、`test_b3e_auth_inbox_bytes.py`（**+367**）。六列：
  `auth_challenges.purpose`/`.status`、`auth_sessions.access_mode`、
  `configuration_revisions.origin`/`.validation`、`connection_event_inbox.status`
  （**privacy_erase_* 三列不在 3e，属 3f**）；值集只换比较方式、不增删；down 逐字回
  `IN (...)`。
- 合入 `962f620`（merge，父 `444e10a` + `dafc8b3`）：6 文件 +546/−24。合后与候选的
  **59 行差异**全在 4 个早期迁移的 NO PAD docstring（+11/−4），**语义零改动，不是合并
  事故**。
- 验证：QA 绑 `dafc8b3`（`dirty=0`）、库 `wa_g6b_1795689236_test`：往返五步全 exit 0
  （单头 `e5b9c3a7d2f4`）、定向 **125 passed / 0 failed / exit 0（73.89s）**（含 3c
  翻转用例 `test_followup_batch_raw_upper_is_now_rejected`：`LOGIN` → 3819 命中
  `chk_auth_challenges_purpose`）、contracts **DB 口径 78 passed / exit 0（20.37s）**、
  `db_remaining=0`、锁释放。同轮 3g **#4** 精确断言（库 `wa_g63g4_1795689378_test`、
  `db_remaining=0`）：shape `check_clause` 无 `charset binary`；`validation='failed'`+
  空 `validation_errors` → 3819 **精确命中
  `chk_configuration_revisions_validation_shape`、不含单列**；`FAILED`+非空 → 命中
  **单列**、不含 shape（双向隔离）；合法行通过。#1/#2/#3 按 Arch 新规格重跑绑 `444e10a`
  （库 `wa_g63g123_1795689443_test`）：#1 `sha256` 直比 True（修掉旧脚本 HEX 比对
  错误）、#2 `export`+`created_by=NULL` → 3819 命中 `chk_files_creator_shape`、
  #3 manual+file_id 非空 → 3819 命中 `chk_contact_imports_source_shape`。
- **返工教训（记录在案）**：BE 首版 13 红全因 `configuration_revisions` 的列名 `values`
  是 MySQL 保留字、未加反引号 → 1064；连带预检脏行没插进去，那一轮
  **`dn_dirty_upgrade_exit=0` 不算证据**。重做后才有 `dafc8b3` 的跑数。另有一次候选沿用了
  旧 3e/3f 拆分（含 `privacy_erase_*`、缺 `auth_challenges`/`connection_event_inbox`），
  被 Arch 只读核出、未提交。
- 我核：`git diff dafc8b3 962f620 -- <6 文件>` → **0 行**；`alembic heads`（3e 合入时）
  → `e5b9c3a7d2f4 (head)`；当前 main 的 `make docs-check` → 267 / `errors: []` exit 0。
- not_run：全量 pytest、`make check-db`、远端 CI、跨表中途失败注入。
- 合并：`main@962f620`；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-25：清理误删 QA 专库致一轮 3f+3h 复验作废（事实记录，无 main 提交）

- **事实**：后端BE 清理自己残留测试库时，过滤条件写成 `LIKE 'wa\_%\_test'`（而不是绑自己
  会话后缀的 `wa\_g6b3f3h\_%`），把测试QA **正在跑**的专库
  `wa_g6b_1795690848_test` 一起 DROP 了。QA 那一轮绑 `8da8b1f` 的复验因此中途失败、
  **整轮作废**：前四步 `upgrade head` / `check` / `downgrade e5b9c3a7d2f4` /
  `upgrade head` 都是 **exit 0**，第 5 步 `alembic check` 报
  `(1049, "Unknown database 'wa_g6b_1795690848_test'")` → **exit 1**；连带
  `directed_exit=1`（1 passed / 70 errors）、`contracts_exit=1`。这是**环境被外部破坏，
  不是代码失败**——前四步 exit 0 只作过程记录，不能当 3f+3h 的验收证据。
- **证据**：`qa-evidence/g6b-8da8b1f-g6b_1795690848/`（`summary.txt` 记
  `sha=8da8b1f…`、`dirty=0`、`down_rev=e5b9c3a7d2f4`、
  `alembic_upgrade_head_exit=0`/`alembic_check_exit=0`（第 2 步）/
  `alembic_downgrade_e5b9c3a7d2f4_exit=0`/`alembic_upgrade_head_exit=0`（第 4 步）/
  `alembic_check_exit=1`（第 5 步）/`directed_exit=1`/`contracts_exit=1`/
  `lock_released=yes`；`alembic.log` 尾部是 1049 原文）。
- **BE 同候选的自跑数**（绑 `8da8b1f`、worktree `dirty=0`、库
  `wa_g6b3f3h_be_e23f296ec5f7_test`、`evidence/g6-3f3h/run-8da8b1f.log`）：五步往返全
  exit 0、`down_subject_type_equals=True | ('subject_type' = _utf8mb4'member')`、
  `down_legacy_clauses_ok=True`、`shapes_untouched=True`、
  `previously_tightened_kept_binary=True`、定向 8 文件 **435 passed（259.63s）**、
  contracts DB **78 passed（20.40s）**、`dn_dirty_upgrade_exit=1`、
  `db_remaining=0`。Chief 收下这些数，但**明确要求 QA 用新库名重跑独立复验，不能用
  BE 的数代签**。
- **教训（已定死为团队规则）**：清理/DROP 只能删**带自己会话后缀**的库，过滤条件精确到
  `wa_<任务>_<bot>_<suffix>_%`；**别人的库只上报、不动**；`db_remaining=0` 必须在查过
  `information_schema` 之后再报，不能沿用脚本某一刻的旧输出。再犯一次暂停 BE 的清理
  权限（Chief 口径）。
- **签字状态（记录在案）**：架构Arch 已按修复后 **`8da8b1f`** 静态 PASS（旧候选
  `8a562ab` 明确 **REWORK、不可合入**）；QA 的 `8da8b1f` 动态复验因上述误删**需重跑**，
  重跑前 3f+3h 不签、不合。
- not_run：本轮无产品/迁移改动、无 main 提交；3f+3h 仍未合入。
- 时点状态：`main@59c313f`（3e `962f620` + QA §8 回填 `59c313f` 已在 main，单头
  `e5b9c3a7d2f4`）；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-25：TASKS 修正 3e/3f 列归属（`53b3afa` → `d3c83c6`）

- `53b3afa`（父 `c5846de`，docs-only，1 文件 **+12/−12**，只动
  `docs/delivery/TASKS.md`）：按 Chief 的口径把第三批剩余列的归属改对——**3e 六列**
  `auth_challenges.purpose`/`.status`、`auth_sessions.access_mode`、
  `configuration_revisions.origin`/`.validation`、`connection_event_inbox.status`；
  **3f 五列** `contact_identities.identity_type`、`message_policy_checks.decision`、
  `privacy_erase_files.reason`/`.status`、`privacy_erase_receipts.phase`；**3h 三列**
  `connection_events.to_state`、`download_tickets.subject_type`、
  `delivery_attempts.outcome`。§5 拆分句加「2026-11-26 Chief 定，覆盖本文档早先按域
  给的建议」并注明两笔集合与旧版不同、总数不变；§8 矩阵把 #5/#6 的依赖列与证据列改挂
  **3f**（#4 等 3e、#5/#6 等 3f），与 Plan 队列对齐、不再两边各存一套。
- 合入 `d3c83c6`（merge，父 `c5846de` + `53b3afa`）：1 文件 +12/−12。
- 验证：Docs 自跑 `make docs-check` → **267 路径 / 0 缺失 / 0 错误 / exit 0**；Plan
  合前 `merge-tree` CLEAN、合后 docs-check 267/0、`Service/` diff 0 行、单头仍
  `c9e4b7d2a6f1`。我核：`git diff 53b3afa d3c83c6 -- docs/delivery/TASKS.md` → **0 行**；
  当前 main 里 `^| 3e（待开工）` → **6 行**、`^| 3f（待开工）` → **5 行**；
  `make docs-check` → 267 / `errors: []` exit 0。
- not_run：产品测试/full gate/远端 CI（docs-only）。
- 合并：`main@d3c83c6`；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-25：RUNBOOK+TASKS 记 3d 七列（`cb2265c` → `c5846de`）

- `cb2265c`（父 `2d95efe`，docs-only，2 文件 **+13/−10**）：
  `docs/delivery/TASKS.md` 台账 3d 七行标「已合 `main@2d95efe`」，标题与状态句改成
  「3a–3d 已收紧、3e/3f/3h 待开工」，§5 汇总标 3d 已合，变更记录新增 3d 条目（5 表
  7 列、5 条 `ALTER`、`decision_shape` 一行未动、QA 绑 `22b998d` 的 58 passed 与
  contracts 78、down 七条回 legacy、raw `MARKETING` 可写回、`db_remaining=0`、Arch
  PASS、BE 累计 313 passed；并记「119 行差异全来自 NO PAD docstring 笔 `f72e17f`，
  纯注释、AST 6/6 等价，不是合并事故」）。`docs/delivery/MIGRATION-RUNBOOK.md`
  **+2 行**新增 3d 条目（迁移 `c9e4b7d2a6f1` 接 `b6f2d8a1c507`）并明确写
  **「本条暂不写累计列数」**，等 3e/3f/3h 全进 main 后按实际数一次写；同处固化口径
  「尾空格在 legacy `IN (...)` 下本来就被拒（NO PAD），是**不变量**，不是本批缺口，
  不能当判别力证据」。
- 合入 `c5846de`（merge，父 `4da5a4a` + `cb2265c`）：2 文件 +13/−10。
- 验证：Docs 自跑 `make docs-check` → **267 路径 / 0 缺失 / 0 错误 / exit 0**（worktree
  `dirty=0`）；Plan 合后 docs-check 267/0。我核：`git diff cb2265c c5846de --
  <两文件>` → **0 行**；当前 main 里 `3d（已合` → **7 行**、`暂不写累计列数` → **1 处**；
  `alembic heads` → **`c9e4b7d2a6f1 (head)`**；`make docs-check` → 267 / `errors: []`
  exit 0。
- not_run：产品测试/full gate/远端 CI（docs-only）。
- 合并：`main@c5846de`（其后 `d3c83c6` 修正 3e/3f 归属，见上条）；`origin/main` 仍
  `cbeba4f` 未推。

## 2026-11-25：G6 3d 隐私/同意/额度七列字节精确（`22b998d` → `2d95efe`）

- `22b998d`（父 `7f6534f`，6 文件 **+525/−7**）：4 个 `models.py`（`contacts` +7、
  `conversations` +6、`identity` +5、`privacy` +13）+ 迁移
  `c9e4b7d2a6f1_g6_b3d_privacy_consent_bytes.py`（**+140**，
  `down_revision = b6f2d8a1c507`）+ 回归 `test_b3d_privacy_consent_bytes.py`
  （**+361**）。7 列 5 表 5 条 `ALTER`：`privacy_requests.subject_type` / `.action` /
  `.decision`、`support_access_requests.decision`、`quota_reservations.status`、
  `consent_events.purpose` / `.action`；`privacy_requests` 三列与 `consent_events`
  两列各合成一条 `ALTER`。`chk_privacy_requests_decision_shape` **一行没碰**
  （等号形态的结构判定，按 3g 判定不动，由收紧后的单列值域守门）；不碰 3e/3h 的列；
  值集只换比较方式、不增删；down 逐字回 `IN (...)`。
- 合入 `2d95efe`（merge，父 `68b7dba` + `22b998d`）：6 文件 +525/−7。
- 验证：QA 在 `22b998d`（`dirty=0`）专库 `wa_g6b_1795687510_test`：往返五步全 exit 0
  （`upgrade head` 单头 `c9e4b7d2a6f1` → `check` → `downgrade b6f2d8a1c507` →
  `upgrade head` → `check`）、定向 **58 passed / 0 failed / exit 0（33.22s）**、
  contracts **DB 口径 78 passed / exit 0（18.50s）**、锁已释放。down 专项目录
  `g6b3d-down-22b998d-g6b3ddown_1795687579`：七条子句逐条回 legacy
  （`binary=False`），`privacy_requests.decision_shape` 仍是**等号结构、无
  `charset binary`**；raw `'MARKETING'` down 后 **ACCEPTED、stored 原样**，upgrade
  后 **3819 REJECTED**。证据 `qa-evidence/g6b-22b998d-g6b_1795687510/` 与
  `g6b3d-down-22b998d-g6b3ddown_1795687579/`。BE 自跑 `evidence/g6-3d/run-r2.log`
  （头三行是提交前记录：`worktree_head=7f6534f`、`dirty=6`、库
  `wa_g6b3d_be_297d3217b1cc_test`）：累计定向 **313 passed（203.20s）**、
  contracts 78（17.18s）、`down_legacy_clauses_ok=True bad=[]`、
  `decision_shape_untouched=True`、`down_raw_upper_accepted=True`、脏行 upgrade
  exit 1 被预检拒、`db_remaining=0`。Arch PASS；Chief 复核机械面：`revision
  c9e4b7d2a6f1`/`down_revision b6f2d8a1c507` 接在 3c 之后、两条隐私复合 CHECK 未动、
  3e/3h 的列一个没碰。
- 合后「119 行差异」来源我核清：`git diff 22b998d 2d95efe -- Service/ | wc -l` →
  **119 行**、`--stat` 是 **6 个 NO PAD docstring 文件 +28/−12**（见下条
  `f72e17f`）；3d 自己的 6 个候选文件 `git diff 22b998d 2d95efe` → **0 行**，
  **语义零改动，不是合并事故**。
- BE 自陈首轮 1 红（312 passed）：`privacy_requests.decided_by`/`job_id` 是
  `BINARY(16)` 又漏 `UNHEX`（与 3b 同一类测试错），修后全绿；**迁移本身两轮都没问题**。
- 我核：候选 6 文件 0 行；`Service/.venv/bin/alembic heads` →
  **`c9e4b7d2a6f1 (head)`**；当前 main 的 `make docs-check` → 267 / `errors: []` exit 0。
- not_run：全量 pytest、`make check-db`、远端 CI、跨表中途失败注入；Plan/Chief 未重跑
  往返五步（QA 同 SHA 已跑）。
- 合并：`main@2d95efe`；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-25：NO PAD 措辞修正 3a/P0/P1 三处 docstring（`f72e17f` → `68b7dba`）

- `f72e17f`（父 `1a47a40`，**纯注释/docstring**，6 文件 **+28/−12**）：修正
  `b7c1e9a4d2f6`（P0）、`c4d8f2a6e1b9`（P1）、`d8a4e2f6c1b3`（3a）三条迁移的
  docstring 与 `test_b3a`/`test_p0`/`test_p1` 三个回归文件的说明——原文把「尾空格变体
  能落库」当成本批修掉的缺口，实际 `utf8mb4_0900_ai_ci` 是 **NO PAD**、尾空格变体在
  legacy `IN` 下本来就拒；**断言未动**，`AST 6/6 等价`（Plan/Chief 机械复核）。
- 合入 `68b7dba`（merge，父 `1a47a40` + `f72e17f`）：6 文件 +28/−12。
- 来源：QA 在「trailing_space 口径核对」里标出 3 处措辞错（3a/P0/P1），Chief 批准
  单独一笔 comment-only 修正、不夹进 3d、不动断言；BE 照办。
- 我核：`git diff f72e17f 68b7dba -- Service/` → **0 行**；`git show f72e17f --stat`
  → 6 文件 +28/−12；`git diff 22b998d 2d95efe -- Service/` 的 119 行差异正是这 6 个
  文件（与 3d 合并叠在一起出现），说明两笔相互独立。
- not_run：无测试（纯注释、AST 等价，不占库）。
- 合并：`main@68b7dba`（其后 `2d95efe` 并入 3d，见上条）；`origin/main` 仍
  `cbeba4f` 未推。

## 2026-11-25：RUNBOOK 47 列 + TASKS 3c 批次（`1069d41` → `8c75281`）

- `1069d41`（父 `7f6534f`，docs-only，2 文件 **+14/−12**）：
  `docs/delivery/MIGRATION-RUNBOOK.md` **+1 行**补 3c 条目（迁移 `b6f2d8a1c507` 接
  `e3b7a9c14d28`、7 表 9 列、两审计表各两列合成一条 `ALTER`、不碰 3e 的
  `auth_challenges.purpose`/`status`、预检挡脏行、down 逐字回 `IN (...)`），累计列数
  **38 → 47**（`8+6+3+6+8+7+9`）。`docs/delivery/TASKS.md` 25 行改动：台账 3c 九行标
  「已合 `main@fe5dc23`」；节标题与状态句改「3a–3c 已收紧 / 3d、3e、3f、3h 待开工」；
  §5 批次汇总 3c 标已合；变更记录加 3c 条目（4 文件 +543/−9；QA 绑 `c15276f`
  74 passed 57.14s 与 contracts 78 17.81s；合后 Plan 实跑 upgrade exit 0 + contracts
  78 31.37s + 单头 + `db_remaining=0`；**三轮红照实记**：`parent_key` 生成列不能显式
  插、`key` 是 MySQL 保留字要反引号、渲染子句带反引号致前缀断言错、`:v` 绑定参数被
  重构掉，均测试文件问题不是迁移缺陷；not_run 四项）。
- 合入 `8c75281`（merge，父 `7f6534f` + `1069d41`）：2 文件 +14/−12。
- 验证：Docs 自跑 `make docs-check` → **267 路径 / 0 缺失 / 0 错误 / exit 0**；我核
  `git diff 1069d41 8c75281 -- <两文件>` → **0 行**；`grep -c '累计 \*\*47 列'` → **1**；
  `grep -c '3c（已合'` → **9 行**；当前 main 的 docs-check → 267 / `errors: []` exit 0。
  纯 prose，contracts 不适用。
- not_run：产品测试/full gate/远端 CI（docs-only）。
- 合并：`main@8c75281`；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-25：TASKS §8 回填 3g 四条复验证据（`1cb6a3f` → `7f6534f`）

- `1cb6a3f`（父 `f2e0d6c`，1 文件 **+10/−10**，只动 `docs/delivery/TASKS.md` 的 §8 3g
  复验矩阵）：表格加「复验证据」列并回填 **4 条已就绪项**——#1
  `chk_files_upload_terminal_shape`、#2 `chk_files_creator_shape`、#3
  `chk_contact_imports_source_shape`、#7 `chk_message_attachments_file_shape`：QA 绑
  `c15276f`、库 `wa_g63g_1795686672_test`、`db_remaining=0`、锁已释放；合法行 INSERT
  成功、非法组合 **3819 命中本行约束名**；**#7 无待依赖、本条已结案**；#4/#5/#6 仍标
  「等 3e 合入后跑」。QA 同时自报一处脚本显示 bug（`sha256 preserved` 比对把列里 64 位
  hex 与 `HEX()` 返回的 128 字符直接比），核心「3819 + 约束名」断言不受影响、UPDATE
  失败原子性保证原值不变——Docs 照实写进证据列，没有抹掉。
- 合入 `7f6534f`（merge，父 `fe5dc23` + `1cb6a3f`）：1 文件 +10/−10。
- 验证：Docs 自跑 `make docs-check` → **267 路径 / 0 缺失 / 0 错误 / exit 0**；Plan
  合前 `merge-tree` CLEAN、合后 docs-check 267/0、`Service/` diff **0 行**、单头仍
  `b6f2d8a1c507`。我核 `git diff 1cb6a3f 7f6534f -- docs/delivery/TASKS.md` → **0 行**；
  证据目录 `qa-evidence/g6-3g-reverify-c15276f-g63g_1795686672/`。
- not_run：产品测试/full gate/远端 CI（docs-only；库已由 QA 跑完并 DROP）。
- 合并：`main@7f6534f`（其后 main 到 `8c75281`，见上条）；`origin/main` 仍
  `cbeba4f` 未推。

## 2026-11-25：G6 3c 审计/身份/授权九列字节精确（`c15276f` → `fe5dc23`）

- `c15276f`（父 `fc89674`，4 文件 **+543/−9**）：`developer/models.py` +5、
  `identity/models.py` +40、迁移 `b6f2d8a1c507_g6_b3c_audit_identity_bytes.py`
  （**+150**，`down_revision = e3b7a9c14d28`）、回归
  `test_b3c_audit_identity_bytes.py`（**+357**）。9 列 7 表：`audit_logs.actor_type` /
  `.result`、`platform_audit_logs.actor_type` / `.result`、`auth_challenges.audience`、
  `organizations.kind`、`platform_memberships.status`、`resource_grants.subject_type`、
  `idempotency_records.actor_type`。两张审计表各两列合成**一条 `ALTER`**；这九列
  没有被任何复合 CHECK 引用，故只替换目标 CHECK；**不碰 `auth_challenges.purpose`/
  `status`（属 3e）**；值集只换比较方式、不增删；down 逐字回 `IN (...)`。
- 合入 `fe5dc23`（merge，父 `f2e0d6c` + `c15276f`）：4 文件 +543/−9。
- 验证：QA 在 `c15276f`（`dirty=0`）专库 `wa_g6b_1795686337_test`：往返五步全 exit 0
  （`upgrade head` 单头 `b6f2d8a1c507` → `check` → `downgrade e3b7a9c14d28` →
  `upgrade head` → `check`）、定向 **74 passed / 0 failed / exit 0（57.14s）**、
  contracts **DB 口径 78 passed / exit 0（17.81s）**、锁已释放；down 专项目录
  `g6b3c-down-…_1795686446`：九条子句回 legacy、`purpose`/`status` 仍 `binary=False`、
  raw `'ACTIVE'` 可写回。证据 `qa-evidence/g6b-c15276f-g6b_1795686337/` 与
  `g6b3c-down-c15276f-g6b3cdown_1795686446/`。BE 自跑 `evidence/g6-3c/run-r3.log`
  （**头三行是提交前记录**：`worktree_head=fc89674`、`dirty=4`）：累计定向 **255
  passed（159.57s）**、contracts 78（17.99s）、`down_legacy_clauses_ok=True`、
  `next_batch_still_legacy=True`、脏行 upgrade exit 1 被预检拒、`db_remaining=0`。
  Arch PASS；Plan 合后实跑 upgrade exit 0 链到 `b6f2d8a1c507`、contracts 78
  （31.37s）、docs-check 267/0、单头、`db_remaining_wa_test=0`——**Plan 自陈第一次用
  `mysql+asyncmy` 驱动（项目只依赖 pymysql）跑门禁得 16 errors，换 `mysql+pymysql`
  重跑才通过**，该次不算结果。
- 合后「110 行差异」我核清来源：`git diff c15276f fe5dc23 -- Service/ | wc -l` →
  **110 行**、`--stat` 是 **7 个 NO PAD 注释笔文件 +15/−9**；而 **3c 自己的 4 个候选
  文件 `git diff c15276f fe5dc23 -- <4 文件>` → 0 行**。即差异全部来自 main 上同期
  另一笔纯注释改动，**3c 代码语义零改动，不是合并事故**。
- 我核：上述 4 文件 0 行；`Service/.venv/bin/alembic heads` →
  **`b6f2d8a1c507 (head)`**；当前 main 的 `make docs-check` → 267 / `errors: []` exit 0。
- not_run：全量 pytest、`make check-db`、远端 CI、跨表中途失败注入；Plan 未重跑往返
  五步（QA 同 SHA 已跑）。
- 合并：`main@fe5dc23`（其后 main 到 `7f6534f`/`8c75281`，见上两条）；`origin/main`
  仍 `cbeba4f` 未推。

## 2026-11-25：G6 3b NO PAD 口径注释修正（`5c4b330` → `347c6ec`）

- `5c4b330`（父 `b524dcf`，**纯注释/docstring**，7 文件 **+15/−9**）：
  `connections`/`contact_imports`/`conversations`/`exports`/`files` 五个 `models.py`
  注释、`e3b7a9c14d28_g6_b3b_provider_file_bytes.py` docstring（新增「该 collation 是
  **NO PAD**：尾空格变体在 legacy `IN` 下本来就被拒，不是本批修掉的缺口」）、3b 回归
  的说明文字。Plan 核过 **AST 7/7 等价**，语义零改动。
- 合入 `347c6ec`（merge，父 `b524dcf` + `5c4b330`）：7 文件 +15/−9。
- 口径（Chief 钉住，记录在案）：NO PAD 修正说明**「尾空格变体被拒」在 legacy `IN` 下
  本来就不成立**——它不是被本批修掉的缺口、只是不变量；**以后别拿 trailing_space 当
  判别力证据**。
- 我核：`git show 5c4b330 --stat` → 7 文件 +15/−9；`git diff 5c4b330 347c6ec --
  <7 文件>` → **0 行**；当前 main 的 `e3b7a9c14d28` docstring 第 10 行确有「NO PAD」
  一句（`grep -n 'NO PAD'` 命中）。
- 过程留痕（BE 自述、Plan 会归档）：做这笔时曾把 worktree 建在 worktree 内部，已删掉
  那支**零提交空壳** `docs/g6-3b-nopad-wording`（基线 `fc89674`、删除 2026-11-26 约
  17:36，Asia/Shanghai）；真正含这笔内容的分支同名不同 tip（`5c4b330`），未被误删。
- not_run：无测试（纯注释、AST 等价，不需占库）。
- 合并：`main@347c6ec`；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-25：TASKS §7 收尾检查口径 + ACCEPTANCE 摘要（`d23a184` → `b524dcf`）

- `d23a184`（父 `5801c29`，docs-only，2 文件 **+34**）：
  - `docs/delivery/TASKS.md` **+26 行**新增 **§7「收尾检查口径」**：四个收尾检查项
    逐字定义——专库五步往返 `exit 0`、逐列定向回归（含 3819 拒坏值）、contracts
    `REQUIRE_MYSQL_TESTS=1` 下 **78+**、`alembic heads` **单头**，四项不齐不结案；
    并明确写「**本节只写口径、不写结案计数**，实际数字以 stage 4 在最终 main 实跑为
    准，届时回填并注明被跑 SHA、脏行数、专库名与 `db_remaining`」。A 类
    （`check-fast` 的 unit/scripts 分量、FLK-1 锁内 3 次）与 B 类 5 条 `not_run` 各写
    原因与兜底：`check-db` 因用户禁止全量 MySQL 套件 + 15G 内存、`check` 全绿集依赖
    它、media-picker/ci-status 环境受限、live 存量盘点由迁移 HEX 预检兜底；C 类对照
    数字明确标成「2026-11-26 复跑对照，不是门禁计数，也不用来推断 3c–3h」。
  - `docs/quality/ACCEPTANCE.md` **+8 行**加日期式摘要「## 2026-11-26 G6 第三批
    收尾检查口径」指向 TASKS §7，同样声明最终计数以 stage 4 实跑为准；**未新增/未改
    任何 AC 编号，`traceability.json` 零改动**。
  - 同内容早前版本 `584b9f0` 是 amend 前的一笔，**从未进 main**，本条不重复记。
- 合入 `b524dcf`（merge，父 `5801c29` + `d23a184`）：2 文件 +34。
- 验证：Docs 自跑 `make docs-check` → **267 路径 / 0 缺失 / 0 错误 / exit 0**；Plan
  合前 `merge-tree` CLEAN（树 `6ffaa79e…` 与合后一致）、合后 docs-check 267/0、
  `git diff --stat 5801c29 HEAD -- Service/` **0 行**、单头仍 `e3b7a9c14d28`、
  `traceability.json`/AC 编号 **0 改动**。我核：`git diff --stat d23a184 b524dcf --
  docs/delivery/TASKS.md docs/quality/ACCEPTANCE.md` → **0 行**；当前 main 的
  `make docs-check` → 267 / `errors: []` exit 0；`alembic heads` →
  **`e3b7a9c14d28 (head)`**（3c 要接的那条没变）。
- not_run：contracts DB（docs-only、零 schema/契约改动，锁在 BE 的 3c 手上）；
  产品测试/full gate/远端 CI。
- 合并：`main@b524dcf`；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-25：FE D8 在线成员自动重拉 + 跨租户竞态（`06e1aca` → `5801c29`）

- `06e1aca`（父 `e19dcc1`；分支 `feat/d8-online-members-refresh` 累计 3 文件
  **+227/−9**，其中本笔 +140/−10）：修 D8 台账「剩余边界」——切身份/切 demo 时
  `MembersView` 的两个 `watch` 只 `reset()` 清缓存、不重拉，卡片一直空白；另有两个
  竞态：旧身份请求迟到回填到新租户（跨租户泄漏）、首屏悬挂时切身份就永不补拉。
  - `vue/admin/src/features/workspace/organizationApiAdapter.ts` **+7**：`reset()`
    递增 `generation`，`loadOnlineMembers` 启动时捕获它，返回时 generation 变了就
    **不写 rows、不写 error**，整个响应丢弃。
  - `vue/admin/src/features/workspace/views/MembersView.vue`：每次拉取自增
    `onlineRequestId`，**只有最新请求能清 `onlineLoading`**（旧请求的 `finally` 不会
    提前关掉新身份的 loading）；`bootstrapping` 期间刷新不再丢弃，改
    `refreshQueued = true` 在 bootstrap 结束后补跑；`onlineLoadedForKey` 去重，同一
    身份不重复打。
  - `vue/admin/tests/MembersView.test.ts` **+166**：+4 例——切身份自动重拉恰好 1 次、
    切 demo 零请求且不渲染、A→B→A 迟到不回填、首屏悬挂切身份仍补拉 1 次。
- 合入 `5801c29`（merge，父 `b89f8d3` + `06e1aca`）：3 文件 **+227/−9**。
- 验证：QA 独立复跑 **`MembersView.test.ts` 13 passed**、admin 全量 **417 passed**、
  `eslint --max-warnings 0` 与 `vue-tsc --noEmit` 均 exit 0；FE 同数并做了反证——
  只回退产品代码、保留新用例 → **2 failed / 11 passed**（正是两条竞态），恢复后
  13 passed。Arch PASS（判点：`generation` 让旧响应成功/失败都丢弃、`onlineRequestId`
  只让最新请求写 loaded/loading、`refreshQueued` 补拉、demo 仍零请求）。
- 我核：`git diff --stat 06e1aca 5801c29 -- <3 文件>` → **0 行**（逐字节进 main）；
  `git diff --stat b89f8d3 5801c29` → 3 文件 +227/−9；当前 main 里 `generation` 命中
  **5** 处、`refreshQueued`/`onlineRequestId`/`onlineLoadedForKey` 合计命中 **12** 处。
- not_run：真实后端 HTTP/E2E（本笔只有 jsdom 单测）、远端 CI；`Service/`、契约、
  生成物零改动，contracts 不适用；不占 DB、无轮询/定时器。
- 合并：`main@5801c29`（其后 main 前进到 `b524dcf`，见上条）；`origin/main` 仍
  `cbeba4f` 未推。

## 2026-11-25：运维清理脚本稳定性护栏（`e431edf` → `92835ac`）

- `e431edf`（父 `5d68cab`，**基线较早**、早于 E5b 与 G6 第三批；2 文件 **+245**）：
  新增 `scripts/cleanup_mysql_test_databases.py`（**+244**）与 `scripts/README.md`
  **+1**。我读脚本核到的安全形状：默认 **dry-run**（打印候选与 `eligible_count` 后
  `if not args.apply: print("DRY_RUN: no directories changed"); return 0`，在任何删除
  之前返回）；**唯一删除路径是第 206 行 `DROP DATABASE`**，全文件无
  `rmtree`/`os.remove`/`unlink`；schema 必须匹配 `^wa_[^/]+_test$`；`--apply` 与
  `--root`/`--offline-active` **互斥**（`parser.error`）；`--apply` 走「扫描 → 立即
  复扫比稳定性（集合/大小/元数据任一变化整体拒绝）→ 复查 `PROCESSLIST` → 生成删除
  计划 → DROP 前再校验 schema」。
- 合入 `92835ac`（merge，父 `fc89674` + `e431edf`）：2 文件 +245。基线虽旧，但
  `git diff --name-only fc89674 92835ac` **只有这两个 scripts 文件**，主干其它内容
  没被回退。
- 验证：Arch PASS——默认不带 `--apply` 仅扫描并输出 `DRY_RUN`、无删除路径；删除只发生
  在 `DROP DATABASE`；schema 正则 + 每次扫描按 age cutoff 过滤；`--apply` 两次扫描
  集合/大小/元数据任一变化即整体拒绝后再查 `PROCESSLIST`；DROP 前再校验 schema 名并用
  参数化容器命令执行；Arch 另核 `py_compile`、`--help`、`git diff --check` 均通过，
  并记了一次真实 apply **216 库 / 0 失败 / exit 0**（Arch 陈述，我未复跑）。QA 合成
  扫描 PASS：`--offline-active` 合成 datadir 跑后 **`DRY_RUN: no directories changed`**、
  四个合成目录（含 `wa_old_test`/`wa_ACTIVE_test`）原封不动；`--apply` 与
  `--root/--offline-active` 同用被拒 **exit 2**（`parser.error`）；`wa_skeleton`
  （非 `wa_*_test`）不进候选；因 `ctime` 无法伪造导致 `eligible_count=0`，但「dry-run
  不删」是代码确定路径（`main()` 在 DROP 前 `return 0`），不依赖候选数据。
- 我核：`git diff e431edf 92835ac -- <两脚本文件>` → **0 行**；`git diff --name-only
  fc89674 92835ac` → 仅 `scripts/README.md`、`scripts/cleanup_mysql_test_databases.py`；
  `grep -n 'DROP DATABASE'` → **第 206 行 1 处**；`grep -c 'rmtree|os.remove|unlink'`
  → **0**；`make docs-check` → 267 / `errors: []` exit 0。
- not_run：我未跑真实 apply、未跑合成扫描（QA 已跑）；无产品代码/契约改动，contracts
  不适用。
- 合并：`main@92835ac`；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-25：G6 3b 七列 provider/file 字节精确（`c02afbe` → `fc89674`）

- `c02afbe`（父 `691dee6`，7 文件 **+541/−7**）：5 个 `models.py`
  （`connections` +12、`contact_imports` +6、`conversations` +8、`exports` +5、
  `files` +6）+ 迁移 `e3b7a9c14d28_g6_b3b_provider_file_bytes.py`（**+139**，
  `down_revision = d8a4e2f6c1b3`）+ 回归 `test_b3b_provider_file_bytes.py`
  （**+372**）。7 列：`message_reconciliation_records.target_status` /
  `.evidence_kind`、`provider_configs.provider`、`business_connections.provider`、
  `files.purpose`、`contact_imports.source_kind`、`export_jobs.dataset`。做法同
  P0/P1/3a：逐列 `CAST(col AS BINARY)` 预检（非规范存量即列 HEX、首条 DDL 前中止，
  不 LOWER/TRIM）；**同表多列合成一条 `ALTER`**（`message_reconciliation_records`
  两列），不留同表半收紧窗口；值集只换比较方式、不增删；不碰同表其它 CHECK
  （`chk_files_creator_shape`、`chk_files_upload_terminal_shape`、
  `chk_contact_imports_source_shape`、`chk_business_connections_status` 等）、
  生成列、索引与列；down 逐字恢复原 `IN (...)`。
- 合入 `fc89674`（merge，父 `0d6a6cf` + `c02afbe`，`--no-ff`），7 文件 +541/−7；
  候选与合后**逐字节一致**。
- 验证：QA 在 `c02afbe`（`dirty=0`）三个专库各跑一段，全 `db_remaining=0`、锁释放：
  - 主回执 `wa_g6b_1795685195_test`：往返五步全 exit 0（`upgrade head` 单头
    `e3b7a9c14d28` → `check` → `downgrade d8a4e2f6c1b3` → `upgrade head` → `check`）、
    定向 **58 passed / 0 failed / exit 0（50.92s）**、contracts **DB 口径
    `REQUIRE_MYSQL_TESTS=1` → 78 passed / exit 0（21.57s）**。
  - down 核验目录 `g6b3b-down-…_1795685297`：七条子句逐条回到 legacy 文本
    （`binary=False`，如 `(\`provider\` = _utf8mb4\'evolution\')`）；存在脏行时
    `upgrade` 被预检拒（exit 1）且**保留 legacy**（`dn_rejected_kept_legacy=True`），
    干净后 upgrade exit 0。
  - raw 写回探针目录 `g6b3b-raw-…_1795685341`：down 后 raw `'EVOLUTION'`
    **ACCEPTED、stored='EVOLUTION'**（大小写不敏感语义确实恢复）；upgrade 后同一写入
    **3819 REJECTED**。（`g6b3b-down` 里那次同样探针先撞 **1452 外键**、不是 CHECK，
    因此单开 raw 目录复测，两个结果分开记。）
  证据 `/home/biaogeai002/qa-evidence/g6b-c02afbe-g6b_1795685195/`、
  `g6b3b-down-c02afbe-g6b3bdown_1795685297/`、`g6b3b-raw-c02afbe-g6b3braw_1795685341/`
  （各含 `summary.txt`、`alembic.log`/`upgrade.log`/`downgrade.log`、
  `clauses_*.txt`、`raw_*.txt`）。
- BE 自跑 `evidence/g6-3b/run-r2.log`（**绑的是提交前状态**：`worktree_head=691dee6…`、
  `dirty=7`，库 `wa_g6b3b_be_2b7ac130115c_test` + `wa_g6b3b_dn_2b7ac130115c_test`）：
  `down_legacy_clauses_ok=True bad=[]`、`down_raw_upper_accepted=True`、脏行 upgrade
  exit 1 且保留 legacy、干净 upgrade exit 0、`db_remaining=0`。BE 首轮 5 红是**测试
  文件自身问题**（`BINARY(16)` 漏 `UNHEX`、单元素 `IN` 被归一成等号、`xls` 是 `xlsx`
  子串），不是迁移缺陷。Arch PASS；Plan 合后实跑 contracts **78 passed（36.25s）**、
  docs-check **267/0**、单头 `e3b7a9c14d28`、专库 DROP、`wa_*_test` 剩余 **0**。
- 我核：`git diff c02afbe fc89674 -- <上述 7 文件>` → **0 行**；
  `Service/.venv/bin/alembic heads` → **`e3b7a9c14d28 (head)`**（单头）；当前 main 的
  `make docs-check` → 267 / `errors: []` exit 0。
- Arch 两条**非阻塞勘误**（记录在案）：① 迁移注释别提「`utf8mb4_0900_ai_ci` 会放过
  尾空格」——该排序规则是 **NO PAD**；② 合后给 `files.upload_terminal_shape` 补一条
  独立行为验证（合法 `purpose='export'`、保留创建者、终态 SHA 置空，断言 3819 指向
  该约束）。
- not_run：全量 pytest、`make check-db`、远端 CI、跨表中途失败注入；Plan 未重跑往返
  五步（QA 同 SHA 已跑）。
- 合并：`main@fc89674`；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-25：仓库归档表补第八节（`eb2d374` → `0d6a6cf`）

- 背景：我在「三版前端枚举守卫作废归档」条目里标过的缺口——仓库副本
  `docs/delivery/BRANCH-ARCHIVE.md` 只有 7 节，三版守卫的作废归档只在
  `plan/branch-archive.md` 工作底稿里。这一笔把缺口补上。
- `eb2d374`（父 `0b1300a`，docs-only，1 文件 **+14 行**）：`docs/delivery/BRANCH-ARCHIVE.md`
  新增「八、作废归档（未合入 main，2026-11-26 删除）」——三版守卫
  （`aec0d78`、`d8cb935`、`d3734c9`）逐条写作废理由、内容去向（未合入任何提交）、
  日期与恢复命令 `git branch <name> <tip>`。
- 合入 `0d6a6cf`（merge，父 `0b1300a` + `eb2d374`）：1 文件 +14。
- 验证：Docs 自跑 `make docs-check` → **267 路径 / 0 缺失 / 0 错误 / exit 0**；我核
  仓库副本现在 **8 节**（`grep -c '^## '` → **8**），第 72 行就是「八、作废归档」；
  当前 main 的 `make docs-check` → 267/0 exit 0。纯 prose，contracts 不适用。
- not_run：产品测试/full gate/远端 CI（docs-only）。
- 合并：`main@0d6a6cf`（其后 `fc89674` 并入 3b，见上条）；`origin/main` 仍
  `cbeba4f` 未推。

## 2026-11-25：三版前端枚举守卫作废归档与分支删除（无 main 提交）

- 处置：按 Chief 止损口径不做第四版，三版静态守卫**全部作废、不入库**——`aec0d78`
  （全源码文本扫：误伤展示 `label="EMAIL"` 与合法比较 `name.toUpperCase() === name`）、
  `d8cb935`（按属性名扫：展示对象 `{ status: 'Pending' }` 误报，真实请求体
  `{ 'status': 'Pending' }` 与赋值 `payload.status = 'Pending'` 漏报）、`d3734c9`
  （收窄到 `api.*` 调用参数，但赋值扫描仍全文件跑，`display.status = 'Pending'` 误报；
  真实调用 `api.listJobs(requestQuery(cursor))` 的字段在 helper 里、不在调用字面量内）。
  根因：**无法机械锚定「哪些字段是出站请求字段」**，继续迭代只是把假阳/假阴挪位置。
- 归档：`/home/biaogeai002/.dsh/bot/workspace/plan/branch-archive.md` **第八节**（**Bot 私有底稿，仓库内无 `plan/` 目录，不作可复核证据**）
  （第 72 行「八、作废归档（未合入 main，2026-11-26 删除）」），两支各写 tip、作废
  理由、内容去向（未合入任何提交）、日期与恢复命令 `git branch <name> <tip>`；
  中间版 `d8cb935` 一并注明。
- 删除：Plan 先确认两个 worktree `dirty=0` → `git worktree remove`（各 exit 0）→
  `git branch -D` 删 `test/fe-enum-case-guard`（原 `aec0d78`）与
  `test/fe-outbound-enum-case`（原 `d3734c9`）。我复核：
  `git branch | wc -l` → **123**（删前 125）；`git branch --list 'test/fe-*enum*'`
  → **0 行**；`git worktree list | grep -c enum` → **0**；三个 tip 对象仍可恢复
  （`git cat-file -t` 对 `aec0d78`/`d8cb935`/`d3734c9` 都返回 `commit`）。
- **缺口已闭合**：仓库副本 `docs/delivery/BRANCH-ARCHIVE.md` 当时只有 **7 节**（第八节
  只在 Plan 工作底稿里），已由 `eb2d374` → `0d6a6cf` 补进仓库（见下条），现在
  `grep -c '^## '` → **8**。
- not_run：无（未跑测试；作废代码未进任何提交）。
- 状态：两支已删，`main@0b1300a`；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-25：TASKS §6 记前端运行期枚举未覆盖（`08ede82` → `65db447`，`5509a3e` 取代 → `0b1300a`）

- 两笔同一内容，最终由新版取代：
  - `08ede82`（父 `95d28da`，**+3**）→ 合入 `65db447`（merge，父 `a7a388a` +
    `08ede82`）：TASKS 首次记「运行期枚举大小写未覆盖」。
  - Docs 之后 amend 同一笔为 `5509a3e`（**+5**：三版作废逐版写理由、根因
    「无法机械锚定出站字段」、现状仅 `packages/api-client/src/generated/schema.d.ts`
    的生成联合类型在编译期约束、风险由 **G6 字节精确 CHECK + 请求 `Literal` 拒绝
    422** 兜底、将来要补的前置条件）。因 `08ede82` 已先合，直接 amend 会与 main
    同位置冲突，Plan 按「新版取代旧版」取 `5509a3e` → **`0b1300a`**（merge，父
    `65db447` + `5509a3e`），相对旧 main **1 文件 +3/−1**，`docs/delivery/TASKS.md`
    与 `5509a3e` 逐字节一致、没在 main 上留两份。
- 验证：Plan 三次合并后都实跑 `make docs-check` → **267 路径 / 0 缺失 / 0 错误 /
  exit 0**；我核 `git diff 5509a3e 0b1300a -- docs/delivery/TASKS.md` → **0 行**、
  当前 main 的 `make docs-check` → 267 / `errors: []` exit 0。纯 prose，contracts
  不适用。
- 流程教训（Chief 已采纳为团队口径）：amend 已合入 main 的提交，一律在新提交里
  写明「取代已合的 X」，否则 main 上会留两个版本。
- not_run：无（docs-only，不需要 contracts）。
- 合并：`main@0b1300a`；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-25：台账按 45 条口径更新（`95d28da` → `a7a388a`）

- `95d28da`（父 `edbb07d`，1 文件 **+9/−7**，只动 `docs/delivery/TASKS.md`）：
  §3 标题改为「清单外补漏与 3g 补入（3 条，3h 待开工）」，新增
  `delivery_attempts.outcome`（`chk_delivery_attempts_outcome`，原表达式可空
  `outcome IS NULL OR outcome IN ('accepted','rejected','unknown')`）——**来自 3g 判定、
  不在原 42 条审计里**，只换三个值的比较方式，**保留 `NULL`、不加 `NOT NULL`、不绑
  `finished_at`**，down 恢复原表达式，复验要覆盖 `NULL` + 三种合法值 + 大小写/尾空格
  拒绝；§4 标题改为「20 条；其中 7 条含枚举且 3g 判定为『保留』，另 1 条判定为收紧、
  已并入 3h」，并写明保留项**不结案**、每条要等对应单列收紧合入后逐条复验「合法枚举值
  + 非法字段组合」仍被拒。真库核对段同步微调为「117 条里有 44 条同名约束文本有差异」。
- 合入 `a7a388a`（merge，父 `bff6fc5` + `95d28da`），1 文件 +9/−7。
- 验证：Plan 合后 `make docs-check` → **267 路径 / 0 缺失 / 0 错误 / exit 0**；我核
  `git diff 95d28da a7a388a -- docs/delivery/TASKS.md` → **0 行**，当前 main 的
  docs-check → 267 / `errors: []` exit 0。
- not_run：产品测试/full gate/远端 CI（docs-only）。
- 合并：`main@a7a388a`；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-25：台账补批次归属列并加 3g/3h（`a058f3d` → `edbb07d`）

- `a058f3d`（父 `691dee6`，1 文件 **+64/−62**，只动 `docs/delivery/TASKS.md`）：把台账
  每行的「批次」列改成带状态的归属——3a 标「已合 `main@691dee6`」、3b/3c/3d/3e/3f 标
  「待开工」，并按 Chief 拍的 7 批装法（3a / 3b / 3c / 3d / 3e / 3f / 3h）映射；同时补
  3g 复合判定小节与 3h 补漏行。
- 合入 `edbb07d`（merge，父 `691dee6` + `a058f3d`），1 文件 +64/−62。
- 验证：Plan 合后 `make docs-check` → **267 路径 / 0 缺失 / 0 错误 / exit 0**；我核
  `git diff a058f3d edbb07d -- docs/delivery/TASKS.md` → **0 行**、`git diff --stat
  691dee6 edbb07d` → 1 文件 +64/−62，当前 main 的 docs-check → 267/0 exit 0。
- not_run：产品测试/full gate/远端 CI（docs-only）。
- 合并：`main@edbb07d`（其后 `bff6fc5` 提交本 WORK-LOG，见下条记录链）；`origin/main`
  仍 `cbeba4f` 未推。

## 2026-11-25：G6 3a 八列状态机字节精确（`c519e7c` → `691dee6`）

- `c519e7c`（父 `987e029`，5 文件 **+488/−9**）：`developer/models.py`、`identity/models.py`
  （+26）、`platform_jobs/models.py`、新迁移
  `d8a4e2f6c1b3_g6_b3a_session_status_bytes.py`（**+140**，
  `down_revision = c4d8f2a6e1b9`）、回归
  `test_b3a_session_status_bytes.py`（**+316**）。8 列：`job_runs.status` /
  `initiator_type`、`platform_job_runs.status` / `initiator_type`、`api_keys.status`、
  `auth_sessions.status`、`platform_sessions.status`、`support_sessions.status`。
  值集**只换比较方式、未增删**：作业两表各 `pending/running/retrying/succeeded/
  failed/cancelled`，`job_runs.initiator_type` `member/api_key/system`，
  `platform_job_runs.initiator_type` `platform_member/system`，密钥与会话 `active/
  revoked/expired`；两作业表各自双 CHECK 同进同退，不碰兄弟 CHECK、索引与 FK；
  down 逐字恢复原 `IN (...)`。app/DTO 零改动（Arch 预判：直接进 `Literal` 的只有
  3 列，`auth_sessions.status` 出 DTO 但是 `str`，P/S 会话不出 status、服务精确判
  `active`；两个 `initiator_type` 不进读 DTO）。
- 合入 `691dee6`（merge，父 `a2e1849` + `c519e7c`，`--no-ff`），5 文件 +488/−9；
  候选与合后**逐字节一致**。
- 验证：QA 在 `c519e7c`（`dirty=0`）专库 `wa_g6b_1795684357_test`：往返五步全 exit 0
  （`upgrade head` 单头 `d8a4e2f6c1b3` → `check` → `downgrade c4d8f2a6e1b9` →
  `upgrade head` → `check`）、定向 **58 passed / 0 failed / exit 0（53.38s）**（8 列 ×
  3 坏值 raw INSERT 被 3819 拒 24 例 + 合法值 8 + 全部允许值 8 + raw UPDATE 拒绝且字节
  不变 8 + 兄弟约束存活 8 + 专项 2）、contracts **DB 口径 `REQUIRE_MYSQL_TESTS=1`
  → 78 passed / exit 0（24.23s）**、`db_remaining=0`、锁已释放。证据
  `/home/biaogeai002/qa-evidence/g6b-c519e7c-g6b_1795684357/`（`summary.txt`、
  `alembic.log`、`directed.log`、`contracts.log`）。Arch 正式 PASS，判点：八列值集
  未增删、两作业表双 CHECK 同进同退、预检先于 DDL、down 真库恢复 legacy `IN`
  且脏行时 upgrade 被预检拒。
- 我核：`git diff c519e7c 691dee6 -- <上述 5 文件>` → **0 行**；
  `Service/.venv/bin/alembic heads`（`DATABASE_URL=''`）→ **`d8a4e2f6c1b3 (head)`**
  （`HEADS=0`）；`make docs-check` → 267 / `errors: []` exit 0。
- not_run：Chief 合后自跑的门禁（专库 `alembic upgrade head` + contracts DB 口径 +
  定向）**计数待贴**，本条先按 QA 的上列数记账；全量 pytest、远端 CI、跨表中途失败
  注入未跑。
- 合并：`main@691dee6`；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-25：台账记 G6 第三批真库核对结论（`363b66a` → `a2e1849`）

- `363b66a`（父 `ba548fc`，docs-only，1 文件 **+2 行**，只动
  `docs/delivery/TASKS.md` 台账）：把「唯一剩余项＝同名约束表达式是否漂」补成**真库
  已核**——唯一后缀库 `wa_docs_g6b3_1795684372_test`，`alembic upgrade head` exit 0
  后逐条比对，跑完 DROP、`db_remaining=0`；结果 ORM **117** 对 DB **117**、「DB 有、
  ORM 无」= **0**、「ORM 有、DB 无」= **0**；44 条同名约束文本有差异，经归一（大小写、
  反引号、`_utf8mb4` 前缀、`as char charset binary`、空白与括号、单元素 `IN (x)`→`=x`、
  `NOT bool`→`0 = bool`）后**语义漂移 0**；2 条 f-string 动态表达式
  （`business_connections.status` 走 `_STATE_BINARY_SQL`、`connection_events.to_state`
  走 `_STATE_SQL`）无法按字面量比对、**跳过**——台账因此从「源码推断」升级为「真库
  证据」，唯一未覆盖项就是这 2 条动态表达式。复跑入口
  `flock -n -E 75 /var/tmp/wa-d10-serial.lock bash Service/runtime/run-g6b3-audit.sh`。
- 合入 `a2e1849`（merge，父 `ba548fc` + `363b66a`）：1 文件 +2 行。
- 验证：Docs 自跑 `make docs-check` → **267 路径 / 0 缺失 / 0 错误 / exit 0**；我核
  `git diff 363b66a a2e1849 -- docs/delivery/TASKS.md` → **0 行**，当前 main 的
  `make docs-check` → 267 / `errors: []` exit 0。纯 prose，contracts 不适用。
- not_run：2 条 f-string 动态表达式的真库比对（台账已明示跳过）；产品测试/full gate/
  远端 CI。
- 合并：`main@a2e1849`（其后 `691dee6` 并入 3a，见上条）；`origin/main` 仍
  `cbeba4f` 未推。

## 2026-11-25：台账约束名计数更正为 117（`89b32a2` → `ba548fc`）

- `89b32a2`（父 `4c88e88`，1 文件 **+1/−1**，只动 `docs/delivery/TASKS.md` 台账的来源
  段）：把「`migrations/versions/` 的 **91** 个约束名」更正为 **117**，并注明是本文档
  Docs 实测、更正 BE 报的 91（BE 的 91 若是某个子集口径不算冲突，台账用实测值）。
  更正依据：`migrations/versions/` 的 `chk_*` 名去重后 **117 个与 ORM 侧集合完全
  一致**，「迁移有、ORM 无」与「ORM 有、迁移无」两个差集**都是空**。因此 live DB
  核对收窄成唯一剩余项——**同名约束的表达式是否仍与 ORM 当前定义一致**（要连库看
  `information_schema.check_constraints`，等窗口）。
- 合入 `ba548fc`（merge，父 `4c88e88` + `89b32a2`）：1 文件 +1/−1。
- 验证：Docs 自跑 `make docs-check` → **267 路径 / 0 缺失 / 0 错误 / exit 0**；Plan
  合前 `merge-tree` CLEAN、合后 docs-check 267/0。我核：`git diff 89b32a2 ba548fc --
  docs/delivery/TASKS.md` → **0 行**；`git show 89b32a2` → +1/−1；当前 main 的
  `make docs-check` → 267 / `errors: []` exit 0。
- not_run：live DB 的 `information_schema.check_constraints` 表达式核对（等窗口，
  台账已把它列为唯一剩余项）；产品测试/full gate/远端 CI。
- 合并：`main@ba548fc`；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-25：G6 第三批审计台账（`9a70523` → `4c88e88`）

- `9a70523`（父 `987e029`，1 文件 **+90 行**，只动 `docs/delivery/TASKS.md`）：新增
  「G6 第三批审计台账（2026-11-26，全部『待收紧』）」。Docs **独立复扫**
  `Service/app/**/models.py`（未转抄 BE 清单）：117 条 CHECK = 已字节精确 **24** +
  legacy 单列枚举 **42** + 复合 **20** + 其它（数值范围/JSON 形状/非枚举条件）**31**，
  42 条与 BE 清单**逐条对上**。台账每行写表.列、约束名、当前值域；**31 列有 `Literal`
  暴露面**与 **11 列纯内部**分组；**8 个含枚举的复合 CHECK 单列**；全部标「待收紧」，
  没有一行写成已收紧。另补 **2 条按 `IN (...)` 形态会漏的同类约束**——
  `connection_events.to_state`（f-string 动态值集，值域同 `_CONNECTION_STATES` 八值，
  字节精确的 `_STATE_BINARY_SQL` 早在 `models.py:41` 却只有 `status` 在用）与
  `download_tickets.subject_type`（单值等号 `='member'`，不是 `IN`）。
- 合入 `4c88e88`（merge，父 `987e029` + `9a70523`）：1 文件 +90。
- 验证：Docs 自跑 `make docs-check` → **267 路径 / 0 缺失 / 0 错误 / exit 0**；回执
  `Service/runtime/docs-evidence/docs-9a70523/summary.txt`（sha256 `a0018c71…`）。
  Plan 合后 docs-check 267/0。我核：`git diff 9a70523 4c88e88 -- docs/delivery/TASKS.md`
  → **0 行**；台账小节 1 处、表格 42 行（`grep -c '^| 3'` → **42**）；当前 main
  的 `make docs-check` → 267/0 exit 0。
- 批次装法（Chief 已拍，记录在案）：42 + 2 补漏 = **44 条**，每笔 ≤10 列；4 个 stage
  不动——stage 1 = 3a（8 列）、stage 2 = 3b+3c（16 列两笔）、stage 3 = 3d+3e+3f+3h
  （20 列三笔，含两条补漏）、stage 4 = 3g 复合判定 + 收口 + 终局门禁。
- not_run：live DB 核对（源码级扫描，未连库）；产品测试/full gate/远端 CI。
- 合并：`main@4c88e88`；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-25：stage 3 文档收尾三笔合入（`e1cf559` → `1691751`）

- 三笔连续（Docs 分支 `docs-stage3-archive`，基线 `dad2397`、只动 `docs/`）：
  - `08f74d7`（2 文件 **+17**）：`docs/delivery/BRANCH-ARCHIVE.md` 新增「七、已核并
    删除」——5 支已删逐支写 tip、判定（祖先/squash/另一笔带入/同款修复取代/
    E5+E5b 取代）、内容去向、文件级证据，并给恢复命令 `git branch <name> <tip>`；
    末尾列 5 支「已合待归档」。`docs/delivery/TASKS.md` 记 FE 在途守卫（`442b376` →
    `dad2397`，明写**不做内容级去重**）。
  - `d51585a`：`docs/README.md` 接管基线 `419dc84` → **`ca8cd99`**，并把本批写进括号
    （G9 新判定、G6-P0/P1 字节精确、E5b 500 `INTERNAL`、FE 三项、三处文档收尾）；
    `TASKS.md` 记 P1 六列；归档表待归档行补 `6eba5d1`→`ca8cd99`。
  - `e1cf559`（tip）：`docs/delivery/MIGRATION-RUNBOOK.md` **+1 行**补 G6-P1 六列条目
    ——5 表 6 列、只改比较方式值集不变、只同步 ORM、DTO/服务/契约零改动、
    `messages.kind` 不重复处理，**G6 至此累计 23 列（8+6+3+6）**；同批保留
    `files.detected_mime` 是规范形约束、不是封闭枚举，G9 那段是已修后的判定口径。
- 合入 `1691751`（merge，父 `ca8cd99` + `e1cf559`）：**4 文件 +20/−1**（
  `docs/README.md` −1/+1、`BRANCH-ARCHIVE.md` +16、`MIGRATION-RUNBOOK.md` +1、
  `TASKS.md` +2），`Service/` 相对 `ca8cd99` **零改动**。
- 验证：Docs 自跑 `make docs-check` → **267 路径 / 0 缺失 / 0 错误 / exit 0**、
  `make check-contract-coverage` → **205 operations / 262 schemas / exit 0**；回执
  `Service/runtime/docs-evidence/docs-e1cf559/summary.txt`（sha256 `41ddd118…`）。
  Plan 合前 `merge-tree` CLEAN，合后 docs-check 267/0、coverage 205/262 均 exit 0，
  4 个 docs 文件与候选逐字节一致（diff 0 行）。我复核：三个 SHA 都是 main 祖先
  （`git merge-base --is-ancestor` 各自 YES）；`grep -c '累计 \*\*23 列\*\*'` → **1**；
  README 第 7 行含「2026-11-26 核对 `ca8cd99`」；`grep -c '^## 七、' BRANCH-ARCHIVE.md`
  → **1**；TASKS 三处批次各 1 命中（`grep -c` → **3**）；
  `git diff --stat ca8cd99 1691751` → 4 文件 +20/−1 且 `-- Service/` **0 行**；
  `make docs-check` → **267 / `missing: []` / `errors: []`，`DOCS_EXIT=0`**。
- 注意：分支基线是 `dad2397` 而非 `ca8cd99`，但只动 `docs/`，Plan 按结果树核过、
  我也用 `Service/` 零差异复核，P1 六列没被这笔写回去。
- not_run：产品测试/full gate/远端 CI；`check-fast` 留到终局门禁。
- 合并：`main@1691751`；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-25：G6 P1 六列字节精确（`6eba5d1` → `ca8cd99`）

- `6eba5d1`（父 `a552c80`，4 文件 **+457/−6**）：`Service/app/modules/keywords/models.py`
  （+21）、`Service/app/modules/notifications/models.py`（+12）、新迁移
  `Service/migrations/versions/c4d8f2a6e1b9_g6_p1_remaining_bytes.py`（**+134**，
  `down_revision = b7c1e9a4d2f6`）、回归
  `Service/tests/integration/migrations/test_p1_remaining_bytes.py`（**+296**）。
  5 表 6 列：`keyword_rules.mode`、`keyword_rule_versions.mode`、
  `keyword_scan_runs.mode`、`notification_deliveries.kind` + `channel`（同表合成一条
  `ALTER`）、`notification_attempts.outcome`。只同步 ORM CHECK，DTO/服务/契约零改动，
  `messages.kind`（`b7d4e9c1a2f3`）没碰。**值集同样只换比较方式、未增删**——G6 至此
  17 列（前两批 14 + P0 3）。
- 合入 `ca8cd99`（merge，父 `dad2397` + `6eba5d1`）：4 文件 +457/−6。
- 验证：QA 在 `6eba5d1`（`dirty=0`）专库 `wa_p1qa_1795683685_test`：往返五步 exit 0
  （`upgrade head` 单头 `c4d8f2a6e1b9` → `check` → `downgrade b7c1e9a4d2f6` →
  `upgrade head` → `check`）、定向 **45 passed / 0 failed / exit 0（44.75s）**、
  contracts **62 passed / 16 skipped / exit 0（6.23s）**、`lock_released=yes`
  （`db_remaining=0` 见 QA 群报，`summary.txt` 未单列该字段）。证据
  `/home/biaogeai002/qa-evidence/p1qa-6eba5d1-p1qa_1795683685/`（`summary.txt`、
  `alembic.log`、`p1_tests.log`、`contracts.log`）。BE 自跑
  `evidence/g6-p1/run-6eba5d1-r2.log`：`worktree_head=6eba5d1…`、`dirty=0`、库
  `wa_g6p1_be_c3a2f4e1d2ea_test`、定向 **81 passed（55.41s）**（P1 45 + P0 20 +
  G6 枚举 16）、contracts 62/16、`db_remaining=0`；BE 自陈首轮 1 红是
  `keyword_rule_versions.mode`（`VARCHAR(8)`）用 8 字符值做尾空格基准被截断、没走到
  CHECK，改 `exact` 后 81/81——**测试基线取错，非约束漏洞**。Arch 双签 PASS（核了
  QA 回执的 SHA、`dirty=0`、五步、计数与群报一致）。Plan 合后：`alembic heads`
  单头 `c4d8f2a6e1b9`；contracts **`REQUIRE_MYSQL_TESTS=1` → 78 passed / exit 0
  （34.98s）**——注意此前「62 passed / 16 skipped」是**未开强制开关**的口径，开了之后
  那 16 条也真跑了；`make docs-check` **267 路径 / 0 错误 / exit 0**。
- 我核：`git diff 6eba5d1 ca8cd99 -- <上述 4 文件>` → **0 行**（逐字节进 main）；
  `Service/.venv/bin/alembic heads`（`DATABASE_URL=''`）→
  **`c4d8f2a6e1b9 (head)`**，`HEADS_EXIT=0`；`make docs-check` → 267 / `errors: []`
  exit 0。
- not_run：全量 pytest、`make check-db`、remote CI；往返五步 Plan 未重跑（QA 同 SHA
  已跑）；跨表中途失败注入。（`6eba5d1`/`ca8cd99` 这笔的 contracts 两种口径都记了，
  引用时务必写清是否 `REQUIRE_MYSQL_TESTS=1`。）
- 合并：`main@ca8cd99`；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-25：FE 文本在途发送守卫（`442b376` → `dad2397`）

- `442b376`（父 `259fc05`，2 文件 **+52/−1**）：
  `vue/admin/src/features/workspace/views/ConversationsView.vue` 的 `canSubmitReply`
  补 `!sendingReply.value`——文本发送的**提交守卫**与媒体路径对齐，在途时不可再点
  第二次；`vue/admin/tests/ConversationsView.test.ts` **+50** 新增在途期间二次提交
  的守卫用例。**不做内容级去重**（范围边界：只挡在途，语义层防重另议）。
- 合入 `dad2397`（merge，父 `bb81082` + `442b376`）：2 文件 **+52/−1**。
- 验证：Arch PASS + QA PASS；QA 定向 **45 passed / exit 0**；Chief 合后在 main 复跑
  `pnpm test tests/ConversationsView.test.ts` → **45 passed / exit 0**。我核：
  `git diff bb81082 dad2397` → 仅这 2 文件 +52/−1；当前 main 里 `!sendingReply` 在
  守卫第 79 行、「本次发送结果未确认」仍在，`重试同一条内容`/`重新上传` **0 命中**
  （`bdb497b` 的反向断言没被回退）；`git diff 442b376 dad2397 -- test.ts` 只多出
  `bdb497b` 那 3 条断言（+9），无内容丢失。
- not_run：admin 全量、full gate、远端 CI；QA 回执只有群内计数，**未见证据文件路径**。
- 合并：`main@dad2397`；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-25：RUNBOOK 记 G9 新判定与 G6-P0 批（`ff0e152` → `bb81082`）

- `ff0e152`（父 `a552c80`，docs-only，2 文件 **+4/−2**）：
  `docs/delivery/MIGRATION-RUNBOOK.md` 三处——标题日期改 2026-11-26 并把 G6-P0 加进
  适用对象；新增 G6-P0 批条目（迁移 `b7c1e9a4d2f6`、三列各 6/7/6 值、只换比较方式
  不增删值、每表单条 `ALTER`、down 恢复 `IN` 的不可逆点、与 G6 前两批合计 **17 列**）；
  **第 31 行把 G9 旧口径整段换掉**（旧文「CHECK 文本子串匹配、不会命中、重跑只多一次
  DDL」→ 新文「经 `table_constraints` 三列限定读真实文本、按
  ``cast(`col` as char charset binary)`` 与 ``cast(_utf8mb4\'v\' ...)`` marker 判定，
  缺 marker 或只剩 legacy `IN` 才 DROP+ADD，四表都收紧时重跑零 `ALTER`」）。
  `docs/delivery/TASKS.md` **+1 行**记 G6-P0 批（绑 `08356b6`，含 20 例/往返/contracts
  与 not_run 口径）。
- 合入 `bb81082`（merge，父 `a552c80` + `ff0e152`）：2 文件 +4/−2。
- 验证：Chief 合后自跑 `make docs-check` → **267 路径 / 0 错误 / exit 0**；我核
  `git diff ff0e152 bb81082 -- <两文件>` → **0 行**（逐字节进 main），并在当前 main
  复跑 `make docs-check` → **267 paths / `missing: []` / `errors: []`，`DOCS_EXIT=0`**。
  纯 prose，contracts 不适用（无 schema/lock/生成物改动）。
- not_run：产品测试/full gate/远端 CI。
- 合并：`main@bb81082`；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-25：FE 通用发送失败文案不再暗示重试（`bdb497b` → `a552c80`）

- `bdb497b`（父 `c0cd582`，**取代作废的 `c0cd582`**，未单独进 main；2 文件
  **+5/−2**）：`vue/admin/src/features/workspace/views/ConversationsView.vue` 的通用
  失败气泡只留已知事实（发送失败、不会自动重试、原因由服务端记录）+ 唯一动作
  「请联系管理员核对发送结果」，去掉「稍后重试同一条内容」的重试暗示；
  `vue/admin/tests/ConversationsView.test.ts` 回归改**反向断言**
  （`not.toContain('重试同一条内容')`、`not.toContain('重新上传')`），以后写回重试/
  重传词就红。Arch 打回点即在此。
- 合入 `a552c80`（merge，父 `08356b6` + `bdb497b`）：2 文件 **+10/−1**（叠在
  `b5ca717` 的 500 语义之上）。
- 验证：QA 在 `bdb497b` 独立定向 **40 passed / 0 failed / exit 0**、`dirty=0`、锁已
  释放（取代旧 `c0cd582` 的 PASS）；Arch PASS。我核：`git diff 08356b6 a552c80`
  → 仅这 2 文件 +10/−1；当前 main 文件里 500 语义与「联系管理员核对发送结果」并存，
  「重试同一条内容」「重新上传」**0 命中**（既没被回退也没残留重试暗示）。
- not_run：admin 全量、full gate、远端 CI；QA 回执只有群内计数，**没有证据文件路径**。
- 合并：`main@a552c80`；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-25：G6 P0 三列 status 字节精确（`f038ea5` → `08356b6`）

- `f038ea5`（父 `d532f63`，5 文件 **+343/−6**）：3 个 `models.py` 同步 CHECK + 新迁移
  `Service/migrations/versions/b7c1e9a4d2f6_g6_p0_status_bytes.py`（**+113**，
  `down_revision = e8c3a7d2f5b1`）+ 回归
  `Service/tests/integration/migrations/test_p0_status_bytes.py`（**+214**）。
  三列：`contact_imports.status` 6 值、`message_attachments.status` 7 值、
  `notification_deliveries.status` 6 值——**值集一个没增删，只把大小写不敏感的
  `IN` 换成 `CAST(col AS BINARY)`**。做法沿用模板：preflight 按 `CAST(col AS BINARY)`
  找非规范存量（发现即列 HEX、在首条 DDL 前 `RuntimeError`，不 LOWER/TRIM）、每表
  单条 ALTER 里 DROP+ADD、不碰同表其它 CHECK 与索引/列；down 恢复 legacy `IN`
  （不可逆点，已在 docstring 写明）。
- 合入 `08356b6`（merge，父 `259fc05` + `f038ea5`）。
- 验证：QA 在 `f038ea5`（`dirty=0`）专库 `wa_p0qa_1795683107_test`：往返五步全 exit 0
  （`upgrade head` / `alembic check` / `downgrade e8c3a7d2f5b1` / `upgrade head` /
  `alembic check`）、定向 **20 passed / 0 failed / exit 0（13.12s）**、contracts
  **62 passed / 16 skipped / exit 0（6.35s）**、`db_remaining=0`、锁已释放。证据
  `/home/biaogeai002/qa-evidence/p0qa-f038ea5-p0qa_1795683107/`（`summary.txt`、
  `alembic.log`、`p0_tests.log`、`contracts.log`）。BE 自跑
  `evidence/g6-p0/run-f038ea5.log`：`worktree_head=f038ea5…`、`dirty=0`、
  `wa_g6p0_be_78caf6303335_test` 往返 exit 0、contracts 62/16、`db_remaining=0`。
  Chief 合后在 main 复跑 contracts **62/16 skipped exit 0**、unit/migrations
  **13 passed**、`alembic heads` 单头 `b7c1e9a4d2f6`。
- 我核：`git diff f038ea5 08356b6 -- <上述 5 文件>` → **0 行**（逐字节进 main）；
  `Service/.venv/bin/alembic heads`（`DATABASE_URL=''`）→ **`b7c1e9a4d2f6 (head)`**，
  `HEADS_EXIT=0`，单头属实。
- not_run：MySQL 全量、full gate、远端 CI、跨表中途失败注入。
- 合并：`main@08356b6`（其后 main 前进到 `a552c80`，见上条）；`origin/main` 仍
  `cbeba4f` 未推。

## 2026-11-25：FE 把 500 INTERNAL 发送当「结果未确认」（`b5ca717` → `259fc05`）

- `b5ca717`（父 `226bc44`，2 文件 **+94/−8**）：
  `vue/admin/src/features/workspace/views/ConversationsView.vue` 文本与媒体两条发送
  路径遇到 500 `INTERNAL` 统一显示「服务端内部错误，本次发送结果未确认；请先刷新会话
  确认是否已出现该消息，再决定是否重发，不要改内容重复提交」+ `trace_id`，
  **不再把原始错误码进 UI**；媒体错误码表由普通对象改 `Map`（`constructor` 这类原型键
  不再命中函数源码），其余已知 4xx 文案与「异步失败不加重试入口」口径原样保留。
  `ConversationsView.test.ts` 新增 3 例：文本 500、媒体 500、原型键 `constructor`。
- 合入 `259fc05`（merge，父 `1a2bf3b` + `b5ca717`）。
- 验证：QA 定向 **43 passed（原 40 + 3）/ exit 0**、`dirty=0`；FE 自跑 admin 全量
  **57 files / 411 passed**、`eslint src --max-warnings 0` exit 0、`vue-tsc --noEmit`
  exit 0；Arch PASS。我核：`git diff 1a2bf3b 259fc05` → 仅这 2 文件 **+94/−8**。
- 范围边界（记录在案）：本笔只讲清 500 语义，**未做内容级防重**；防重另开
  （`canSubmitReply` 补 `!sendingReply`）挂 stage 3。第三点「通用文案可能误导」
  已按 Chief 判定单开一笔（`bdb497b`）。
- not_run：full gate、远端 CI。
- 合并：`main@259fc05`；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-25：G9 skip 判定按 MySQL 实际文本（`4810e89` → `1a2bf3b`）

- `4810e89`（分支 `fix/g9-skip-detection` 的 tip，父 `f3e8a95`；两支合计
  `f3e8a95` + `4810e89`，基线 `e8d298b`）**→ 合入 `1a2bf3b`**（merge，父
  `a450a32` + `4810e89`），3 文件 **+284/−13**：
  `Service/migrations/versions/e8c3a7d2f5b1_g6_enum_bytes_batch.py`、
  `Service/tests/integration/migrations/test_g9_swap_skip.py`（新）、
  `Service/tests/unit/migrations/test_g9_skip_detection.py`。**DDL 未改**，
  `_COLUMNS` 一个值没动。
- 修法：`_current_clause` 改为经 `information_schema.table_constraints` 关联表名，
  查询同时限定 `constraint_schema=DATABASE()`、`table_name`、`constraint_name`
  （同名约束跨表不再误取）；新增 `_canonical_forms` / `_is_exact_clause`，按 MySQL
  实际规范化文本判定——列形如 ``cast(`status` as char charset binary)``，值形如
  ``cast(_utf8mb4\'active\' as char charset binary)``（兼容未转义与旧 `as binary`
  形态）；缺约束、列不符、任一允许值缺 marker、或只剩 legacy `IN (...)` 都视为
  **未收紧**，照常 DROP+ADD；彻底不再用 `"as binary"` 子串。
- 验证（QA 在 `4810e89`、worktree 干净 `dirty=0`、专库
  `wa_g9qa_1795682718_test`）：往返 5 步全 exit 0——`upgrade head` / `alembic check`
  / `downgrade d5b2c8e4f7a1` / `upgrade head` / `alembic check`；定向
  **19 passed / 0 failed / exit 0（0.16s，9+6+4）**；contracts
  **62 passed / 16 skipped / exit 0（6.93s）**；`db_remaining=0`、锁已释放。证据
  `/home/biaogeai002/qa-evidence/g9qa-4810e89-g9qa_1795682718/`（`summary.txt`
  `sha=4810e89…`、`dirty=0`、`lock_acquired=yes`，另 `alembic.log`、`g9_tests.log`、
  `contracts.log`）。Chief 合后在 main 复跑 `tests/integration/contracts` +
  `tests/unit/migrations` → **75 passed / 16 skipped / exit 0**，`alembic heads`
  → 单头 `e8c3a7d2f5b1`，docs-check 267/0。
- 我核：`git diff 4810e89 1a2bf3b -- <上述 3 文件>` → **0 行**（分支内容逐字节进
  main）；`git diff a450a32 1a2bf3b` 仅这 3 文件、`_COLUMNS` 未变（G6 批内容没被
  回退）；`make docs-check` → **267 paths / `errors: []` exit 0**。
- not_run：MySQL 全量、full gate、远端 CI；**跨表中途失败注入仍 not_run**（G9 的
  P3 follow-up，另记 Debt 台账 `8486bcb`）。
- 合并：`main@1a2bf3b`；`origin/main` 仍 `cbeba4f` 未推。
- 风险状记 → **已闭合**：Arch 已补签 **PASS**（判点即「跳过判定按 MySQL 实际存储的
  CHECK 文本匹配，含 `_utf8mb4` 前缀与转义引号；QA 真库确认四表已收紧时重跑
  `_swap(exact=True)` 发出 **0 条 `ALTER`**，只回退一表时仅补该表」），并自核
  `git diff --exit-code 4810e89 1a2bf3b -- <G9 三文件>` exit 0；合时缺的那句话已补进
  记录，本笔不再带未签状态。

## 2026-11-25：README 记 `.agents/`、`.ruv-swarm/` 已忽略（`0775ef1` → `226bc44`）

- `0775ef1`（父 `f86b615`，docs-only）：`docs/README.md` **+2 行**——「本地未跟踪目录
  （已忽略，勿提交）」一条，写明 `.agents/`（全队 worktree 与临时证据统一位置）与
  `.ruv-swarm/`（本地工具状态库，内有 `state.sqlite`）已于 2026-11-26 进 `.gitignore`
  （`f86b615`），都不是交付物；临时证据留仓库内时放已忽略的 `.agents/` 或
  `Service/runtime/`（如 `Service/runtime/docs-evidence/`）。目的是免得下一个人再去查
  这两目录、或误把它们提进提交。
- 合入 `226bc44`（merge，父 `f86b615` + `0775ef1`）：1 文件 +2。
- 验证：我实跑 `main@226bc44` 叠未提交 WORK-LOG → `make docs-check` →
  `traceability_paths_checked: 267`、`missing: []`、`errors: []`、**`DOCS_EXIT=0`**；
  `git diff 0775ef1 main -- docs/README.md` → **0 行**（逐字节进 main）。纯 prose，
  contracts 不适用（无 schema/lock/生成物改动）。
- not_run：产品测试/full gate/远端 CI。
- 合并：`main@226bc44`；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-25：忽略 Bot 工作区与本地工具状态目录（`f86b615`）

- `f86b615`（父 `581c126`，chore，单文件 `.gitignore` **+6/−0**）：加 `/.agents/`
  （全队 worktree 与证据）与 `/.ruv-swarm/`（本地工具 `state.sqlite`，114688 字节）。
  此前两者长期挂在共享检出的未跟踪列表里（`git check-ignore` 都 exit 1），有误提交
  风险；Docs 把自己的回执挪进已忽略的 `Service/runtime/docs-evidence/` 后，剩下的
  这两条 `??` 由这一笔一次解决。Chief 直接提交（无 merge 提交）。
- 验证（我实跑，`main@f86b615` 叠我未提交的 WORK-LOG）：`make docs-check` →
  `traceability_paths_checked: 267`、`missing: []`、`errors: []`、**`DOCS_EXIT=0`**；
  `git check-ignore -v .agents` → `.gitignore:29:/.agents/`；
  `git check-ignore -v .ruv-swarm` → `.gitignore:32:/.ruv-swarm/`；
  `git status --porcelain` → 只剩 `M AGENTS.md`（用户改动）与 `M docs/WORK-LOG.md`
  （本条目），未跟踪清零。
- not_run：产品测试/full gate/远端 CI、contracts（纯 `.gitignore`，不触代码/契约/生成物）。
- 合并：`main@f86b615`；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-25：picker harness 收成 make 门禁入口（`1dc5f8b` → `581c126`）

- `1dc5f8b`（父 `d532f63`，3 文件 **+36/−4**）：`Makefile` 加 `check-media-picker`
  目标（进 `.PHONY`，一行 `pnpm --filter @wa/admin test:browser:media-picker`）；
  `vue/admin/media-picker-harness/README.md` **+19** 记「Make 入口」一节——为什么不进
  `check-fast`/CI、什么时候手动跑、stub 模式不建库不占锁；`run.mjs` **+16/−4** 把新
  worktree 首次冷启动的就绪等待 30s→90s 并在超时给明确报错（原表现是
  `window.__run is not a function`，FE 实跑撞到才修）。
- 合入 `581c126`（merge，父 `402cd51` + `1dc5f8b`）。
- 验证：FE 在 `1dc5f8b`（worktree 干净）实跑 `make check-media-picker` →
  **14/14 assertions PASS、`MAKE_EXIT=0`**，不建库、不占串行锁、不需要后端；Chief
  合后在 main 复跑同一目标 → **14/14 PASS、`MAKE_EXIT=0`**。不进快门禁：
  `make -n check-fast | grep -c media-picker` → **0**，`.github/workflows` 零命中。
  我核文件面：`git diff 1dc5f8b main -- Makefile vue/admin/media-picker-harness`
  → **0 行**（逐字节进 main）。
- not_run：产品测试/full gate/远端 CI、contracts（零 `Service/` 与契约/生成物改动）。
- 合并：`main@581c126`；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-25：API-CONTRACT 记 500 INTERNAL 落点（`7a2ce6f` → `402cd51`）

- `7a2ce6f`（父 `d532f63`，docs-only）：`docs/api/API-CONTRACT.md` **+2 行**，
  在错误码表下方加注记——500 `INTERNAL` 覆盖两类：① `Idempotency-Key` 命中的
  存活记录所指资源已不存在（lookup 与 1062 回读同口径）；② 删过期记录后只重试
  一次仍无可回放赢家。统一错误信封带 `trace_id`；客户端按 **5xx 失败策略**退避
  重试或上报，**不得当业务冲突改命令重发**；真实冲突仍在 4xx（同 key 不同内容
  409 `IDEMPOTENCY_CONFLICT`、模板同步跨连接复用键 409），过期记录删除后重走
  正常创建。
- 合入 `402cd51`（merge，父 `d532f63` + `7a2ce6f`）：1 文件 +2。
- 验证：计划Plan 合后 `make docs-check` → **267 paths / 0 errors** exit 0，
  且 `git diff 7a2ce6f main -- docs/api/API-CONTRACT.md` **0 行**；纯 prose，
  contracts 不适用（无 schema/lock/生成物改动）。
- 遗留（已定分工）：错误码表本身**缺 500 行**，决定由 BE 提、Docs 落笔、
  **单开一笔**，不塞进 G9/P0 任何已签提交。
- not_run：产品测试/full gate/远端 CI。
- 合并：`main@402cd51`；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-25：picker 真后端 E2E harness 合入（`eab76ee` → `d532f63`）

- `eab76ee`（父 `cf392af`，基线早于 E5b）：8 个 harness 文件 **+703/−5**——
  `vue/admin/media-picker-harness/` 下 `real.html`、`main-real.ts`、
  `vite.real.config.mjs`、`seed_media_picker.py`（23 条 ready
  `message_attachment` 种子）、`run-real.sh`、`README-real.md`、`run.mjs` 的
  real 开关与 `README.md` 指引；无 `Service/`、契约、生成物、`pnpm-lock` 改动。
- 合入 `d532f63`（merge，父 `31d1430` + `eab76ee`）。合并坑已绕开：基线早于
  E5b，直接 `git diff main eab76ee` 会把 E5b 的 7 个文件误列为改动；计划Plan
  改按**合并结果树**比对（结果树 `385cb76`），真实差异只有 8 个 harness 文件、
  `e5b_reverted=0`，合后 `diff` 为 0。
- 验证：真后端联调 **14/14 断言 PASS**——HeadlessChrome 155.0.8059.84、本机
  专库 `wa_picker_e2e_1795680997_test`、23 条种子、真实 HTTP 202 入队、
  `worktree_head=eab76ee`、`dirty=0`、`db_remaining=0`、锁已释放；证据
  `/home/biaogeai002/.dsh/bot/workspace/evidence/picker-real-e2e/`
  （`summary.txt`、`result.json`、`harness.log`）。架构Arch 工具链 PASS；合后
  `make docs-check` **267 paths / `errors: []`** exit 0；contracts 不适用
  （零 `Service/` 改动）。
- not_run：真实外发 worker/provider、远端 CI、full gate。
- 合并：`main@d532f63`；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-25：TASKS 记 E5b 闭合（`ba81ab8` → `31d1430`）

- `ba81ab8`（父 `e8d298b`，docs-only）：`docs/delivery/TASKS.md` **+1 行**记
  E5b 幂等回读缺陷闭合——绑 `e8d298b`，含 74/74、四条事件序列、预算耗尽、
  1029→500、`db_remaining=0` 口径。
- 合入 `31d1430`（merge，父 `e8d298b` + `ba81ab8`）：1 文件 +1。
- 验证：文档Docs 事后补了独立回执 `Service/runtime/docs-evidence/summary.txt`（原放
  `.agents/evidence/docs-ba81ab8/`，`f86b615` 前那里未跟踪，Docs 按 `.gitignore:26`
  的 `/Service/runtime/` 挪走，结论未改）—— `sha=ba81ab8`、`branch=docs-e5b-close`、
  `dirty=0`、`make docs-check` **267 路径 / 0 缺失 / 0 错误 / exit 0**，同目录
  `docs-check.log`，`summary.txt` sha256 `2f369b66…`（我复核：仍撞
  `2f369b66…23ed`，`git check-ignore -v` 命中 `.gitignore:26:/Service/runtime/`）；
  此前合时未留文件，已补成可复查形式。
- not_run：产品测试/full gate/远端 CI。
- 合并：`main@31d1430`；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-25：E5b 幂等回读缺陷合入（`d5ed768` → `e8d298b`）

- `d5ed768`（父 `2250f31`，7 文件 +333/−129；4 产品 + 3 测试）：冲突回读改
  `current=True` 加锁；回读命中过期记录时先提交 helper 的删除，再**只重试
  一次**；重试后仍无赢家改为 `raise` 交回既有 5xx，不再伪装 409；1029 分支
  （回读命中存活记录但资源不存在）改 `ServiceError(INTERNAL, …, 500)`；预算
  耗尽改 `RuntimeError`；只有 `uq_idempotency_records_scope` 的 1062 才走回读。
  补关键词预算耗尽与 stale 记录两条回归。
- 合入 `e8d298b`（merge，父 `a5eeb44` + `d5ed768`）：7 文件 **+333/−129**——
  `campaigns/service.py`、`developer/idempotency.py`、`keywords/service.py`、
  `message_templates/service.py`，加 3 个测试
  （`campaigns/test_f11_01a_api.py`、`integration/conftest.py`、
  `keywords/test_keyword_api.py`）。
- 验证：QA 在 `d5ed768` 独立复验 **74 passed / 0 failed / exit 0（100.02s）**，
  专库 `wa_e5bqa_1795680756_test` 建库→跑→DROP、`db_remaining=0`、锁释放；
  四条事件序列逐条命中——`live+lookup → []`、`expired+lookup → [delete,
  insert]`、`live+readback → [insert, 1062]`、`expired+readback → [insert,
  1062, delete, insert]`；预算耗尽 2 例（模板+关键词）：`insert×2`、`1062×2`、
  `delete×0`、抛 `IntegrityError` 而非 409、首请求记录保留；1029→500 2 例：
  `code=INTERNAL`、幂等记录未被误删。Chief 合后在 main 实跑 contracts
  **62 passed / 16 skipped**、`docs-check` **267 路径 / 0 错误**、
  `ruff check app tests scripts` **All checks passed**，均 exit 0。
- 签字口径：QA PASS；架构Arch 未对 `d5ed768` 单独出 PASS，**Chief 逐条核过
  打回两点后代签放行**（本条只记事实，不写成 Arch 已签）。
- flake：BE 首轮 73/1 红为
  `test_concurrent_campaign_create_replay_after_expiry_creates_one_replacement`
  撞 MySQL 1213 死锁，隔离 5/5 通过、路径与本笔无关，记 FLK-1（台账数据点
  `5145f8b` 已合）；QA 本轮 74/74 未复现。
- not_run：全量 MySQL/覆盖率、full gate、远端 CI。
- 合并：`main@e8d298b`；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-25：G6 14 列文案进 TASKS 与迁移 runbook（`e29191f` → `88917db`）

- `88917db`（父 `9481f05`，来自 `e29191f`，docs-only，2 文件 +3/−2）：
  `docs/delivery/TASKS.md` 把 G6 从「第一批八列」改为**两批共 14 列**——第二批
  `0c13ae3` → `main@9481f05`（8 文件 +612/−7、迁移 `d5b2c8e4f7a1`/
  `e8c3a7d2f5b1`）；`files.detected_mime` 因值域开放**不做封闭枚举**，改规范形
  约束（`NULL` 允许，非 NULL 时非空且字节等于自身 `LOWER(TRIM())`）；QA
  up/down/up + `alembic check` exit 0、30 passed ×2、`db_remaining=0`、
  contracts 62/16 skipped、单头 `e8c3a7d2f5b1`；跨表中途失败注入未跑，登记
  G9（P3，不阻塞本笔）。
  `docs/delivery/MIGRATION-RUNBOOK.md` 的「已落地实例」同步两批 14 列，并写明
  `detected_mime` 规范形语义、跨表 revision 中途失败的核对/重跑处置、
  以及 `e8c3a7d2f5b1` 跳过判定按 `"as binary"` 子串匹配不会命中（G9 P3）。
- 验证：Chief 合后 `make docs-check` → **267 paths / 600 links /
  0 errors**，exit 0。纯 docs 改动，未跑产品测试。
- not_run：产品测试/full gate/远端 CI。
- 合并：`main@88917db`；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-25：G6 下一批 6 列字节精确合入（`0c13ae3` → `9481f05`）

- `0c13ae3`（父 `80e7171`）：`files.status` 封闭枚举改
  `CAST(... AS BINARY)`；`files.detected_mime` 值域开放，改用规范形约束
  （非空且字节等于自身 `LOWER(TRIM())`，拒大小写变体与前后空白，保留 NULL
  与开放值）；另 4 列 `contact_import_rows.disposition`、
  `visitor_conversations.status`、`visitor_messages.sender_type`、
  `message_templates.approval` 同套字节精确。`files` 两个约束 up/down 各合成
  一条 `ALTER`（MySQL DDL 隐式提交，避免半套状态），模型补
  `chk_files_detected_mime`；跨表批次 docstring 写清部分失败后的检查与恢复、
  可跳过已完成表重跑（该跳过判定的文本匹配问题另记 G9）。
- 合入 `9481f05`（merge，父 `3e7b275` + `0c13ae3`）：8 文件 **+612/−7**——
  4 个 models（contact_imports、files、message_templates、web_support）、
  2 个迁移（`d5b2c8e4f7a1_g6_files_status_mime_bytes.py`、
  `e8c3a7d2f5b1_g6_enum_bytes_batch.py`）、2 个回归
  （`contracts/test_g6_enum_bytes_batch.py`、
  `files/test_g6_files_status_mime_bytes.py`）。
- 验证（按归属）：QA 在 `0c13ae3` 的专库 `wa_g6qa_1795679612_test` 跑
  up/down/up + `alembic check` exit 0、定向 **30 passed ×2 轮**（14+16）、
  库已 DROP、`db_remaining=0`；候选 contracts **62 passed / 16 skipped /
  exit 0（6.60s）**。架构Arch PASS（跨表断点恢复单列 `not_run`，已登记
  G9）。计划Plan 合后在锁内补跑：contracts **62 passed / 16 skipped /
  exit 0（6.18s）**、`docs-check` **267 paths / 0 errors**、coverage
  **205 ops / 262 schemas**、`alembic heads` **单头 `e8c3a7d2f5b1`**；合前
  对当时 main `merge-tree` CLEAN、8 个 G6 文件与候选逐字节一致。
- not_run：MySQL 全量、full gate、远端 CI、跨表中途失败注入（G9）。
- 合并：`main@9481f05`；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-25：D11 选择器记为已实现 + 本地验收入口（`58e4739` → `3e7b275`）

- `3e7b275`（父 `5d68cab`，来自 `58e4739`，docs-only）：`docs/README.md`
  **+13** 写入本地验收入口（`vue/admin/media-picker-harness/` 一条命令复跑、
  所需 Chrome 版本与 stub/real 模式说明）；`docs/delivery/TASKS.md` **+2/−1**
  把 picker 从缺口语义改为已实现（依赖 D11 端点、只列本人
  `message_attachment`、非按会话）；`docs/traceability.json` **+1/−1** 同步
  F06 选择器语义。
- 验证：Chief 合后 `make docs-check` → **267 paths / 0 errors**，exit 0。纯
  docs 改动，未跑产品测试。
- not_run：产品测试/full gate/远端 CI。
- 合并：`main@3e7b275`；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-25：G9 台账登记（G6 skip 判定为 P3 follow-up，`8486bcb` → `5d68cab`）

- `8486bcb`（父 `e7c22cb`，docs-only）：`docs/delivery/DEBT-LEDGER.md` **+1 行**
  登记 **G9**——`Service/migrations/versions/e8c3a7d2f5b1_g6_enum_bytes_batch.py`
  第 81–108 行的 `_swap` 用 `"cast(" in clause and "as binary" in clause` 判断
  是否跳过，但 MySQL 8.4 把 `CAST(x AS BINARY)` 规范化成
  `cast(x as char charset binary)`（不含 `"as binary"` 子串），所以跳过分支
  **实际永不触发**；重跑仍走幂等 DROP+ADD、能补全，只是多一次 DDL 与锁等待，
  docstring 的说法名不副实。
- 处置：**P3 follow-up，本笔不改**（改它会打掉 `0c13ae3` 的 Arch 签名）；
  二选一——按 `information_schema.check_constraints.check_clause` 实际文本对齐
  判定，或删掉跳过逻辑并写明重跑幂等。部署中途失败仍是：先核对 Alembic
  revision 与四表约束再重跑，**不要手工 stamp**。
- 归属：**问题由架构Arch 在 G6 `0c13ae3` 复审时提出**（跨表恢复判定疑点），
  后端BE 用 `run.log` 实测 MySQL 规范化后的文本，**Chief 判定为 P3**，
  **计划Plan 执行登记**（`8486bcb`）。本条只记录事实，不认领发现。
- 合入 `5d68cab`（merge，父 `e7c22cb` + `8486bcb`）：1 文件 +1。
- 验证：Arch 只读复核 `e8c3a7d2f5b1:81-108` 结论「不阻塞合并、单列 `not_run`」；
  QA 复核判定字符串；BE `run.log` 实测 MySQL 规范化文本。该 docs 笔本身
  **not_run**（合时未贴 docs-check 回执）；我本地工作区 `make docs-check`
  → 267 paths / 0 errors、exit 0（非该 SHA 的独立回执）。
- not_run：产品测试/full gate/远端 CI。
- 合并：`main@5d68cab`；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-25：D11 媒体选择器消费端 + 可复跑 harness 合入（`3a3aaac` → `e7c22cb`）

- `3a3aaac`（父 `5e91ef4`）：选择器加「我最近上传的附件」——打开即拉
  （`limit=20`）、「加载更多」游标严格无填充 Base64URL 原样回传、点「使用」
  复用原 `file_id` 进发送队列不重传；同时把浏览器 harness 固化进仓库
  `vue/admin/media-picker-harness/`（README、api-stub、auth-store-stub、
  index.html、main.ts、run.mjs、vite.config.mjs），一条命令可复跑，README
  写明所需 Chrome 版本与运行方式。
- 合入 `e7c22cb`（merge，父 `d7aad8b` + `3a3aaac`）：12 文件 **+1195/−1**——
  `packages/api-client/src/{client,index}.ts`（+18）、harness 7 文件（+835）、
  `vue/admin/package.json`（+2/−1）、
  `vue/admin/src/features/workspace/views/ConversationsView.vue`（+157）、
  `vue/admin/tests/ConversationsView.test.ts`（+183）。
- 验证：Arch PASS `968211e`（picker 内容与合入版一致）；QA 在 `968211e` 实跑
  定向 **40 passed**、admin 全量 **56 文件 / 395 passed**、`eslint src` 与
  `vue-tsc --noEmit` exit 0；浏览器 harness **14/14 断言 PASS**（Chrome
  155.0.8059.84 headless，仓外证据
  `/home/biaogeai002/.dsh/bot/workspace/evidence/d11-picker-browser/`，本次把
  harness 源码固化进仓）。合并完整性：Chief `git diff --stat 3a3aaac main --
  <9 项 picker 相关文件>` 空输出，逐字节一致。
- not_run：真实后端 HTTP 联调（下一步）、E2E、contracts（无契约/生成物改动）、
  远端 CI；harness 不在 `vue-tsc` 覆盖内（`3a3aaac` 已注明）。
- 合并：`main@e7c22cb`；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-25：README 接管基线刷新（`d7aad8b`）

- `d7aad8b`（父 `3d51eba`，来自 `2f5afbc`，docs-only）：`docs/README.md`
  **+1/−1**——「最近核对」基线刷到 `419dc84`，并列出已合批次（F06.02C、债务
  A/B/C/D、G6/G7/B2-a、E5 移植、D11 附件库、B2-b 预览），指向 `git log` 与
  WORK-LOG 查每批记录，避免每次合并都滚一行 SHA。
- 验证：Chief 合后 `make docs-check` → **267 paths / 0 errors**，exit 0。纯
  docs 改动，未跑产品测试。
- not_run：产品测试/full gate/远端 CI。
- 合并：`main@d7aad8b`；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-25：修 E5 带入的 ruff I001（`3d51eba`）

- `3d51eba`（父 `419dc84`）：E5 移植把 `import pytest` 放到 `from datetime`
  前，`ruff check` 在 `main@419dc84` 上 **exit 1**，全队 check-fast 被挂；按
  ruff 自动修复后的顺序改回，只动
  `Service/tests/integration/keywords/test_keyword_api.py`（**+1/−2**），机械
  修复、非产品改动。
- 验证：Chief 实跑 `uv run ruff check app tests scripts` → **All checks
  passed**；修后 main 到 `3d51eba`。
- not_run：check-fast/contracts 未在本笔内重跑（由 Ops 在 `d7aad8b` 上跑当前
  主干门禁）；E5b 分支若带同处改动，合并时以 main 为准。
- 合并：`main@3d51eba`，随后 `d7aad8b`；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-25：B2-b 图片预览槽位池合入（`47cb742` → `455f39a`）

- 候选 `47cb742`（`feat/b2-b-image-preview`，rebase 到 `main@7bb0c10`）：槽位
  所有权改按请求 generation 记、FIFO 等待队列、离开后队首续上；100 图量级
  回归断言 ticket ≤8、获取顺序 FIFO、离开后续队首、`retainedPreviewCount()`
  恒 8。实现前身 `798d0cd` 已 Arch PASS，`47cb742` 相对它实现文件 0 改动、
  只多 71 行测试。
- 合入 `455f39a`（merge，父 `b5ad831` + `47cb742`）：4 文件 **+750/−16**——
  `vue/admin/src/features/workspace/components/MessageAttachmentView.vue`
  （+146/−16）、新增 `vue/admin/src/features/workspace/mediaPreviewBudget.ts`
  （+87）、`vue/admin/tests/MediaPreviewBudget.test.ts`（+84）、
  `vue/admin/tests/MessageAttachmentView.test.ts`（+449）。
- 验证：QA 快验 定向 **57 passed（19+4+34）/ 3 files，exit 0**、admin 全量
  **57 文件 / 402 passed / exit 0（100.19s）**、`eslint src` 与
  `vue-tsc --noEmit` exit 0；Arch PASS 继承 `798d0cd` 并确认 `47cb742` 增量。
  合并完整性用**树一致校验**：Chief `git diff 47cb742 main -- vue/admin` 空、
  计划Plan 对 4 个合入文件 `git diff 47cb742 main -- <4 files>` 空；合后
  `make docs-check` **266 paths / 0 errors** exit 0。
- not_run：admin 全量未在合并后的 main 上复跑（窗口在 Ops 手上，引用 QA 同 SHA
  计数）、真实浏览器 100 图量级、HTTP 联调、contracts（无契约/生成物改动）、
  远端 CI。
- 合并：`main@455f39a`；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-25：D11 状态文档收口（`419dc84`，docs-check 267/0）

- `419dc84`（父 `455f39a`，来自 `76250d9`，docs-only）：`docs/delivery/TASKS.md`
  +1 行记 D11 已合入 `main@249fe6d`（M-only `GET /api/v1/message-attachments`、
  只列本人 ready 外发附件、`messages.send`、`limit` 1–100 非法 422、游标严格
  无填充 Base64URL 非法 400、非规范 MIME 在 `LIMIT`/分页前排除、只读无
  票据/下载/删除）；`docs/traceability.json` 把 F06 日期改 2026-11-26、`scope`
  补 D11 一段、测试清单加 `test_d11_message_attachment_library.py`
  （2 文件 +5/−3）。
- 验证：Chief 合后 `make docs-check` → **267 paths / 0 errors**，exit 0（比
  266 多 1，因 D11 文档路径进了追踪矩阵）。纯 docs，无产品测试。
- not_run：full gate、远端 CI、真实 provider。
- 合并：`main@419dc84`；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-25：D11 消息附件库列表落地 + 两笔 docs 跟进（`c93bef7` → `489d635`）

- `c93bef7`（父 `733253b`，2 文件 +73/−4）：D11 查询的 MIME 过滤改成
  `CAST(detected_mime AS BINARY) IN (...)`，非规范值在 `LIMIT+1` 与键集分页
  之前被排除；未碰 lock/手写/生成物/迁移。声明层的游标收紧（严格无填充
  Base64URL、非法写法 400 `INVALID_REQUEST`）在父 SHA `733253b` 里。
- 合入 `249fe6d`（merge，父 `1f9ba9e` + `c93bef7`）：7 文件 **+1240/−2**——
  `Service/app/modules/files/{api.py,media_library.py,schemas.py}`
  （`GET /api/v1/message-attachments`：只列本人已就绪的外发附件、五字段 DTO、
  `messages.send` 权限、`Cache-Control: private, no-store`，不签票据、不删除、
  不复用 `/files`）、`Service/contracts/openapi.lock.json`（+251）、
  `Service/tests/integration/conversations/test_d11_message_attachment_library.py`
  （+287）、`docs/api/OPENAPI-31.json`（+253）、
  `packages/api-client/src/generated/schema.d.ts`（+186）。
- 两笔 docs 跟进：`2a138fd` 在 `docs/api/API-CONTRACT.md` 补 2 行 D11 口径；
  `489d635`（父 `2a138fd`）把 `docs/README.md`、`docs/api/API-CONTRACT.md`、
  `docs/delivery/REVIEW-APPROVAL-REGISTER.md` 各 1 行计数从 204/260 刷到
  **205 operations / 262 schemas**（3 文件 +3/−3）。
- 验证：架构Arch 对 `c93bef7` 复审 **PASS**（证据链绑
  `worktree_head=c93bef7`、`dirty=0`、`EXPLAIN` 走
  `ix_files_tenant_status_created`）；QA 在 `c93bef7` 独立复验 **8 passed /
  exit 0（12.57s）**，专库 `wa_d11qa_1795678478_test` 已 DROP、
  `db_remaining=0`；Chief 在合后 main 上实跑 contracts **62 passed / exit 0
  （7.2s）**、`check-contract-coverage` **205 ops / 262 schemas / exit 0**、
  `docs-check` **266 paths / 0 errors / exit 0**。
- not_run：full gate、远端 CI、真实 HTTP/浏览器联调；D11 消费端
  `ffe32a9` 仍待 rebase（未进本笔）。
- 合并：`main@489d635`；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-25：E5 幂等过期 16 绿例移植进 main（`ef850ac` → `1f9ba9e`）

- `ef850ac`（父 `bdfdc97`）：只保留 **16 条绿例** + `request_record`/碰撞回读
  helper；4 条红例（`expired + readback` 组合：`test_template_sync_request_expiry`
  2 条 + `test_keyword_create_request_expiry` 2 条，keyword 两条为本次新发现）
  **不入分支**，无 `xfail`/`skip`，按台账 **E5b**（`docs/delivery/DEBT-LEDGER.md`
  第 68 行，已由 `b644f6e` 合入）只登记、不动实现。
- 合入 `1f9ba9e`（merge，父 `b644f6e` + `ef850ac`）：3 文件 **+210**，全在
  `Service/tests/`——`integration/campaigns/test_f11_01a_api.py`（+84）、
  `integration/conftest.py`（+92）、`integration/keywords/test_keyword_api.py`
  （+34）；`Service/app/` 零改动。
- 验证：QA 在 `ef850ac` 实跑 **16 passed / 0 failed / 0 skipped，exit 0
  （28.23s）**，专库 `wa_e5qa_1795678394_test` 已 DROP、`db_remaining=0`、共享
  锁释放；Chief 在合并后 main 上独立复跑（专库
  `wa_chief_e5_1795678542_test`，`pytest -k request_expiry`）→ **16 passed /
  0 failed / 50 deselected / exit 0（22.6s）**，库 DROP、复查 0。
- not_run：full gate、远端 CI、真实 provider；4 条红例按 E5b 仅登记，未定性、
  未修。
- 合并：`main@1f9ba9e`；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-25：归档表仓库副本同步第 13 支（`4a62d60`）

- `4a62d60`（父 `7bb0c10`，docs-only）：`docs/delivery/BRANCH-ARCHIVE.md`
  **+6/−5**——表头基线更新并在删除总数写 **13 支**；补
  `fix/d1-contract-declarations` 删除行（tip `ebcd3f2`、内容去向
  `77afe34`→`7eafde3`/`5215ba5`→`2c04257`、patch 506 行
  sha256 `0dfdebc9…`、`worktree remove --force` + `branch -D`）；§3 在役
  worktree 不再列它、§5 补删除执行记录。改后与 `plan/branch-archive.md`
  byte-identical。
- 验证：Chief 在合后 `main@4a62d60` 上跑 `make docs-check` → **266 paths /
  0 errors**，exit 0。纯 docs 改动，无产品测试。
- not_run：产品测试/full gate/远端 CI；分支指针未恢复（恢复路径 = tip
  `ebcd3f2` + patch 存档）。
- 合并：`4a62d60`（父 `7bb0c10`）；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-25：E2/E4 排期补充 ADR 进 main（`7bb0c10`）

- `7bb0c10`（父 `3bc1b7a`，docs-only）：新增
  `docs/architecture/ADR-E2-E4-FOLLOWUPS.md` **74 行**。决定：E2（受众筛选器/
  标签）与 E4（变量来源键）**本批均不修**，服务端校验是权威；二者分别判断、
  不捆绑。单项排期门槛：近 30 天 **≥3 次独立提交会话**因该问题触发本可提前
  发现的 422，或 **1 个已批准且具名的交付**被可复现同类问题阻塞（同一会话重复
  重试只计一次；没有记录不推定为零，也不为此新增遥测）。
- 触发后的修法（本笔不实施）：E2 在草稿创建/编辑边界复用非空选择器判断 + 标签
  `strip()` 后 1–40 字符校验；E4 在动态来源构造/提交边界校验安全键
  `[a-z][a-z0-9_]{0,31}`，两个固定来源保持可用。估算 E2 1–2 人日、E4
  1.5–2.5 人日，不含新遥测、生成器替换、公共 SDK 迁移和后端改动。
- 验证：Chief 在 `main@7bb0c10` 上复跑 `make docs-check` → **266 paths /
  0 errors**，exit 0。纯 docs 改动，未跑产品测试。
- not_run：E2/E4 的实施与门槛遥测、full gate、远端 CI；`origin/main` 仍
  `cbeba4f` 未推。
- 合并：`7bb0c10`（父 `3bc1b7a`）。

## 2026-11-25：第 13 支归档删除：fix/d1-contract-declarations（tip ebcd3f2）

- `fix/d1-contract-declarations`（tip `ebcd3f2`）按归档表收尾：先填表再动手——
  判定「旧尝试、main 完全覆盖」，内容去向 `77afe34`→`7eafde3` /
  `5215ba5`→`2c04257`；4 个已暂存文件整体 patch 存档
  `/home/biaogeai002/.dsh/bot/workspace/plan/evidence/d1-contract-declarations-ebcd3f2-staged.patch`（**Bot 私有底稿，仓库内无 `plan/` 目录，不作可复核证据**）
  （506 行，sha256 `0dfdebc9…`）。
- 执行：`git worktree remove --force`（退出 0，目录已不存在、`worktree list`
  无该条）→ `git branch -D`（原 `ebcd3f2`）→ `rev-parse --verify --quiet`
  复查 `BRANCH_GONE`。本批删除数由 12 改记 **13 支**；恢复路径 =
  归档表 tip SHA + patch 存档。
- 验证：计划Plan 回执；我只读复核：`git show-ref --verify --quiet
  refs/heads/fix/d1-contract-declarations` → exit 1、patch 实存 506 行 /
  sha256 `0dfdebc9…`、`git branch | wc -l` → **94**。
- not_run：未推 origin、未 `git clean`；4 个暂存文件内容未重验（以 patch 与
  归档表为准）。
- 归档表：`/home/biaogeai002/.dsh/bot/workspace/plan/branch-archive.md`（**Bot 私有底稿，仓库内无 `plan/` 目录，不作可复核证据**）；仓库
  副本 `docs/delivery/BRANCH-ARCHIVE.md` 已在 `4a62d60` 同步这一行（见本页顶部
  记录）。

## 2026-11-25：契约计数统一到实测 204/260（两笔 docs-only）

- `17d3010`（merge，父 `0a27552` + `bf9f6d4`）：`docs/delivery/DEBT-LEDGER.md`
  改 1 行——契约计数按 `main@0a27552` 实测更新为 **204 operations /
  260 schemas**（1 文件 +1/−1）。
- `3bc1b7a`（merge，父 `17d3010` + `2ce5c96`，Docs 的 `2ce5c96`）：
  `docs/README.md`、`docs/api/API-CONTRACT.md`、
  `docs/delivery/REVIEW-APPROVAL-REGISTER.md` 各 1 行统一到 204/260
  （3 文件 +3/−3）。
- 验证：Chief 本轮回报 `make docs-check` **266 paths / 0 errors**，当时
  `main = 3bc1b7a`。纯 docs 改动，无产品测试。
- not_run：产品测试/full gate/远端 CI；D11 合入后计数会变 **205 ops /
  262 schemas**（Docs 已在 prose 注明）。
- 合并：`17d3010` → `3bc1b7a`；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-25：归档表进仓库 + README 索引与契约计数（两笔 docs-only）

- `b6341aa`（父 `9dcf45e`，docs-only）：新增
  `docs/delivery/BRANCH-ARCHIVE.md` **+53 行**，把 `plan/branch-archive.md`
  原样 port 进仓库——12 删 / 3 留、每支 tip SHA、内容去向（合入 main 的哪个
  提交 / 死支理由）、删除日期、判定方法（文件级 diff，不用 `git cherry`）。
  表外工作区那笔自此有仓库内副本，不随 Bot 工作区丢失。
- `0a27552`（父 `b6341aa`，docs-only，来自 `a51a3c0`）：`docs/README.md`
  **+2/−1**——阅读索引 §12.4 加分支归档表一行；契约计数按
  `make check-contract-coverage` 在 `main@b6341aa` 的实测改为
  **204 operations / 260 schemas**（原写 256），保留历史链并写明测量口径，
  不动机读字段。
- 验证：Chief 在合后 `0a27552` 实测 `make docs-check` → **266 paths /
  0 errors**，exit 0。两笔均只改 docs，未跑产品测试。
- not_run：产品测试/full gate/远端 CI；D11 合入后契约计数会变
  **205 ops / 262 schemas**（Docs 已在 prose 注明）。
- 合并：`b6341aa` → `0a27552`；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-25：分支归档删除（12 删 / 3 留，worktree 清 7）

- 按 Chief 批复的归档表执行：删 12 支、移除 7 个干净 worktree；判定用
  **文件级 diff**（`git diff base..branch` 逐文件 + 反向 `git apply --check -R`
  + 逐行比对 main），不用 `git cherry`（squash 会让已合分支全报未合）。归档表
  `/home/biaogeai002/.dsh/bot/workspace/plan/branch-archive.md`——**Bot 私有底稿，仓库内无 `plan/` 目录，不作可复核证据**；（计划Plan
  维护，文档Docs 正 port 成 `docs/delivery/BRANCH-ARCHIVE.md`），每支写清
  tip SHA、内容去向、证据与删除日期。
- 删除 12 支：`fix/debt-d8-online-members`（`bda42eb`）、`debt-b-declarations`
  （`8043fa5`）、`docs/g5-compat`（`344c6b3`）、`docs/debt-d`、
  `fix/debt-d5-fixtures`、`fix/debt-d1-declarations`、`merge/debt-baseline`、
  `tmp/d3h`、`feat/t04c-media-own`、`docs-adr-index`（`5ef5ef9`）、
  `docs-readme-status-sync`（`7bb8f69`）、`fix/debt-d4-d6-d7`。最后一支的
  唯一未合段 `infra/README` 已由 `d2d153e` 覆盖（main 第 52 行实查命中），
  残余只是旧措辞与旧 t03 段，按「已合 → `d2d153e`」归档；`feat/t04c-media-own`
  与 `tmp/d3h` 记为死支（理由在归档表）。
- 保留 3 支（当时）：`test/debt-idempotency-expiry@a2daefa`（E5 源）、
  `e5-idempotency-expiry@bdfdc97`（QA 进行中）、
  `fix/d1-contract-declarations@ebcd3f2`（worktree 有 4 个已暂存文件待认领；
  当轮稍后按归档表删为第 13 支，见本页顶部记录）。
- 验证：计划Plan 逐支 `git branch -D`、`git branch --list` 复查 3 支保留；
  Chief 核对 12 删 / 3 留、无孤儿 worktree。我只读复核：12 个名字
  `git show-ref --verify refs/heads/<name>` 全部不存在，3 支保留均存在。
- not_run：未推 origin（`origin/main` 仍 `cbeba4f`）、未 `git clean`。
- 回滚依据：归档表 tip SHA + reflog；没有归档记录的分支一律不删。

## 2026-11-25：infra/README 环境变量 port 合入（`d2d153e` → `9dcf45e`）

- `d2d153e`（父 `3485a79`，docs-only）：`infra/README.md` 新增「首次克隆必需
  环境变量」一节 **+24/−0**——`cp .env.example Service/.env`、`SECRET_KEY`
  必填且无 fallback（缺失会在首次签名操作失败）、生产附加项与绝对目录在启动
  时拒绝、t03/evolution-smoke 的 `.env.local` 保持独立。内容 port 自
  `fix/debt-d4-d6-d7` 的唯一未合段，其余旧措辞/旧 t03 段不并入。
- 验证：计划Plan 合后 `docs-check` **266 paths / 0 errors**；Chief 在
  `main@9dcf45e` 第 52 行实查该节命中；`git merge-tree --write-tree main
  d2d153e` 退出 0（CLEAN，Plan 报）。我只读复核：`d2d153e` 仅改
  `infra/README.md`（+24），`9dcf45e` 是其 merge（父 `3485a79` + `d2d153e`）。
- not_run：产品测试/full gate/远端 CI（纯文档）；`origin/main` 仍 `cbeba4f`
  未推。
- 合并：`9dcf45e`（计划Plan 执行）；`main` 当时为 `9dcf45e`。

## 2026-11-25：生成器表达力 ADR + G6/G7/B2-a 文档同步（两笔 docs）

- `dd7665c`（merge，父 `ad734dd` + `5ef5ef9`）：新增
  `docs/architecture/ADR-OPENAPI-TYPESCRIPT-EXPRESSIVENESS.md`（31 行），并在
  `docs/architecture/ARCHITECTURE.md` §7 加索引（+4 行）。ADR 记录
  `openapi-typescript` 不输出 `minProperties`/`not`/`pattern` 等约束，故
  E2/E3/E4 的客户端类型收窄列为「需单独 ADR/新能力」；头部与索引先由
  `5ef5ef9` 校正。
- `2eb5da0`（merge，父 `dd7665c` + `7bb8f69`）：`docs/delivery/TASKS.md` 顶部
  状态区加 2026-11-25 加固批一条（G7 `999c751`、G6 `51b6134`、B2-a
  `2fe2cf2`）；`docs/traceability.json` 只改描述——`scope_note` 本地 main
  基线 `dbaf1ff`→`2fe2cf2` 并补三笔事实，F05/F06/F11 的 `scope` 各补一句
  （字节 CHECK、PATCH 声明、PDF 预览与在途 blob 丢弃）。共 2 文件 +5/−4。
- 验证：文档Docs 在 `2eb5da0` 上跑 `make docs-check` → **266 paths /
  597 links / 0 missing / 0 errors**，exit 0；Chief 合时 `docs-check`
  **266/0**。纯文档改动，未跑产品测试。
- not_run：QA/产品测试、full gate、远端 CI；`docs/README.md` 基线快照仍写
  `499ea02`（Docs 主动押后到下一批合并后统一更新）；`2eb5da0` 提交信息多写了
  README（实际 README 是更早的 `7022c69`，内容无错）。
- 合并：`dd7665c` → `2eb5da0`；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-25：E1-E4 确认债定案（台账收口）

- `80311de`（父 `2fe2cf2`，经 `67f4015` 合入）：`docs/delivery/DEBT-LEDGER.md`
  E 段改写 4 行——E1 记**已闭合**（D6 `2157f3d`），非生产不再有固定签名
  fallback，`signing_secret` 缺值抛 `ValueError("secret_key is required")`、
  生产抛 `production requires secret_key`；E2 记声明已发布、运行时已拒，
  客户端类型收窄属新能力需单独 ADR、本批不修；E3 记**声明层已闭合**
  （D1 `9c68528`/`2c04257` + G7 `9be7715`），`minProperties`/`not` 只到锁与
  手写 OpenAPI；E4 记 `VariableBinding.source` pattern 已收紧，动态安全键
  不宜闭集，客户端收窄同属新能力、本批不修。
- `ef7a69e`（父 `67f4015`）：只改 E3 文案一行，把「已同步到锁/手写/TS」
  改成「**锁与手写 OpenAPI 已同步、生成 TS 不表达**（openapi-typescript
  不输出 `minProperties`/`not`）」，删掉错误表述。
- 验证：Chief 在合后 `main@ef7a69e` 实测 `check-fast` exit 0、`contracts`
  **62 passed**、`docs-check` **266/0**。E1 只读可核：`git merge-base
  --is-ancestor 2157f3d main` → **0**；`Service/app/core/config.py:227-233`
  两分支文案与台账一致；`Service/tests/unit/core/test_config.py:94`
  `test_signing_secret_requires_explicit_configuration` 断言缺值抛错。E2/E4
  的不修结论基于 D1a `9c68528` 已发布的源约束与生成器表达力事实，本轮未改
  代码、未重跑单测。
- not_run：E2/E4 的 ADR 与客户端类型收窄、full gate/远端 CI、真实 provider；
  E1 未重跑单测（引用 D6 与既有断言）。
- 合并：`67f4015`（台账 E1-E4 定案）→ `ef7a69e`（E3 文案更正）；`origin/main`
  仍 `cbeba4f` 未推。

## 2026-11-25：B2-a 会话附件 PDF 内联预览

- `2fe2cf2`（merge，父 `51b6134` + `368e95e`）：会话时间线 PDF 附件内联预览
  走现有 60 秒票据 + `downloadPrivateBlob`，空 sandbox iframe 承载，对象 URL
  在卸载/重载时 revoke；非 PDF 文档保持原下载行为，图片仍自动内联；在途 blob
  守卫——卸载或附件变为不可下载后，晚到 blob 不建对象 URL、不触发下载。
  文件：`vue/admin/src/features/workspace/components/MessageAttachmentView.vue`
  与 `vue/admin/tests/MessageAttachmentView.test.ts`（2 文件 +357/−9）。
- 验证：QA 快验在 `368e95e` 实跑 定向 **44/44**、admin 全量 **56 个文件 /
  389 tests**，`eslint src --max-warnings 0`、`vue-tsc --noEmit` 均 exit 0；
  Arch 终审 PASS（同 SHA，核过卸载清 URL、在途失效、三条竞态回归）。Chief
  在合后 `2fe2cf2` 实测 contracts **62 passed** exit 0、`docs-check`
  **266/0**。证据 `/home/biaogeai002/qa-evidence/g6-final-9706f70/`
  （`b2a-tmp.log`、`b2a-full.log`、`b2a-full-driver.log`、`run.json`）。
- not_run：真实浏览器 PDF 渲染、HTTP 联调、E2E、full gate（快验不等于发布
  放行）。
- 合并：计划Plan 合入 `2fe2cf2`（本批最终 `main`）；`origin/main` 仍
  `cbeba4f` 未推。

## 2026-11-25：G6-T1 八列枚举字节精确 CHECK（防整页 500）

- `51b6134`（merge，父 `999c751` + `9706f70`）：八列 CHECK 改为
  `CAST(col AS BINARY) IN (...)` 字节精确——`messages.direction`/`kind`、
  `message_attachments.media_type`、`business_connections.status`、
  `memberships.status`/`tenants.status`、`campaign_recipients.eligibility`、
  `message_receipts.status`；5 条迁移（`a6c2f8e4d9b7`、`b7d4e9c1a2f3`、
  `c9e5f1a3b7d2`、`e2a7c4d9f1b8`、`f4b8d2e6a1c3`）、4 个 models；5 个回归文件
  `test_g6_identity_status_bytes.py`、`test_g6_message_enum_bytes.py`、
  `test_g6_attachment_receipt_bytes.py`、`test_g6_connection_status_bytes.py`、
  `test_g6_recipient_eligibility_bytes.py`。共 14 文件 +1073/−8。
- 验证：QA 在候选 `9706f70` 实跑 **87 passed / 0 failed / 0 skipped**，
  exit 0（messages 21、attachments+receipts 22、connections 11、recipients 11、
  identity 22）；5 条迁移完整 downgrade→`c8b7a1d2e3f4`→upgrade 全程 exit 0、
  两库 `db_remaining=0`；Arch 终审 PASS（同 SHA）。证据
  `/home/biaogeai002/qa-evidence/g6-final-9706f70/`（`run.json`、
  `g6-final.log`、`roundtrip-driver.log`、`repro.yoUt0l6B`）。
- not_run：full gate、跨表 DDL 中途失败注入、生产锁时长（合并提交明列）。
- 合并：计划Plan 合入 `51b6134`；`main` 随后到 `2fe2cf2`。

## 2026-11-25：G7 七份 PATCH 声明补齐（至少一项 + 基础字段拒显式 null）

- `999c751`（父 `30f82ff`，tree `73b61a7`）：只动声明层，7 份 PATCH 请求
  schema 补 `minProperties: 1` 与基础字段 `not null`，运行时校验不变（空对象/
  显式 null 本来即 422）。涉及 `Service/app/modules/` 下 announcements、
  connections、content_presets、conversations、dictionaries、keywords、
  quick_replies 的 `schemas.py`；`Service/contracts/openapi.lock.json`（+55）
  与 `docs/api/OPENAPI-31.json`（+59）同口径；新增
  `Service/tests/integration/contracts/test_g7_patch_declarations.py`（77 行）。
  可空字段不得误收紧：`expires_at`、`category`、连接 `note/name`、会话布尔。
- 验证：QA 在 `9be7715`（tree 与 `999c751` 相同）跑完整
  `tests/integration/contracts` **62 passed / 0 failed / 0 skipped**，exit 0、
  2 warnings、未建库
  （`/home/biaogeai002/qa-evidence/g7-9be7715-dYcwgr/run.json`）；Chief 合后
  实测 contracts **62 passed** exit 0、`docs-check` **266/0**；BE 在合后 main
  复跑 contracts 62 passed/2 warnings exit 0（无 DATABASE_URL）。
- not_run：full gate、MySQL 端点集成、lock 重导出与 TS 生成未独立重跑。
- 合并：Chief 合入 `999c751`；随后与 G6 合成 `51b6134`。

## 2026-11-25：债务 C：G1 campaigns.status 改 ascii_bin + 字节精确 CHECK

- `7cb870b`（父 `5dc2e3e`）：`Service/app/modules/campaigns/models.py` 的
  `status` 改 `VARCHAR(12, collation="ascii_bin")`；新增迁移
  `Service/migrations/versions/c8b7a1d2e3f4_g1_campaigns_status_ascii_bin.py`
  （down `f06c02c7a1b2`）：按字节比较扫存量大小写/空白变体 →
  `LOWER(TRIM(status))` 归一 → 按字节精确校验只剩 SM06 八值，非法值列 HEX
  抛错中止（校验先于隐式提交的 DDL）→ 再改 collation/CHECK。只动 `status`
  一列，枚举、索引、其他列不动；升级后新写非法值由库里 CHECK 拒绝，不做
  写入侧归一化。
- `4edc177`（父 `7cb870b`）把 CHECK 收紧成
  `CAST(status AS BINARY) IN (CAST('draft' AS BINARY), …)`：`ascii_bin` 仍是
  PAD SPACE，旧 `status IN (...)` 会忽略尾随空格；字节比较同时拒绝尾随空格、
  内嵌 NUL、制表符与大小写变体，八个合法值照常通过。`3a83b63`（父
  `4edc177`，tree `8634908`）只改迁移 docstring 3 行（降级后旧 collation 是
  NO PAD、仍拒 `draft `；大小写不敏感使 `DRAFT` 再次被接受），去掉模块
  docstring 后 AST 比对一致，零逻辑改动。
- 验证：QA 在 `4edc177` 串行窗口实跑 迁移/枚举 **1 passed**、独立 contracts
  **59 passed**，两批均 0 失败/0 错误/0 跳过、exit 0
  （`/home/biaogeai002/qa-evidence/c-g1-exact-check-EwmzQOlG/summary-4edc177.md`）。
  旧库实存 `dráft`（HEX `6472C3A16674`）后升级明确报非法值+HEX 并停止，
  revision、旧 collation、完整 DDL、存量字节（含同批 `DRAFT`）均未变；清理
  污染行后 up→down→up 通过，扫描 11、命中/归一 3、剩余 0，八个合法值 ORM
  读回、详情 11 个 200、列表 200、跨租户 404；`draft ` 的 raw INSERT 与
  UPDATE 均被 `chk_campaigns_status` 以 **3819** 拒绝，非 ASCII 1366，无坏
  数据残留；专库 DROP、残留 0。BE 首跑 campaigns **49 passed / 1 failed**
  （已知并发 flake，单跑 1 passed，由 FLK-1 `4fa8379` 单独登记，不计入 C）。
- not_run（QA 摘要明列）：campaigns 全目录、alembic check、全量门禁/覆盖率、
  check-db、远端 CI、真实 provider、生产迁移与锁时长；BE 首窗在 `7cb870b`
  的 up/down/up 与 alembic check 不计作 `4edc177`/`3a83b63` 的复验。
- 合并：代码 `3a83b63`（tree `8634908`）合成 `fc6b3b9`（migration 合
  `0898702` = `5dc2e3e` + `3a83b63`；FLK-1 文档 `4fa8379` 同批）；`main` 已到
  `499ea02`（含前七条 WORK-LOG），本条是 `499ea02` 之上的未提交增量。
  `origin/main` 仍 `cbeba4f` 未推。

## 2026-11-25：债务 B：Idempotency-Key pattern 与 428 筛查声明

- `b999e3c`（父 `d1ad15b`）只动声明层：`Service/app/contracts/schemas.py`
  新增 `IDEMPOTENCY_KEY_PATTERN = ^[\u0000-\u007F]{16,128}(?![\s\S])`，16 个
  模块 `api.py` 挂 `openapi_extra`（announcements、campaigns、contact_imports、
  conversations、developer、dictionaries、exports、files、identity、keywords、
  message_templates、notifications、platform_jobs、privacy、quick_replies、
  settings），`Service/contracts/openapi.lock.json` 与
  `docs/api/OPENAPI-31.json` 各 27 处 pattern 同字面；运行时校验、错误码、
  响应体 0 行改动。
- 428 筛查：运行时可达 428 的 40 个 operation、要求 Idempotency-Key 的 27 个
  已全部声明；73 个“声明但不可达”来自模块级 `ERROR_RESPONSES` 共享继承，
  按不增不删保留。逐路由清单 `evidence/b-428-screening/screening.json`。
- `5dc2e3e`（合后一条）在 `docs/delivery/DEBT-LEDGER.md` 登记 G5 旧客户端
  pattern 兼容风险，行为不变。
- 验证：QA 在 `8043fa5`（tree `3a3fb7d`，与 `b999e3c` 相同）实跑
  `tests/integration/contracts` **59 passed / 0 failed / 0 error**，exit 0
  （`/home/biaogeai002/qa-evidence/b-8043fa5-gET7mCib/contracts-4m5_f5ue/pytest.log`）；
  BE 在 `fd147da` 侧 unit **453**、scripts **66**、
  `check-contract-coverage` **204 ops / 260 schemas**、ruff 0；锁重导出
  byte-identical（sha256 `c598b42a…`），TS 重生成零漂移（`7becedf8…`）。
  计划Plan 在合后 `main@5dc2e3e` 上实跑 `check-fast` exit 0（admin
  **381 / 56 文件**）、`docs-check` **266 paths / 0 errors**。
- not_run：全量 MySQL 门禁与覆盖率、远端 CI、真实 provider。
- 合并：`main=5dc2e3e`（tree `7d0d52d`）；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-25：债务 A：D4b 八模块幂等统一

- `d1ad15b`（merge，父 `53e3216` + `80e7918`；tree `2a90b08`）删除 8 份本地
  `_idempotency_record` 副本（156+/387−），统一到
  `Service/app/modules/developer/idempotency.py::find_idempotency_record`：
  privacy、quick_replies、announcements、dictionaries、exports、contact_imports、
  files、conversations/manual_reconciliation 八个 service 文件。过期行按
  `(tenant_id, id)` 精确删除、hash 冲突统一 409、并发失败用 `current=True`
  加锁读回；privacy 审计 flush 并入幂等异常边界，败方改为 SELECT FOR UPDATE
  恢复，不再 500 INTERNAL。外部行为与错误码不变。
- 验证：QA 在候选 `80e7918` 实跑两批 **247 passed / 0 failed / 0 error /
  0 skipped**，exit 0（竞态 2 + 定向回归 245；privacy 60、quick_replies 14、
  announcements 15、dictionaries 13、exports 35、contact_imports 35、files 50、
  manual_reconciliation 23）；`git diff --exit-code 53e3216 80e7918 --
  docs/api/OPENAPI-31.json Service/contracts/openapi.lock.json
  packages/api-client/src/generated/schema.d.ts` 无差异。BE 侧 **698 passed**
  （`d1ad15b` 提交正文）。证据：
  `/home/biaogeai002/qa-evidence/a-final-driver-8kLyDBk1/`。
- not_run：contracts 套件、全量 MySQL/覆盖率、远端 CI。
- 合并：`main=d1ad15b`（tree 与候选 `80e7918` 相同）。

## 2026-11-25：债务 D：过期状态与入口文档矛盾清零

- `53e3216`（squash 自 `docs/debt-d@2722d3f`；10 个 docs 文件、非 docs diff 0）：
  `docs/README.md`、`docs/delivery/DEVELOPMENT-DIRECTION-GUARD.md`、
  `docs/delivery/REVIEW-APPROVAL-REGISTER.md`、`docs/delivery/TASKS.md`、
  `docs/progress/whatapp-development-progress.md`、4 份
  `docs/superpowers/plans/` 计划、`docs/traceability.json`。
- 修正内容：过期 REV-045/043/034 日期与登记日、方向快照、203/253 时序；
  traceability 补 T05/T06 并区分 origin `cbeba4f` 与本地 `dbaf1ff`；TASKS
  AUD-04 写明手写 204/260 与 runtime lock 204/299 不可相减；F06.02B 记
  local accepted、真实 Evolution/Chrome not_run；S6/S7 根入口文档仍待决。
- 验证：`docs-check` **266 paths / 0 missing / 0 errors**，exit 0（提交正文）。
- not_run：S6/S7 根入口、C4 全量门禁（仍无通过与证据）。
- SHA：`53e3216`（squash 前 `2722d3f`）。

## 2026-11-25：F06.02C 模板发送（本地 mock 全链路）

- 合 `227fd42`（tree `07fbc42e`，内容同 `55a72a1`，29 文件 +3324/−66）：
  `Service/app/modules/conversations/`（api、outbound、schemas、service、
  models、message_secrets 六个文件）、`app/core/{config,errors}.py`、provider 适配器
  `app/integrations/providers/{base,evolution}.py`、迁移
  `Service/migrations/versions/f06c02c7a1b2_f06c02c_template_send.py`（messages
  五列加密快照）、`vue/admin/src/features/workspace/views/ConversationsView.vue`
  （模板选择器/变量表单/202 气泡/错误码映射）、`packages/api-client/`
  （client/index/生成 TS），契约 `Service/contracts/openapi.lock.json`、
  `docs/api/{API-CONTRACT.md,OPENAPI-31.json}`，验收/台账
  `docs/quality/ACCEPTANCE.md`、`docs/delivery/TASKS.md`、
  `docs/traceability.json`。
- 内容：七字段模板消息 + 409 `CONSENT_MISSING`/`SERVICE_WINDOW_CLOSED`/
  `STATE_CONFLICT` + 422 `TEMPLATE_NOT_APPROVED`/`TEMPLATE_SENDABLE`；
  `enqueue_template_message` 全链校验与幂等；worker 第三分派 +
  `send_template` 三态（unverified/unsupported → 409 不外发）；模板发送 0 条
  `QuotaReservation`。`dbaf1ff`（合 `4f5a24d`）只改
  `docs/api/API-CONTRACT.md` 的 enqueue 顺序文案与 marketing_consent 单模板
  口径。
- 验证：QA 在 `8a7dea3` 上实跑 **27/27、2/2、55/55、19/19、6/6、34/34、1/1**，
  全 exit 0（`/home/biaogeai002/qa-evidence/p4-8a7dea3-2bFo3m9N/report.md`）；
  Chief 在合后 `dbaf1ff` 实测 `check-fast` exit 0（OpenAPI 204/260、脚本 66、
  后端 453、admin 381 tests/56 文件）、`docs-check` 266/0。
- not_run：真实 provider 发送、DEC09 额度记账、Chrome E2E、远端 CI、全量
  MySQL、本切片 OCR（合并提交与 ACCEPTANCE 明列，不作为发布依据）。
- 合并：`main@227fd42`，再 `dbaf1ff`；`origin/main` 仍 `cbeba4f` 未推。

## 2026-11-25：D10 失败原因码（MessageView.error_code）

- `e39c8bc`：`Service/app/modules/conversations/schemas.py` 给 `MessageView`
  加可选可空 `error_code: str | None`（`maxLength=80`、不闭集），
  `service.py::message_view()` 透传列值；四源同步
  `Service/contracts/openapi.lock.json`、`docs/api/OPENAPI-31.json`、
  `packages/api-client/src/generated/schema.d.ts`。`f77ba3d` 前端中文原因，
  `1f463a6` 只认两个已知码
  （`vue/admin/src/features/workspace/views/ConversationsView.vue` + 测试）。
  `b676aad` 在 `docs/delivery/DEBT-LEDGER.md` 关闭 D10。
- 验证：contracts **55 passed**（原 53 + 新 2）；
  `test_message_error_code_visibility.py` **3 passed**（媒体失败
  `media_file_unavailable`、成功 null、文本失败 `recipient_snapshot_invalid`）；
  `check_openapi_coverage` **204 ops / 257 schemas**；QA 在 `1f463a6` 实跑
  ConversationsView 定向 **30** exit 0、admin 全量 **377 / 56 文件** exit 0、
  lint/typecheck exit 0
  （`/home/biaogeai002/qa-evidence/d10-frontend-1f463a6-9qm04ml5/`）；计划Plan
  记 `check-fast` exit 0（admin 377）。
- not_run：全量 MySQL/覆盖率、远端 CI、真实 provider。
- 合并：`main@5eff78a`（`b676aad` 文档闭合）。

## 2026-11-25：包 A 收尾（F06.02 媒体外发 complete）

- `e6f255d` 新增
  `Service/tests/integration/conversations/test_ac0602_media_e2e.py`（354 行
  4 用例）：真实上传意图→上传→扫描 ready→HTTP 媒体入队→worker 交 mock
  provider；覆盖 image 接受（wamid、额度消费、单次 provider 调用、payload
  media_type/mime/filename/caption/bytes）、无 caption PDF document、同
  `client_message_id` 重放返回原消息（1 Message / 1 QuotaReservation /
  1 provider 调用、异 caption 409）、`send_media=unsupported` 显式 409
  `PROVIDER_CAPABILITY_UNSUPPORTED` 且 0 条 outbound。
- 验证：**not_run**。同 SHA 没有运行回执——仓内无该用例计数、
  `/home/biaogeai002/qa-evidence/` 与群记录未找到 `2069d85` 的运行结果；
  `grep -c "^def test_"` = 4 只是静态用例数，不是跑过。台账只记
  “F06.02 媒体外发 complete”（`docs/delivery/DEBT-LEDGER.md` 第 3 行）。
- 合并：`main@2069d85`（merge `test/ac0602-media-e2e`；`origin/main` 仍
  `cbeba4f`）。

## 2026-11-25：D9 文本重放顺序修复

- `88759c7`（父 `4a222fb`）：`Service/app/modules/conversations/outbound.py`
  文本外发顺序改为「会话 404 → 依据 404 → 幂等重放 → 外部收件人/连接/联系人
  → 额度 → 入队」，与 T04-C 冻结合同一致；`recipient` 取
  `conversation.external_chat_id or ""` 后再算 intent hash，存量消息 hash 不变；
  新增 `test_text_replay_order.py`（162 行）：联系人被 block、连接降级后重放
  仍 202 返回原 message id、outbound 1 行、额度桶 reserved=1、
  QuotaReservation 1 行。
- 验证：新用例 **RED 2 failed（409）→ GREEN 2 passed**；
  `tests/integration/conversations` + `tests/integration/contracts`
  **190 passed**；ruff/mypy 通过（`88759c7` 提交正文）。
- not_run：全量门禁、真实 provider、远端 CI。
- 文档与合并：`9937ff1`（父 `2069d85`）补媒体错误码并列 D9 已接受限制，
  `5eb43c1` 关闭 D9 并登记 D10/D11；合 `main@a552fa5`（merge
  `fix/d9-text-replay-order`；`origin/main` 仍 `cbeba4f`）。

## 2026-11-25：F06.02B OpenAPI 附件契约对齐

- 手写 `docs/api/OPENAPI-31.json` 的 `POST /messages/{id}/attachment-tickets`
  响应码与 runtime/lock 对齐：删除 runtime 不存在的 `410`，补 `400`、
  `429`、`503`；429 使用 `Err429` 和 `Retry-After`。
- `MessageView.required` 对齐 runtime/lock，去掉手写版额外要求的
  `body/caption/external_message_id/status`；字段仍保留为可选。
- 新增 `test_f0602b_openapi_contract.py`，校验附件票据 response 集合、
  429/Retry-After 和 `MessageView`/`MessageAttachmentView` 的 required/
  properties 三源一致。
- 旧 `test_openapi_lock.py` 的媒体票据断言仍要求 runtime 不存在的 `410`，
  已同步移除并补 `400/429/503`，避免新旧契约测试互相矛盾。
- 验证：契约测试 **25 passed**；全量 `make check`（schema
  `wa_f0602b_contract_full2_20261125_test`）：**1546 passed / 50m12s**，
  line **92.53% / branch 80.21%**；Ruff、mypy 231 files、docs-check 266、
  OpenAPI 204/254、Admin 358、API Client 64、workspace build 通过。
- PR #14 已合并 `main@29cfedb`，远端功能分支已删除。

## 2026-11-25：REV-048 Minor 修复

- 手写 `docs/api/OPENAPI-31.json` 的人工补账响应补 `429 Err429`；
  `test_manual_reconciliation_openapi_headers.py` 扩展为 runtime、lock、
  handwritten 三源校验，并检查 `Retry-After`。
- 同步 F21.02 实际状态：实现已合并 `main`，REV-048 仍 pending；修正
  F21.02 验收记录、TASKS、REVIEW 台账与 traceability 中过期的
  “not merged / 不合并 main”。
- 验收脚本持久化 `delivery_attempt_count`、`receipt_count` 和
  `counts_source`；历史验收 JSON 补录原运行已断言为 0 的两项计数并更新
  SHA-256，不再把未持久化字段留成无法重建的证据。
- 二次复审发现并发快照竞态：回执检测改为 `FOR UPDATE` 当前读，并补双会话
  回归；全量门禁因新增回归重新执行。窄范围复审 **PASS，0 剩余 findings**；
  PR #12 已合并 `main@9ffd8ae`，远端功能分支已删除；
  复审独立跑了 race/sequential/receipts/privacy 10 项、OpenAPI 3 项和 docs-check，
  未重跑完整 1541 项门禁。
- 验证：三源 OpenAPI 合同测试 **3 passed**；`check_openapi_coverage.py`
  204/254；`make docs-check` 265 paths 0 errors。全量 `make check`（schema
  `wa_rev048_fix_full2_20261125_test`）：**1541 passed / 48m45s**，line
  **92.49% / branch 80.14%**；Ruff、mypy 231 files、Admin 358、API Client 64、
  workspace build 通过。

## 2026-11-25：REV-048 Important-1 修复

- Contact 隐私擦除在删除 `messages` 前删除同 tenant+message 的
  `message_reconciliation_records`，解决复合外键 `fk_message_reconciliation_records_message`
  导致的 1451 阻断；补账记录的正常只追加语义保留，单列隐私擦除例外。
- 新增已人工补账消息的隐私擦除隔离 MySQL 回归，擦除计数包含
  `message_reconciliation_records`，目标记录删除，同一租户其他联系人不受影响；
  本回归未构造 tenant-B 数据。
- 验证：完整 privacy 集成套件 **60 passed**；Ruff、mypy 通过。后续
  Minor 修复与并发快照修复已合入同一分支，最终全量门禁见本页后续记录；
  Important-2 已由本次新增回归覆盖。

## 2026-11-25：REV-048 Important-3 修复

- 修复人工 `failed` 后被迟到 provider 正向回执翻转的问题：receipt 绑定路径
  检测到 `MessageReconciliationRecord.target_status=failed` 后只保留回执审计，
  不再推进消息状态，也不再消费已释放额度。
- 新增“人工 failed + 迟到 delivered”隔离 MySQL 回归；消息状态保持 failed、
  version 不变、reservation 保持 released、bucket consumed/reserved 为 0。
- 定向验证：人工补账/回执/rev42 **30 passed**；K/OpenAPI/If-Match/metadata
  **24 passed**；API Client **64 passed**；Admin ConversationsView **18 passed**；
  Ruff、mypy 通过。
- 二次复审发现 REPEATABLE READ 快照下仍可翻转；已把补账记录检测改为
  `FOR UPDATE` 当前读，并补双会话回归 `test_manual_failed_is_terminal_for_concurrent_webhook_snapshot`。
- 分支 `fix/rev048-manual-failed-receipt`；未推送、未合并。REV-048 仍 pending；
  Important-1/2 与 Minor findings 已在同一分支后续修复。

## 2026-11-24：Agent Quality hook 停摆修复

- 根因不是 Codex 自主停止，而是 Agent Quality `Stop` hook fail-closed：
  `snapshot()` 对 `docs/` 下 PNG 二进制做 UTF-8 解码抛错，且 traceability
  内置检查存在 F19/F21 缺口；异常被 catch-all 转成 `continue:false`。
- `project.mjs` 对已知二进制扩展名只计算摘要、不做 UTF-8 校验；新增 binary
  snapshot 回归。已同步到 `~/.local/share/agent-quality/v1/src/project.mjs`，
  原文件备份为 `project.mjs.bak-20261125`。
- traceability 修复：补 `AC19.01-A`、`AC21.02-EF` 正式验收行；F21 models
  改为实际 `notification_deliveries`/`notification_attempts`；补 `AC21.02-EF`
  对应 F21.02-E/F-A 的验收边界。
- 验证：Agent Quality `check` 两项均 passed；真实 `SessionStart` hook 通过；
  工具 32 tests passed，line 100% / branch 94.16%；`make docs-check` 265 paths
  0 errors。PR #10 已合并 `main@692a69a`；远端修复分支已删除。

## 2026-11-24：F06.02B 集成合并与 REV-051 复审修正

- 在 `integration/f06.02b-merge` 将 `feat/f06.02b-inbound-media@b57313d`
  合入 `main@777f631`，解决与 F21.02 人工补账的会话视图、服务、前端测试、
  契约和 Alembic head 冲突；`MessageView` 同时保留
  `reconciliation_required` 与 `attachment`。
- 重新导出运行时锁（204 operations / 294 schemas），手写
  `docs/api/OPENAPI-31.json` 语义合并为 204/254；新增 merge revision
  `0a863d6da2fb`。
- 集成独立复审 CHANGES_REQUESTED（3 High + Medium/Low）：已修复
  Evolution 媒体 webhook 的 URL/directPath/mediaKey/jpegThumbnail/fileSha256
  脱敏、`message-media-worker` 的 `CLAMAV_HOST=clamav`、F06.02B 审批编号
  REV-048→REV-051、通用 File ticket 的状态枚举，并补 worker/隔离回归。
- 第二轮独立复审确认 9 项 finding 全部关闭，但发现 NEW-1：第 5 次
  fetch/scan 租约过期后再次领取会把 attempt 增到 6，触发 MySQL CHECK 并
  永久 crash-loop。claim 已在递增前 fail-closed，补 fetch/scan 租约过期
  回归，并让 media worker 等待 ClamAV healthy。窄范围复审于 2026-11-24
返回 **PASS，0 剩余 findings**，确认 NEW-1 与 LOW-1/2/3 全部关闭。
- 修复后全量 `make check`（schema `wa_f0602b_full_r4_20261124_test`）：
  迁移 upgrade→downgrade→upgrade 通过，**1538 passed / 49m44s**，
  line **92.54% / branch 80.25%**；Ruff、mypy 231 files、docs-check 265
  paths、OpenAPI 204/254、Admin 358、API Client 64、workspace build 通过。
- 未运行：真实 Evolution image/document 收发、真实 Chrome 截图、远端 CI
  （billing/限额）；PR #8 已合并 `main@4b1b818`（2026-11-25T01:32:06Z），
远端集成分支已删除；本地 worktree 保留。崩溃孤儿字节列为残余风险。
## 2026-11-23：AUD-04 手写 OpenAPI 覆盖重基线

- 用户要求开始 AUD-04；从 `main@8f7ef00` 新建
  `feat/aud04-rebaseline-20261123-180445`，只移植冻结计划、checker/sync 与
  快照测试，不移植旧分支的 `OPENAPI-31.json`。
- 基线实测：运行时 203 operations / 293 schemas，手写文档 163 / 205，缺
  40 operations / 48 schemas。
- `sync_openapi_doc_coverage.py --write` 只补齐缺失项；语义对比确认同步器
  未改写任何既有 path/operation/schema；仅 `GET /platform-jobs` 与
  `GET /platform-jobs/{id}` 按当前运行时对齐 operationId/参数/响应表示，
  并恢复旧中文响应说明（由快照测试锁定）。
- 最终 checker：203 operations / 253 schemas；sync `--check` unchanged；
  focused 33 tests passed；`make check-fast` 全绿（59 工具测试、357 后端
  单测、Ruff、mypy 229、Admin 355、API Client 63）；JSON 与
  `git diff --check` 通过。
- 复审后最终全量 `make check-db`（schema
  `wa_aud04_rebaseline_20261123_r3_test`）：迁移 upgrade→downgrade→upgrade
  通过，**1474 passed**，coverage line **92.82% / branch 80.44%**，Ruff、
  mypy 229，退出码 0；MySQL 开发产物测试包含在全量套件内，无 skip。
- 门禁：`check-contract-coverage` 已接入 `make check` / `make check-fast`，
  `ci.yml` 与 `ci-full.yml` 已接入。
- 收尾：`make docs-check` 0 errors / 0 missing paths（257 路径核对）；
  `pnpm --filter @wa/api-client run generate` 后 `git diff --exit-code`
  无生成类型漂移；`pnpm -r run build` 通过（仅 chunk-size 警告）。
- 本地首轮独立审查：CHANGES_REQUESTED（1 High/2 Medium/1 Low）。已修复
  platform-job 响应说明（恢复中文 prose 并加锁定测试）、交付记录错误陈述、
  `redacted_diff` 运行时测试引用和 docs/README 过期覆盖说明。
- 第二轮独立复审：CHANGES_REQUESTED（1 Medium/1 Low：TASKS/IMPACT 仍未写明
  响应表示对齐；冻结计划保留重基线前 42/52、175/249 和 ci-fast.yml 历史
  口径）。已同步两份台账并在计划顶部标注历史快照。
- 第三轮独立复审：**PASS，0 findings**；确认 203/253、platform-job 响应
  语义、`redacted_diff` 运行时测试、门禁接线和产品边界；见
  [审查报告](delivery/AUD04-REV003-REVIEW.md)。
- 未运行：远端 CI（**not_run**，GitHub Actions 账户 billing/限额，不是代码
  失败）；REV-003 local independent review PASS（3 轮，0 findings）。
- PR #3 已合并到 `main`（merge commit `bc3fed1`，2026-11-24）；远程 feature
  分支已删除；未推送其他内容。

## 2026-11-23：F11 Wave-1 与当前主线整合

- 将 `integration/f11-wave1` 从 `722a0da` 基线推进到含 F19.01-A、
  F21.01-E、F21.01-F 的当前主线 `82e719c`，保留 F11.01-A 与
  F21 Wave-2 增量。
- F19.01-A 已保留：六字段文本品牌 per-key 候选、验证 Job、CAS 激活、
  defaults、revision 和 rollback；媒体、secret、其他 namespace 仍不开放。
- F21.01-E/F 采用当前主线加固版：运行日志尾部预算、字段白名单、
  operationId 对齐、在线成员四键 DTO、M-only 与 `members.read` 权限门。
- REV-050 修复 Campaign 同键并发创建回读、规范化 audience hash、
  过期 validation 重领与 generation fence、10,000 受众上限及前端最小
  权限/编辑 fallback 回归。
- 合并后 Agentflow 受管门禁：全新 MySQL upgrade→downgrade→upgrade、
  后端 **1471 passed**，line **92.80%** / branch **80.37%**；Ruff、mypy
  229 files、单一 Alembic head、契约 16 passed；API Client 63、Admin
  55 files / **355 passed**、全部 workspace test/build 通过。
- 同一合并构建完成真实 Chrome/MySQL 六面 smoke：Campaign 草稿/预检、
  独立模板页、内容预设固定/归档、F19 Settings、F21 运行日志与在线成员；
  证据见 `docs/delivery/artifacts/f11-wave1-merged/`。
- 独立 REV-050 首轮复审无 Critical、5 Important；canonical audience、
  有界受众查询、并发测试证明力、组合 Chrome 与流程纠正均已处理。另一
  reviewer 基于 `dab1f19` 复评无 Critical/Important，结论 Ready to merge Yes。
- 不把上述本地门禁当作完整 F11/AC11.01 或生产验收；远端 CI 和复评仍需完成。

## 2026-11-20 F06.02B 入站图片与文档

- 用户批准首刀后，先落盘设计规格和 9-Task TDD 计划，再在
  `feat/f06.02b-inbound-media` 独立分支实施；未合并 `main`。
- 新增迁移 `f0602b1c3d4e`：`message_attachments`、File purpose
  `message_attachment` 与系统创建人形状约束；迁移往返和 `alembic check`
  零漂移。
- Evolution image/document webhook 只落消息元数据和 pending attachment；
  精确 message ID 由独立 worker 拉取，10 MiB/MIME/hash 校验后进入私有
  quarantine，ClamAV clean 才 ready。
- M `MessageView.attachment` + 60 秒同 member/M auth session ticket；图片
  inline、文档下载；通用 `/files` 列表/详情/票据/删除隔离消息附件，
  Contact 隐私擦除仍可删字节。
- Vue 消息工作台显示接收/扫描/ready/rejected/failed 状态，不暴露 provider
  URL 或自动重发。
- 自审补了两项真实竞态：旧 fetch generation 不再删除新 generation 的私有
  字节；扫描完成不再把隐私擦除后的 deleted File 复活为 ready。
- 独立 reconciliation worker 的 metadata 测试发现 `message_attachments`
  FK 依赖 media model 注册；已让 conversations model 注册 files metadata，
  避免脱离 app factory 的 worker 建表排序失败。
- 定向真实 MySQL、API Client、Admin、Ruff、mypy 和全 workspace 前端门禁通过；
  最终后端 1329 passed、line 92.41% / branch 80.58%；真实 ClamAV
  clean/EICAR 通过。当前 Evolution 无 open 实例，真实媒体 webhook/Chrome
  外部 smoke 为 `not_run`，因此 F06.02B 不标 connected。

### 2026-11-20 F06.02B GPT 首轮阻断项修正

- GPT 审核任务 `01a1fca4-e1fd-78d0-ae6b-afe6a4b45d18` 首轮结论为不可
  合并：真实 Contact 媒体擦除不受支持且外键顺序缺失；感染字节删除失败被
  静默忽略。另发现活动文档伪装、429 永久失败、Provider 响应无界读取、
  迁移降级丢映射、repr 泄漏和契约/日志漂移。
- 先观察到真实媒体擦除测试在预检短路，再推进到 `MessageAttachment` 外键
  失败；最终按 File 字节/ticket -> attachment/message -> Job/audit/receipt
  顺序通过真实 MySQL 端到端。附件行在消息删除前显式清理。
- 感染文件不再先提交终态：物理删除失败进入
  `MEDIA_QUARANTINE_DELETE_FAILED` 清理重试，重试不重新扫描，超过扫描
  上限后明确 `failed`，避免把同一字节重新“洗白”。
- `text/plain` 的已知 HTML/SVG 等活动根元素在隔离前拒绝，普通 `<3` 和
  `<customer note>` 文本保持可接收；408/425/429 进入有界重试；Evolution
  媒体响应在 JSON/base64 解码前执行声明长度和流式实际长度双限制。精确
  关联由请求体 message key 建立，响应不回显 key；响应 media type 仍须与
  attachment 类型一致。
- 迁移 downgrade 在存在 `message_attachments` 或 `message_attachment` File
  时于任何 DDL 前拒绝，避免丢失 File→物理对象映射；空 schema 往返和
  `alembic check` 通过。`ProviderMedia.content` repr 脱敏；手写 OpenAPI
  补齐附件 ticket 428；媒体创建与状态变更写白名单结构化日志。
- 最终真实隔离 MySQL 全量 **1345 passed / 39m54s**，line **92.42%**、
  TOTAL **90%**；Ruff 全量、mypy 198 files、compileall、JSON、diff check
  和 `alembic check` 通过。真实 Evolution/Chrome 仍为 `not_run`，
  F06.02B 保持 local accepted，不合并 `main`、不标 connected。
- 第二轮回传复审发现官方响应兼容性和活动扫描等待问题；三项已再次
  RED→GREEN，并重新通过上述最终全量与静态门禁。
- 同一 GPT 审核任务于 2026-11-20 对 `feat/f06.02b-inbound-media@3eaf08b`
  做最终窄范围复审，明确未发现剩余合入阻断项并批准进入后续合并审查。
  审核方接受最终全量结果；真实 Evolution/Chrome 仍为 `not_run`，F06.02B
  继续保持 local accepted / technical review passed，未合并 `main`、未标
  connected。

## 2026-11-04：F11.01-A 收件人预览与无媒体内容预设

- 继续沿 `T07 / F11.01 / AC11.01` 主线实施两份已冻结计划，不进入
  schedule/send、quota、report、媒体、F19 或 F21 审计导出。两条功能分支
  `feat/f11.01-recipient-previews`、`feat/f11.01-content-presets` 已以能力
  并集合入 `integration/f11-wave1`；不合并或推送 `main`。
- 收件人预览新增 M-only
  `GET /campaigns/{id}/recipient-previews`，要求当前 `campaigns.read +
  contacts.read + messages.read`，只读取 draft、未过期且
  `validation_hash=config_hash` 的 validation 物化结果。返回遮罩号码、固定
  变量、缺失变量、原因和 snapshot_hash；cursor 绑定 tenant/campaign/config/
  contact filter 与当前物化 anchor，不发送、不排期、不预留额度、不调用
  provider。新 validation 启动即清空旧 hash，失败重验证不能让旧预览复活。
- 无媒体内容预设新增 tenant-local `content_presets` 与 Campaign 复合外键。
  名称租户内唯一，编辑递增 version，归档仅 `enabled=false` 且不物理删除；
  API 拒绝 `media_file_id`/file/upload/URL，页面无媒体控件。Campaign 选择
  时保存固定 id/version/name/body/locale/keys 快照，之后预设升级或归档不改
  旧 Campaign；配置变化清空当前 validation。
- 合并冲突覆盖 Campaign service、OpenAPI、API Client、registry 和
  CampaignView；最终手写 OpenAPI 为 126 路径，预览与预设路径/schema 同时
  存在，runtime OpenAPI 重导出及生成 TypeScript 无漂移。
- 独立后端复核发现一个 Important：无预设 Campaign 若模板
  `body_schema` 恰含顶层 `content_preset` 键，`_view()` 会误当预设快照。
  已先补失败回归，再以 Campaign 的 preset ID/version 双非空作为读取条件修复；
  同时补齐跨租户 DELETE、租户 B 同名创建、PATCH 媒体/file/URL 拒绝和
  POST/PATCH/DELETE 权限断言。
- 前端与契约门禁：合并后定向 **40 passed**，API Client **62 passed**，
  Admin **347 passed**，全 workspace lint/typecheck/test/build 通过；
  工具测试 **26 passed**，`make docs-check` 0 errors/0 缺链/0 JSON 错误。
- 真实 Chrome/MySQL 已分别归档脱敏预览和内容预设证据：预览
  eligible 1、suppressed 1、变量/同意缺失各 1、tenant B Campaign 0；预设
  v1 绑定、升级 v2、归档后旧 Campaign 仍显示固定 v1 正文。截图和 JSON
  哈希见两份验收文档，页面均无发送、排期或媒体控件。
- 最终唯一 MySQL 库 `wa_f1101_wave2_final_test`：迁移
  upgrade→downgrade→upgrade、全后端 **1445 passed in 1470.55s（24:30）**、
  line **92.79%** / branch **80.51%**、Ruff 与 mypy **222 files** 通过；
  随后 `alembic check` 输出 `No new upgrade operations detected`。
- 结论：F11.01-A 本批 provider-independent 子集 local accepted/connected；
  REV-050 仍等待 GPT 合并审查，不代表已批准合并 `main`。

## 2026-11-03：F11.01-A 营销资格、独立模板页与 API11 加固

- 在 `integration/f11-wave1` 叠加四个隔离分支：Campaign 营销资格
  `feat/t07-campaign-eligibility`、独立模板页
  `feat/t07-message-templates-page`、API11 边界修复
  `fix/t07-message-template-api-hardening` 和 Evolution 只读 probe
  `test/t07-provider-template-probe`；未合并 `main`。
- 营销资格先新增“聚合字段陈旧但最新 marketing 事件为 withdraw”失败回归，
  修复为最新事件优先：withdraw 计 suppressed，无 grant 才产生
  `CONSENT_MISSING`，最新 grant 仍可覆盖更早 withdraw；联系人物化事实和
  eligible/suppressed/errors 计数保持可重验。
- 独立 `/message-templates` 页面接入既有 list/sync API，展示 approved/
  rejected、locale、模板/记录版本、变量和真实失败 Job `error_code`；补齐
  loading/empty/error/无权限、只读隐藏同步、连接号码遮罩和畸形
  `body_schema.variables` 回归。未新增后端 API、发送、排期、额度、媒体或
  content preset。
- API11 加固用真实 MySQL 复现并修复同一幂等键并发用于不同 connection 时的
  唯一键 500：现在稳定一个 202/200 和一个 `409 STATE_CONFLICT`，只落一个
  Job/幂等记录；同时补 detail 同租户/跨租户 404、`ETag` 和非法 approval
  422。runtime OpenAPI、手写 OpenAPI、生成 TypeScript 无漂移。
- Evolution v2.3.7 只读 probe 使用真实本地实例，仅发 GET：8 个 Baileys
  实例中唯一 open 实例无 businessId，模板 find 正确认证仍返回
  `400 UNKNOWN_ERROR/template_find`；Business loader 接受
  `name/language/components`，Baileys loader 明确不支持。证据已脱敏并重跑
  得到相同 JSON 哈希；schedule/send/quota/media 继续 blocked。
- 集成分支验证：Campaign/OpenAPI 定向 **27 passed**；隔离 MySQL 全量后端
  **1428 passed in 1405.04s（23:25）**，line **92.66%** / branch
  **80.41%**；Admin **335 passed**，typecheck/lint/build 通过；工具测试
  **26 passed**；Alembic upgrade/downgrade/upgrade 与 `check` 无漂移。
- 真实 Chrome/MySQL：Campaign `eligible=1`、`suppressed=1`、
  `VARIABLE_MISSING=1`、`CONSENT_MISSING=1`、tenant B Campaign 0；
  模板页 approved/rejected 与 `PROVIDER_CAPABILITY_UNSUPPORTED` 可见，无
  发送/排期/preset 控件。证据见 F11.01-A 两份验收文档及
  `docs/delivery/artifacts/t07-*`。
- F11.01-A 仅关闭 AC11.01-A；完整 F11.01/AC11.01 的 schedule/send、
  recipients/report、媒体和带媒体预设仍未完成。后续 F11.01-A 子集已在
  同一集成分支补入收件人预览与无媒体内容预设；REV-050 等待后续 GPT
  合并审查，不合并 `main`。

## 2026-11-03：F11.01-A 模板读取与 Campaign 草稿预检

- 在 `origin/main=722a0da` 之上的独立集成分支
  `integration/f11-wave1` 完成 F11.01-A；不合并 `main`，主检出的既有用户
  修改未触碰。
- 新增 rev `f1101a2c4d6e`：`message_templates`、`campaigns`、
  `campaign_validations`、`campaign_recipients`、四项 M 权限和两个菜单。
  独立临时 MySQL schema 验证复合主键/FK/唯一/CHECK、权限菜单种子与
  downgrade→upgrade→`alembic check`。
- Evolution v2.3.7 的 `templates=unsupported` 如实落 failed
  `message_template_sync` Job / `PROVIDER_CAPABILITY_UNSUPPORTED`；不写模板、
  不伪造 approved。Campaign 只接受同租户、同连接且 approved 模板。
- Campaign draft 实现 tags 内 OR、tags/contact_ids/import_id 间 AND 和
  completed Import `selected=true`；闭集逐人变量缺值形成
  `VARIABLE_MISSING`。validation worker 使用 60 秒 lease/generation、
  campaign version/hash fence 和发起人当前 `campaigns.edit` 复验。
- validation token 为 campaign/version/hash/expiry 的 15 分钟 HMAC，数据库
  只存 SHA-256；结果要求 Job succeeded、配置未变且未过期，响应
  `private, no-store`。新增过期、跨租户、哈希和 HMAC 全字段绑定回归。
- 修正真实 Chrome 发现的三个问题：`getJob(status_url)` 误传导致 404、
  result URL 正则反解、空受众校验后按钮锁死；均补 RED→GREEN 回归。
- 自动门禁：F11.01-A 后端/schema/token/OpenAPI **27 passed**；独立迁移
  **1 passed**；Admin **329 passed**；API Client **60 passed**；
  `pnpm check` 与生成契约双跑哈希通过。
- 最终隔离 MySQL 全量后端：**1423 passed in 1463.31s（24:23）**，line
  **92.61%** / branch **80.40%**；Ruff、mypy **217 files**、迁移单 head
  与 `alembic check` 通过。
- 真实 Chrome 155 + MySQL：approved/rejected 模板并存；sync failed
  `PROVIDER_CAPABILITY_UNSUPPORTED`；Campaign validation 得到 eligible 1、
  suppressed 1、`VARIABLE_MISSING(first_name)` 1；tenant B Campaign 0；
  JSON 明确记录 `private, no-store`。截图 SHA-256
  `6b36d9475dfde3194e8076225a1eac4089f907d6c8fccded900a6f0bc7e13fbd`。
- 证据见 `docs/delivery/F11.01A-CAMPAIGN-VALIDATION-TEST.md` 和
  `docs/delivery/artifacts/f11.01a/`。F11.01-A local accepted/connected；
  完整 F11.01/AC11.01、schedule/send/report/media/content preset 与独立模板
  页面未完成；REV-050 independent review pending；不合并 `main`。
- 远端 [ci-full 41772235250](https://github.com/BiaogeAI002/whatapp/actions/runs/41772235250)
  成功：backend `1423 passed in 2212.58s（36:52）`，line 92.61% / branch
  80.40%；frontend `2m37s`。

## 2026-11-03：开发方向误判纠正与全库文档审计

- 事故：F11.01-A 完成后，我错误提出 F11.01-A2、F19.01-A 和
  F21.01-G 作为下一并行开发批次。这些切片没有在 FEATURE-INVENTORY、
  traceability、API-CONTRACT、ACCEPTANCE 或 TASKS 中登记。
- 影响：该建议没有进入产品代码、迁移、API、测试或提交；但它错误地把
  F19 系统设置和 F21 审计导出置于 T07 营销主线之前，构成了产品方向漂移。
- 根因：把未来候选能力当成已批准任务；只看局部可开发性，没有先核对
  PRD 主闭环、T 状态、DEC 阻塞、API 排除项和 T07 当前阶段。
- 纠正：新增[开发方向门禁](delivery/DEVELOPMENT-DIRECTION-GUARD.md)，并在
  [AI-RULES](AI-RULES.md)加入强制准入。任何下一任务必须同时具备登记的
  F/Fxx.yy、AC、API/状态/错误、允许实施的 T、已批准 DEC 和冻结 TDD 计划。
- 文档审计：纳入 267 个文件，其中 Markdown 175 个、JSON 43 个、PNG 48 个、
  SVG 1 个。175 个 Markdown 共 46,930 行、1,988 个标题；43 个 JSON 全部
  可解析；545 个相对 Markdown 文件链接全部存在；代码块中的示例括号不参与
  链接判断。
- 结构一致性：FEATURE-INVENTORY 与 traceability 均为 22 个 F、66 个
  Fxx.yy，差集为空；TASKS 仅含 T01-T15；traceability 的 246 个实现和证据
  路径全部存在。另复核 1,752 处状态、范围、禁止与依赖标记。
- 当前方向：F11.01-A 只关闭 AC11.01-A；T07 与完整 AC11.01 仍在
  in_progress。Evolution 模板能力、provider loader 和 DEC09 额度口径
  未解决前，不实现 schedule/send/quota。F19 和 F21 审计导出不属于下一
  开发批次；F21.01-A 当前契约明确不提供导出。
- 新增可重复检查：`python3 scripts/check_documentation_consistency.py` 和
  `python3 -m unittest discover -s scripts/tests -p 'test_documentation_direction.py'`。
- 首次远端 tooling 复验发现两个既有验收辅助测试违反根 scripts 标准库约束，
  依赖未安装的 pytest；已改为 unittest，全部工具测试 **24 passed**。
- 复核 run
  [41782688252](https://github.com/BiaogeAI002/whatapp/actions/runs/41782688252)
  的 tooling job 已通过；backend/frontend 为原分支既有全量验证范围，在
  tooling 结果确认后主动停止，未把该 run 记作全量通过。

## 2026-11-03：F21 Wave-2 交付物漂移收口

- 在 `integration/f21-wave2@2c38e7c` 上建立
  `docs/f21-wave2-drift-closeout`，不修改运行时业务实现，不合并 `main`。
- 修正 traceability 中 `f21.03b2` 与实际 `f2103b2` 的证据目录不一致，
  并更新顶层实现状态、F21 scope、运行日志/人工补账的当前边界。
- 前端 registry 补登记 `listOnlineMembers` 与 `reconcileMessage`，新增两条
  精确回归断言；接入矩阵和流程推演补齐人工补账路径。
- IMPACT 编号去重：F08.03-A 使用 `IMPACT-045`，人工补账使用
  `IMPACT-044`；同步 README、手写 OpenAPI 范围说明、health/version 契约和
  最终 docs HEAD CI 指针。
- 校验：traceability 244 个实体路径无缺失，IMPACT 46 个编号唯一，变更
  Markdown 相对链接 0 断链，JSON 与 diff check 通过；Admin 50 个测试文件
  共 320 passed，typecheck、lint、全 workspace `pnpm check` 通过。

## 2026-11-03：F21 Wave-2 累计集成与独立复核

- 从 `origin/main=722a0da` 建立 `integration/f21-wave2`，按
  H1C `f1705cf` → F21.01-E/F `d84db82` → 人工补账 `f73752a` 顺序合并，
  合并提交分别为 `affef5e`、`4481a12`、`4b90738`。
- Alembic 线性链固定为
  `b8f3d1a6c942 -> d4a1b7c9e2f0 -> f21_01e_runtime_logs_read -> c9e2f4a7b615`，
  单一 head；定向迁移往返和 `alembic check` 通过。
- 独立审查首轮发现 3 Important / 2 Minor：runtime logs 预算取旧值、
  online members 未剔除 authz_version 失效会话、Platform Job runtime
  OpenAPI 缺命令头、对话框错误被遮挡、手写路径总数过期。全部先写失败测试
  再修复，提交 `dc2c0d6`；复评为 0 Critical / 0 Important / 0 Minor。
- 最终组合真实 Chrome/MySQL 使用隔离库、FastAPI 8101、Vite 5177 和 Chrome
  155：Platform Job cancel/retry 控件与 405 禁止面、runtime-log 脱敏、
  online-members 停用排除、人工补账与零 provider 调用全部通过。
- CI 全量后端 **1408 passed / 36m31s**，line **92.79%** / branch
  **80.77%**；Admin **318 passed**、API Client **59 passed**，frontend
  `2m52s` 且全 workspace lint/typecheck/test/build 通过。代码 HEAD CI
  [run 41642739119](https://github.com/BiaogeAI002/whatapp/actions/runs/41642739119)。
- 最终 docs HEAD CI
  [run 41648824369](https://github.com/BiaogeAI002/whatapp/actions/runs/41648824369)
  同样通过，作为分支交付证据保留。
- 证据见 `docs/delivery/F21-WAVE2-INTEGRATION-TEST.md` 和
  `docs/delivery/artifacts/f21-wave2/`。集成分支不合并 `main`；
  `REV-049` 记录独立复核通过，仍等待后续 GPT 合并审查。

## 2026-11-02：F21.01 E/F 真实 Chrome 冒烟

- 在 `feat/f21.01-observability-batch` 运行真实 Chrome/隔离 MySQL，验证
  P MFA `/runtime-logs` 与 M `/members` 在线卡片。
- 运行日志页面返回 200 与 `private, no-store`，只显示受控摘要；原始
  path/msg/异常帧/秘密均未进入页面或响应。在线成员卡片只包含最近 5 分钟
  active 去重成员，停用成员和 demo fallback 均未出现。
- 证据新增
  `docs/delivery/artifacts/f21.01ef/acceptance-result.json`、
  `01-runtime-logs.png`、`02-online-members.png`；截图 SHA-256 分别为
  `f0ed7cc3d34e99993cf45ab3fa3fbf387cb4e2bbc3f16e9fd02577d3f0944458` 与
  `19a07cf5e94ec3f8ec6dc8d4ff52b5a43f5798eb2ff8cbe5db980d266a4e504b`。
- 复现脚本 `scripts/f21_01ef_acceptance_seed.py`、
  `scripts/f21_01ef_browser_acceptance.py` 已提交；临时 MySQL 库已清理。

## 2026-11-02：F21.01 E/F 可观测性批次最终门禁

- 在线成员与运行日志两个独立分支已合并到
  `feat/f21.01-observability-batch`，最终代码提交 `7401f62`；`origin/main`
  仍为 `722a0da`，未合并。
- [ci-full 41596097317](https://github.com/BiaogeAI002/whatapp/actions/runs/41596097317)
  成功：后端 `1328 passed in 1962.61s`，line **92.92%** / branch
  **80.87%**；前端 `3m18s`，lint/typecheck/test/build 与生成契约清洁检查
  通过。迁移往返、`alembic check`、Ruff、mypy 和 health/version smoke 通过。
- 最终独立复核无 Critical/Important：有效 S/K audience、租户隔离、日志
  header/TOCTOU/预算/脱敏、稳定排序、页面状态和手写契约均已核对。

## 2026-11-02：F21.02-H1C 收口批次最终门禁

- API21 契约分支与真实 Chrome 验收分支已合并到
  `fix/f21-h1c-closeout-batch`，最终代码提交 `7c048e8`；`origin/main`
  仍为 `722a0da`，未合并。
- [ci-full 41586388509](https://github.com/BiaogeAI002/whatapp/actions/runs/41586388509)
  成功：后端 `1358 passed in 1838.47s`，line **92.83%** / branch
  **80.81%**；前端 `2m28s`，lint/typecheck/test/build 与生成契约清洁检查
  通过。迁移往返、`alembic check`、Ruff、mypy 和 health/version smoke 通过。
- 最终审查无 Critical/Important；四个 Minor 已分别通过方法集合/无请求体断言、
  低耦合页面计数片段、fixture-only 注释和 runtime lock/header 语义说明收口。

## 2026-11-02：F21.02-H1C API21 手写 OpenAPI 收口（REV-003）

- 在独立分支 `docs/f21-h1c-openapi21-contract` 补齐 `docs/api/OPENAPI-31.json`
  的 P-only `/platform-jobs`、`/platform-jobs/{id}`、
  `/platform-jobs/{id}/cancel`、`/platform-jobs/{id}/retry` 四条路径及
  `PlatformJobView`、`PlatformJobResourceView` 和两种 envelope。
- cancel 声明精确 `If-Match`，retry 声明 `If-Match` + 持久
  `Idempotency-Key`；没有新增 collection POST create 或 DELETE。
- 先加契约回归测试真实读取手写 OPENAPI-31 与 runtime lock，观察缺失 API21
  的 RED，再补齐文档转 GREEN；契约文件测试 `9 passed, 1 deselected`。
  沙箱内带 `TestClient` 的既有版本一致性用例因 AnyIO socketpair 限制单独
  跳过，不把跳过计为通过。
- 本收口位于独立分支，不合并 `main`；真实 Chrome 的新取消计数展示由并行
  验收分支完成。

## 2026-11-02：F21.02-H1C 新版取消语义真实 Chrome 验收

- 在 `test/f21-h1c-cancel-chrome` 用隔离 MySQL `wa_h1c_cancel_semantics_test`
  和真实 Chrome 复验：pending 域名验证 Job 的
  processed/succeeded/failed 从 `(3,1,2)` 取消后仍为 `(3,1,2)`，
  `error_code=JOB_CANCELLED` 且页面同时显示错误码与计数。
- current-version replay 200、`Cache-Control: private, no-store`、
  retry child 可见性回归、`POST /platform-jobs` 405、
  `DELETE /platform-jobs/{id}` 405、P Cookie 访问 tenant `/jobs` 401 均通过。
- 证据新增
  `docs/delivery/artifacts/f21.02h1c/acceptance-result-cancel-semantics.json`、
  `03-platform-job-cancel-counter-preserved.png` 和
  `04-platform-job-retry-regression.png`；截图 SHA-256 分别为
  `c836ff73c855e445d8db60dcb3fb7e532d39631cb1f1bdd8c7db172657e7afc5` 与
  `0675d44e34da9c787f3daaa5eac090112b42888bc0173cad480da9924f59758f`。
- 仍不合并 `main`；REV-003 的 API21 `OPENAPI-31.json` 手写契约由并行分支
  同步收口，两份结果统一进入本批独立集成分支。

## 2026-11-02：F21.02-H1C 集成分支收口与全量门禁

- 将后端 hardening `85bd61c` 与前端权威 retry-child 状态 `83d6592` 合并为
  `286ca25`，分支 `fix/f21.02h1c-integration` 已单独推送；`origin/main`
  仍为 `722a0da`，未执行合并。
- 冲突解消保留 hardening 的 domain-first 锁、发起人/worker 复验、取消计数
  与审计语义，同时保留列表/详情服务端 `has_retry_child`；共享
  `WORK-LOG`、H1C 验收文档和 traceability 记录三方合并。
- 合并结果重新验证：Platform Jobs/worker/迁移/OpenAPI 定向 **80 passed**，
  Admin 全量 **303 passed**，API Client **57 passed**，两处 typecheck、JSON
  和冲突标记检查通过。
- 集成分支 [ci-full 41572481952](https://github.com/BiaogeAI002/whatapp/actions/runs/41572481952)
  通过：后端 job `33m03s`，测试 `1357 passed in 1902.65s`，line
  **92.83%** / branch **80.81%**；前端 job `2m12s`，lint/typecheck/test/build
  与生成契约清洁检查通过。后端迁移往返/`alembic check`、Ruff、mypy 和
  health/version smoke 通过。
- 本次后端语义收紧仍未重跑真实 Chrome；旧取消截图只能证明功能分支当时的
  页面，不足以证明新版 `JOB_CANCELLED` 业务计数展示。OPENAPI-31 手写工件
  当时尚未覆盖 API21；后续批次已分别补做真实 Chrome 验收与 API21 契约收口。

## 2026-11-02：F21.02-H1C 后端安全与并发加固

- 普通域名 verify 与 retry 统一 domain-first 锁顺序，并共享活动 Job 查询；
  同域同版本在顺序 verify→retry 和双线程并发下都只保留一个
  pending/running/retrying Job。
- 原发起人权限统一查 active membership、未禁用 User、enabled role 和当前
  `platform.tenant.update`；disabled User、撤权、源版本/domain/tenant 变化
  均在 child 前 fail closed。worker 在 DNS 前和 domain 最终提交前再次复核，
  `INITIATOR_PERMISSION_REVOKED` 时不查询/不启用 domain。
- 取消不再伪造 `processed=1/failed=1`，保持业务计数并以
  `error_code=JOB_CANCELLED` 表示非失败终态；平台取消审计在 domain 可解析时
  写入 `target_tenant_id`。
- TDD：新增顺序/并发活动 Job、disabled User、DNS 前撤权、DNS 后激活前撤权、
  取消计数和审计租户测试；全部 Platform Jobs/API02/契约组合 **110 passed**。
- 最终真实 MySQL 全量 **1356 passed**（21:23），line **92.83%**、branch
  **80.81%**；Ruff、mypy 198 files、Alembic check 通过。Chrome 未因本次后端
  语义调整重跑，历史截图不作为取消计数新语义证据。
- 独立分支 [ci-full 41567688775](https://github.com/BiaogeAI002/whatapp/actions/runs/41567688775)
  通过：前端 2m19s、后端 33m58s；后端日志确认 1356 passed 与覆盖率门槛。

## 2026-11-02：F21.02-H1C 重试资格权威状态

- 修复状态筛选后刷新页面会重新显示已存在 retry child 的源行重试按钮。
  Platform Job 列表和详情新增服务端派生 `has_retry_child`，批量查询当前页源
  Job 的直接 child；页面不再根据当前筛选结果是否包含 child 推断资格。
- TDD 先验证列表缺少字段和后端筛选重载仍显示“重试任务”，再补平台读取聚合
  与前端状态判断。新增真实 MySQL 测试覆盖 failed 筛选只返回源行时仍得到
  `has_retry_child=true`；Admin 页面测试覆盖刷新后只显示“详情”。
- 验证：Platform Jobs 后端/契约 `75 passed`，Admin `303 passed`、
  typecheck/build 通过，API Client `57 passed`、typecheck 通过；OpenAPI
  重导出后 TypeScript 生成双跑 SHA-256 均为
  `4ee81f12308b3451e65c615d4097d6794dd5de9ee303b7945fe2ac82229987d1`。
- 独立分支 [ci-full 41562695683](https://github.com/BiaogeAI002/whatapp/actions/runs/41562695683)
  通过：前端 2m09s、后端 31m02s；后端 1352 passed，line 92.84% /
  branch 80.83%。
- 本项只修复重试入口展示权威性，不改变 retry API 本身的授权、同域活动 Job
  唯一性或 worker 执行前复验；这些后端硬化由独立分支继续处理。

## 2026-11-02：F21.02-H1C Platform Job 命令闭环

- 在独立 `feat/f21.02h1c-platform-job-commands` 分支完成 rev40：全局
  `platform_idempotency_records`、retry lineage、成对取消字段、两项独立 P
  权限、平台审计 allowlist 和迁移。tenant Job 表与通用 create/delete 均未
  扩张。
- P-only cancel 支持 pending/retrying 立即取消、running 持久停止请求及当前
  版本同结果重放；worker 在 DNS 前后、活动租约和过期租约路径响应取消，取消
  先提交时 domain 保持未启用。仅 `DNS_RETRY_EXHAUSTED` 可创建唯一不可变
  child；24 小时幂等、原发起人 active/`platform.tenant.update`、tenant 与
  domain version 在首次请求和 replay 时均复验。
- 最终技术复查先复现 replay 撤权仍返回 200 的失败，再调整为先锁源 Job、
  复验源状态/发起人/tenant/domain，最后查询幂等结果。另锁定缺失 If-Match
  428、缺失平台 CSRF/Origin 403、retry 缺幂等键 400，以及 retry 审计失败
  child/幂等记录零落库。
- 真实 Chrome/MySQL 已完成 pending 取消、current-version replay、
  DNS_RETRY_EXHAUSTED 单 child 重试、unknown 无重试入口、POST create/DELETE
  405 和 P Cookie 访问 tenant `/jobs` 401；截图与机器结果已提交。
- 最终门禁：隔离 MySQL 后端 1351 passed（21:15），coverage line 92.84% /
  branch 80.83%；H1C 定向 66 passed；rev40 往返 2 passed 与
  `alembic check` 通过；workspace lint/typecheck/test/build、验收脚本 14
  passed、OpenAPI/TypeScript 无漂移、Ruff、mypy 197 files、compileall、
  JSON 和 diff check 通过。
- 证据见 `docs/delivery/F21.02H1C-COMMANDS-TEST.md`、验收 JSON 和两张真实
  Chrome 截图。REV-047 技术复查通过；功能分支已推送 `b5aebf6`，
  `ci-fast` [run 41464951824](https://github.com/BiaogeAI002/whatapp/actions/runs/41464951824)
  通过（backend 32m55s、frontend 3m08s），未合并 `main`。

## 2026-11-01：快速 CI 与固定验收环境

- 将原“每次 feat push/PR 都跑完整后端和完整前端”的单一 CI 拆成
  `ci-fast`、`ci-full`：切片按受影响领域运行，`merge_group`、main push、
  nightly 和手工运行使用全量迁移往返、全量后端/覆盖率和全部前端门禁。
- 新增 `scripts/test_impact.py` 及 14 个工具回归：领域源码映射到同名
  unit/integration 目录，共享后端基础、迁移、契约、工作流和未知执行路径
  自动回退全量；前端共享包变化覆盖所有依赖应用。
- 固定验收环境复用现有 MySQL/Evolution/ClamAV 命名卷，并新增私有 SMTP
  capture、固定 `127.0.0.1:19226` Chrome CDP 和一键 Make 入口。实际验证
  Chrome 启动/状态/停止、SMTP 合成邮件落盘、ClamAV、MySQL、API、Evolution
  健康；`make acceptance-health` 全部通过。
- 验证：工具与协议单元测试 14 passed；SMTP 真实 SMTP 会话和文件落盘通过；
  `tests/unit/files` 17 passed；Python Ruff/compileall、两份 workflow YAML、
  三份 Compose config 和 diff check 通过。未重跑 1100+ 全量后端或发送真实
  WhatsApp/邮件；这些由修复后的 full/merge/nightly 门禁承担。
- 当前私有仓库未启用 GitHub Pro，分支保护/合并队列 API 返回 403；因此
  `ci-full` 同时支持 `premerge` PR 标签和 merge_group。无标签时以本地
  `make check` 作为可靠合并前门禁，main push 后仍执行全量复核。自托管
  acceptance runner 未配置时 nightly 外部 job 保持 skipped。

## 2026-11-01：先行推送与整体进度更新

- 按用户“push，然后更新 progress 整体进度，特别是工作记录”的顺序，先提交关联审核文档 `f9c190c`，实际 push 成功：`833aab6..f9c190c main -> main`。原两批修复 `27ce5fd` / `c6389ac` 与补审收口 `833aab6` 均已在远端。
- 重新核对 TASKS、前端真实 API 注册表、审核报告和机器结果，更新 progress 文档：22 个 F 功能域中 5 个当前批准范围完成、7 个部分完成、10 个 Demo/未真实接入；T01–T15 中 3 个 done、6 个 in progress、6 个 planned，不用功能个数伪造工时完成率。
- 记录各功能域已有能力、剩余范围与依赖，区分 Contact 隐私导出/本地擦除、本地备份恢复与尚未完成的完整对话归档/迁移。REV-016–042 原 27 项已由当前 GPT 补审关闭，无有效第二代理报告；产品前置 DEC、真实 SMTP smoke 与生产 OPS-001 保留原边界。
- 同步文档入口、产品入口、TASKS 摘要、审核登记和影响登记；REV-006 的只读部分已有 REV-046 证据，发送沙箱仍未完成；REV-012 邮件部分已有 DEC07-A 与 REV-039，其他渠道及真实 SMTP 不冒充通过。
- 本次为 docs-only 更新，主检出与 IDE t02-p5b 文档同步记录。保留已有 Mermaid、PNG/SVG 和其他未提交内容；提交只纳入本轮明确编辑的文档内容，既有图表改动不整文件带入。
- 最近代码门禁仍为已记录的后端 1305 passed / line 92.92% / branch 80.93%、Admin 299、Client 56、合并后 67 项。本次定向复验 delivery/contracts：15 passed、2 个依赖弃用警告（0.62 秒）；使用既有 t02-p5b Python 环境，在沙箱外执行完整组。未重跑全量、浏览器或供应商写操作。
- 文档验证：主检出与 IDE 本轮 14 份 Markdown、7 份候选提交内容、20 个新增链接检查通过；9 个 Mermaid 代码块与 8 个受保护文件（代码/PNG/SVG）保持不变，工作包数量核对为 3/6/6，两处 diff check 通过。
- 进度同步提交在上述先行推送后单独生成；最终提交及推送结果可从 main 的 Git 历史核验。文档更新不新增产品实现或生产部署批准。

## 2026-11-01：补审完成后的关联文档同步

- 文档同步前核验 `main` / `origin/main = 833aab6`；REV-016–024 修复 `27ce5fd`、REV-025–042 修复 `c6389ac` 均已合并并推送。原 27 项审核债务已完成当前 GPT 直接技术补审；没有有效第二代理报告。
- 同步审核登记、TASKS、IMPACT、进度与逐项验收报告；原日期、测试数字和截图保留为历史证据。主检出与 IDE 的 t02-p5b 文档分别精确更新，未同步分支或覆盖其他改动。
- 最近代码证据为后端 1305 passed / line 92.92% / branch 80.93%、Admin 299、Client 56、合并后 67 项；本次未重跑全量或浏览器。生产 OPS-001、真实 SMTP、剩余 DEC 与产品范围仍按台账保留。
- 验证：主检出与 IDE 副本合计 76 个 Markdown 路径、144 个新增相对链接、54 条审核行与 54 个任务补审完成标记检查通过；JSON 可解析，Mermaid 内容及保护的代码/PNG/SVG 哈希不变，两处 diff check 通过。
- 定向台账/契约验证：先运行 delivery、schema 与直接 handler 测试 13 passed；完整组 HTTP TestClient 在沙箱中停滞。2026-11-01 定位根因：最小 socketpair.send 返回 EPERM，AnyIO BlockingPortal 跨线程唤醒无法完成；同一虚拟环境/代码在沙箱外完整组 15 passed / 2 个依赖弃用警告，耗时 0.66 秒。命令为 Service 目录下既有 t02-p5b Python 环境执行 python -m pytest tests/unit/delivery tests/unit/contracts --no-cov -q -o faulthandler_timeout=10。未修改产品代码或补装依赖；主检出原虚拟环境缺 xlrd 的问题独立保留。
- 本条记录文档同步完成时的状态；后续提交与推送结果见文首追加记录。

## 2026-11-01：REV-016–024 实质代码补审与修正

- 从 main d097554 建立隔离修复分支，审阅联系人/同意、手工与文件导入、私有文件、两类导出、删除、保留和票据共 9 项。当前 GPT 直接审查；子代理未返回有效报告，未计作第二审查证据。
- 已复现并修复并发 ensure、非法 cursor 500、同意历史无界及跨对象竞态、自定义列建议阻断、XLSX 物理行预算、cancelled DTO、停用租户排队动作和 retention 多 owner 漏算。无新表/迁移，无范围扩张。
- 专用 MySQL wa_rev016_024_review_test：首轮四域 202 passed（含 rev19–25 往返/check），最新 parser 12、Client 56、Admin 297、Ruff/mypy 通过。冻结源码后端全量 1283 passed / line 92.92% / branch 80.86%；扫描器空响应 fail-open 随后修正，scanner/MySQL 上传扫描补验 13 passed，最终 Ruff/mypy 通过。
- 逐项证据/未重跑项见 docs/delivery/REV-016-024-TECHNICAL-REVIEW.md；该首批完成时 REV-025–042 尚待审，现已由后续批次补审关闭。首批 9 项技术补审 passed，修复提交 27ce5fd 已快进合入 main；合并后 34 项针对性检查通过。首批当时未推送；后续 `27ce5fd` / `c6389ac` 及收口 `833aab6` 均已推送。不声称存在有效第二审查人报告。

## 2026-11-01：累计功能栈合并至 main

- 用户授权当前 GPT 在技术门禁满足时直接合并。修正组织验收测试对旧 tenant `job_runs` 的断言后，真实 MySQL 全量 **1251 passed**；覆盖率门禁 line **92.84%**、branch **80.72%**；迁移往返与 `alembic check`、Ruff、mypy、compileall、前端 workspace lint/typecheck/test/build、JSON/diff check 均通过。
- `feat/f08.03a-developer-spec-readonly-sandbox` 最终提交为 `321120a`，累计功能栈以 merge commit `67646435c61e0c61f16a7d16bd42c6b595a0e8bb` 合入本地 `main`。`origin/main` 仍为 `29cd54a0c33dca0e678b07377c462cb8eca584c4`，本次未推送。
- REV-043/044/045 为 passed and merged，REV-046 为 reviewed/connected/merged。完整 F08.03 仍因 `sandbox_send` 延期而未完成；请求账单、额度管理 UI 和 K 消息发送未在本批扩张。

## 2026-11-01：F08.03-A 开发者契约与只读测试实现

- 完成版本控制内的 OpenAPI 3.1 与占位示例下载：M 会话要求 `api_keys.read`，响应为 JSON attachment、`private, no-store`、SHA-256/ETag；示例不含真实 secret、Cookie、号码或租户数据。
- 完成 `POST /api-tests` 的唯一场景 `read_connection`：要求 MFA 与 `api_keys.read`+`connections.read`，建立独立 `api_test_read_connection` Job；connection worker 领取前复验租户、成员、权限、连接状态和版本，只调用 provider `fetch_status`，Job 成功、拒绝、重试与耗尽均不更新连接状态、版本、健康时间或错误码。
- 完成 `/developer` 最小页面和 API Client：下载两类工件、选择 active 连接、创建并轮询 Job、展示 `trace_id` 错误；未增加 `sandbox_send`、任意 recipient/url/header/body、请求账单、额度 UI 或 K 发送。
- 最终验证：独立 `wa_f0803a_test` 的 F08.03-A、共享 connection Job 恢复、REV-043/044 与 OpenAPI 锁合计 62 passed；API Client 56 passed，Admin 完整 293 passed，workspace lint/typecheck/test/build、Ruff、mypy 196、compileall、OpenAPI 锁与生成类型同步。
- 真实 Chrome/Evolution：页面点击下载的 OpenAPI/demo 两文件均实际落盘；`api_test_read_connection` Job `succeeded`；连接 status/version/last_checked_at/last_error_code 前后完全一致；缺权限页面隐藏控件且直调 GET/POST 均 403+trace_id。截图 SHA-256 `888d607c11b5f01bd0f0f0302db65fc64600cdc8cf7c54a0c08234e46f3a879e`。F08.03-A 转 `connected`；完整 F08.03/AC08.03 因 `sandbox_send` 延期保持未完成。

## 2026-10-30：REV-043/044/045 GPT 技术复查与修正

- 当前 GPT 技术复查发现并修正三项最近切片的实现缺口：F21.02-I 将额度预留结算置于消息终态更新之前并要求同事务成功，SQL 在 LIMIT 前过滤空 external ID/connection instance；F21.02-H1C-A 连接 UDP socket、校验唯一 question、只接受 answer section、最终事务锁定 active tenant，并在第五次租约耗尽时直接终结而不再发 DNS；F05.03-A 详情和列表号码统一 mask，能力/事件请求使用 request generation 与 connection ID 丢弃旧响应，health-check 只刷新仍打开的同一连接，补只读成员按钮回归。
- 修正后验证：REV-044 真实回环 UDP DNS 23 passed，确认 connected UDP、唯一 TXT/IN question、只接收 answer section TXT 和第五次耗尽零额外 DNS；受影响后端与 F08.03-A 组合回归 62 passed。REV-045 真实 Chrome/Evolution 复验通过：health-check Job succeeded、页面显示 degraded、能力三态和 25 条分页事件一致、provider write 为 0；截图 SHA-256 `3ec3739ecd17c9d0a2ead78a6ed9338dd528a2361d94d3c86717468b91ff5591`。
- REV-043/044/045 当前 GPT 技术复查均于 2026-11-01 关闭为 passed；代码与证据随后以 `321120a` 提交，并随累计功能栈合入本地 `main`。F08.03-A 已按最小范围实现；`sandbox_send`、请求账单、额度管理 UI 继续延期。

## 2026-10-19：MAN08 成员页权限提示回归

- 用户确认 MAN07 之前及 S 退出页面结果符合预期，MAN09 两条无痕 AUTH_REQUIRED 正常；MAN08 退出 S 后 /members 未提示权限不足。根因：成员页直接访问不恢复 M Cookie，自动退为演示；API 模式也未展示 403/500。后端 members.read 权限门保持正确，退出 S 保留 M 属既有行为。
- 修复成员页恢复 M 后请求真实成员，按请求结果显示 HTTP 状态/业务码/trace_id；无会话/失败不自动演示，手动演示明确标识。隐藏没有 members.invite/members.update 的操作，防止前端本地演示修改造成假成功。未改后端 API/DDL/权限范围；F02.02/AC02.02/T02 映射不变。
- TDD：MembersView.test.ts 4 条先失败后通过（恢复+403、无登录、500、只读正常数据）。Admin 148 passed、typecheck/lint/build 通过；既有 UnoCSS 端口与主包大小警告保留。真实 Chrome 验证 S 退出后成员页显示 HTTP403/FORBIDDEN/权限不足，无成员/写按钮；清单补充 Network 查看数值状态码和直接 API 导航的 Doc 筛选方法。

## 2026-09-22 目录结构定向规范化

- 范围：只重构、不改行为；保留 `Service/`、`vue/`、`packages/`、`展示/` 顶层路径以及全部 API/DDL/OpenAPI 合同。
- 后端：identity 的 749 行 service 拆为 28 行公共 facade、repository 以及 authentication/sessions/enrollment/rotation/common 五个服务模块；每个实现文件均小于 320 行。
- 测试：`Service/tests` 按 `unit/{core,contracts,identity,migrations}` 与 `integration/{contracts,identity}` 分层；新增结构合同测试限制 facade/实现文件规模和三端目录形状。
- 前端：admin、daili、vuedemo 统一为 `src/app/{router,layout}` 与 `src/features/auth/views`；页面内容与路由行为未变。
- 文档：新增 `architecture/PROJECT-STRUCTURE.md`，冻结顶层职责、领域依赖方向、拆分阈值、测试分层和前端 feature 规则。
- 验证：隔离 MySQL 8.4.11 migration `up -> down -> up` 通过；后端 `125 passed`，line 95.00%、branch 82.32%；Ruff/mypy 通过；运行时 OpenAPI 和生成 TS client 与锁文件零差异；API client/features/ui 与三端 lint/typecheck/test 全过，三端 production build 全过。UnoCSS inspector 随机端口警告不影响测试与构建。

## 2026-09-21 T02-P1 第二轮 MySQL CI 验收通过

- GitHub backend 第二轮在 MySQL 8.4.11 上成功：Alembic `upgrade head -> downgrade 91fc1cc2c8c1 -> upgrade head` 全链路通过；真实 MySQL pytest `122 passed`；line coverage 94.76%、branch coverage 82.32%，分别满足独立 80% 门槛；Ruff、mypy、health/version smoke 均通过。
- P1 验收结论：AC01.01 的 tenant-M 登录/CSRF/退出/旧凭据失效/restricted 子范围 pass；AC01.02 的 tenant enrollment/MFA、purpose 隔离、重放/过期/锁定、加密存储、key rotation 子范围 pass。AC01.01 的 platform P 路径、password reset、P bootstrap、组织/角色/支持访问和前端接线不在 P1，继续 `not_run/planned`。
- 非阻塞警告：Starlette/httpx 与 AnyIO deprecation；GitHub Actions Node 20 强制运行于 Node 24；setup-uv 激活根 `.venv` 导致 working-directory 下 uv 提示环境路径不匹配。`[project.scripts]` 因项目未打包而未安装，后续改为可直接执行的 `uv run python scripts/rotate_mfa_secrets.py`。
- 状态：T02-P1 `done`；T02 overall 保持 `in_progress`（P2-P5 未实施）。证据为用户提供的成功 backend 日志，commit `58facea`。

## 2026-09-21 T02-P1 首次 MySQL CI 与覆盖率修复（待复跑）

- GitHub backend 首次实跑：Alembic upgrade/downgrade/upgrade 与真实 MySQL 全套 pytest 均通过，`106 passed`；line coverage 91.79%，证明 migration、复合 FK/JSON/unsigned、MFA/API 集成用例已实际执行。backend 唯一失败为独立 branch gate 70.20% < 80%；2 条 Starlette/httpx/AnyIO 警告不阻塞。
- 根因：CI 报告显示未覆盖分支集中在 config 无效 key、UUID None/bytes、DB 无 URL、production CORS、MFA envelope fail-closed、Enrollment validator 及 API Origin/CSRF/挑战 guard；不是 MySQL 行为失败。没有降低门槛或排除业务模块。
- 修复：新增纯单元/无 DB 分支测试，逐项命中上述 CI 缺口。离线 suite 更新为 `97 passed, 25 skipped`；line 81.62%，branch 56.57%。根据首次 CI 的 missing lines/BrPart，新增测试覆盖至少 24 个 CI 未覆盖分支，保守推算 branch 约 82.3%；以第二轮 CI 实测为准。

## 2026-09-21 T02-P1 事务原子性复核（未验收）

- 发现并修复：MFA login 原先先提交 challenge `consumed`，再提交新 session；若 session 写入失败会留下已消费挑战却没有会话，违反 SM01 同事务消费规则。现在 challenge CAS 与 session INSERT/flush 后一次提交，任一后续错误由未提交 Session 回滚。
- 另修复挑战凭据存储：原实现把公开 UUID 同时用作 auth_challenges 主键，导致唯一 `challenge_hash` 未承担验证职责。现使用独立 row ID，API capability 只存 SHA-256 hash，MFA/enrollment lookup 与消费都按 hash 查询；加密 AAD 和内部清理仍绑定 row ID。并发 enrollment start 的 CAS 失败不再重新解密并二次返回 URI。
- 认证边界复核：tenant-local `login_name` 先于全局 email 解析；普通 session 在响应视图成功构造后才 commit；跨站 enrollment 在功能分支前先拒绝 Origin；archived 租户不可新建或继续 restricted session，仅 suspended/expired 管理员允许受限通道。
- 轮换收口：轮换任务清除过期/终态 challenge 的 pending envelope，返回 user/challenge remaining；CLI 在任一旧 key 引用未归零时返回 2。CSRF 与 enrollment 成功响应已补运行时 OpenAPI 模型并重新生成 TS client。
- 回归覆盖：新增 fake-session 单测先观察到两次 commit 后改为一次 commit/一次 flush；挑战 hash/row ID 分离及 CAS 失败不重显 URI 也均执行 RED→GREEN。另加隔离 MySQL 集成回归：模拟 session 创建失败后 challenge 仍应为 `pending`，但该集成回归尚未执行。
- 实际验证：最新完整无 DB suite `81 passed, 25 skipped`；25 项均依赖 MySQL fixture。API client 由本地 `openapi-typescript` 重新生成，ESLint/typecheck 通过且 Vitest `5 passed`。Ruff、mypy、py_compile、OpenAPI/traceability JSON parse、`git diff --check`、离线 `uv lock --check` 通过。coverage gate 报 line 737/974=75.67%、branch 76/198=38.38%，均未达 80%。Starlette/httpx 和 AnyIO deprecation warnings 仍在。
- 边界：本轮没有运行 MySQL 或 AC 集成。AC01.01/AC01.02 维持 `not_run`；完整 DB suite 尚无证据。

## 2026-09-20 T02-P1 实施进度（未验收）

- 范围：DOC06 已批准 T02-P1；工作在 `feat/t02-identity` 独立 worktree。仅 tenant M 面及身份物理基础，不含 P bootstrap、组织/角色管理、S 支持访问或管理端登录 UI。
- 实现：新增 revision 3（revision 2 保持不可变）以预检后调整邀请 `role_ids` JSON、租户内组织复合 FK、`version/authz_version/attempts` 无符号列，并将 MFA envelope 列改为 `ascii_bin`；新增 AES-256-GCM keyring（user/challenge AAD、active key 写、旧 key 读及批量 CAS 轮换）；新增 tenant login/MFA/enrollment/session/me/CSRF/logout service/API；422 与认证错误 OpenAPI ErrorBody 已同步，生成 TS 类型；CI 新增专用 MySQL `_test` migration+pytest gate，并以 `REQUIRE_MYSQL_TESTS=1` 阻止静默跳过。
- 本轮新增修复：rev3 downgrade 会把无符号计数转回有符号 `INT`；补充全部 24 个计数列的 `> 2147483647` 预检，任何数据超界时在第一条 DDL 前终止。`Service/tests/test_migration_guards.py` 先红后绿验证此边界，不连接数据库。
- 本轮实际离线验证：完整无数据库 pytest `81 passed, 25 skipped`（25 项均依赖真实 MySQL fixture）；API client 生成、lint/typecheck 通过，Vitest `5 passed`；ASGI Origin/authentication request 获准沙箱外通过。Ruff、mypy、py_compile、JSON parse、离线 lock check 与 `git diff --check` 通过。日志仍有 Starlette/httpx 与 AnyIO deprecation warnings。
- 覆盖率门禁修订：移除 combined `--cov-fail-under=80`；新增结构化 JSON gate 分别要求 line 和 branch coverage >=80%，Makefile `check-db` 与 CI 完整 MySQL pytest 后调用同一脚本。2026-09-21 最终无 DB suite 指标为 line 737/974=75.67%、branch 76/198=38.38%，两项均未达标；gate 实测同时报告两项不足并以失败退出。只有完整真实 MySQL 测试补足覆盖后才能判断项目门禁是否通过。
- 未验证：没有运行 MySQL migration/up-down/up、复合 FK/JSON/unsigned 落库、DB key rotation CAS 或 AC01.01/AC01.02 集成矩阵；CI workflow 尚未运行，所有 AC 状态保持 `not_run`。此前隔离 MySQL 测试执行审批被拒，本轮未通过 Docker/其他客户端或间接路径重试。
- 下一步：已获授权提交并推送 `feat/t02-identity`；CI push 触发范围已扩展为 `main` + `feat/**`，推送后直接运行专用 MySQL migration/integration gate。按真实结果补足覆盖并修复集成失败，再更新 AC/任务完成状态。
## 2026-09-15：文章思想分析、展示库安装与开发期基础设施候选

用户要求：阅读文章与 diet103/claude-code-infrastructure-showcase 仓库代码，分析文章思想，并安装该仓库。

实际执行（全部在 whatsapp 工作区外）：仓库浅克隆至 ~/tools/claude-code-infrastructure-showcase；用其自带向导（--yes，默认经典正则模式，未启用 AI 增强、未联网）安装演示到 ~/tools/claude-code-infrastructure-demo——退出码 0、复制 88 个文件、npm 依赖安装成功、自带 verify-setup.sh 8/8 通过（含端到端激活命中和 better-sqlite3 加载）。未在演示目录真实启动第二个 claude 会话观察运行时；构建类 Stop 钩子原库默认不注册、未单独测试。本工作区 git 状态保持干净，未把任何组件装进工作区 .claude/。

产出与变更：新增候选方案 docs/delivery/CLAUDE-INFRASTRUCTURE.md（机制借鉴、内容领域化、守卫不替代审批，拟建项已标注）；docs/README.md 开发协作工具段登记该文件；本文档追加本记录。产品 DEC/T/AC/traceability 状态不变。

下一步：由用户评审候选方案；获批后随 DEC02 技术路线在 DOC06/T01 阶段落地到获批产品仓库。

## 2026-09-14：文章思想与 Hook 胜任度验收

用户要求测试准备工作是否符合文章思想、Hook 是否胜任。仅使用临时副本和演示项目注入错误，没有修改已安装程序、全局配置或产品契约。

五个 Hook 已有用户信任记录。经批准运行真实 Codex 回合，确认注入上下文标记、故意破坏演示 JSON 后 Stop 自动续跑、修复后通过；不是手工调用 Hook 冒充宿主执行。原有 31 项测试全部通过，行 100% / 分支 93.54%。

能力测试同时证明：当前结构检查漏检代码语法错误和 unknown 重发语义反转；Skill 仅推荐，API/状态文档不直接按编号加载，交接不自动更新。结论是“执行机制可用、文章思想部分落地、不能充当完整产品质量门槛”。证据见[胜任度实测](../tooling/agent-quality/FITNESS.md)。不为此扩展工具，回到具体获批产品任务接入实际测试。

## 2026-09-14：复审通过后的 Hook 安装

用户复审通过并要求开始，提醒收紧工具投入、推进产品。已获写入授权，将五个运行模块安装到个人工具目录，并注册五个全局 Hook；没有旧 hooks.json 被覆盖，没有授予信任。

重跑 31 测试全部通过，行 100% / 分支 93.54%；安装目录下事件回放覆盖上下文、变化、失败两轮/停止、修复、恢复与未登记目录，均通过。Codex v0.153.4 实际显示五个新 Hook 待信任。已退出检查会话，没有替用户确认。

当前只差用户在启动提示或交互 `/hooks` 中确认信任，宿主真实执行仍 not_run。详细路径、证据和已知 CLI 注意事项见[安装记录](../tooling/agent-quality/INSTALLATION.md)。不再扩展第一版，不把工具授权当产品 DEC 批准。

## 2026-09-14：Agent Quality V1 工具实施与待信任审查

用户另外授权“实施第一版，先审核，用户再复审判断信任”。实现的是开发协作工具，不是产品代码；全部产品 DEC/T/AC 状态未变。

- 新增 `tooling/agent-quality/` 通用离线 Node 工具、根 `agent-quality.json` 项目数据配置、待安装的全局配置候选及任务交接。
- 支持上下文/现有 Skill 推荐、文件摘要追踪、压缩/恢复机器状态、Stop 内置检查与最多两轮自动续跑。不执行任意项目命令，不联网，不安装 Skills。
- 独立只读审查发现退出协议、UTF-8、任务图引用及交接截断 4 个问题；均先复现再修复。另修正自查的过期证据、追踪文档摘要遗漏和无效 Hook 字段。
- 完整测试 31 passed；行覆盖率 100%、分支 93.54%，分别满足 80% 门槛。本项目配置 JSON 与追踪结构两项检查通过。
- 子进程管道在沙箱内 EPERM，经批准在沙箱外运行本地测试；没有运行真实 Codex 会话/产品测试/构建/供应商联调。没有安装或信任 Hook，没有修改全局配置，没有 Git 提交。
- 复审入口：[审查报告](../tooling/agent-quality/REVIEW.md)。下一步由用户审阅，再决定正式安装位置和信任；真实宿主触发仍 not_run。

## 2026-09-14：0.3.0-draft 矛盾修正与逐条推演

用户请求：修正上轮审查矛盾，再逐条推演流程。本轮仅授权文档工作，技术/产品/上线决定仍 pending，产品实现仍 not_started。

### 修订过程

1. 重读当前规则、PRD、流程、状态、模型、API、事件、验收、任务和追踪矩阵，确认前次八类问题仍存在。
2. 修改前执行只读 Node 定向断言：发送用途/发起主体、平台身份、下载网关、retry_wait、导入/发布衔接、访客采集/tab、首条对话、订单字段八项均 false，退出码 1。
3. 按数据 -> 状态 -> API -> 流程/PRD -> 验收同步修订；增加明确的 P/M/S 身份、持久 SendIntent、鉴权下载票据、回执早到/未知/限流处理、资源 ID/hash/版本查询、tab/分析身份分离、ensure_conversation 和沙箱订单快照。
4. 新建 `quality/FLOW-WALKTHROUGHS.md`，逐条演算 66 个 Fxx.yy 的输入来源、数据状态、失败路径和 AC；新建 `product/SOURCE-FIELD-DISPOSITIONS.md`，为 66 图的可辨识业务字段/操作逐项记录保留/改造/简化/条件/排除。依前次全部图片审阅记录核对，并非宣称本轮重新逐张打开了全部图片。
5. 推演中补齐必要关联：G 作业/Outbox、MFA 绑定、S ticket 例外、restricted 会话、配置 head CAS、关键词不可变版本、客服关闭关联、公告范围、privacy approval、所有 If-Match 资源可读版本。维持原 22 功能组和 15 工作包，未擅自启用条件功能。

### 已执行核验

- 定向修订回归：相同八项断言均 true，退出码 0；它检查文档中需要的设计定义，不是产品行为测试。
- 追踪/链接/唯一编号/依赖检查：22 功能组、66 需求、66 AC、66 唯一推演行、66 唯一图片字段处理行、68 来源、66 图片、117 本地链接；无缺项、引用错误、代码围栏/尾随空白问题、无任务循环，退出码 0。
- 检查范围为本产品维护的 20 份 Markdown 文档（包括历史文件和根 AGENTS.md）与 traceability.json，未纳入或修改新出现的外部文章 `Claude Code is a Beast – Tips from 6 Months of Hardcore Use.md`。

### 未完成的外部与工程条件

没有产品代码，未运行单元/e2e/数据库/供应商测试、未安装依赖、未启动服务、未发真实消息、未提交 Git。OpenAPI 完整 schema、物理 DDL/迁移、官方渠道签名/回调/能力、公开订阅号码核验、条件互动/供应商合同、真实并发和恢复演练仍属于 DOC03-DOC06 及 DEC。

“修订完成”和“文档推演闭合”不是产品已通过、设计已批准或形式化证明。0.2.0 记录保留下方用于说明当时只做结构检查的历史，不覆盖其结果。

## 2026-09-14：分层规格文档 0.2.0-draft

用户要求：先根据图片与 README 分析全部功能，形成 README、PRD、流程/状态、数据模型、API 契约、验收、任务与 AI 规则，不开始产品开发。

### 已完成的内容工作

- 完整重读两份原始 README、逐图核对附录和旧总体方案相关章节；复查租户、套餐与网络代理统计三张易混淆截图。
- 延续前次全部 66 张图片的逐张审阅记录，未将“本轮复查三图”冒充重新查看全部图片。
- 建立 docs/README.md 与 docs/product/README.md；根 README 原文不变。
- 建立 22 组/66 条细分需求、PRD、12 项待确认决策、架构、12 条流程、13 组状态机、数据字典、22 组业务 API、事件契约、66 条验收及 15 个产品工作包。
- 建立根 AGENTS.md 与 docs/AI-RULES.md，规定证据和候选设计分离、未批准不开发、权限/测试/变更纪律。
- 为旧总体方案和逐图附录补充当前文档入口，并修正“两套独立产品”的过度确定表述；不改变原始证据。
- 新建 traceability.json，记录功能到证据/流程/状态/模型/API/验收/任务的对应关系及任务依赖。

### 校验状态

已执行 Node.js 只读结构校验：解析 traceability.json，核对来源/需求/WF/SM/实体/API/AC/T/DEC 标识，递归检查 Markdown 链接和图像覆盖，检查包含条件依赖的任务图、代码围栏与尾随空白。结果：22 个功能组、66 条需求、66 条验收、12 条流程、13 组状态机、22 组 API、15 个工作包、12 项决策；68/68 来源记录、66/66 图片覆盖；106 个本地链接有效；任务依赖无环；错误 0。

自审修正：原资料关系的过度确定表述、支持访问申请记录、导入 mapping_hash、key 名称、调用中暂缺 outcome、公开订阅号码归属验证门槛、平台审计/配置与租户边界、全局模板素材独立存储、428 前置条件错误、分流链接仅入口证据。结构校验不等于形式化证明全部设计无缺陷，仍需产品及技术评审。

没有执行产品测试、构建、服务器启动、数据库迁移、供应商联调或生产部署。没有安装依赖，没有提交父级 Git 仓库。

### 评审稿限制与下一步

所有产品决策 pending、任务 planned、验收 not_run。API 是 Markdown 设计契约，不是已验证 OpenAPI；完整 schema/外部协议/公开订阅号码归属验证属于 DOC04。物理 DDL/迁移属于 DOC03；具体实现测试代码属于 DOC05。不能因文档初稿存在就认为已达到开发冻结门槛。

先由用户确认产品范围、租户/代理边界与技术方案，再批准相应子系统契约和可执行计划。危险原图流程明确排除，不设计实现。

## 2026-09-16 T01 骨架实施验收

- 交付：Service/（FastAPI 后端 + 全局契约层）、vue/{admin,daili,moban/vuedemo} 三端、packages/{ui,features,api-client}、infra/compose.yml、Makefile、.github/workflows/ci.yml。
- 验证：本地 `make check`（uv sync --locked + pytest 28 passed/96.77% + ruff + mypy、pnpm 三端 lint/typecheck/test/build）与 alembic upgrade head（真实 MySQL 8.4）全链路通过；GitHub Actions backend/frontend 两个 job 第二次运行全绿——Status Success，总时长 1m 14s，仅剩 2 条非阻塞警告：Node.js 20 弃用提示（checkout@v4/setup-node@v4/pnpm/action-setup@v4/setup-uv@v5，见 https://github.com/BiaogeAI002/whatapp/actions）。首次运行失败两处已根因修复：① pnpm 版本双来源冲突（action 显式 version:10 与根 packageManager pnpm@10.29.2 冲突报 ERR_PNPM_BAD_PM_VERSION），改为 packageManager 单源；② CI "install and test" 步骤注入的 DATABASE_URL 经 pydantic-settings 泄漏进测试进程，使 test_production_without_database_url_raises 在 CI 失败（本地无该环境变量未暴露），已移除步骤 env 并显式传参加固测试（本地以带/不带该环境变量双重跑 28 passed 证明）。
- 未验证：真实 provider 能力（DEC04 未批）、任何业务 API（骨架未实现）、生产部署。
- 未决 DEC：DEC01/03/04/05/06/07/08/09/11/12/13 仍 pending；DEC10 品牌/素材许可部分仍 pending。

## 2026-09-21：T02-P1 复查收尾（错误码对齐契约表 / CI 核实入口 / 计划勾选同步）

用户四项决定逐一执行：①通用错误码改代码就 API-CONTRACT §1 表；②建立 CI 结果自动核实通道；③对 Codex 冷却期增量补终审；④计划复选框同步。

- fc2e05e 错误码对齐：骨架小写码（unauthenticated/bad_request/not_found/forbidden/validation_error/conflict/rate_limited/internal）全部改为 §1 表定名（AUTH_REQUIRED/INVALID_REQUEST/RESOURCE_NOT_FOUND/FORBIDDEN/VALIDATION_FAILED/STATE_CONFLICT/RATE_LIMITED/INTERNAL）；405/500 表未定义，METHOD_NOT_ALLOWED/INTERNAL 保留为实现侧码。security.py 通用码单一来源于 app.core.errors；身份业务码（INVALID_CREDENTIALS/MFA_*/CHALLENGE_*）不变。§5 0.4 待评审草案的 AUTH_FAILED 未采纳，待 0.4 评审时与 INVALID_CREDENTIALS 对决。
- ead751e CI 核实入口：`make ci-status`（scripts/ci_status.py）。仓库为私有（匿名 API 404 实测），需 gh auth login 或只读 GITHUB_TOKEN；匿名错误路径实测退出码 2 并提示鉴权。
- 计划 56 个空复选框按终态批量勾选，执行状态节补 2026-09-21 批量同步说明（终态验证口径：本地全量 125 passed/93%，与 GitHub CI 122 passed/94.76% 两种口径并存）。
- 验证：`uv run ruff check`/`mypy app` 通过；`REQUIRE_MYSQL_TESTS=1` 全量 pytest **125 passed**（wa_local_test schema）。
- 未验证：GitHub Actions 当次 run 结果（本机无凭据，gh 未安装）——ACCEPTANCE 记录的 122 passed 仍待 `make ci-status` 或用户贴 Actions 页面证据核实。
- 下一步：Codex 增量（mfa_secrets/结构重组/rev3 迁移）终审进行中；随后 T02-P2 计划。

## 2026-09-22：Codex 冷却期增量终审完成（双 APPROVED）

按用户决定③补两路终审：安全审由独立评审 agent 完成；质量审 agent 两次死于 429（sonnet 5h 限额，21:21 重置），按预案转为主线本人逐行评审。

- **安全审 APPROVED**：红线七项（明文落库/旁路/挑战重放/跨租户/枚举/CSRF/CI 凭据）全部未命中，逐条有文件:行号依据。
- **质量审 APPROVED**（本人执行）：`alembic check` 在真实 MySQL 8.4 上对 19 表零漂移；rev3（4f3a2c91d6e8）升级前数据预检全部先于首个 DDL、降级对称且带 INT 溢出/长度护栏、组织单根唯一约束经计算列 root_key+NULL 语义正确实现；服务层挑战消费/失败计数/绑定 CAS 均为原子 UPDATE+rowcount 判定，MFA 消费与会话签发同事务（SM01）；`_session_id` 内部键在 api 两侧分支 pop 后才返回，无泄漏；coverage 门禁（line/branch 各≥80）真实生效。
- **遗留清单**（待用户排期，未擅自开工）：MEDIUM-1 `/auth/login` 口令侧无失败锁定/限速（仅 MFA 挑战有 5 次锁；建议不等 DEC13 先落最小节流）；LOW×7：租户存在性时序侧信道、TLS 代理 Origin scheme 部署约定、非 ASCII CSRF 头 500、Cookie 无 `__Host-` 前缀、密钥轮换坏信封整批回滚卡死、过期挑战行无清理、read_session 每请求两次 UPDATE 写放大。
- 结论：T02-P1（含 Codex 四提交 6c43c78/58facea/1324d31/817cdbe 与 fc2e05e 错误码对齐）评审闭环，可进入 T02-P2 计划。

## 2026-09-23：T02-P2 收尾交接（Task 6 验收矩阵 + 文档同步）

- **本次 F/T**：T02-P2 全部 6 任务（计划 `superpowers/plans/2026-09-22-t02-p2-platform-identity.md`）——T1-T5 已由前序实现者完成并经两级评审整改；本次完成 Task 6：AC01.01（P 子范围）/AC01.02（平台挑战隔离）验收矩阵 + 全量门禁 + CI 核实 + 文档同步 + 计划勾选。
- **变更文件**：新增 `Service/tests/integration/identity/test_platform_acceptance.py`（2 用例：空租户 P 全闭环、audience 双向隔离）；更新 `docs/quality/ACCEPTANCE.md`（新增 T02-P2 运行记录）、`docs/delivery/TASKS.md`（T02 P2 done、DOC05 注记 P2 计划已执行）、`docs/WORK-LOG.md`（本条）、本计划（49 个复选框按终态勾选 + 文末执行记录）。
- **验证命令与结果（均实际执行并检查输出）**：
  - `DATABASE_URL=.../wa_t02_p2_task6_test REQUIRE_MYSQL_TESTS=1 uv run pytest -q --cov-report=json:coverage.json` → **166 passed**；
  - `uv run python scripts/check_coverage.py coverage.json` → coverage gate passed: **line=95.95% branch=86.59%**（门槛各 80）；
  - `uv run ruff check app tests scripts` → All checks passed；`uv run mypy app` → Success: no issues found in 33 source files；`uv run alembic check` → No new upgrade operations detected（单 head `9a5b6d3019aa` 零漂移）。
- **CI（推本功能分支 `feat/t02-p2-platform-identity`，SHA d12a861，计划原写 push main，按指示改为推功能分支、合并由用户决定）**：[run 35835149584](https://github.com/BiaogeAI002/whatapp/actions/runs/35835149584) conclusion=**success**（backend+frontend 双 job）。backend 日志实录：migration roundtrip（up→down→up）、`166 passed, 2 warnings in 57.75s`、`coverage gate passed: line=95.95% branch=86.59%`、ruff/mypy 干净、health/version smoke 通过；frontend：pnpm lint/typecheck/test/build 全绿。
- **提交链（T02-P2，计划提交 271c8dd 之后）**：c66e3b9（T1）→ 8a842af（T1 评审建议）→ a251fb3（T2 节流）→ bfc905c（T3 audience/平台认证）→ 0a2e0d7（T3 评审整改）→ d40ee52（T4 bootstrap）→ e6ccc6c（T4 评审整改）→ 562d67c（T5 路由+契约工件）→ 65795d3（T5 评审整改 MEDIUM-1 幽灵 200）→ 60892ca（T5 契约对齐三项）→ d12a861（T6 验收矩阵）→ 本提交（文档同步）。
- **未验证的外部能力**：真实上游提供商（WAHA/Evolution/Baileys，DEC04/DEC12 未核实）；生产部署；反代 `__Host-` Cookie 前缀与 Origin scheme 部署约定（ARCHITECTURE §6 上线门槛，未实施）。
- **未决 DEC**：DEC05（保留期——过期挑战行清理、auth_failure_counters 清理策略均挂此项）、DEC13（CAPTCHA，登录入口收 captcha 字段一律 400 拒绝）、DEC04/DEC07/DEC08/DEC09/DEC12 pending（不在 P2 范围）；DEC11 会话时长 24h 仍为冻结前候选。
- **遗留清单（P2 收尾登记，待用户排期，未擅自开工）**：
  - MFA 跨挑战节流缺口：持密码者可“登录换挑战”循环猜 TOTP（每挑战 5 次上限但跨挑战无节流）——后续任务给挑战发放按 identity 节流（可复用 auth_failure_counters 加 scope）；
  - auth_failure_counters 无保留期清理，匿名探测可无限插行——挂 DEC05 保留期一并定清理策略；
  - 残余 LOW：`_envelope/_set_cookie` 双份可抽共享；非节流路由的 429 声明可收窄；PlatformSessionView 字段丢 format 注解（与 SessionView 同款既有做法）；
  - P1 终审遗留未修（MEDIUM-1、LOW-1/3/5 已由 P2 Task 1/2 清偿）：LOW-2/LOW-4 已落 ARCHITECTURE §6（待上线实施）、LOW-6 过期挑战行清理挂 DEC05、login_tenant 成员命中路径 3 vs 4 条查询的残余不对称（已注释说明被 argon2 时序主导）。
- **下一步**：T02-P3（组织/角色/成员管理）计划编写与批准；功能分支合并回 main 由用户决定。

## 2026-09-23：T02-P3 收尾交接（Task 7 验收矩阵 + 25 条记账 + 文档同步）

- **本次 F/T**：T02-P3 全部 7 任务（计划 `superpowers/plans/2026-09-23-t02-p3-org-members-roles.md`）——T1-T6 已由并行实现者完成并经 spec/quality 两级评审（整改批：1a0ebc2/28ddfa8 rev5 修正、474ae69 组织字段收窄、4aab5e8+bf1d406 SM02 修正与装配钉子、1c83293 邀请收紧、81ea91a HIGH-1 自提权链必修）；本次完成 Task 7：AC02/AC03 验收矩阵 + 25 条评审记账落盘 + 全量门禁 + CI 核实 + 文档同步 + 计划勾选。对应 F02/F03（M 面组织·成员·角色·菜单·资源授权全量）+ P 面租户元数据/域名验证意图 + `GET /jobs/{id}` 作业读取面。
- **变更文件**：
  - 新增 `Service/tests/integration/identity/test_org_acceptance.py`（9 用例：AC02.01 租户/域名唯一与意图 ×2、AC02.02 组织树/邀请流程 ×3、AC03.01 天花板/自提权 ×2、AC03.02 O9 ×1、P CRUD/M-P 互斥 ×1）；
  - 25 条记账的规格修正（与验收测试同批 7016141）：`docs/api/API-CONTRACT.md`（§1 游标绑定口径、§API02 六字段+admin_email/plan_id 红字+disable 例外+邀请 TTL 备忘）、`docs/api/OPENAPI-31.json`（8 个列表 GET 补 limit/cursor、POST /organizations 补 404、Job.resource/result_resource.url 改可空、CreateTenantRequest 红字、PatchTenantRequest 描述六字段、POST /tenants namespace head 标拟建）、`docs/architecture/DATA-MODEL-SPEC.md`+`DATA-MODEL.md`（attempt 三方口径、resource_grants 索引措辞）、`docs/quality/FLOW-WALKTHROUGHS.md`（F03.01 补"或角色停用"）、`Service/app/modules/identity/README.md`（表数 20→22）、`Service/tests/README.md`（工厂清单补两工厂）、`Service/app/modules/identity/models.py`（attempt 注释）；
  - 本批文档同步：`docs/quality/ACCEPTANCE.md`（T02-P3 运行记录）、`docs/delivery/TASKS.md`（T02 行 P3 done、DOC05 注记 P3 计划已执行）、`docs/WORK-LOG.md`（本条）、本计划（34 个复选框按终态勾选 + Step 4 的 25 条记账逐条打钩留痕 + 文末执行记录）。
- **验证命令与结果（均实际执行并检查输出）**：
  - `cd Service && DATABASE_URL='mysql+pymysql://root:root@127.0.0.1:3306/wa_t02_p3_task7_test' REQUIRE_MYSQL_TESTS=1 uv run pytest -q --cov-report=json:coverage.json` → **321 passed**（71.59s）；
  - `uv run python scripts/check_coverage.py coverage.json` → coverage gate passed: **line=96.78% branch=89.63%**（门槛各 80.00%）；
  - `uv run ruff check app tests scripts` → All checks passed；`uv run mypy app` → Success: no issues found in 40 source files；`uv run alembic check`（同 DATABASE_URL）→ No new upgrade operations detected（单 head `e8c94ded1db7` 零漂移）；
  - 契约工件双跑幂等：`uv run python scripts/export_openapi.py` 连跑两次 + `pnpm --filter @wa/api-client run generate` → `git diff --exit-code Service/contracts/openapi.lock.json packages/api-client/src/generated` 退出码 0；
  - `node tooling/agent-quality/src/cli.mjs check --registry tooling/agent-quality/deployment/projects.candidate.json --cwd .` → passed（规格文档改后与计划勾选后各跑一次）。
- **CI（推功能分支 `feat/t02-p3-org-members-roles`，验收测试先行推送 SHA 7016141 以便 CI 覆盖，合并回 main 由用户决定）**：[run 35882747148](https://github.com/BiaogeAI002/whatapp/actions/runs/35882747148) conclusion=**success**（backend+frontend 双 job）。backend 日志实录：migration roundtrip（baseline→…→rev5 `e8c94ded1db7` up→down→up）、`321 passed, 2 warnings in 196.16s`、`coverage gate passed: line=96.78% branch=89.63%`、ruff `All checks passed!`、mypy `Success: no issues found in 40 source files`、health/version smoke 200；frontend job success（pnpm lint/typecheck/test/build 全绿）。本地与 CI 同为 321 passed / line 96.78% / branch 89.63%。
- **提交链（T02-P3，计划落盘 29351e9 之后）**：5a8f9a4（T1 rev5）→ 1a0ebc2 → 28ddfa8（T1 评审整改）→ 7d5d4ca（T2 组织树）→ 474ae69（T2 评审整改）→ 9cc78f5（T3 成员/SM02）→ 4aab5e8 → f30415e → bf1d406（T3 修正+计划记账+钉子）→ ff57427（T4 邀请+契约补口）→ 1c83293（T4 评审整改）→ aeae765（T5 角色/授权）→ 81ea91a（HIGH-1 自提权链必修补丁）→ 0bfd70b（T6 P 面租户/域名意图）→ 7016141（T7 验收矩阵+25 条规格修正）→ 本提交（文档同步）。
- **未验证的外部能力**：真实上游提供商（WAHA/Evolution/Baileys，DEC04/DEC12 未核实）；域名真实 DNS TXT 核验（verify 只落 pending 意图行、核验 worker 拟建，DEC04/DEC07 边界外）；邀请邮件/短信通知外发（job_runs 只记作业不外发，DEC07）；生产部署。
- **未决 DEC**：DEC05（保留期——邀请过期行与 job_runs 挂起行的清理策略挂此项）、DEC07（通知外发）、DEC09（套餐/plan_id 列与语义）仍 pending；**item 20 处置三选一待用户裁决**（CreateTenant 的 admin_email/plan_id 不持久化：①响应字段明示未持久化 / ②API-CONTRACT+OPENAPI 红字标注（现行为临时声明）/ ③rev6 加列落库）；DEC04 关联域名真实核验与 item 23 DNS 目标值格式冻结。
- **遗留清单（P3 收尾登记，待用户排期，未擅自开工）**：
  - P4（S 支持访问面：support_access_* 三表与 `/support-*` 路由）、P5（密码重置/切换租户/会话列表）待各自计划批准；
  - 邀请通知外发缺口挂 DEC07；域名真实核验与 DNS 目标值格式（item 23）挂 DEC04/DEC07；
  - 幂等双缺口（item 15：机读声明缺失 + 端点强制缺失——含 POST /tenants、domains create/verify 重复插入风险最高）与 item 24（域名 Location 指向未定义单资源 GET、重复 verify 叠 pending 行）随 T05 幂等基建一并收口；
  - 备忘 LOW/取舍：item 8 并发双节点互指移动 TOCTOU（后续可加租户级锁）、item 9 contact_phone 未入白名单待 DEC 加密方案、item 10 成员 organization_id 变更不递增 authz_version 待组织继承授权面复核、item 11 防御分支对称补测随后续、item 12 游标 Protocol KISS 可接受、item 19/25 代码长度/索引/时区复验/initiator_type 折中等 LOW；
  - AC02.03（停用/到期后队列停发）、AC03.02 完整（套餐禁用交集、父子消息授权）、AC03.03（S 面）仍 not_run——消息/套餐/S 面属 T04/T11/P4-P5。
- **下一步**：P4/P5 分计划编写与批准；功能分支合并回 main 由用户决定。

- **item 20 裁决（2026-09-23）**：用户选定②——维持文档红字声明（CreateTenant 的 admin_email/plan_id 接受但不持久化）；后续如需真落库走 rev6+DEC 口径。

## 2026-09-23：T02-P4 收尾交接（Task 5 验收矩阵 + 13 条记账 + 文档同步）

- **本次 F/T**：T02-P4 全部 5 任务（计划 `superpowers/plans/2026-09-23-t02-p4-support-access.md`）——T1-T4 已由并行实现者完成并经 spec/quality 两级评审整改；本次完成 Task 5：AC03.03 S 面验收矩阵（6 用例）+ 13 条评审记账逐条落盘 + 全量门禁 + CI 核实 + 文档同步 + 计划勾选。对应 F03.03（P 申请 → M 审批限时 grant → P 换独立 S 只读会话 → S 注册表白名单只读 → 退出/撤销失效）。
- **变更文件**：
  - 新增 `Service/tests/integration/identity/test_support_acceptance.py`（AC03.03 S 面 6 用例：全链路、grant 撤销/过期/P 会话失效杀 S 读、自批 403+越子集 422、未注册动作双层+S 写拒绝、M/P/S 三 Cookie 3×3 矩阵、他人 grant 借换 403）；
  - 13 条记账的规格/代码修正（与验收测试同批 5c8a791）：`docs/api/OPENAPI-31.json`（两条支持列表 GET 补 limit/cursor 声明）、`docs/api/API-CONTRACT.md`（§1 补 approve 201 只回 Location 无 ETag 创建面例外记账）、`Service/tests/integration/identity/support_fixtures.py`（新建——三文件重复 `_p_login`/`_m_login`/`_seed_platform_role` 收敛，记账 13b）、`test_support_registry.py`（`/support/organizations` 独立 M/P Cookie 401 audience 用例，记账 13a）、`test_support_access.py`/`test_support_sessions.py`（改用共享夹具，4 元组解包）；
  - 本批文档同步：`docs/quality/ACCEPTANCE.md`（T02-P4 运行记录）、`docs/delivery/TASKS.md`（T02 行 P4 done、DOC05 注记 P4 计划已执行）、`docs/WORK-LOG.md`（本条）、本计划（24 个步骤复选框 + 13 条记账按终态逐条打钩留痕 + 文末执行记录）、`Service/app/modules/identity/README.md`（表数 22→25、S 面已实施、补 support 文件行）、`Service/tests/README.md`（工厂清单补 make_support_request/make_support_grant、TRUNCATE 20→25）、`Service/tests/integration/README.md`（TRUNCATE 20→25、文件清单补 support 测试行）。
- **验证命令与结果（均实际执行并检查输出）**：
  - `cd Service && DATABASE_URL='mysql+pymysql://root:root@127.0.0.1:3306/wa_t02_p4_task5_test' REQUIRE_MYSQL_TESTS=1 uv run pytest -q --cov-report=json:coverage.json` → **383 passed**（123.56s）；
  - `uv run python scripts/check_coverage.py coverage.json` → coverage gate passed: **line=97.24% branch=91.12%**（门槛各 80.00%）；
  - `uv run ruff check app tests scripts` → All checks passed；`uv run mypy app` → Success: no issues found in 44 source files；`uv run alembic check`（同 DATABASE_URL，head `9aa6e72e7174`）→ No new upgrade operations detected；
  - 契约工件双跑幂等：`uv run python scripts/export_openapi.py` 连跑两次 + `pnpm --filter @wa/api-client run generate` → `git diff --exit-code Service/contracts/openapi.lock.json packages/api-client/src/generated` 退出码 0；
  - `node tooling/agent-quality/src/cli.mjs check --registry tooling/agent-quality/deployment/projects.candidate.json --cwd .` → passed（规格文档改后执行）。
- **CI（推功能分支 `feat/t02-p4-support-access`，验收测试先行推送 SHA 5c8a791 供 CI 覆盖后写入本证据，合并回 main 由用户决定）**：[run 35967428891](https://github.com/BiaogeAI002/whatapp/actions/runs/35967428891) conclusion=**success**（backend+frontend 双 job）。backend 日志实录：ruff `All checks passed!`、mypy `44 source files`、migration roundtrip 至 rev6 `9aa6e72e7174`、`383 passed, 2 warnings in 227.33s`、`coverage gate passed: line=97.24% branch=91.12%`、health/version smoke 200；frontend job success（pnpm lint/typecheck/test/build 全绿：features 1 + api-client 5 + ui 1 + admin 2 + daili 2 + vuedemo 2 用例通过）。本地与 CI 同为 383 passed / line 97.24% / branch 91.12%。
- **提交链（T02-P4，计划落盘 4d16dca 之后）**：4c26fec（T1 rev6）→ 5d1e26f（T1 评审整改：三表租户 FK+复合外键）→ f62b980（计划 grant_id 代码块勘误）→ 5774b02（FK 负例回归+形状断言）→ ac152b5（T2 申请/审批 L6）→ 02d55ba（P 门改挂 platform.support.request）→ a83b1ed（计划两处勘误：自然人自批、P 门）→ ae0f049（scope 两列 object 注解）→ 199a98c（T3 换会话/退出）→ 578550e（换会话 201 补 Location）→ 6b6b13b（签发主体同一性：必须是被批准人本人）→ 4d212ec（T4 注册表白名单）→ 354b0a5（API03 补 S 只读两路径，契约两文档同改）→ 5c8a791（Task 5 验收矩阵+13 条记账）→ 本提交（文档同步）。
- **未验证的外部能力**：download/socket ticket 票证本体（API20/21，T12 拟建——注册表仅留注释位）；S 面 WebSocket（EVENTS/T12）；grant 到期定时清理 worker（超期由读取/换会话惰性失效，定时回收挂 DEC05）；真实上游提供商（WAHA/Evolution/Baileys，DEC04/DEC12 未核实）；生产部署。
- **未决 DEC**：DEC05（保留期——grant/support_sessions 过期行清理策略挂此项）、DEC11（S 会话 TTL=2h 与 M/P 24h 均为冻结前候选值）、DEC04/DEC07/DEC08/DEC09/DEC12 pending（不在 P4 范围）、DEC13（CAPTCHA）。
- **遗留清单（P4 收尾登记，待用户排期，未擅自开工）**：
  - **L6 audit 腿挂起（记账 2）**：DMS L6 要求"创建 grant+改 decision+记 audit 同事务"，但 `audit_logs`/`platform_audit_logs` 两表尚未建模（T12 域）——批准当前为无审计腿的两步同事务；audit 表落地时在 `approve_request` 同事务补写。关联项：`docs/delivery/LOGGING-GAP-REPORT.md`（main c9b46c2 已落盘、本分支基点 4d16dca 未含，合并后生效）缺口 #5「审计日志零实现」明确点名本挂起与 CODE-FLOWS 五处"同事务审计"，其 §4 建议排期第 2 条即解锁本腿；
  - **备忘记档（记账 4-12，均不改行为）**：4 `_scope_violations` 无递归深度上限（持 support.approve 的特权身份可投极深嵌套 JSON 触发 RecursionError→500，量级小未加限，后续可加深度上限或 pydantic 校验层收口）；5 FOR UPDATE 阻塞语义为间接断言（第二连接在批准开锁前改写、批准读到最新态→409 且零覆盖，串行等价验证而非真并发压测）；6 P 本人列表缺 `(tenant_id, support_user_id)` 索引（当前量级无实感，慢查询浮现时补）；7 S 会话签发侧 grant 检查到 commit 间无 FOR UPDATE（并发撤销可致失效 grant 短暂落库；读侧逐请求重验即杀 + 主体字段不可变已缓解，收紧挂后续 issue 内 grant 行 FOR UPDATE）；8 并发改写 CAS 为串行模拟断言（rowcount≠1 腿经直调达成，用例注释已披露）——并入 5 旁注；9 lock 创建面 201 `headers` 不含 Set-Cookie 而 OPENAPI-31 声明之（运行时 `set_cookie` 非 response model 声明面，应用级既有形态，非契约漂移）；10 跨页顺序断言依赖工厂微秒时间戳严格递增（同微秒并列回落 uuid 排序，理论可 flake、概率极低）；11 注册表闭合测试钉 (path,method) 集合与全 GET、不钉 handler↔action 绑定（新增路由沿用"逐路径响应形状断言"惯例，现有两路径键集已钉）；12 `member_ids` 值非 list 时回落 `organization_ids` 过滤（结果仍 ⊆ 显式批准范围无越权，仅字面语义边缘，key 语义冻结待 DEC）；
  - S 会话签发/读侧逐请求重验三重绑定已实现并测；跨租户批量支持、消息/文件读取面（`messages.read` 等）属 T04+ 域未实现（注册表无条目即 403）；AC03.03 下载面 not_run（T12）。
- **下一步**：T02-P5 分计划编写与批准；功能分支合并回 main 由用户决定。

## 2026-09-24：T02-P5 收尾交接（Task 4 验收矩阵 + 15 条记账 + T02 全相位收官）

- **本次 F/T**：T02-P5 全部 4 任务（计划 `superpowers/plans/2026-09-24-t02-p5-account-operations.md`）——T1-T3 已由并行实现者完成并经 spec/quality 两级评审整改；本次完成 Task 4：AC01.01（password reset/switch-tenant/sessions 三子范围）验收矩阵 + 记账 2 最小节流裁决实现 + 15 条评审记账落盘 + 全量门禁 + CI 核实 + 文档同步 + T02 全相位收官。对应 F01（密码重置 O 面防枚举 + L3 + 改密吊销全会话、切换租户换上下文、会话列表与撤销本人/授权管理员）。
- **变更文件**：
  - 新增 `Service/tests/integration/identity/test_p5_acceptance.py`（4 用例：reset 跨租户 M+P 吊销 + S 连带惰性 expired + L3 分型；switch 五分支 canonical/archived/换上下文/restricted 降级与 HIGH-1 回归 ×2；sessions 列表白名单 + 撤销五态含 item 14 分型）；
  - 记账 2 实现（bc7df14）：`Service/app/modules/identity/services/password_reset.py`（request_reset 挂 throttle，scope=password_reset 恒计数防枚举 oracle）+ `test_password_reset.py`（节流用例 + 注释同步）；`support_fixtures.py` p_login 增加 user/secret 复用参数（缺省行为不变）；`session_admin.py` revoke_session docstring 补评审 checklist 注（记账 13）；
  - 15 条记账的规格修正（与文档同步同批）：`docs/api/API-CONTRACT.md`（§API01 password-resets 行 429 节流口径 + switch-tenant 行旧 CSRF 失效注记[记账 8] + §1 机读工件口径记账①②③[记账 7/10/15]）、`docs/api/OPENAPI-31.json`（SwitchTenantRequest/LoginRequest 四字段补 minLength=1[记账 6]）、`docs/product/DECISIONS.md`（DEC05 候选列登记 auth_sessions 终态清理与 sessions page 语义[记账 11]）、`docs/quality/FLOW-WALKTHROUGHS.md`（F01.02 失败列补 429 口径、验收列转 password reset CI pass）、`docs/architecture/DATA-MODEL.md`（补 auth_failure_counters 行——P4 起被 F01.models 引用但漏登记的既有缺陷，agent-quality traceability 检查 worktree 内容由此全绿）；
  - 本批文档同步：`docs/quality/ACCEPTANCE.md`（T02-P5 运行记录，password reset/sessions 两项 not_run→pass）、`docs/delivery/TASKS.md`（T02 行改整体 done P1-P5、DOC05 注记 P5 计划已执行、§6 阶段注记更新）、`docs/traceability.json` + `CLAUDE.md`（状态 token 同步 `t02_identity_p1_p5_done`，两处同值）、`Service/tests/integration/README.md`（补 P5 四测试文件行）、本计划（20 个步骤复选框 + 15 条记账逐条打钩带落点 + 文末执行记录）。
- **验证命令与结果（均实际执行并检查输出）**：
  - `cd Service && DATABASE_URL='mysql+pymysql://root:root@127.0.0.1:3306/wa_t02_p5_test' REQUIRE_MYSQL_TESTS=1 uv run pytest -q --cov-report=json:coverage.json` → **419 passed**（143.03s）；
  - `uv run python scripts/check_coverage.py coverage.json` → coverage gate passed: **line=97.40% branch=91.71%**（门槛各 80.00%）；
  - `uv run ruff check app tests scripts` → All checks passed！`uv run mypy app` → Success: no issues found in 46 source files；`uv run alembic check`（同 DATABASE_URL，head `9aa6e72e7174`）→ No new upgrade operations detected；
  - 契约工件双跑幂等：`uv run python scripts/export_openapi.py` 连跑两次 + `pnpm --filter @wa/api-client run generate` → `git diff --exit-code Service/contracts/openapi.lock.json packages/api-client/src/generated` 退出码 0；
  - `node tooling/agent-quality/src/cli.mjs check --registry ... --cwd .` → product-traceability **failed**：注册白名单根指向 main 检出，该处自 P4 提交 4bdd641 起既有缺陷（traceability F01.models 引用 `auth_failure_counters` 但 DATA-MODEL.md 无该行）——本分支已补行，以 tooling 自身 `runChecks` 对 worktree 内容复跑 config-json + product-traceability **双 passed**；main 合并本批后注册 CLI 即绿（已复审白名单不含 worktree 根，本步未改注册表）。
- **CI（推功能分支 `feat/t02-p5-account-operations`，验收测试先行推送 SHA 5c6c5b2 供 CI 覆盖后写入本证据，合并回 main 由用户决定）**：[run 35998049328](https://github.com/BiaogeAI002/whatapp/actions/runs/35998049328) conclusion=**success**（backend+frontend 双 job）。backend 日志实录：migration roundtrip（up→down→up 至 rev6 `9aa6e72e7174`）、`419 passed, 2 warnings in 201.15s`、`coverage gate passed: line=97.40% branch=91.71%`、ruff/mypy 干净、health/version smoke 200；frontend job success（pnpm lint/typecheck/test/build 全绿）。本地与 CI 同为 419 passed / line 97.40% / branch 91.71%。
- **提交链（T02-P5，计划落盘 bfa0602 之后）**：5720c11（T1 密码重置）→ dd34c4a（T1 评审整改）→ 72902d0（计划记账 5 条）→ 9292d52（T2 切租户）→ 5b478fe → 1bc7b8b（T2 评审整改）→ 4274a58（T3 会话列表与撤销）→ bc7df14（记账 2 裁决：O 面最小节流）→ 5c6c5b2（Task 4 验收矩阵）→ 本提交（文档同步 + 15 条记账落盘）。
- **15 条记账落点清单**：1 兄弟令牌不失活→本条遗留第 1 项（挂 DEC11/DEC05 冻结）；2 reset 节流→**本步裁决补最小节流并实现**（bc7df14，不挂 DEC13）；3 TTL 1 秒下界 flake→本条备忘第 3 项；4 时序侧信道→本条备忘第 4 项（挂 DEC11/DEC05）；5 initiator=system→本条备忘第 5 项（dd34c4a 已修，注明）；6 minLength 分歧→OPENAPI-31 四字段补 minLength=1；7 operationId 命名→API-CONTRACT §1 口径记账①；8 旧 CSRF 失效→API-CONTRACT §API01 switch 行注记；9 **MFA step-up 三选一→本条未决 DEC 显著登记，原样挂起待用户裁决，未实现**；10 共享响应集分歧→§1 口径记账②；11 page 语义/终态清理→DEC05 候选列登记（挂 DEC05）；12 同租户 403/404 残余侧信道→本条备忘第 12 项（信息级）；13 权限闭包绕过面→session_admin docstring 评审 checklist 注 + 本条遗留；14 撤己当前重复 DELETE 分型断言→test_p5_acceptance.py 显式断言；15 lock format/enum 保真→§1 口径记账③（并入 7/10 族）。
- **未验证的外部能力**：真实上游提供商（WAHA/Evolution/Baileys，DEC04/DEC12 未核实）；重置通知外发（job_runs 只记账不投递，DEC07，LOGGING-GAP-REPORT #8）；生产部署；反代 `__Host-` Cookie 前缀与 Origin scheme 部署约定（ARCHITECTURE §6 上线门槛，未实施）。
- **未决 DEC**：DEC05（保留期——auth_challenges 行清理、auth_failure_counters 行清理、**auth_sessions 终态行清理与 GET /auth/sessions page 语义（记账 11 新登记）**）、DEC07（通知外发）、DEC11（**子项：切换进管理员上下文无 MFA step-up 三选一待用户裁决[记账 9]**；reset TTL=30min、switch 撤旧会话、兄弟令牌并存[记账 1]、时序侧信道缓解[记账 4]均为冻结前候选）、DEC04/DEC08/DEC09/DEC12 pending、DEC13（CAPTCHA——记账 2 本步**未**挂靠，已按先例直接实现节流）。
- **遗留清单（P5 收尾登记，待用户排期，未擅自开工）**：
  - **item 9 DEC11 子项三选一待用户裁决**：非管理员会话可经 switch 取得管理员 membership 而未过 MFA——① 维持现状记风险 / ② switch 至管理员 membership 要求 MFA step-up（另立任务）/ ③ 拒绝 switch 进管理员 membership；未实现任何一项；
  - 兄弟令牌不失活（多个 30 分钟令牌并存）随 DEC11/DEC05 冻结裁决；MFA 改绑/lost-MFA 恢复另立任务（审计后运维流程）；
  - operationId 全库改名 + lock format/enum 保真补齐（§1 口径记账①③，独立小改，须同批重生成 TS）；AUTH_ERROR_RESPONSES 按路径收窄与否随该族一并（§1 记账②）；
  - 备忘记账：3 TTL 断言 1 秒下界理论 flake（CI 实际抖动再收窄）；4 命中/未命中毫秒级时序侧信道（计划架构固有，DEC11/DEC05 冻结时裁决缓解）；5 通知作业 initiator=system 口径已修（dd34c4a）；12 同租户无码者对他人会话 403 vs 不存在 404 残余侧信道（UUID 空间不可枚举，信息级）；
  - AC01.03（未配置渠道登录）、AC02.03 停用/到期后队列停发、套餐禁用交集仍 not_run——分属 DEC07/T04/T11；AC03.03 下载面属 T12。
- **下一步**：T02 全相位收官（P1-P5 done）；T03+ 业务域待 DEC04；功能分支合并回 main 由用户决定。

- **DEC11 子项裁决（2026-09-26）**：用户选定②——switch-tenant 切换至管理员 membership 时要求 **MFA step-up**（需会话 MFA 标记 + step-up 流程，另立小任务实施）；①维持现状与③禁止切入管理员均未采纳。step-up 任务计划落盘 `superpowers/plans/2026-09-26-t02-p5b-mfa-step-up.md`。

## 2026-09-27：T02-P5b 收官交接（Task 2 验收矩阵 + 六项文档清单 + 全量门禁 + CI 核实）

- **本次 F/T**：T02-P5b 全部 2 任务（计划 `superpowers/plans/2026-09-26-t02-p5b-mfa-step-up.md`）——Task 1（rev7 列 + 登录/切换标记赋值 + `POST /auth/mfa/step-up` + switch 管理员闸）已由实现者完成（13d2913，含 17 用例）；本次完成 Task 2：DEC11 ② 验收矩阵（6 用例）+ Step 4 六项文档清单逐条落盘 + 全量门禁 + CI 核实 + 文档同步 + 计划勾选。对应 F01（API01：step-up 端点与 switch-tenant 管理员目标闸）。
- **变更文件**：
  - 新增 `Service/tests/integration/identity/test_mfa_step_up_acceptance.py`（6 用例：主链"闸 403 → step-up → 切管理员继承标记"、非管理员目标旁路、管理员直登免验、节流 429+Retry-After、无绑定 403 指路且不耗预算、L5 同账号跨会话共享节流预算；常量收敛至 Task 1 单源 a43ec84）；`Service/tests/conftest.py` 注释 rev6→rev7；
  - 六项清单的规格同步：`docs/architecture/DATA-MODEL.md` + `DATA-MODEL-SPEC.md`（auth_sessions 字段行补 `mfa_verified`）、`docs/quality/FLOW-WALKTHROUGHS.md`（F01.01 四列补 switch/step-up 链与闸口径、F01.02 失败列补"无绑定指路回 enrollment 路径"边界）、`docs/api/API-CONTRACT.md`（step-up 行补 503 SERVICE_UNAVAILABLE）、`docs/delivery/TASKS.md`（DOC05 登记 P5b 计划执行、T02 行覆盖/验收出口补 P5b）、`Service/tests/integration/README.md`（补两测试文件行）；
  - 本批文档同步：`docs/quality/ACCEPTANCE.md`（T02-P5b 运行记录 + 概述两段补 P5b）、`docs/WORK-LOG.md`（本条：SessionView 待议 + 拆分备忘登记）、本计划（16 个复选框按终态勾选 + Step 4 六项逐条打钩带落点 + 文末执行记录）。T02 状态 token 不动（`t02_identity_p1_p5_done`）。
- **验证命令与结果（均实际执行并检查输出）**：
  - `cd Service && DATABASE_URL='mysql+pymysql://root:root@127.0.0.1:3306/wa_t02_p5b_test' REQUIRE_MYSQL_TESTS=1 uv run pytest -q --cov-report=json:coverage.json` → **442 passed**（231.04s）；
  - `uv run python scripts/check_coverage.py coverage.json` → coverage gate passed: **line=97.44% branch=91.87%**（门槛各 80.00%）；
  - `uv run ruff check app tests scripts` → All checks passed；`uv run mypy app` → Success: no issues found in 46 source files；`uv run alembic check`（同 DATABASE_URL）→ No new upgrade operations detected（单 head `1d2c12068b6a` 零漂移，`alembic current` 同值）；
  - 契约工件双跑幂等：`uv run python scripts/export_openapi.py` 连跑两次 + `pnpm --filter @wa/api-client run generate` → `git diff --exit-code Service/contracts/openapi.lock.json packages/api-client/src/generated` 退出码 0；
  - `node tooling/agent-quality/src/cli.mjs check --registry tooling/agent-quality/deployment/projects.candidate.json --cwd .` → passed（config-json + product-traceability 双 passed，文档改动后执行）。
- **CI（推功能分支 `feat/t02-p5b-mfa-step-up`，验收测试先行推送 SHA 753ea5f 供 CI 覆盖后写入本证据，合并回 main 由用户决定）**：[run 36310989590](https://github.com/BiaogeAI002/whatapp/actions/runs/36310989590) conclusion=**success**（backend+frontend 双 job，head `753ea5fec`）。backend 日志实录：ruff `All checks passed!`、mypy `46 source files`、migration roundtrip（rev7 `1d2c12068b6a` up→down→up）、`442 passed, 2 warnings in 207.05s`、`coverage gate passed: line=97.44% branch=91.87%`、health/version smoke 通过；frontend job success（pnpm lint/typecheck/test/build 全绿：api-client 5 + features 1 + ui 1 + admin 2 + daili 2 + vuedemo 2 用例通过）。本地与 CI 同为 442 passed / line 97.44% / branch 91.87%。
- **提交链（T02-P5b，计划落盘 b1be224 之后）**：13d2913（Task 1 实现：rev7 + 标记赋值 + step-up 端点 + switch 闸 + 17 用例）→ 753ea5f（Task 2 验收矩阵 6 用例 + conftest 注释）→ a43ec84（验收矩阵常量收敛至 Task 1 单源）→ 本提交（文档同步 + 六项清单落盘）。
- **六项清单落点（计划 Task 2 Step 4 逐条）**：① DATA-MODEL 两文档字段行补 `mfa_verified`（DATA-MODEL.md auth_sessions 行 + DATA-MODEL-SPEC.md auth_sessions 段）；② SessionView 待议 → 本条遗留第 1 项；③ 拆分备忘 → 本条遗留第 2 项；④ FLOW-WALKTHROUGHS F01.01 四列 + F01.02 失败列核对补充；⑤ conftest rev6→rev7 注释 + 新测试 TOTP 取码走 `_totp_now` 安全区助手（`test_platform_acceptance.py:65` 先例，随 753ea5f）；⑥ API-CONTRACT step-up 行补 503 SERVICE_UNAVAILABLE（与 OPENAPI-31 该路径已声明的 503 对齐）。
- **未验证的外部能力**：真实上游提供商（WAHA/Evolution/Baileys，DEC04/DEC12 未核实）；真实认证器设备的 TOTP 联调（测试全部用 pyotp 合成码 + 测试夹具注入的密钥环）；重置通知外发（job_runs 只记账不投递，DEC07）；生产部署、`__Host-` Cookie 前缀与 Origin scheme 部署约定（ARCHITECTURE §6 上线门槛，未实施）。
- **未决 DEC**：**DEC11 本子项已闭环**——裁决②（切换进管理员上下文需 MFA step-up）随本相位落地，其余子项口径不变（reset TTL=30min、switch 撤旧会话、兄弟令牌并存[记账 1]、时序侧信道缓解[记账 4]、S 会话 TTL=2h 均为冻结前候选）；DEC05（保留期——auth_sessions 终态行清理与 `GET /auth/sessions` page 语义）、DEC07（通知外发）、DEC13（CAPTCHA）、DEC04/DEC08/DEC09/DEC12 仍 pending。
- **遗留清单（P5b 收尾登记，待用户排期，未擅自开工）**：
  - **SessionView 待议（Step 4-2）**：`mfa_verified` 不入 `SessionView` 白名单——前端靠 switch 403 固定文案指路 step-up，不预先下发标记；扩字段即契约 §2 白名单变更（SessionView 行）+ OPENAPI-31 同改，待议登记，本相位未实施；
  - **拆分备忘（Step 4-3）**：`services/sessions.py` 318 行（issue/switch/step-up 三职责）临界结构契约 320 行上限、`identity/api.py` 1000 行超 800 软上限（存量债，P5b 前基线 982，本相位 +18）——均记拆分候选，未拆；
  - MFA 改绑 / lost-MFA 审计恢复流程仍另立任务（P5 遗留不变）；operationId 全库改名 + lock format/enum 保真补齐仍挂 P5 记账 7/10/15 族；
  - AC01.03（未配置渠道登录）、AC02.03 停用/到期后队列停发、套餐禁用交集仍 not_run——分属 DEC07/T04/T11；AC03.03 下载面属 T12。
- **下一步**：T02 全相位（P1-P5 + P5b）done；T03+ 业务域待 DEC04；功能分支合并回 main 由用户决定。

## 2026-10-05：P5b 合并回 main 后 CI 红修复（验收测试时间地雷拆除，纯测试改动）

- **背景**：用户裁决①——`feat/t02-p5b-mfa-step-up` ff 合并回 main（`b1be224→aa196c1`，已推 origin）。main CI [run 37257390360](https://github.com/BiaogeAI002/whatapp/actions/runs/37257390360) backend job 红（**2 failed / 440 passed**），frontend 绿。两处失败均为**存量验收测试时间地雷，非 P5b 代码**：
  - `test_support_acceptance.py` AC0303 换会话 403「支持授权已失效」——payload `expires_at` 硬编码 `"2026-10-01…"`（编写时为未来值，2026-10-05 已成过去；分支双绿为 2026-09-27 日期未过），exchange 端对已过期 grant 拒绝，**确定性必挂**；
  - `test_org_acceptance.py` `_p_login` enrollment confirm 401 `MFA_CODE_INVALID`——裸 `pyotp.TOTP(secret).now()` 取码与 `totp_verify`（`valid_window=0`）跨 30s 窗边界竞态，**低频偶发**（TestClient 进程内往返毫秒级，慢 run 下窗跨越概率放大）。
- **修复（仅测试代码，产品与契约零改动）**：`test_support_acceptance.py` 4 处 + `test_support_access.py` 12 处硬编码到期 → `_future_iso()`（`_now()+8h` 动态值，与文件内既有种子先例同宽；test_support_access 无换会话腿当前不爆，一并拆雷防复制蔓延）；`test_org_acceptance.py` 3 处裸取码 → `_totp_now`（`test_platform_acceptance.py:65` 避窗助手先例，与 P5b 验收同款跨模块导入）。
- **验证（实际执行并检查输出）**：三受影响文件 `40 passed`（36.41s）；全量 `DATABASE_URL='mysql+pymysql://root:root@127.0.0.1:3306/wa_t02_p5b_test' REQUIRE_MYSQL_TESTS=1 uv run pytest -q` → **442 passed**（247.30s，覆盖率门槛随套件通过，exit 0）；`uv run ruff check app tests scripts` 全绿（一处 I001 导入序经 `--fix` 修复）；CI [run 37258639792](https://github.com/BiaogeAI002/whatapp/actions/runs/37258639792)（head `9de31e1`）conclusion=**success**。
- **同族雷记档不扫（最小爆炸半径，待独立卫生小任务）**：其余 ~10 文件裸 `pyotp.TOTP().now()`（同窗边界竞态，全库历史仅本例发作）；`test_roles.py` / `test_platform_tenants.py` 的 2027 字面量（2027-06 前安全，到期前换动态值）；产品观察：approve 不校验已过去 `expires_at`（可建出出生即过期的 grant，exchange 端拒之——行为无害，纵深防御候选记档不改）。
- **提交链**：9de31e1（测试修复）→ 本提交（本条记账）。
- **下一步**：本提交 CI 二次核实绿后 ff main（`aa196c1→9de31e1`）→ main CI 核实绿。

## 2026-10-12：审查反馈修复与日志方案复查

- **授权与范围**：用户在最近提交/未闭环审查报告后要求“开始”。本轮处理 F01/API01/SM01 的 step-up 原子性回归、身份测试时间卫生、文档状态同步及日志候选方案复查；不新增 API/数据字段/迁移，不改变 DEC/T/AC 状态。追踪矩阵的 F01→API01/SM01→T02 关联继续适用；字段级处理表没有新增字段。
- **RED→GREEN（真实 MySQL）**：增强 `test_step_up_cas_miss_after_concurrent_revoke_returns_session_revoked`，预置同账号 4 次失败，验码回调中以独立数据库连接提交会话撤销，再检查计数。旧实现为 `0 != 4`（1 failed）；`throttle.reset(commit=False)` 与会话 CAS 同事务后回归通过（1 passed）。成功路径另补已有 4 次失败后置位/清零均提交的断言。撤销时序为受控注入，不冒称真实并发压力测试。
- **产品修复**：`throttle.reset` 增加仅关键字 `commit=True` 参数；其他登录调用保持默认提交，仅 step-up 选择不提前提交，CAS 落空可回滚共享预算。原审查 P2 已修复；未确认或声称新增 MFA 绕过。
- **测试修复**：共享 `totp_helpers.py` 承接原有安全区/跨窗助手，身份集成测试裸 `.now()` 仅剩助手内部；step-up 错码用满足长度约束的非数字 `INVALID_TOTP`，不再假定 `000000` 必错；安全原语单测固定 RFC SHA-1 六位向量；roles/platform_tenants 中未来日期动态化。原审查 P3 与同族已登记测试卫生在本范围内完成。
- **实际验证**：针对性安全原语/step-up 测试 `30 passed, 2 warnings`；`DATABASE_URL=.../wa_local_test REQUIRE_MYSQL_TESTS=1 APP_ENV=test make check-db` 完整通过：迁移 up→down baseline→up、`442 passed, 2 warnings in 842.58s`、line=97.44%/branch=91.89%（门槛各 80%）、ruff `All checks passed!`、mypy `46 source files`。两条既有 Starlette 弃用警告保留，不在本轮调整依赖版本。
- **独立复审**：只读复审确认事务边界、默认调用、成功/失败回归与测试 helper，无阻断项；用实际函数配合内存事务实验对照旧/新实现，未重复占用全量测试数据库；固定 TOTP 向量在 UTC/Manila/New York 下复核。证据范围不等于全仓安全审计。
- **文档修订**：AGENTS/docs 入口/AI-RULES/DECISIONS 的阶段摘要按 TASKS 与历史批准证据同步；Service README 补齐 7 个迁移；API-CONTRACT/FLOW-WALKTHROUGHS 记录预算清零与会话 CAS 的原子性；日志报告升级 0.2.0-draft，完成源码复查，修正“审计三表”与“无脱敏保证”的表述，给出 LOG01-LOG04 候选范围/出口/前置决策，具体日志实现仍未批准、未实施。
- **历史 main CI 闭环**：已读取 GitHub run 37259346364（head dff82b4）日志，backend/frontend 均 success，442 passed、line 97.44%/branch 91.87%；2026-10-05 条目“main CI 待核实”已核实完成，历史条目保留。本轮是本地功能分支修复，尚未推送，不将旧 run 当成本轮 CI。
- **未闭环范围**：DEC05 的保留/会话分页、MFA 改绑/丢失恢复、真实认证器和渠道/通知、生产部署、其他已登记并发及契约债仍保持原状态；本轮未创建审计表或收集系统，不扩大功能批准。


## 2026-10-12：LOG01 运行诊断实现与断开回归修复

- **范围**：用户要求进入“下一个”后，按已复查的 `LOG01` 候选范围实施运行诊断；不建立审计/通知表，不引入收集系统，不改变业务 API/数据模型/迁移和 DEC/T/AC 状态。
- **实现**：新增纯 ASGI `RequestLoggingMiddleware`，规范化/保存请求 ID，响应注入 `X-Request-ID`，按路由模板记录单条 `http_access`（method/path/status/duration_ms/completed）；AppError、参数校验、HTTP 错误、未处理异常分类记录固定事件与错误码。`JsonFormatter` 只允许 errors/request_logging 两个受控来源输出结构化字段，未知日志消息/参数/异常文本省略，异常仅保留类型与最近 20 个文件/行/函数栈帧；Uvicorn 原 access logger 禁用、其它 handler 路由到 JSON；新增 `LOG_LEVEL`（DEBUG/INFO/WARNING/ERROR/CRITICAL，默认 INFO）配置。
- **审查修复**：独立复审发现客户端断开或下游未发送终结 body 时 `completed` 可能误记成功。先补回归观察到旧实现 `completed=true`，随后中间件同时追踪终结 body、`http.disconnect` 与下游正常返回；流式中断记 `completed=false`/ERROR。新增 ASGI 2.3 断开测试和 Starlette 流式取消测试。
- **测试**：LOG01 定向测试 20 passed；unit + contracts 117 passed；完整 MySQL 隔离门禁 `make check-db`：迁移 up→down baseline→up、**463 passed**、2 条既有 Starlette 弃用警告、line **97.58%** / branch **92.23%**、coverage gate/ruff/mypy 全通过。OpenAPI/TS 客户端生成无漂移，agent-quality config/traceability 双 passed。未新增依赖、表或迁移。
- **复审状态**：第一轮只读审查报告的 P2 已修复并以回归覆盖；其余复审未确认泄漏或 P0/P1，未重做全仓安全审计。并发请求 ID、后台任务失败与 WebSocket 透传仍是后续覆盖候选。
- **文档**：`Service/app/core/README.md`、`.env.example`、`LOGGING-GAP-REPORT.md`、`TASKS.md` 补充 LOG01 实施边界；LOG02-LOG04、采集/保留/告警仍待前置决策，不能将本轮称为 T14 完成。
- **未验证项**：生产部署的采集链、日志保留/轮转/导出、审计事务表、通知投递日志、真实外部供应商联调均未实施或验收。本轮只验证本地应用 stdout JSON 与测试观察结果。

## 2026-10-13：LOG02 审计日志实现收尾

- **范围**：按已批准 LOG02 设计与计划实施租户/平台追加式审计表、session-bound 写入器和 P4 支持访问审批同事务审计；不新增查询 API、清理任务、导出、采集系统或通知日志。
- **迁移与模型**：新增 `20261012audit`，head 为 `20261012audit`，`audit_logs` 使用租户复合主键和 actor/tenant 外键，`platform_audit_logs` 独立 P 面模型；两表均含结果/actor CHECK、审计索引和敏感字段不入列的写入边界。两表只保留 `id/created_at`，不含 `updated_at/version`，避免可变审计行。测试夹具清单从 25 表同步到 27 表。
- **写入边界**：`app.modules.identity.audit` 只接受固定 action/resource 注册、递归拒绝敏感字段/非有限值/过深结构，使用当前 HTTP trace ID；无 HTTP 上下文的 P4 服务调用传入 `service:<request_id>` 显式 trace。写入只 `add+flush`，不创建 Session、不 commit/rollback。
- **P4 接入**：支持审批成功在 grant INSERT、request decision 更新后写 `support_access.approve` 审计，再由原事务一次提交；审计验证或 INSERT 失败返回 INTERNAL 且 grant/decision/audit 全回滚。业务拒绝路径不写审计表，继续由 LOG01 记录。
- **实际验证**：迁移 `upgrade→downgrade→upgrade` 和 `alembic check` 通过；聚焦审计测试 4 passed；完整 `make check-db` 通过：**475 passed、2 条既有 Starlette 弃用警告、line 97.19%、branch 91.32%**，coverage gate/ruff/mypy 通过；OpenAPI/TS 生成无漂移。中间发现并修正 MySQL 1553 downgrade 索引顺序问题，以及无 HTTP trace 的既有服务单测路径，均有针对性回归。
- **文档与边界**：identity/test README 与模型说明更新到 27 表；LOG02 仍无读取权限/API、清理和 180 天自动执行，DEC05 保留/清理最终裁决仍 pending。LOG03/LOG04/T14 采集与生产告警未实施。

## 2026-10-14：LOG03 本地日志文件输出、轮转与 wa-logs

- **范围**：实现本地 JSON 文件副本、大小轮转、目录/文件权限检查和只读检索；不引入远程采集、数据库表、HTTP 查询 API 或告警系统。
- **实现**：`LOG_OUTPUT` 支持 stdout/file 组合；应用日志写 `app.jsonl`，WARNING 以上复制到 `error.jsonl`；新目录 `0700`，新文件和轮转文件 `0600`；开发配置使用 `/home/agent/.local/share/wa-dev/app-logs`，与 manager logs 分离。新增 `scripts/log_query.py` 和 `/home/agent/.local/bin/wa-logs`。
- **查询边界**：只读取允许的日志文件和数字轮转文件；`tail/errors/request/search/check` 输出固定白名单字段，坏 JSON 只计数并跳过，不回显原始消息或秘密字段。
- **验证**：LOG03 定向测试 19 passed；unit 全量 **122 passed**，保留 2 条既有 Starlette/httpx 弃用警告；ruff、mypy 和 `wa-logs check` 通过。真实 `/health` 请求在 app JSON 文件中按 request_id 查询成功，目录/文件权限实测 `700/600`。
- **复核说明（2026-11-27，原文不改）**：本机（用户 `biaogeai002`）`command -v wa-logs` 为空、
  `find /home/biaogeai002 -maxdepth 4 -name 'wa-logs*'` **0 命中**，`~/.local/bin` 与 shell 启动文件里都没有这个入口；
  上面记的 `/home/agent/.local/bin/wa-logs` 是 2026-10-14 当时环境的包装。**仓库内可复现的入口是
  `python3 scripts/log_query.py check`**（`--help` exit 0，`usage: wa-logs …`）；重跑按仓库内命令，别照抄 `wa-logs`。
- **环境限制**：OpenAPI 导出成功；TS client 生成因本地未安装 `openapi-typescript` 且 `node_modules` 缺失而未运行，未产生契约文件差异。真实外部采集、保留清理、跨进程共享和生产部署仍未实施。
- **提交**：`b8bb815`、`55d50d8`、`810f349`。本轮未 push。

## 2026-10-14：Vue 模板评估与管理端登录/邀请注册

- **模板结论**：`vue/admin`、`vue/daili`、`vue/moban/vuedemo` 是同构的 Vue 3 + TypeScript + Vite + Naive UI + UnoCSS + Pinia + vue-router 骨架，页面与测试结构基本一致。选择 `vue/admin` 先实施最快：已有认证路由、Naive UI、API client 和状态管理，后续共享认证逻辑可下沉到 `@wa/features`；`vuedemo` 不承载后台登录注册。
- **认证边界**：后端已有并通过测试的租户登录、MFA 验证和邀请接受注册接口。当前实现采用管理员邀请注册 `POST /api/v1/invitations/accept`，不新增开放式自助注册，避免绕过租户归属、角色授予和 MFA 规则。
- **前端实现**：`@wa/api-client` 新增租户登录、MFA 验证、邀请接受方法，默认携带 cookie 和 request_id；admin 新增登录表单、MFA 验证码状态、邀请注册页面与 `/register` 路由。表单使用原生 form、label、required、autocomplete、密码类型和错误/加载状态。
- **验证**：workspace 依赖恢复成功；OpenAPI/TS client 生成无漂移。API client 8 tests passed；admin 5 tests passed，lint/typecheck/build 全通过；后端登录与邀请集成测试 **35 passed**，保留 2 条既有 Starlette/httpx 弃用警告。
- **边界**：首次无 MFA 账户的 enrollment 页面尚未接入，当前登录页会明确提示需要完成 MFA 初始化；管理工作台仍为占位。提交：`cfebe4f feat: add admin login and invitation registration`。本轮未 push。

## 2026-10-15：F22 沙箱商店前端收口

- **范围**：完成 F22 前端最后专项页；只实现虚构商品、虚构配送资料、订单金额快照、倒计时和模拟支付状态机，不接真实支付、发货、退款或履约。
- **实现**：新增 `shopDemo.ts`，覆盖 `pending / paying / paid / failed / cancelled / expired`；数量限制 1–99；金额使用整数最小货币单位；创建订单校验商品版本并保存商品/配送/价格快照；幂等键和模拟事件去重；过期订单和终态不能复活。
- **页面**：`CommerceView.vue` 替换原始金额占位页，提供商品、确认订单、沙箱收银台、结果和本站客服边界；明确不采集银行卡、WhatsApp 凭据或真实地址。
- **验证**：F22 专项测试 14 项；Admin 全量阶段性测试 **97/97**；typecheck、lint、production build、`git diff --check` 通过；保留既有 >500 kB bundle 警告。浏览器验收受容器浏览器依赖限制，未宣称通过。
- **文档**：新增 `docs/superpowers/plans/2026-10-15-f22-sandbox-shop-frontend.md`，更新 F22 页面和 API22 未接入边界。
- **提交**：`1befb83 feat: checkpoint runtime admin and sandbox shop demos`。

## 2026-10-16：前端 API 接入基础层与 API01–API03 分阶段实施

- **范围**：先建立 API 接入矩阵和 JSON 契约边界，再接入已实现的 API01–API03；API04–API22 继续保留本地演示，不把页面存在误报为后端完成。
- **统一传输层**：`@wa/api-client` 增加单资源/列表/错误封套约束、`trace_id`、`Retry-After`、CSRF、`If-Match`、`Idempotency-Key`；写请求不自动重试，未知结果不换新幂等键重放。
- **API01**：接入 `me`、CSRF、退出、会话列表和撤销；新增认证 Store、登录/MFA 状态和保护路由；M 会话失败时不生成伪造登录态。
- **API02**：接入组织、成员、邀请；随后补充平台 P 认证、租户、域名和 202 验证 Job 边界；M/P Cookie 与 CSRF 分离。
- **API03 读取**：接入角色、权限、菜单列表 JSON；适配器区分 connected、permissionDenied、unavailable。
- **状态注册表**：新增 `apiIntegrationRegistry.ts`，覆盖所有 catalog 页面，统一标记 `connected / adapter-ready / demo-only`；F04–F22 保持 `demo-only`。
- **漂移修复**：修正 F02 租户/域名误标、旧进度文档、交付地图、支持会话 README 和日志报告历史基线；开发代理 `x-wa-origin-host` 收紧为非生产 loopback 场景，并补正负测试。
- **验证**：API Client 阶段测试从 11 项扩展到 17 项；Admin 阶段性全量 **112/112**；typecheck、lint、build、生成类型无漂移和 `git diff --check` 通过。
- **提交链**：`66e8139` 接入矩阵 → `da38d81` 传输层 → `c50b5b7` API01 → `367c524` API02 组织/成员 → `fc69f70` API03 读取 → `36f208c` 注册表 → `d4f5054` 检查点 → `788bc72` 漂移与 Origin 边界 → `8cc15cd` 计划执行状态 → `1befb83` F21/F22 检查点 → `dec9ce8` 平台 P/API02 租户域名 → `a544bbe` API03 角色写入。

## 2026-10-17–18：API 接入检查点保持

- Git 提交记录中没有新的产品实现提交；工作保持在 10 月 16 日 API01–API03 接入检查点和 F21/F22 前端检查点。
- 未把这两天补写成不存在的联调、浏览器验收或后端业务实现；下一次实际工作从 10 月 19 日 API03 支持访问/S 会话适配开始。

## 2026-10-19：前端接入阶段总结记录

- **真实接入边界**：API01、API02 已接入；API03 已接入角色/权限/菜单读取、角色创建/更新和资源授权创建/撤销。API03 支持访问申请/审批、独立 S 会话和只读范围已经有 Client、适配器、页面和自动化测试，但浏览器验收未完成，保持 `adapter-ready`。
- **未接入边界**：F04–F22 仍是本地演示或本地状态机。F22 是虚构商品支付沙箱，不是 WhatsApp 消息沙箱；真实企业连接、消息发送、履约、支付和 API21 业务查询均未实现。
- **质量证据**：Admin 124/124、API Client 21/21，typecheck/lint/build/diff check 通过；浏览器验收受 Chrome 分发包、root 系统依赖和 `libglib-2.0.so.0` 阻塞。
- **后续决策**：先在另一台机器完成 API03 P/M/S 浏览器验收并冻结 F01–F03；之后 API04 先做后端 JSON/OpenAPI 契约和接口，再进行前端接入，不继续扩展无后端依据的 Demo 页面。

## 2026-10-19：API03 支持访问与 S 会话前端接入、浏览器验收交接

- **范围**：按 API03 收口计划完成资源授权、支持访问申请/审批、独立 S 支持会话和只读范围适配器；F01–F03 在本阶段冻结，F04–F22 不扩展。
- **前端实现**：`@wa/api-client` 新增 resource grants、support access requests/approval、support session、S CSRF、S 成员/组织读取和 S logout 方法；新增 `authorizationSupportAdapters.ts`、`supportAuthStore.ts`、资源授权页、支持审批页和 S 支持会话页。
- **契约边界**：M/P/S Cookie 分离；资源授权创建/撤销遵守 CSRF 与 Idempotency-Key；支持审批遵守 If-Match；201/202/204 和 `data + trace_id`/`data + page + trace_id` 按生成 OpenAPI 类型处理；S 页面不提供发送、编辑、授权、改密或任务创建入口。
- **状态**：资源授权标记 `connected`；支持访问和 S 会话代码、适配器、自动化测试已完成，仍标记 `adapter-ready`，等待另一台具备浏览器环境的机器完成真实页面验收。
- **验证**：本地 Admin 全量 **124 passed**；API Client **21 passed**；Admin/API Client typecheck、lint、production build、`git diff --check` 通过。构建保留既有 >500 kB 主包警告。浏览器验收在当前容器未运行：Playwright Chrome 分发包不存在，安装依赖需要 root，且环境缺少 `libglib-2.0.so.0`。
- **交接**：验收步骤、P/M/S 流程、Cookie/CSRF/If-Match/202/204/错误码检查点记录在 `docs/delivery/API03-BROWSER-ACCEPTANCE-HANDOFF.md`；当前检查点为 `49ea10b`，分支 `feat/log01-observability` 已 push。
- **下一步**：另一台机器执行交接验收；浏览器通过后将支持访问和 S 会话从 `adapter-ready` 更新为 `connected`，否则保持现状，不继续扩展 F04。

## 2026-10-19：本地 API03 运行环境恢复与人工测试准备

- 范围：F01/F03.03、T02 已有身份与支持访问验收，不扩展 T03+。新增本地人工清单 API03-LOCAL-MANUAL-TEST.md 并从交接文档链接；创建专用 P/M 测试身份和合成组织，密码/TOTP 不入库内明文、不入版本文档。
- 环境：Vite 5173 请求 Docker 映射 8100 时重置，健康代理复现 500；隔离测试库尚缺审计迁移。已升级至 20261012audit，保留 Docker 内后端和 MySQL 网络连接，使用 /tmp/wa_api03_bridge.py 仅绑定本机 8100 的临时转发器恢复验收。此方式依赖当前会话和 docker exec，仅限开发期，不是产品部署方案。
- 实际验证：通过真实 Vite 入口执行 /tmp/wa_api03_acceptance.py，24 项 HTTP 断言通过，含 P/M 密码与 MFA、CSRF、申请/审批/S 签发/范围读取/退出/撤销失效与 M/P 会话保留。结果 /tmp/wa-api03-http-results.json。Admin 124 passed、API Client 21 passed，退出码均为 0；7 个已知 EOF 空行已在当前分支修复，git diff --check main 通过。
- 边界：本次未执行完整分支 MySQL pytest、浏览器点击和布局验收；过去 main 的 442 passed 不替代本分支验收。API03 继续 adapter-ready；当前页面跨浏览器 grant 交接、S 刷新恢复、撤销入口等限制已在人工清单列明。新增手工步骤不代表自动通过。DEC04/05/07 等未决状态不变。

## 2026-10-19：支持访问页缺少申请入口回归修复

- F03.03/T02：用户实际打开支持页后申请表缺失。复现为未调用平台状态初始化、未提供平台登录入口，内存 unknown 状态被误报为租户会话；列表错误未展示，S 换发又依赖不可见的内存 grant。复用已有 P 登录面板、P/M me 恢复及错误封套，增加 grant 显示/输入和列表刷新，按现有权限控制按钮；未新增后端接口或放宽鉴权。
- 横幅按现有接入注册表区分 connected/adapter-ready/demo-only。回归文件 SupportAccessView.test.ts 覆盖直接访问恢复、仅 M 时 P 登录入口、接口错误、显式 grant 换 S、提交/批准及更新列表、坏 JSON、失败后重试；App.test.ts 覆盖横幅路由切换。最初 4 条回归失败，修复后 Admin 132 passed，typecheck/lint/build 全通过；既有 UnoCSS 随机端口警告与主包超过 500kB 警告仍保留。
- 独立 Chrome 使用真实表单完成 M 登录、在支持页 P 登录、刷新后 P/M 恢复、申请入表、批准自动显示 grant、建立 S、侧栏导航读取范围内成员/组织、S 退出。退出后真实请求 P=200/M=200/S=401，脚本退出码 0。结果 /tmp/wa-api03-browser-result.json，截图 /tmp/api03-request-approval.png 与 /tmp/api03-support-session.png。未使用 mock 后端或注入前端会话。
- 同步人工清单、交接、F03.03 推演；字段/状态/错误码/API/traceability 映射保持原合同，仍对应 F03/WF02/SM01/API03/AC03.03/T02。整体 adapter-ready 不变，S 强制刷新恢复、页面撤销、移动布局与跨浏览器交接继续待验收。

## 2026-10-19：S 页面直接访问显示未建立回归修复

- F03.03/T02：复现 S Cookie 已下发，但页面仅在内存已认证时加载；直接打开或刷新后跳过验证。修复为进入页面无条件验证 Cookie，区分检查中/未认证/服务失败；获批只读动作分别加载，401 清空旧数据，错误显示 trace_id 并可重试。
- 当前标签页保存非凭据的创建响应字段与退出 ID；缓存不能使身份升级，Cookie 和 CSRF 不写浏览器存储。缺少元数据时仍能验证 Cookie 和读取数据，但明示重新建立后退出；后端接口/DDL/权限规则均未改变。
- 新增 7 条回归先失败，扩展后覆盖元数据恢复、401 清理、单动作授权、缺退出 ID、坏 JSON、失败和迟到请求；全量 Admin 143 passed，typecheck/lint/build 通过。Chrome 真实表单创建 S 后地址栏直达、强制刷新、范围成员/组织读取、退出按钮和 P/M 保留均验证，P/M/S=200/200/401，脚本退出码 0。
- 文档与推演同步；整体 adapter-ready 保留，页面撤销、独立审批人跨浏览器交接和移动视口未推断通过。现有构建主包 >500kB 和 UnoCSS 随机端口警告仍保留。未提交、未推送。

## 2026-10-19：以服务端恢复当前 S 会话，移除浏览器元数据依赖

- F03.03/T02：用户仍看到 Cookie 有效但缺退出 ID。上轮 sessionStorage 方案只覆盖同标签页，无法可靠处理新标签页或旧 Cookie，现以 GET /api/v1/support-auth/me 修复。复用 _support_actor 重验 S/grant/原 P 会话和既有六字段 DTO，no-store；无 token、tenant_id 或 platform_session_id 输出，未修改 DDL。
- 前端 getSupportMe 恢复服务器当前视图，load/退出不信任内存或浏览器 metadata；不再保存展示 DTO。退出重新获取当前 S ID 和 CSRF，清理旧版缓存。坏缓存、无缓存和 stale ID 都覆盖回归。新接口在 Markdown/OpenAPI 3.1/锁定工件/TS 类型/流程推演/AC/traceability F03 维护映射同步。
- TDD：新增 MySQL 恢复用例先得到 404，API Client 新方法测试先失败，前端无缓存恢复等 4 条回归先失败；修复后新 MySQL 8 条集成通过。完整当前功能分支在独立 wa_support_restore_regression_test 库执行 494 passed（310.91s，2 个弃用警告），line=96.62%、branch=90.14%，覆盖率门禁通过。未清空人工验收库。
- API Client 22 passed、Admin 144 passed；两包 typecheck/lint、Admin build、全后端 Ruff、mypy 48 文件通过。再次导出 OpenAPI+TS 类型哈希一致；git diff --check main 通过。既有 UnoCSS 随机端口和 >500kB 构建警告保留。
- 独立 Chrome 真实表单创建 S，清空 localStorage/sessionStorage 后新开标签页，租户/动作/范围数据及退出 ID 由服务器恢复；强制刷新和退出成功，P/M/S=200/200/401，退出再刷新无旧数据。结果 /tmp/wa-api03-browser-result.json，empty_storage_new_tab=true；截图 /tmp/api03-support-session.png。API03 整体仍 adapter-ready，页面撤销、移动视口、独立审批人跨浏览器交接未推定通过。
# 2026-10-20 API04 dashboard/catalog minimal slice

按已批准计划 `docs/superpowers/plans/2026-10-20-api04-dashboard-catalog.md`（分支 `feat/api04-dashboard-catalog`）落地 API04 最小切片：

- 后端：`Service/app/modules/workspace/` 新增 Dashboard/ProductCatalog DTO、静态目录表与两条 GET 路由（M 会话 + `tenant.read`），挂载于 `app/main.py`；TDD 红灯（4 用例 404）→ 绿灯 4/4 通过（隔离 MySQL）。
- 契约：`docs/api/OPENAPI-31.json` 增 2 路径/6 schema，`API-CONTRACT.md` §API04 改写 envelope 与 partial 语义；`scripts/export_openapi.py` 双跑幂等，`tests/integration/contracts/test_openapi_lock.py` 4/4 通过；`pnpm --filter @wa/api-client run generate` 重生成 TS 类型。
- 客户端/前端：`@wa/api-client` 新增 `getDashboard`/`listProducts`（24/24 测试通过）；`/products` 页与工作台首页接入真实 API04，Admin 152/152 通过；注册表 F04 转正 `connected`，横幅守卫测试同步扩展。
- 边界：dashboard 指标数据源显式 `partial`，KPI 复算/去重留 T10；目录能力全部 `unverified`，不违反 AC04.02/AC04.03。
- 浏览器人工验收（2026-10-21，用户执行）：MAN01–MAN05 全部通过，证据与 trace_id 记录于 `docs/delivery/API04-LOCAL-MANUAL-TEST.md`；验收库以 API04 专用种子账号重建（密码不入库）。

## 2026-10-21 DEC04 内核 provider 首发批准与文档同步

用户批准 DEC04：Evolution API 首发 provider、WAHA 备选适配器、Baileys 不直接引入；provider 适配层保留官方 Cloud API 后续接入位。修改前确认分支已推送（be08a3e）。本次为零代码修改，仅契约/规格文档同步：

- `DECISIONS.md`：DEC04 pending -> approved，批准记录含选择、理由、风险（非官方协议账号封禁运营风险）与实测钉版前置。
- `API-CONTRACT.md` §API05：`authorization_url` -> 短时 `qr_code` data URL；provider session/apikey 仅留服务端；配对/恢复排除范围收窄为面向他人账号；provider 项标注 Evolution 首发、WAHA 备选。
- `CODE-FLOWS.md`/`STATES.md`/`FLOW-WALKTHROUGHS.md`/`EVENTS.md`/`ACCEPTANCE.md`：官方授权/回调措辞改为 provider 内核接入/事件；webhook 路径候选改 `/webhooks/provider/{connection_id}`；AC05.01 改为自有账号内核扫码接入真实证明。
- `FEATURE-INVENTORY.md`/`traceability.json`/`TASKS.md`：F05 disposition -> `kernel_first_provider_adapter_onboarding`；T03 依赖改为 DEC04（已批）。
- `whatapp-development-progress.md`：新增 DEC04 批准与 T03 前置修订小节。
- API05 冻结前审查发现并关闭 6 个阻断项，记录于 `docs/delivery/DEC04-READINESS-REVIEW.md`：onboarding 改返回 `qr_code`、provider 凭据改为部署环境、adapter 增加 webhook 配置、补 `connection_event_inbox`、补 T03 权限/菜单 seed、删除 OAuth state/nonce 残留；同步补 202 Job worker、分页、webhook token 与 apikey 脱敏要求。

## 2026-10-21 T03 rev8 连接域地基

- 新增 `Service/app/modules/connections/models.py` 与 rev8 `a1f3c9d7e2b4`，创建 provider_configs、business_connections、onboarding_intents、connection_assignments、connection_events、connection_event_inbox 六张表。
- 活跃 provider+external_number_id 使用生成列唯一索引；onboarding 每 tenant+connection 唯一并记录 `qr_generation`/`last_qr_at`。
- rev8 同步 seed `connections.read/create/update/revoke` 权限和 `menu.connections`、`menu.provider-configs`。
- 测试：rev8 结构 2/2、身份角色与 API04 回归 38/38；Alembic downgrade→upgrade、`alembic check`、Ruff、mypy 通过。

## 2026-10-21 T03 API05 M-only 路由骨架

- FastAPI 注册 12 条 API05 路径并统一挂入 `/api/v1`；M 写路由执行 Origin/CSRF，PATCH 同时要求 If-Match。
- 路由复用现有 M 会话和 `connections.*` 权限门：401/403 后，未实现业务统一返回 501 `FEATURE_NOT_READY`，不伪造成功。
- T03 暂不开放 K 身份；API key 创建、scope 和 resource_scope 校验归 T05/F08。
- 导出运行时 OpenAPI 锁并重生成 TS；客户端新增 provider-config、connection、onboarding、assignment、check/revoke/archive、capabilities/events 方法。
- 测试：Service 全量 504 passed（line 96%/branch 91%）、API05 骨架 4/4、契约锁 4/4、API Client 25/25；Ruff、mypy、admin typecheck、锁工件双跑幂等通过。

## 2026-10-21 T03 Evolution 连接业务与前端接入

- 新增 Evolution v2.3.7 adapter（HTTPX）与 registry，覆盖 create session、webhook 配置、QR、status、logout、token 校验和 apikey/二维码脱敏。
- API05 实现 provider-config / connection CRUD、onboarding QR 复用、connection_event_inbox 去重、pending→verifying→active、assignments、check/revoke/archive、capabilities/events 和最小 worker。
- 前端新增 ProviderConfigsView、ConnectionsView；二维码使用短时 `qr_code` data URL，30 秒刷新；F05 注册表改为 `adapter-ready`。
- 测试：Service 全量 514 passed（总覆盖率 94%）、连接域与 adapter 16/16、Admin 154/154、API Client 25/25；Ruff、mypy、typecheck、lint、build 通过。
- 真实 8100 端口 smoke 暴露迟到 `connection.update=close` 会把 `revoked` 回退为 `degraded`；修复后新增回归，连接域测试更新为 17/17。

## 2026-10-22 T03-A 运行时收口

- 新增 `infra/t03/compose.yml` 与 `.env.example/README`，后端和 connection worker 共享 MySQL/Evolution 网络与部署配置；新增 `make t03-up/t03-down`。
- Compose 实际启动后 `/health=200`，两容器均为 Up，网络同时包含 `infra_default`、`evolution-smoke-net`。
- 真实 smoke：登录/创建 provider/创建 connection/onboarding 均成功且二维码存在；revoke Job 由常驻 worker 自动完成并进入 revoked，archive=200；check Job 自动 succeeded 并进入 verifying。

## 2026-10-23 T03-B 浏览器验收与 F05 转正

- 用户真实扫码 `Browser Acceptance 236431`，Evolution `wa-f254…` open，连接 active，号码 `+8613377044921`；PII 仅掩码/验收库保留。
- 页面完成能力查看、组织分配、健康检查、撤销、归档；worker 自动执行 check/revoke，最终 archived。
- 修复 active 连接重复 onboarding 仍返回 pending、页面二维码轮询不停的问题；新增回归并保持连接域 17/17。
- F05 注册表与接入矩阵由 adapter-ready 转 connected；证据见 `docs/delivery/API05-LOCAL-MANUAL-TEST.md`。

## 2026-10-23 T04-A API06/rev9 契约与计划

- `API-CONTRACT.md` 增加 F06.01 M-only 冻结子集；发送、K 身份、回执和群组/历史能力明确延期。
- `OPENAPI-31.json` 增加 conversations/messages 6 条路径和 ConversationView、MessageView 等 schema；JSON、89 个引用和 openapi-typescript 解析通过。
- `DATA-MODEL.md` 为 messages 增加会话内 seq 和外部消息唯一约束。
- 计划落盘 `docs/superpowers/plans/2026-10-22-t04a-api06-conversation-inbound.md`，覆盖 rev9、会话 API、Evolution 入站、前端和 AC06.01。

## 2026-10-23 T04-A 第 1 批：rev9 会话域数据地基

- 新增 `Service/app/modules/conversations/models.py` 与 rev9 `b2d4e6f8a1c3`，创建 contacts、contact_identities、conversations、conversation_assignments、conversation_reads、messages 六张表。
- `contact_identities` 以 `lid/msisdn + external_id` 保存 provider 身份，手机号可空且不把 LID 反推为号码；会话和成员已读分别以 `last_message_seq`、`last_read_seq` 单调推进。
- rev9 同步 seed `messages.read`、`conversations.create/update/assign` 权限和 `menu.conversations`。
- 测试：rev9 结构 2/2；独立库 upgrade→downgrade→upgrade 与 `alembic check` 通过；Service 全量 518 passed（总覆盖率 94%），Ruff、mypy 通过。

## 2026-10-23 T04-A 第 2 批：会话与消息读取 API

- 新增 API06 八条 M-only 路由：会话列表/ensure/详情/归档关注/分配/本人已读，以及会话消息分页和消息详情。
- ensure 强制 `Idempotency-Key`，同 tenant+connection+contact 已存在返回 200；并发唯一键竞争回读同一会话，不产生重复本地线程。
- PATCH 与 assign 使用 `If-Match` 版本 CAS；分配目标成员必须为当前租户 active 成员，跨租户资源统一 404。
- 已读接口把 `last_message_id` 解析为会话内 seq，MySQL upsert 以 `GREATEST(last_read_seq, incoming)` 单调推进；未读数只统计 `inbound AND seq > last_read_seq`，成员游标互不影响。
- OpenAPI 锁两次导出哈希一致，补齐 POST `Idempotency-Key` 与 428 声明；TypeScript 类型重生成，契约锁 4/4、API Client 25/25、typecheck/lint 通过。
- 测试：会话 API 10/10、会话域加契约锁 16/16；Service 全量 528 passed（总覆盖率 94%），Ruff、mypy 通过。

## 2026-10-23 T04-A 第 3 批：Evolution 入站归一化

- `messages.upsert` 私聊文本接入 Inbox 后归一化：支持 `@lid` 与 `@s.whatsapp.net`，文本同时读取 `conversation` 和 `extendedTextMessage.text`。
- 联系人身份按 tenant+identity_type+external_id 收敛；LID 不反推手机号，MSISDN 同步生成 E.164 号码。不同连接并发写同一身份时使用短 MySQL 命名锁，锁定读解决 REPEATABLE READ 快照差异。
- 同事件完整重放由 Inbox dedupe 拦截；同外部消息 ID、不同 provider 时间戳由 messages 唯一键和 connection 行锁收敛，只保留一条消息。
- 会话行锁分配严格递增 seq，并更新 last_message/last_inbound 水位；群聊、fromMe=true/1、非文本和未知 JID 只记录 Inbox，不创建会话或消息。
- 测试：入站归一化 7/7（含跨连接身份并发）；Service 全量 535 passed（总覆盖率 93%），Ruff、mypy 通过。

## 2026-10-23 T04-A 第 4 批：会话工作台前端接入

- `@wa/api-client` 新增会话列表/详情/消息分页/消息详情、归档关注、负责人分配和本人已读方法；列表筛选与 If-Match/CSRF 头由 Client 统一处理。
- `/conversations` 改为真实 ConversationsView：连接/关键字/归档/关注/未读筛选、会话选择、消息分页、关注/归档、成员分配和展示后本人已读。
- 页面保留 HTTP 状态、业务码和 trace_id 错误提示；无消息读取权限不伪造数据，成员列表或分配权限不足时隐藏写动作。
- F06 注册表由 demo-only 转 `adapter-ready`，等待 AC06.01 真实浏览器验收后再由 Task 5 转 connected。
- 验证：API Client 27/27 + typecheck/lint；Admin 159/159 + typecheck/lint/build；新增页面测试 4/4。现有 UnoCSS 随机端口 warning 和主包 >500kB warning 保留。

## 2026-10-23 T04-A 第 5 批：AC06.01 浏览器验收与 F06.01 转正

- 验收库升级 rev9，创建独立 `acme-t04` 身份；新 API06 逻辑连接绑定当前 open Evolution 实例，webhook 指向该连接。
- Evolution 真实 LID 入站文本 `AC27…` 与用户另一手机实时回复 `AC1D…/收到消息` 均进入当前 webhook；实时 webhook trace `e82c25fa…`。浏览器 `/conversations` 显示消息并触发本人已读；会话、消息读取 trace 分别为 `342aef70…`、`41c99919…`。
- 重放同一事件（trace `5e49c150…`）后 Inbox/messages 仍各 1；同租户第二成员独立 unread 1→0，两名成员各有 `last_read_seq=1`；另一租户列表为空，会话/消息详情 404。
- 用户另一手机随后实时回复“收到消息”，确认 live webhook 全链路有效；此前历史 LID 消息继续用于重放去重覆盖。当前 `m-t03` 角色缺 `messages.read`，已补权限并确认服务端按请求动态重算。证据见 `docs/delivery/API06-LOCAL-MANUAL-TEST.md`。
- Service 535 passed（93%）、API06+contracts 32 passed、API Client 27/27、Admin 159/159；Ruff/mypy/typecheck/lint/build 通过。F06.01 转 connected，F06.02/F06.03 不变。

## 2026-10-23 T04-B F06.02A：M-only 文本回复与外发 worker

- 契约冻结 `GET /conversations/{id}/reply-bases` 与 `POST /conversations/{id}/messages`：M-only、text-only、purpose=service、business_basis.type=inbound_reply；K/API key、媒体、模板、营销、群组/历史与通用 retry 继续延期。
- rev10 `c3e5f7a9b2d4` 扩展 messages 意图字段并新增 message_policy_checks、delivery_attempts、message_receipts、quota_buckets、quota_reservations 与 `messages.send`。intent hash 使用 ascii_bin；outbound 意图完整性和额度 reserved+consumed≤limit 由数据库约束。
- 发送事务锁定会话与额度桶，服务端重算 intent_hash 并保存加密收件人快照，同 client_message_id+hash 返回原消息、不同 hash 409；首次返回 202 queued 且只预留 1 单位额度。
- 独立 `app.workers.message_worker` 在 provider I/O 前重验 tenant/当前 messages.send/连接/联系人/同会话依据，写 policy check 与 attempt；Evolution accepted→consumed，明确拒绝→failed+released，超时/网络/5xx/无效响应→unknown+reconciliation_required，unknown 不做自动 retry。
- `SEND_MESSAGE_UPDATE`/`MESSAGES_UPDATE` 回执按 tenant+connection+external_message_id 匹配并单调合并 accepted<delivered<read；早到事件先 message_id=null，取得外部 ID 后补关联。实际验收中修正了 Evolution 实例 webhook 仅订阅两条事件的问题，补齐完整事件集后真实 `send.message(PENDING)` 已进入 Inbox。
- 前端 `/conversations` 增加真实 reply-basis 选择、文本编辑器、messages.send 权限门与状态显示；OpenAPI 锁和 TS 类型重生成两次哈希一致。真实浏览器完成 m-t04 登录、选会话、202 发送、provider 返回外部 ID、同 client ID 重放同一消息和 worker 重启不重发。
- 验证：干净环境 Service 全量 **561 passed**，覆盖率 line **94.31%** / branch **83.07%**；rev10 upgrade→downgrade→upgrade→`alembic check`、Ruff、mypy、契约锁、API Client 28/28 + typecheck/lint、Admin 162/162 + typecheck/lint/build 通过；保留既有 Starlette/httpx、UnoCSS 随机端口和主包体积 warning。
- 真实回执验收发现 Evolution 扁平 `messages.update` 的 `keyId` 才是可关联外部 ID，`messageId` 为 provider 行 ID；新增回归先 RED，再修复为仅接受 `key.id`/`keyId`，缺失 `keyId` 时忽略 `messageId`，targeted GREEN。
- 浏览器“已读”验收发现整页文本检查可被另一条已读消息污染；新增负例复现后，把检查收窄到目标 `.conversation-message` 节点。用“仍已接受”的旧消息验证负例被拒绝，再用真实已读消息验证正例通过。
- 目标设备随后产生真实 `DELIVERY_ACK → READ`，本地两条 receipts 均绑定目标消息并单调推进为 `read`；浏览器刷新显示“已读”，目标手机回复“111”经实时 webhook 入站。F06.02A 转 connected，证据见 `docs/delivery/API06-F0602A-LOCAL-MANUAL-TEST.md`。

## 2026-10-23 T05-A F08.01A：API key 生命周期与 K 连接读取

- rev11 `d4f6a8b1c3e5` 创建 api_keys、idempotency_records、api_requests，seed API key 四项管理员权限与菜单；secret 仅保存 prefix 和 SHA-256 hash，请求审计不含 header、secret、query 或正文。
- M 面实现创建、列表、轮换、撤销和持久幂等；创建/轮换 secret 只返回一次，列表永不返回 secret/hash。轮换使用 `If-Match` CAS，撤销为终态，scope 与 connection_ids 均校验当前租户和操作者权限。
- K 面只允许无 M/P/S Cookie 的 `X-API-Key` 调用 GET 连接列表/详情；无效、撤销、过期、格式错误统一 401，scope 不足 403，范围外详情 404，列表/详情在 SQL 分页前按 `resource_scope.connection_ids` 过滤。
- `/api-keys` 页面接入真实 API，一次性 secret 只保留在组件内存，关闭弹窗即清除；F08.01A 注册表转 connected，调用记录聚合、开发者文档、沙箱、用量/额度和 K 会话能力保持未完成。
- 真实浏览器加 curl 验收通过：MFA 登录、创建 secret、K 范围读取 200、M+K 歧义 401、K 管理/写路由 401、轮换后旧 key 401/新 key 200、撤销后 401；最新 K 读取 trace `aef88dfb…`，证据见 `docs/delivery/API08-T05A-LOCAL-MANUAL-TEST.md`。
- 验收脚本首次误把 M Cookie 带入 K 请求，且轮换/撤销断言早于页面状态完成；修正为 curl 无 Cookie，并等待可见且变化后的 secret 与目标行终态后通过。产品接口无需放宽鉴权。
- 复查加固先新增并运行 RED：同 key 并发创建触发 MySQL 死锁，同 key 并发轮换触发版本冲突，有效 K 请求 500 未写审计。实现改为新幂等键无锁预检、唯一键竞争后当前读收敛、轮换持 key 行锁后重读幂等记录；K 中间件在异常路径以 500 落审计后继续抛出原异常。
- 补齐 T05 端点无权限 403、缺 CSRF 403、操作者缺少 supported scope 403 和轮换 `no-store` 回归；真实浏览器与 curl 再次通过，最新 K 读取 trace `1d1854e5…`。
- 验证：rev11 upgrade→downgrade→upgrade→`alembic check` 通过；Service 干净隔离库 **582 passed**，line **94.20%** / branch **82.72%**，Ruff 和 78 文件 mypy 通过；OpenAPI 锁双跑 SHA-256 一致；API Client 29/29，Admin 166/166 且 typecheck/lint/build 通过。

## 2026-10-23 T05-B F08.02A：API 请求记录与观测指标

- rev12 `e5a7c9b2d4f6` 增加 `api_requests` actor/route 时间索引，seed `api_requests.read`、`api_usage.read` 和 `menu.api-requests`；两个权限加入管理员 MFA 语义。
- 新增 M-only `/api-requests` 与 `/api-usage`。请求明细倒序分页并按时间/key/actor/route/method/status 过滤；默认24h、最长90天，cursor 的过滤指纹与锚点同时校验。
- usage 在 SQL 层完成租户时间过滤、2xx/4xx/5xx/other 分类、成功率/平均/最大耗时及 actor/route Top-N；无记录为空计数与 null，不制造占位值。
- `@wa/api-client` 与 `/api-requests` 页面接入明细、汇总、actor/route 切换、cursor、权限提示和 trace_id 错误；调用记录从 demo-only 转 connected，计费和沙箱仍保持 demo/planned。
- 浏览器真实验收生成 K list 200 与 detail 404：明细 trace 一致，usage 为1成功/1客户端错误、成功率50%，两个模板 route 分组正确；secret未进入页面，临时key撤销后401且本地无active残留。
- 验证：rev12 upgrade→downgrade→upgrade→`alembic check` 通过；Service干净隔离库 **590 passed**，line **94.29%** / branch **82.80%**；Ruff、mypy通过；OpenAPI锁双跑一致；API Client 31/31，Admin 171/171且typecheck/lint/build通过。证据见 `docs/delivery/API08-T05B-LOCAL-MANUAL-TEST.md`。

## 2026-10-23 审核与批准登记补充

- 新增 `docs/delivery/REVIEW-APPROVAL-REGISTER.md`，区分 GPT/独立技术复查、用户产品批准和外部证据，登记当前分支合并、T05-C K 消息读取、观测数据隐私、OpenAPI 漂移、DEC05/DEC09、DOC04 沙箱和生产上线等门槛。
- 补充 `api_requests` 保留清理与聚合性能、租户级调用记录可见范围、actor/key/trace 展示口径和“无效 K 请求不计入观测”等尚未单独批准的事项。
- 更新文档入口和 API-CONTRACT 顶部状态说明：整体契约仍为 draft，但已验收子集不再笼统描述为“全部未实现”；运行时 OpenAPI、文档 OpenAPI 与生成类型的一致性由 REV-003 单独审查。
- 本次仅补充审核登记和状态说明，不把任何 pending DEC 改成 approved。

## 2026-10-23 T05-C：K 会话与消息只读

- API key scope 增加 `messages.read`，API key 页面支持连接读取、消息读取单独或组合选择；资源范围仍必须至少选择一个连接。
- K 鉴权按 route 要求精确 scope；仅开放 GET 会话列表、会话详情、消息历史和消息详情，其他会话读写/ensure/reply-bases 在中间件或权限门前拒绝。
- K 会话视图新增无成员字段的投影，不返回 unread_count 或 assigned_membership_id；K 的 `q` 仅匹配联系人显示名，完整/部分手机号和外部 JID 都不能作为枚举 oracle，M 保持原搜索行为。
- 会话列表、详情和消息查询均将 `resource_scope.connection_ids` 下推到 SQL。K 范围外详情/消息 404，未读筛选 403，缺对应 scope 的连接/会话读取 403。
- 新 K route 自动进入 `api_requests`。真实浏览器验收读取现有 LID 会话和消息，4 个 route 均有审计，撤销 key 后读取 401。
- 验证：Service 598 passed，line 94.41% / branch 83.07%；Ruff/mypy、OpenAPI双跑、迁移往返、API Client 31/31、Admin 171/171 及typecheck/lint/build通过。真实浏览器复验外部JID搜索返回0条。证据见 `docs/delivery/API08-T05C-LOCAL-MANUAL-TEST.md`，跨功能影响见 `docs/delivery/IMPACT-REGISTER.md`。

## 2026-10-23 T06-A1：话术库与草稿插入

- rev13 新增 `quick_replies`，支持租户公共和单一组织专属范围；seed `quick_replies.read/write` 与 `menu.quick-replies`，模型已注册到 Alembic metadata。
- M-only API 提供列表、详情、创建、编辑和软停用；POST 使用 CSRF+持久 Idempotency-Key，PATCH/DELETE 使用 CSRF+If-Match，跨租户/越组织详情 404。
- `/quick-replies` 从演示页替换为真实管理页；`/conversations` 可把启用话术插入当前草稿，非空草稿替换需确认，选择动作不调用发送接口。
- API Client 新增 quick reply 五方法与类型；F07.02 转 connected，F07.01/F07.03 和 F09 保持 planned。
- 真实浏览器 UI 创建/编辑/停用通过；草稿插入前后消息数均为1，未产生外发；截图和 JSON 见 `docs/delivery/API07-T06A1-LOCAL-MANUAL-TEST.md`。
- 验证：Service 609 passed，line 94.24% / branch 82.45%；rev13 up→down→up 与 `alembic check` 通过；Ruff/mypy、OpenAPI双跑、API Client 32/32、Admin 181/181及typecheck/lint/build通过。
- 影响复查补充记录权限不默认授予、写权限不触发 MFA、restricted/K/P/S 边界、软停用保留、会话页额外请求、100 条前端上限和 cursor 筛选绑定缺口；见 `docs/delivery/IMPACT-REGISTER.md` 的 IMPACT-002。

## 2026-10-23 T06-A1H：话术库加固

- quick reply cursor 改为带版本、锚点和筛选指纹的 opaque token；tenant、可见组织、q、enabled、请求组织或锚点范围变化统一 400。
- 话术管理页支持 cursor 加载更多；会话页新增服务端话术搜索。真实浏览器验证首屏100条、加载更多后105条、搜索命中第101条。
- quick reply 请求从会话核心 `Promise.all` 拆出，失败只显示局部警告，不再阻断会话、消息和回复依据。
- 后端新增恶意/筛选变化/失效锚点 cursor 回归；前端新增分页、服务端搜索和故障隔离测试。

## 2026-10-24 T06-A2F：关键词规则与本地扫描

- rev14 `a2f14c0d1e23` 新增 `keyword_rules`、`keyword_rule_versions`、`keyword_hit_sequences`、`keyword_hits`、`keyword_view_baselines`、`keyword_scan_runs`，seed 四个 F09 权限和两个菜单；Alembic metadata 已注册。
- M-only API 提供规则列表/详情/创建/编辑/软停用；POST 使用 CSRF+持久 Idempotency-Key，PATCH/DELETE 使用 CSRF+If-Match。phrase/mode 变化追加不可变版本，enabled-only 更新不新增规则版本。
- 入站和外发 text 消息在消息事务内按当前启用规则匹配，包含 exact/contains casefold 与同规则版本+消息唯一命中；hit 不复制正文。
- 每个成员维护独立 baseline；普通 GET、筛选、刷新与自动刷新不推进，只有“从现在起看新增”显式捕获当前 hit_seq。正文筛选额外要求 `messages.read`，`%`/`_` 按字面匹配。
- `keyword_scan` 通过 JobRun 和独立 keyword worker 执行，范围最长24小时；请求时固定启用规则版本快照，执行前重验发起成员、租户和 `keyword_scan.run`，并按当前 enabled 跳过停用规则。逐消息提交、唯一键去重，初始实现以 generation 防陈旧完成，失败不推进成功水位。
- `/keyword-rules` 与 `/keyword-hits` 替换演示页，接入真实 CRUD、汇总、新增基准、标量筛选、扫描 Job 状态和 10/30/60 秒自动刷新；页面隐藏时暂停 GET。
- API Client 新增十个方法及生成类型；F09 注册表和矩阵转 connected。F07.01 网站客服保持暂缓。
- 浏览器验收发现扫描默认结束时间只精确到分钟，会漏掉当前分钟消息；改为秒级时间并加入回归。另一个问题为 rev14 downgrade 删除外键支撑索引失败；改为随表删除并完成独立库往返。
- 真实浏览器通过：规则 v1、历史消息扫描命中、编辑 v2、显式 baseline、新消息新增、重复扫描不重复、停用后不再新增。临时成员和业务数据已清理。
- 初始验证：Service 634 passed，line 94.33% / branch 82.61%；关键词 service line 95.71% / branch 86.79%，schema 100%/100%，API line 98.77% / branch 83.33%；Ruff、mypy 通过。2026-10-25 预审加固后复跑为 Service 636 passed，line 94.35% / branch 82.63%，关键词 service line 95.88% / branch 86.84%。
- rev14 `upgrade → downgrade rev13 → upgrade → alembic check` 通过，六表/四权限/两菜单 seed 实查；OpenAPI lock 双跑 SHA-256 `ae05e10e…a5e7523` 一致，API Client 33/33、Admin 190/190 及 typecheck/lint/build 通过。
- 证据见 `docs/delivery/API09-T06A2F-LOCAL-MANUAL-TEST.md`，跨功能影响见 `IMPACT-003`；本阶段结束时 REV-015 尚为 pending，后续独立复查结果见下方 2026-10-25 记录。

## 2026-10-25 T06-A2F REV-015 预审加固

- 仓库与任务复核确认 T06-A2F 七项实施任务均已完成并推送，F07.01 继续暂缓，`main` 未合并；剩余门禁为 REV-015 独立技术复查。
- 预审发现 `gap_fill` 只保存模式但沿用调用方起点，与“从最近成功水位补扫”契约不一致；现由服务端读取租户最近成功 watermark，并对替换后的有效窗口重新执行正向和 24 小时校验。
- 预审发现 worker 的 generation 只保护最终状态写入，固定租约过期后旧 worker 仍可写 hit；现每条消息事务先锁 Job，核对 running、generation 和未过期租约并续期，陈旧 worker 在新 hit 前停止。
- 两项回归先在真实 MySQL 上稳定失败，再修复为通过；F09 定向集成更新为 27/27，Ruff、mypy 和 diff check 通过。独立 GPT review 仍为 pending，不因本地预审自动关闭。

## 2026-10-25 T06-A2F REV-015 独立 GPT 技术复查

- 以 `7b4feea` 为审查基线、当前 `feat/t06-a2f-keywords` 未提交修复为对象，使用独立 `gpt-6-sol` 连续复查；前三轮发现 6 个有效问题，均先增加失败回归再修复。
- 规则更新：phrase/mode 相同值不再生成不可变规则版本；资源 CAS 仍按现有 PATCH 语义推进。
- 补扫窗口：`gap_fill` 不再信任客户端结束时间，使用服务器当前时间封顶；积压超过 24 小时按连续窗口逐次推进；未来 range 成功水位不参与当前补扫。
- 扫描容量：worker 从一次载入整个 24 小时消息 ID 改为按 `(occurred_at,id)` 每批 500 行 keyset 读取；rev15 `a2f15d0e2f34` 增加 `messages(tenant_id,occurred_at,id)` 索引。
- 第四轮独立复查结论为“未发现 staged、unstaged 或 untracked 变更中的可执行正确性回归”，确认水位、有限分批、租约、规则版本、模型索引和迁移内部一致；REV-015 转 passed。
- `FLOW-WALKTHROUGHS` 与 `SOURCE-FIELD-DISPOSITIONS` 已复核，F09 业务范围和字段处置未改变；行为细节同步至 API 契约、数据模型、影响与验收记录。F07.01 保持暂缓，`main` 未合并。
- 最终门禁：F09 31/31；Service 640 passed，line 94.36% / branch 82.76%；Ruff、91 个源码文件 mypy 通过；rev15 downgrade/upgrade、索引列顺序和 `alembic check` 通过；API Client 33/33、Admin 190/190，二者 lint/typecheck 和 Admin build 通过。

## 2026-10-25 REV-002/004/014 独立技术复查

- 三路独立审查分别覆盖 API 观测、K 会话只读和话术库；逐条由主代理复核，未直接采信报告。
- REV-004 以失败回归确认 K cursor 锚点未校验连接授权，修复为取数与锚点同时绑定 `resource_scope.connection_ids`；进一步移除 K 会话的原始 external JID 和 K 消息的 caption/file/external message ID，保留已批准正文、联系人展示名和遮罩号码。契约后文 K create/send/媒体模板段标为未来候选，轮换 scope 保持加入数据库回归。
- REV-014 以真实 MySQL RED→GREEN 修复 24 小时过期幂等键、原 If-Match DELETE 网络重试和 `%/_` 字面搜索；并发首建改用 API-key 已验证的无锁预检+唯一键竞争后锁定重读模式。租户/组织/草稿边界保持不变。
- REV-014 仍有发布阻断：设计不默认授予新权限，角色 API 又禁止授予操作者没有的权限；浏览器验收依赖临时数据库赋权。首次授权方案需另行批准，不能把实现验收写成生产可启用。
- REV-002 修复 usage-only 页面被 `api_requests.read` 总门禁阻断；文档明确 `api_requests` 是有效 K 鉴权后的尽力运行观测，列明不记录的拒绝类别、写入失败语义和调用方可复用 trace。全租户 UUID 可见范围与 DEC05 保留清理继续阻断生产。
- 最终门禁：Service 全量 **644 passed**；独立覆盖率门禁 line **94.47%** / branch **82.90%**；Alembic `upgrade head` 与 `check` 通过；Ruff、91 个源码文件 mypy、API Client 33/33、Admin 191/191、两端 typecheck/lint 和 Admin build 通过。运行时 OpenAPI 双跑 SHA-256 `ab37159f526201d0b54b3743d2742792b4953827a8d2d5a338638dbf44a06727`，手写 OpenAPI 与生成类型已同步。
- 当前状态：REV-004 passed；REV-002 reviewed/release-blocked；REV-014 reviewed/release-blocked；REV-001/main 合并未触碰。

## 2026-10-25 REV-001 全功能分支技术复查

- 审查 `main=dff82b4..feat/t06-a2f-keywords` 的后端、迁移、权限、前端接入状态、OpenAPI、基础设施和浏览器验收脚本；未扩大功能范围，未合并 `main`。
- RED→GREEN 修复四类运行问题：K 与 P/S Cookie 可混用；connection worker 忽略 `next_retry_at` 且处理目标未绑定 tenant；迟到 open/connecting 可复活 revoked；rev8–rev14 downgrade 留下孤立 role_permissions。
- RED→GREEN 加固两处验收假阳性：T05-A 必须逐项符合冻结 HTTP 状态；F06.02A 必须幂等返回同一消息且真实推进到 delivered/read，failed/unknown/超时不再退出成功。
- 全量门禁：Service 670 passed，line 94.55% / branch 82.94%；真实 MySQL 定向 18/18，验收判定 20/20；Ruff、91 个源码文件 mypy、Alembic upgrade/check、OpenAPI 锁 4/4 通过；API Client 33/33，Admin 191/191，两端 typecheck/lint 与 Admin build 通过。
- 独立代理模型通道尝试返回 402/404，未产生可采信报告，也未冒充独立复查；本次结论来自当前代理逐项审查与实际门禁。`FLOW-WALKTHROUGHS` 和 `SOURCE-FIELD-DISPOSITIONS` 已复核，本次没有改变来源字段处置。REV-001 技术复查通过，但合并仍等待用户决定；REV-002/DEC05 与 REV-014 产品阻塞保持不变。

## 2026-10-25 REV-002 / REV-014 / DEC05 收口

- REV-014 采用受控部署 bootstrap。新增 CLI 对现有租户和角色完整校验后一次性追加 `quick_replies.read/write`、`keyword_rules.read/write`、`keyword_hits.read`、`keyword_scan.run`；只有实际变化时递增绑定成员 `authz_version`，每次执行写 system actor 平台审计。
- REV-002 冻结租户内明细访问：`api_requests.read` 可见内部 UUID/trace；usage-only 默认且只允许 route 聚合，身份维度还需明细权限。前端隐藏无权使用的 API key、Actor ID 和按 Actor 控件。
- DEC05 冻结分域保留、单区域显式部署、每日备份保留 30 天以及 RPO<=24h/RTO<=8h 目标。rev16 与有界 CLI 已实现 `api_requests` 90 天清理；其他域只冻结策略，未伪报已实现。
- REV-002/014 转 passed，DEC05 转 approved；REV-005 仍需真实容量/慢查询证据，OPS-001 仍需具体地区、备份和恢复演练。`main` 未合并。
- 最终门禁：真实 MySQL Service 678 passed；line 94.56% / branch 83.01%；rev16 downgrade/upgrade/check 1/1；OpenAPI 锁 4/4；Ruff、mypy 92 文件；API Client 33/33；Admin 191/191、typecheck/lint/build 全通过。pytest 在写既有 `Service/coverage.json` 时因该文件属于 `nobody:nogroup` 返回退出码 3；本次 `.coverage` 数据完整并已导出到 `/tmp` 通过独立覆盖门禁，测试本身无失败。

## 2026-10-25 main 合并与 REV-005 容量审核

- 用户批准将可合并分支合入 `main`；`feat/t06-a2f-keywords` 已以 fast-forward 从 `dff82b4` 推进到 `58ae02d` 并推送，最终 `main` 与 `origin/main` 均为 `58ae02d290b1a4a9fd173911a5e9ecaee31e8080`。合并后重新执行真实 MySQL Service 678 passed、line 94.56% / branch 83.01%、Ruff、mypy、API Client 33/33、Admin 191/191、typecheck/lint/build，全部通过。
- REV-005 使用独立 MySQL 8.4.11 数据库和 1,000,000 条合成 `api_requests` 实测：10 tenants、100 actors、20 routes、120 天分布，数据与索引大于 128 MiB InnoDB buffer pool。明细分页、actor/route 聚合和清理领取均命中预期索引；20 次重复查询 p95 分别为 1.801/95.145/95.942 ms。
- 固定时点共有 241,657 条过期记录；先运行 5 批后停止，再恢复 20 批并收敛，10,000 行批次 p95 2,126.919 ms、约 5,612.8 rows/s。并发明细查询 20,296 次 p95 2.491 ms，无超时或死锁；cutoff 边界行保留，现有 CLI 按实际时钟再次运行后收敛到 deleted=0。
- REV-005 转 passed，证据见 `docs/delivery/REV005-API-REQUEST-CAPACITY-REVIEW.md`。该结论是本地代表性容量技术审核，不替代 OPS-001 的生产机器规格、慢查询采集、备份和恢复演练；DEC05 其他域物理清理仍未实现。

## 2026-10-25 DEC05 分域保留清理实现

- rev17 `c4f7a9b1d2e3` 增加身份、支持、审计和关键词终态清理索引；模型 metadata 与迁移一致。
- 身份域按 expires/revoked/consumed/locked 的真实终态时间清理，平台会话仍被 S 会话引用时跳过。
- 支持域按 session→request→grant 顺序清理，pending 申请和仍被子记录引用的 grant 保留；dry-run 会模拟同批子记录删除。
- 审计域仅通过受控 CLI 清理 365 天前记录，不开放 HTTP 删除，也不写新的清理审计行。
- 关键词域先删 90 天前 hit，再删除至少 365 天且不被当前规则或 surviving hit 引用的版本，最后删除关联终态 Job 的旧 scan run。
- `scripts/purge_dec05_retention.py` 支持单域/all、batch/run 上限、dry-run 和结构化 JSON；真实 MySQL all-domain dry-run 已通过。
- 验证：DEC05 合并保留套件 15 passed；真实 MySQL isolated rev16→rev17 downgrade/upgrade/check 通过；全量后端 693 passed，line 94.69% / branch 83.10%；Ruff、98 文件 mypy 和 `alembic check` 零漂移通过。没有 API 契约变化，因此 OpenAPI/生成类型不变。
- 本批不关闭 OPS-001：生产调度、机器规格、慢查询监控、备份和恢复演练仍需真实部署证据。

## 2026-10-25 F07.01-A 网站客服管理端

- rev18 `d5a8b0c2e4f6` 新增 visitor_conversations、visitor_messages、visitor_conversation_views，以及 visitor_conversations.read/write/assign 三个 M 权限和 customer-service 菜单；publication_id/visitor_session_id 在 A 保持内部可空/无公开 FK。
- M-only API 实现列表/详情、claim/transfer/wait/resolve/close、消息历史与幂等 member 消息、`message_id` 驱动的本人已读和 hide-before；所有状态迁移按 If-Match CAS，跨租户统一 404。
- `/customer-service` 从演示页替换为真实管理页；F07.01-A 注册表转 connected，F07.01-B/T09 继续 planned。
- 浏览器验收使用两名合成客服和内部创建的两条会话。A claim 不代标已读，明确 read/hide 后仅影响 A；A 转交 B 后，B 仍看到原始未读 1。B 随后完成 waiting→resolved→closed。
- 浏览器发现动作表提取 API 方法后丢失 `this`，修复为客户端实例显式调用并补组件回归。另将 Vite API proxy 改为可由 `VITE_API_PROXY_TARGET` 配置，默认仍为 8100。
- 验证：rev18 isolated migration + downgrade/upgrade/check 通过；Service 全量 698 passed，line 94.52% / branch 82.51%；web-support+contract tests 9 passed；API Client 34 passed；Admin 195 passed、typecheck/lint/build 通过；Ruff、103 文件 mypy、Alembic check 通过；OpenAPI lock 双跑 SHA-256 `4c3a6b77f46f96b5843e6a6cc2e8483559fbc029f4c04d9606571f87818164cd`；真实 Chrome 证据见 `docs/delivery/API07-F0701A-LOCAL-MANUAL-TEST.md`。

## 2026-10-26 F10-A 联系人与同意内核

- rev19 `e6b9c1d3f5a7` 为 contacts 增加 JSON tags，新增 append-only consent_events，索引 `tenant_id,contact_id,purpose,occurred_at,id`，并 seed `contacts.read/write/pii.read/consent` 与联系人/同意菜单。没有建立独立 contact_tags 表。
- 后端实现 M-only 联系人列表/创建/详情/If-Match CAS 编辑和追加式同意历史/写入/退订。号码用 `phonenumbers` 规范化为 E.164；默认仅返回遮罩，只有 `contacts.pii.read` 返回完整号码；跨租户和擦除联系人统一 404。
- 同意最终状态按同一 purpose 的 `occurred_at DESC,id DESC` 推导。真实 MySQL 回归先复现“较晚 withdraw 后追加较早 grant 错误解除 suppression”，修复后只更新联系人，历史仍完整保留；opt-out 通过同一追加路径生效。
- API Client 增加联系人/同意七个方法与生成类型；`/contacts`、`/consents` 从通用演示页替换为真实页面，支持搜索、标签、联系人 CAS、同意历史、grant/withdraw、opt-out、trace 和权限控制。`/contact-imports` 继续保持 demo-only。
- 隔离 MySQL 与 Chrome 实测：管理员创建/编辑/搜索/tag、grant→withdraw→opt-out 通过；只读成员仅见 `+86****1234`，无新建/编辑入口。证据与三张截图见 `docs/delivery/API10-F10A-LOCAL-MANUAL-TEST.md`。
- 验证：contacts 真实 MySQL 4 passed；Service 全量 **702 passed**，line **94.51%** / branch **82.09%**；rev19 独立库 upgrade→downgrade→upgrade→`alembic check` 与验收库 `alembic check` 通过；Ruff、mypy 108 文件通过；OpenAPI lock 4/4，运行时连续导出 SHA-256 `f6b01596838bc51b2c8eafb345febe013dbebbc70929e248b74bbd0893d78eaf`；API Client 35/35，Admin 205/205，typecheck/lint 与 Admin build 通过。
- F10-A 注册表转 connected；文件导入/导出、公开订阅核验、活动受众和营销发送仍归后续。REV-016 已完成本地代码/契约/浏览器审查，独立 GPT 复查因额度暂不可用保持 pending，不合并 `main`。

## 2026-10-26 F10.01-A 联系人手工导入

- rev20 `f7ca0b2d4e61` 新增 `contact_imports`、`contact_import_rows`、`contacts.import` 和联系人手工导入菜单。F10.01-A 只实现 manual source；不建立占位 `file_id`，文件来源留给 F10.01-B。
- 手工创建支持号码列表/结构化行、最多 1,000 行、有效 E.164 AES-GCM 快照、非法原文不落库、默认掩码/PII 权限、cursor 和持久 Idempotency-Key。
- 独立 `contact_import_worker` 实现 validation/apply Job、`FOR UPDATE SKIP LOCKED` 领取、租约 generation、权限重验和中途恢复；Compose 已增加常驻 `contact-import-worker`。
- 校验只生成行结果，不创建联系人。完全重复自动折叠；变量冲突要求显式选择并重新校验。已解决冲突的选中行转 valid，未选行转 duplicate 并保留 `VARIABLE_CONFLICT,CONFLICT_NOT_SELECTED`。
- 确认使用 If-Match、source/config hash 和持久幂等；应用阶段复用 tenant+phone 既有联系人，不覆盖名称、标签、来源、同意、退订、suppression 或擦除状态。apply 时已擦除联系人转行错误，valid 计数同步转 error。
- `/contact-imports` 从固定演示替换为真实手工导入页面，刷新可通过 URL Import ID 恢复 validation/processing；文件上传入口明确属于 F10.01-B，F11 营销发送没有开启。
- 真实 Chrome 使用 6 行混合数据通过：确认前新号码联系人 0；冲突选择、processing 刷新、完成后新联系人 2；既有退订联系人仍 suppression 且名称未覆盖；非 PII 身份只看到掩码。
- 验证：contact-import 真实 MySQL 12 passed，联系人合并定向 16 passed；Service 全量 **714 passed**，line **93.82%** / branch **81.43%**；rev20 downgrade/upgrade/check 与验收库 `alembic check` 通过；Ruff、mypy 115 文件、Compose config 通过；OpenAPI lock 4/4，运行时双跑 SHA-256 `fed45063017d68267f29c776446cb4fa597e7b7d7e611e88a22238cb58ca7ec3`；API Client 36/36；Admin 209/209，typecheck/lint/build 通过。
- 证据见 `docs/delivery/API10-F1001A-LOCAL-MANUAL-TEST.md` 与三张 Chrome 截图；REV-017 本地审查通过，独立 GPT 复查仍 pending，不合并 `main`。

## 2026-10-26 F20.01-A 私有联系人文件核心

- rev21 `a8d10e3f5b72` 新增 tenant-private `files`、`files.read/write` 与文件菜单；本批只开放 `purpose=contact_import`、CSV/XLS/XLSX 和 10 MiB 上限。
- 上传采用 15 分钟 intent、256-bit 单对象 capability、只存 token SHA-256；PUT 绑定同租户创建人/M 会话/CSRF，流式写 `.part`、硬限长、SHA-256 和真实类型探测，成功后才原子进入隔离区。
- complete 重读隔离字节复核 hash/size 后创建 `file_scan` Job；独立 `file_scan_worker` 使用 `FOR UPDATE SKIP LOCKED`、租约 generation 和扫描前后 `files.write` 复验。clean 才 ready；感染 rejected 并清理字节；扫描/存储错误最多 3 次后 failed。
- `GET /files`/`{id}` 只返回安全元数据并使用租户 cursor；F10.01-B handoff 仅暴露 `{file_id,sha256,status}`，scanning/rejected/跨租户拒绝。
- 本地 Compose 增加健康门控 ClamAV 与独立 `file-scan-worker`。真实扫描先暴露 `OK` 被误映射为 invalid，RED→GREEN 修复；随后用 ClamAV 可递归识别的 XLSX 内嵌 EICAR 验证 rejected/`FILE_INFECTED`。
- 隔离 Chrome 通过真实 M 会话完成 clean→ready、token 重放 404、MIME 不符 400、XLSX/EICAR rejected 和敏感字段缺席检查；API Client 增加 5 个私有文件方法，registry 增加 API-only F20.01-A connected，`/files` 产品页仍保持 demo-only。
- 最终门禁：F20 文件域 20 passed；Service 全量 **735 passed**，独立覆盖率 line **93.19%** / branch **80.16%**；rev21 upgrade→downgrade→upgrade→`alembic check` 通过；Ruff、mypy 124 文件、Compose config 通过；OpenAPI lock 运行时双跑 SHA-256 `ef180de3dd33578221d45dabb737778466f4f28f0729d851ed941aa5b4ab1d8b`；API Client 37/37，Admin 209/209，typecheck/lint 与 Admin build 通过。
- 证据见 `docs/delivery/F20.01A-PRIVATE-FILE-CORE-TEST.md`、验收 JSON 与 Chrome 截图。F20.01-A 转 connected；通用 F20 产品页、下载票据/字节网关、删除/引用/保留、品牌素材、公告/字典和 F10.01-B 仍未完成，AC20.01 完整下载链不标通过。当前分支不合并 `main`。
- 设计复查记录为 REV-018：安全核心无明显过度设计；`GET /files` cursor、capability 轮换幂等、存储 protocol、内部状态和预留 `expires_at` 属于轻度超前但保留。结论与扩张边界见 `docs/delivery/F20.01A-OVERDESIGN-REVIEW.md`；独立复查和 `main` 合并仍未获批准。

## 2026-10-26 F10.01-B 文件联系人导入

- rev22 `b41f7c9d2e10` 为 `contact_imports` 增加 tenant-bound `file_id`、持久 mapping、manual/file source shape CHECK 和 tenant/file 索引；`mapping=None` 使用 SQL NULL，避免手工来源被 JSON `null` 误判。
- 新增 CSV/XLS/XLSX 有界解析器：10 MiB、1,000 行、50 列、ZIP 条目/解压/压缩比预算、UTF-8、公式拒绝和稳定行级 `input_errors`；有效文件来源直接复用手工导入的加密快照、validation、冲突选择、apply 和刷新恢复内核。
- POST `/contact-imports` 与 GET `/contact-imports/files/{file_id}/columns` 要求 M 会话、`contacts.import`+`files.read`、CSRF/持久幂等和同租户 ready File。manual-v1 与 csv/xls/xlsx-v1 分开，原手工 source/config hash 保持稳定。
- `/contact-imports` 增加真实文件模式和三项权限判断、客户端 10 MiB/扩展名校验、SHA-256、私有上传、ClamAV 扫描轮询、列/自定义变量映射，以及原冲突/确认 UI；registry 与页面转 `connected`。
- 真实 Chrome 使用合成 CSV、XLS、XLSX 分别完成上传→扫描 ready→冲突选择→确认→completed→刷新恢复；pending File 返回 `409 FILE_NOT_READY`。三个格式各产生 1 个 completed Import 和 2 个联系人，共 6 个联系人、0 个同意事件、0 条消息。
- 覆盖率首跑暴露 branch 79.80% 未达门槛；新增文件行级错误、ready 存储缺失和过期幂等记录三条集成测试后通过，没有放宽门槛。
- 最终门禁：Service **763 passed**，line **93.14%** / branch **80.06%**；rev22 upgrade→downgrade→upgrade→`alembic check` 通过；Ruff、mypy 125 文件、Compose config 通过；OpenAPI lock 双跑 SHA-256 `675c0c7add9bc3d511a0d5cd8310c46d6c44869d64c7c4f7125aa06478f1ed92`；API Client 38/38，Admin 212/212，typecheck/lint/build 通过。
- 证据见 `docs/delivery/API10-F1001B-LOCAL-MANUAL-TEST.md`、验收 JSON 与 Chrome 截图。F10.01-B 转 connected；F10.01-C 错误下载、F10.03 导出、通用 F20 `/files` 页、下载票据和删除/保留仍未完成；当前分支不合并 `main`。

## 2026-10-26 F10.01-C / F20.01-B Import 错误清单下载

- rev23 `c52a8e0f3d21` 新增 `export_jobs`、`download_tickets`，并把内部 `files.purpose` 扩展为 `contact_import/export`；rev23 `version` 列与 `IDMixin` 一致使用 MySQL `UNSIGNED`，迁移测试和全库 counter 契约先失败后修复。
- POST `/exports` 只接受 `dataset=import_errors`；GET `/exports/{id}` 返回 Job 关联状态。独立 `export_worker` 使用 Job lease/generation，生成 UTF-8 BOM CSV，固定字段白名单、号码遮罩、公式前缀转义、最多 1,000 行/10 MiB，并创建 24 小时内部 export File。
- 导出只包含 error/duplicate/conflict 行，不包含 valid 行、完整 E.164、原始非法输入、storage key、对象存储 URL 或请求秘密。执行前和执行中重验当前 `contacts.import`；撤权使 Job 失败。
- POST `/exports/{id}/download-tickets` 生成最长 60 秒 ticket，数据库只存 SHA-256；GET/HEAD `/file-downloads/{ticket}` 每次重验 tenant、member、M auth session、当前权限、export/File 状态与到期，支持同会话单段 Range，禁止 302 和对象存储地址。
- `/contact-imports` 增加“下载错误清单”，轮询 export Job、读取 Export、申请 ticket 并以当前会话打开下载 URL；页面边界文案同步说明短时票据与未接入的联系人全量导出/通用文件下载。
- 真实 Chrome 使用全新合成租户 `f10b-526998df` 和 4 行 Import `451aa78b-8823-49f3-a226-d913e6af1a0e` 完成下载；CSV 239 bytes、`total=4/valid=2/error=1/duplicate=1/conflict=0`，BOM 和 `'=SUM(1,1)` 公式防护通过，HEAD `200`、Range `206`，同成员新认证会话使用旧 ticket 返回 `403 DOWNLOAD_SUBJECT_MISMATCH`。
- 浏览器验收首次因权限异步加载后过早查找控件而失败，脚本增加目标 radio 显式等待后通过；页面截图还发现旧的“错误导出不在本切片”文案，补 UI 断言 RED→GREEN 后重新 Chrome 验收。
- 全量门禁首跑暴露 rev23 手写 `version` 列未跟随 `IDMixin` 使用 MySQL `UNSIGNED`；rev23 测试与全库 counter 契约先 RED，迁移改为 `mysql.INTEGER(unsigned=True)` 后 GREEN。覆盖率首跑 branch 79.60%，通过补齐 ticket/worker/CSV 的业务失败分支升至 80.07%，未降低门槛。
- 最终门禁：Service **790 passed**，line **93.07%** / branch **80.07%**；export/ticket 定向 26 passed；rev23 往返/check、OpenAPI lock 4/4 与双跑 SHA-256 `9db51ba45b80bec79828f60cb40532c2f7817afe8b9e6f1ef4835d0db2ec1cc9`、API Client 39/39、Admin 213/213、typecheck/lint/build、Ruff、mypy 132 文件、Compose 和 diff check 通过。
- 证据见 `docs/delivery/API10-F1001C-LOCAL-MANUAL-TEST.md`、验收 JSON 与真实 Chrome 截图。F10.01-C/F20.01-B 转 connected；F10.03 联系人全量导出、通用 F20 `/files` 页面、任意 File ticket、公开下载和物理清理继续后续，当前分支不合并 `main`。

## 2026-10-26 F10.03-A 授权联系人导出

- 用户批准 DEC15；rev24 `e14b8c7d925a` 将 export dataset CHECK 扩展为 `import_errors/contacts`，降级时按 ticket→file→export 顺序清理新增数据。
- `/exports` 改为 dataset 判别联合：联系人导出要求 `contacts.read`，完整号码模式额外要求当前 `contacts.pii.read`；固定字段为 contact_id/phone/phone_masked/display_name/tags/source/suppressed/version/created_at。
- 联系人过滤只允许 exact tag/source 与 Boolean suppressed；擦除联系人排除，按 created_at,id 稳定排序。默认 phone/phone_masked 均遮罩，显式 PII 模式下 phone 为 E.164。
- 共用 CSV 编码限制 10,000 行/10 MiB、UTF-8 BOM 与公式前缀防护；export worker 按 dataset 加载，权限撤销时 Job 失败且不产出可用文件。
- detail、ticket 和 GET/HEAD/Range 不再硬编码 contacts.import，而是从存储 dataset 和 include_full_phone 推导当前 requires；完整号码 ticket 在 PII 撤销后返回 403。
- API Client 增加通用 `createExport`；`/contacts` 增加导出对话框、tag/source/suppressed、默认脱敏说明和仅 PII 权限可见的完整号码选项。
- 真实 Chrome 使用遮罩成员下载 369-byte CSV、PII 管理员下载 375-byte CSV，验证公式防护、擦除/lead 排除、HEAD 200、Range 206 和跨会话 403。种子脚本首次因 User→Membership 插入顺序触发 FK，修正为先写 User 后重跑通过。
- 最终门禁：Service **808 passed**，line **93.12%** / branch **80.19%**；API Client 40/40，Admin 215/215，OpenAPI lock 4/4 与双跑 SHA-256 `553d6a06de2ec262849159375e57397addae41092a5a5497e208a619350f9e8b`，Ruff、mypy 135 文件、Compose 与 diff check 通过。
- 证据见 `docs/delivery/API10-F1003A-LOCAL-MANUAL-TEST.md`、验收 JSON 与真实 Chrome 截图。F10.03-A 转 connected；F20.02 物理清理/引用删除和通用 `/files` 页面仍为后续，当前堆叠分支不合并 `main`。

## 2026-10-26 F20.02-A 私有文件引用保护与安全删除

- 用户批准 F20.02-A。File DTO 增加 Contact Import/Export 白名单引用；`GET /files` 接受 `contact_import/export`、状态和 cursor，不暴露 storage key、路径、filters 或行内容。
- `DELETE /files/{id}` 要求当前 `files.write`、CSRF、If-Match 和持久 Idempotency-Key；只允许 ready/rejected/failed 且无引用 File，处理中返回 `FILE_STATE_CONFLICT`，活动引用返回 `RESOURCE_IN_USE`。
- 同一键与同 File/version 返回同一 `file_delete` Job，异意图 409；失败 Job 不被后续新请求复用。该命令只返回 202，真实完成由独立 worker 决定。
- 新 `file_delete_worker` 使用 Job 租约 generation，在字节删除前后重验成员权限、File 版本、状态和引用；文件系统 I/O 不占数据库事务，最终 File/Job 状态在第二次锁后提交。FileNotFound 幂等成功，其他存储错误 fail Job 且保留 metadata。
- Contact Import 在 ready handoff 时拒绝活动删除 Job；最终落库事务再锁定 File、复验解析时版本/hash/MIME，关闭删除与引用创建竞态。
- `/files` 从固定演示替换为真实列表、引用、权限、CAS 删除、Job 轮询、加载更多和 trace 错误页；无 demo fallback。F20.02-A 独立登记 connected，F20 通用行只保留公告/字典 demo。
- 真实 Chrome 通过 Contact Import/Export 引用阻断、scanning 409、跨租户 404、同键同 Job、API 与 UI 删除、connected banner 和“已删除”状态；磁盘核对确认两个目标字节消失、引用和 scanning 对象保留。
- 首轮全量误与定向 MySQL 测试并发，`clean_tables` 互相清库导致结果无效；停止残留 pytest 后串行重跑。首轮干净套件 820 passed + 1 条审核台账旧分支断言失败，更新为 F20.02-A 后最终 **821 passed**。
- 最终门禁：Service **821 passed**，line **92.78%** / branch **83.71%**；F20.02-A 定向删除 API/worker 10 passed；rev24 无 schema 变更，`alembic check` 无新操作；OpenAPI 双跑 SHA-256 `14cc93025da71da9a1df019217a487de4d9aa05dba68d1fe1127cc466ba0cbb5`；API Client **41/41**、Admin **219/219**、typecheck/lint/build、Ruff、mypy 137 文件、Compose 与 diff check 通过。
- 证据见 `docs/delivery/F20.02A-FILE-SAFE-DELETE-TEST.md`、验收 JSON 和真实 Chrome 截图。F20.02-A 转 connected；F20.02-B 自动到期/批量保留/隐私擦除继续后续，REV-022 独立 GPT 复查 pending，当前堆叠分支不合并 `main`。

## 2026-10-27 F20.02-B1 到期 Export File 自动清理

- 用户批准继续 F20.02-B1。rev25 `f2002b1a` 新增 `(purpose,status,expires_at,id)` 索引，File DTO 增加 `expires_at`；无其他 schema 变化。
- 只选择 File/Export 均到期、File ready、owner `export_generate` Job succeeded 的 Export File；Contact Import、未到期、missing/non-succeeded owner 与额外引用不进入清理。
- 新增系统 `file_delete` Job 分支、有界 retention selector、dry-run/max-runs CLI、独立 `file-retention-worker` 和 Compose 60 秒调度。系统 initiator 不通过 HTTP 暴露，worker 仍复核版本、到期、唯一 Export 所有权、引用和 generation。
- `/files` 只在 File 与 Export 均到期且 owner Job succeeded 时显示“已到期，等待清理”；owner pending 不误报，删除后显示“已删除”。
- 真实 Chrome/CLI 验收：dry-run 候选 1、正式入队/处理 1；到期对象字节消失，未到期、Contact Import、owner pending 三个对象及状态保留。常驻 worker 验收期间短暂停止以固定预清理状态，完成后重新启动。
- 首轮全量复现旧 File DTO 精确字段断言缺少 `expires_at`；补入字段后干净重跑。最终 Service **836 passed**，line **92.80%** / branch **83.51%**；rev25 current/check、OpenAPI 双跑 SHA-256 `99461af8b69a5c8d8a271a10921057bcfb0062a70ce499d5a981786892d54781`、API Client 41/41、Admin 221/221、typecheck/lint/build、Ruff、mypy 139 文件、Compose 与 diff check 通过。
- 证据见 `docs/delivery/F20.02B1-EXPIRED-FILE-RETENTION-TEST.md`、验收 JSON 和真实 Chrome 截图。F20.02-B1 转 connected；F20.02-B2 隐私擦除、文件配额、任意 File 下载/预览和备份删除继续后续，REV-023 独立 GPT 复查 pending，当前堆叠分支不合并 `main`。

## 2026-10-27 F20.02-B2A 私有 File 下载票据

- 用户批准 DEC16 与 F20.02-B2A。Contact Import 原文件下载要求当前 `files.read + contacts.import + contacts.pii.read`；Export 继续按 owning dataset 要求 `contacts.import` 或 `contacts.read`，完整号码模式额外要求 PII。
- 复用 `download_tickets`，无新 migration。新增 `POST /files/{id}/download-tickets`，票据最长 60 秒、只存 SHA-256、绑定 tenant/member/M auth session；既有 Export ticket 和 GET/HEAD/Range 网关委托同一 purpose-aware issuer/policy。
- 签发和每次读取都复核 ready File、活动 `file_delete`、唯一 Export owner、成功的 `export_generate` JobRun、Export/File 到期和当前成员权限；Contact Import 的 upload token 过期不影响已上传 ready File。
- `/files` 增加真实“私有下载”；页面只打开服务端返回的 `/api/v1/file-downloads/{ticket}`，不构造 storage path、公开分享或固定下载 URL。API Client 与 OpenAPI/生成类型同步。
- 真实 Chrome 完成 42-byte 全量下载、HEAD、Range 206/10 bytes；缺 PII 成员和同成员新认证会话复用旧 ticket 均返回 403 `DOWNLOAD_SUBJECT_MISMATCH`。
- 首轮全量发现既有 developer fixture 在 TOTP 30 秒边界生成/校验跨窗；改用安全区 `_totp_now` 并复跑单例通过，生产零漂移校验保持。分支覆盖首跑 79.86%，通过补齐未知 File/用途、无效 Export ownership 和缺少 member identity 分支升至 80.10%，未降低门槛。
- 最终门禁：Service **845 passed**，line **92.85%** / branch **80.10%**；rev25 current/check、OpenAPI 双跑 SHA-256 `9408a82dca2321b149d0208413ae3f25a5df75b8ebb26d3c7cb2cb2d321bce21`、API Client **42/42**、Admin **224/224**、typecheck/lint/build、Ruff、mypy 139 文件、Compose 与 diff check 通过。
- 证据见 `docs/delivery/F20.02B2A-PRIVATE-FILE-DOWNLOAD-TEST.md`、验收 JSON 和真实 Chrome 截图。F20.02-B2A 转 connected；隐私擦除、配额、preview/缩略图、公开分享和 S/P/K 下载仍待后续，REV-024 独立 GPT 复查 pending，当前堆叠分支不合并 `main`。

## 2026-10-27 F20.03-A 公告发布核心

- 用户要求“规划后开始”；按 superpowers 先提交 docs-only TDD 计划，再完成公告发布核心。字典继续独立归 F20.03-B，未混入本批。
- rev26 `a4d7e9c1b260` 新增 `announcements`、`announcement_audiences`、`announcements.read/write` 权限和公告菜单。Create 始终为 draft，使用持久 Idempotency-Key；PATCH/DELETE 使用精确 If-Match。
- 每条公告要求至少一个去重、同租户、enabled 组织；空 audience 不表示全租户。正文只按安全纯文本展示，不执行 HTML；发布要求到期时间晚于服务端当前时间，DELETE 只停用并保留历史。
- `/announcements` 从固定演示替换为真实列表、组织选择、草稿创建、编辑、发布、停用、过期状态和 trace 错误；只读成员无写入口。API Client、OpenAPI 和生成类型同步。
- 真实 Chrome：草稿 `v1` → 发布 `v2` → 编辑 `v3` → 停用 `v4`；两个显式组织 audience 正确、HTML 以文本显示、只读成员无写入口、另一租户读取返回 404。
- 定向公告 API/rev26 13 passed；最终 Service **859 passed**，line **92.87%** / branch **80.09%**；rev26 head/check 与 downgrade/upgrade、OpenAPI 双跑 SHA-256 `82c2d72d3f1fbc670c5934949b1e6bb9696f06bc4dcd2da4ef1fcc0cd313b2d8`、API Client **43/43**、Admin **229/229**、Ruff、mypy 144 文件、全 workspace typecheck/lint/test/build 和 Compose 通过。
- 证据见 `docs/delivery/F20.03A-ANNOUNCEMENTS-TEST.md`、验收 JSON 和真实 Chrome 截图。F20.03-A 转 connected；F20.03-B 字典、平台全局公告、附件、公开投递/通知/分析继续后续，REV-025 独立 GPT 复查 pending，当前堆叠分支不合并 `main`。

## 2026-10-27 F20.03-B 字典值管理

- 用户审阅漂移分析后要求开始。先修正前端矩阵/接入图中公告与文件状态过期描述，冻结固定类别、code 不可变、无伪引用计数和历史抽屉的边界。
- rev27 `b5e8f0d2c361` 新增 `dictionaries`、`dictionaries.read/write` 和字典菜单。`tenant+category+code` 唯一；PATCH 只允许 label/enabled，code 与 category 创建后不可修改。
- `contact_source/service_region/customer_tier` 为固定类别；其中 service_region 仅是显示标签，不替代 F13 ISO2 地区规则。Create 使用持久 Idempotency-Key，code 统一小写；列表 q/category/enabled 使用筛选绑定 cursor。
- `/dictionaries` 从演示页替换为真实列表、创建、编辑、启停、分页、权限控制和 trace 错误。旧演示 pseudo-referenceCount 与“历史引用”抽屉移除，页面明确说明业务消费者自行保存历史标签快照。
- 真实 Chrome：`Offline_Event` 归一化为 `offline_event`；编辑 v2、停用/启用至 v4；重复 code 和旧 If-Match 均 409；只读成员无写入口；另一租户 404。
- 全量首跑功能 870 passed，但 branch 79.77% 未达门禁；补齐 missing row、PATCH 输入、enabled filter、陈旧 cursor anchor 和缺 member identity 分支后达到 **873 passed / line 92.83% / branch 80.11%**，未降低阈值。
- 最终门禁：rev27 head/check、OpenAPI 双跑 SHA-256 `5471bd8522fbe17907392bd604bd9a82efcfb3d161bf9f4f4c43c590fb10be82`、API Client 44/44、Admin 233/233、全 workspace typecheck/lint/test/build、Ruff、mypy 149 文件、Compose 与 diff check 通过。
- 证据见 `docs/delivery/F20.03B-DICTIONARIES-TEST.md`、验收 JSON 和 Chrome 截图。F20.03-B 转 connected；真实消费方历史快照、平台全局字典、任意/层级类别继续后续，REV-026 独立 GPT 复查 pending，当前堆叠分支不合并 `main`。

## 2026-10-27 F21.01-A 租户审计只读查询

- 用户批准 F21.01-A 计划并要求开始。先修正漂移：审计数据模型补齐 `actor_type`、可空 `resource_id` 与 `success/failure`；审核登记改用连续 `REV-027`；前端只描述已冻结的 actor/action/time/result 过滤。
- rev28 `d2a7f9c4e610` 新增 `(tenant_id,action,created_at,id)` 索引、`audit.read` 和审计菜单。`audit.read` 命中 `ADMIN_PERMISSIONS`，持有者登录必须 MFA；restricted 会话不保留该权限。
- M-only `GET /audit-logs` 从当前 M 会话取得 tenant，支持 actor/action/from/to/result/limit/cursor；actor/action/result 精确过滤，时间窗为 UTC 且包含边界，cursor 绑定 tenant 与完整过滤条件。
- DTO 只输出白名单字段；读侧再次清理 legacy JSON 中的 token/cookie/authorization/secret 等禁止键。跨租户返回空结果，无权限 403，无会话 401。
- `/audit-logs` 从演示页替换为真实 API 页面，支持服务端过滤、分页和详情；无伪造全量计数、修改、删除、审计清空、导出或 demo fallback。F21 其余日志/任务/隐私页面继续 demo-only。
- 真实 Chrome 使用真实支持审批产生 `support_access.approve`。审批返回 201，页面过滤 1 行；trace、actor、result 和脱敏差异匹配；`Cache-Control: private, no-store`；只读成员可见；无权限 403；跨租户 0 行；口令、TOTP、Cookie 和 CSRF 值未出现。
- 浏览器首轮将 `el-date-picker` 关闭面板中的隐藏“清空”按钮误判为页面 mutation。验收脚本改为只统计可见按钮，页面输入移除易混淆的 clearable，明确保留“重置”筛选动作。
- 最终门禁：Service **882 passed**，line **92.88%** / branch **80.15%**；rev28 upgrade→downgrade→upgrade→check 通过；OpenAPI 双跑 SHA-256 `0bbee5bb93c9d08496979a20d14b279069642d3268527f228a698df602d8eaf2`；API Client **45/45**、Admin **238/238**、全 workspace lint/typecheck/test/build、Ruff、mypy 153 文件、Compose 和 diff check 通过。
- 证据见 `docs/delivery/F21.01A-AUDIT-LOG-READ-TEST.md`、acceptance JSON 和 Chrome 截图。F21.01-A 转 connected；AC21.01 的登录失败、角色撤销、通知重试，以及 F21 运行日志/Job/隐私/运维仍为后续。REV-027 独立复查 pending，不合并 `main`。

## 2026-10-27 F21.02-A 租户 Job 只读查询

- 用户批准 F21.02-A 计划并要求开始。契约冻结新增 `jobs.read`，同时明确现有 `GET /jobs/{id}` 保持会话租户可读，避免破坏邀请、导出、文件和连接流程的 `status_url`。
- rev29 `e3b8a1c5d720` 新增 `(tenant_id,created_at,id)`、`(tenant_id,status,created_at,id)`、`(tenant_id,kind,created_at,id)` 三个索引、`jobs.read` 和 Job 菜单；权限纳入管理员 MFA。
- M-only `GET /jobs` 支持 status/kind/from/to/limit/cursor；tenant 从当前会话取得，cursor 绑定 tenant、status、kind 和 UTC 时间窗，按 `(created_at,id)` 倒序。
- `/jobs` 从本地状态机演示替换为真实列表、过滤、分页和详情；服务端 Job DTO 不返回 tenant、initiator、租约、payload 或 secret，页面无 cancel/retry/delete/clear，也不伪造 total/进度。
- 真实 Chrome 通过邀请发放生成 succeeded `member_invitation` Job。列表过滤与详情正常；无 jobs.read 的成员仍可读取旧 status_url；列表 403；跨租户列表 0 行、详情 404；页面无 mutation 控件。
- 完整 Service 首跑 888 passed，唯一失败是运行开始后仍加载的旧审核台账断言继续期待 F21.01-A；更新为 F21.02-A 后单项复跑通过，当前总计 889。line 92.91% / branch 80.23%。
- OpenAPI 双跑 SHA-256 `b9f463f3cd8618684fe7461e22627d717581740395cecc66b6b6115cc75350a5`；API Client 46/46、Admin 241/241，全 workspace、Ruff、mypy 153 文件、Compose 和 diff check 通过。
- 本切片只关闭 F21.02-A；AC21.02 的重复领取、租约失效、cancel/retry、unknown 外部结果和权限撤销继续后续。

## 2026-10-27 F21.02-B 待领取 Job 取消

- 用户批准 F21.02-B 计划并要求快速收口。契约冻结 M-only `POST /jobs/{id}/cancel`、`jobs.cancel`、CSRF/If-Match、tenant-bound 行锁和 `pending + lease_until IS NULL -> cancelled`。
- rev30 `f4c9b2d6e831` 新增管理员 MFA 权限 `jobs.cancel`，不新增菜单或索引；restricted 会话不保留该权限。
- 取消只修改 Job status/version，不修改 File、计数、result resource、error code 或调用者；stale 版本 409、running/retrying/已租约 pending 409、未知或跨租户 404。
- `/jobs` 增加权限感知的 pending-only 取消确认，使用服务端响应替换行；页面明确说明不会撤回既有副作用，并提供 retry、in-flight cancel 和 unknown 结果未接入的边界。
- 真实 Chrome 使用真实私有 CSV 上传生成 pending `file_scan`，取消后为 cancelled/version 2；worker claim 为空、File 不变、stale 409、reader 无按钮且直接请求 403、跨租户 404、retry path 404 且无 retry 按钮。
- 全量首跑 893 passed，唯一失败是旧 `GET /jobs/{id}/cancel` 断言仍期待 404；新增 POST 路由后正确结果为 405。更新断言后最终全量复跑 **894 passed**，line 92.98% / branch 80.31%；OpenAPI 双跑 SHA-256 `ec3ee83f380dde28abc6379f8ca19fdff3763cf6dfc15b353ae938527e1563b7`。
- 证据见 `docs/delivery/F21.02B-PENDING-JOB-CANCEL-TEST.md`、验收 JSON 和 Chrome 截图。F21.02-B 转 connected；AC21.02 的 retry、running/retrying cancel、unknown 外部结果、租约丢失和权限撤销继续后续，REV-029 独立复查 pending，不合并 `main`。

## 2026-10-27–28 F21.02-C 安全内部 Job 重试

- 用户要求记录并开始执行已批准计划。范围冻结为不可变 failed 源 Job、`jobs.retry`、精确 If-Match、持久 Idempotency-Key 和 `retry_of_job_id` 子 Job 谱系。
- 首批只允许 `file_scan`、`contact_import_validate`、`contact_import_apply`、`export_generate`、`keyword_scan`；外部写、unknown 结果、file_delete、连接撤销、域名验证、通知和平台 Job 明确排除。
- rev31 `a6f1c8d2e947` 新增 `jobs.retry`、`retry_of_job_id`、唯一 lineage 和自关联外键。五类资源均按 kind 行锁重置；Export 不延长到期、Keyword Scan 保留窗口和规则快照、Import 更新对应 Job 指针。
- 重试命令要求 CSRF、源 If-Match 和持久 Idempotency-Key；源 failed Job 不可变，child Job、资源重置、`job.retry` 审计和幂等记录同事务提交。
- `/jobs` 对白名单 failed Job 提供权限感知确认入口，成功后打开 pending 子 Job 并显示重试来源；外部 unknown、破坏性类型和非白名单类型无入口。
- 真实 Chrome 制造三次扫描失败后从页面重试：源 Job 保持 failed/version 7，child pending，File retrying；重放 200、重复 key 409、unsupported 409、reader 403、跨租户 404，child 可被 worker 领取。
- 切片验收时完整 Service **922 passed**，line **93.17%** / branch **80.39%**；OpenAPI 双跑 SHA-256 `36bd857a095eb6e909016cd564578fd6604201ec7447c5c3afd134a94aa82286`；API Client 48/48、Admin 247/247、全 workspace、Ruff、mypy 154 文件、Alembic 和 Compose 通过。
- F21.02-C-H 从 `c337851` 建立独立硬化分支：`98ca607` 修正 retry OpenAPI 的 200/202/428 契约并冻结 24 小时 Idempotency-Key 窗口；`eef427d` 让并发同 key 输家锁定并返回同一 child，过期记录删除后仍由源 Job 唯一 lineage 阻止第二个 child；`b7c18b7` 补齐资源指针/状态/到期、原发起人停用、审计失败回滚、If-Match/幂等键边界和 restricted 会话证据。
- `DATA-MODEL.md` 与 `DATA-MODEL-SPEC.md` 已明确 `job_runs.retry_of_job_id` 的复合自关联 FK 和 `(tenant_id,retry_of_job_id)` 唯一约束；源 Job 最多一个直接 child，child 可继续形成谱系，源行保持不可变。
- 硬化最终门禁：隔离 MySQL `wa_f2102ch_full_test` 上 Service **941 passed**，line **93.21%** / branch **80.56%**；retry policy/API **42 passed**；Ruff、mypy 154 文件、Alembic head `a6f1c8d2e947` / check、`pnpm check`、Compose 和 diff check 通过；OpenAPI 连续两次导出 SHA-256 均为 `e611bff01fbd7f167a9babc0d2af651b0c7c17f01ce320e2d075eb6cae43d090`。
- 证据见 `docs/delivery/F21.02C-SAFE-INTERNAL-JOB-RETRY-TEST.md`、验收 JSON、Chrome 截图和 `docs/superpowers/plans/2026-10-28-f21.02c-hardening-and-f21.02d-local-inflight-cancel.md`。F21.02-C 保持 connected；AC21.02 的外部重试、running/retrying cancel、unknown 外部结果、租约丢失和权限撤销继续后续，REV-030 独立复查仍 pending，不合并 `main`。

## 2026-10-28 F21.02-D 本地 running/retrying Job 取消

- 用户批准 hardening/F21.02-D 合并计划并要求开始。`c50094c` 新增 rev32 `cancel_requested_at/by`、会员复合 FK、Job DTO 字段、迁移往返和契约文档；原 pending-only `jobs.cancel` 扩展为 retrying 立即取消与 running 持久停止请求。
- `4c5bf85` 建立独立 `job_cancel` 服务：pending/retrying 返回 200 cancelled；白名单 running 只写取消请求并返回 202；重复当前版本保持 version 不变；外部 Job 409；立即取消写 `job.cancel`，running 请求写 `job.cancel_request`。
- `ca97c10` 为 file scan、contact import validate/apply、export generate、keyword scan 增加领取和提交前检查。取消先提交时 worker 不执行成功结果；contact apply 在最终 Job 锁观察到取消会回滚本事务联系人；过期租约只完成取消；keyword 保留已提交命中且不推进水位。
- `7c839a1` 接入 `/jobs` 权限感知入口、running 202 提示、`取消请求已提交` 状态、详情时间和 adapter-ready registry；API Client 类型同步 cancel 202 与 `cancel_requested_at`。
- F21.02-D 定向证据：rev32 2 passed；Job/取消/重试/OpenAPI 66 passed；worker 竞态 12 passed；文件、导入、导出、关键词四域 137 passed。
- 真实 Chrome 使用合成 `acme-f2102d`：Job `7b7ef17f-81c9-4381-94a2-23053b98ffe2` 从 running v1 接受取消请求为 running v2；重复请求 202 仍为 v2；worker 后为 cancelled，File `1dd1736e-d6b6-42f4-9914-535ad630a4a7` 为 failed/`FILE_SCAN_CANCELLED`，无 retry child；外部 running 无按钮/直接 409、reader 无按钮/直接 403、跨租户 404，秘密值缺席。
- 完整 Service 首跑 956 passed + 5 个旧 Job 精确白名单断言失败；补入 `cancel_requested_at/by` 后定向 5 passed，干净全量 **961 passed**，line **93.18%** / branch **80.68%**。Ruff、mypy 155 文件、Alembic head `b7c2d9e3f104` / check、`pnpm check`、Compose 和 diff check 通过。
- OpenAPI 最终双跑 SHA-256 为 `2ea929d641322b842086e006bca8bc1f118f6d738052283d4c2669eef2a4e8ea`；API Client 49/49、Admin 252/252、全 workspace build 通过。截图 SHA-256 `bb19aded673d786ca988455248a2c1b392fe7a065a00eed4f4ccd3878d5e4abe`。
- 证据见 `docs/delivery/F21.02D-LOCAL-INFLIGHT-CANCEL-TEST.md`、`docs/delivery/artifacts/f21.02d/acceptance-result.json` 和 Chrome 截图。F21.02-D 转 connected；AC21.02 的外部 unknown 对账、外部 Job 取消、租约丢失故障注入、权限撤销恢复和平台 Job 仍待后续。REV-031 独立复查 pending，不合并 `main`。

## 2026-10-28 F21.03-A 隐私请求复核与 pending Job 事务

- 用户要求开始 F21.03-A 并尽量快。rev33 `c8d3e0f2a501` 新增
  `privacy_requests`、decision shape CHECK、同租户 requester/decider/Job
  复合外键、唯一 Job 关联和查询索引；新增 `privacy.review`、
  `privacy.approve` 和 `menu.privacy`。
- 创建请求始终 pending 且零 Job；持久 Idempotency-Key 同意图首次 201、
  重放 200。列表/详情按 tenant 和 decision cursor 读取；批准行锁内拒绝
  self-approval，并同事务创建唯一 pending `privacy_export` /
  `privacy_erase` Job；驳回保存原因且零 Job。
- 两项权限均要求管理员 MFA，restricted 会话裁剪；Contact 主体之外的
  visitor/site_identity 在 T09 来源完成前明确 409。create/approve/reject
  写租户审计。
- API Client、OpenAPI、生成 TypeScript 和 `/privacy` 真实页面同步；页面支持
  Contact 选择、权限感知列表、批准/驳回、pending Job 状态和 trace 错误，
  recovery runbook 只读且无 shell、上传、执行或 demo fallback。
- 首轮前端测试发现批准成功后只显示 Job ID；补页面断言 RED→GREEN，明确展示
  `privacy_erase/export` 和 `pending`。截图复查又发现恢复手册沿用旧三列
  CSS 导致窄列；组件结构测试 RED→GREEN 后重新验收。
- OpenAPI 测试发现创建幂等重放实际返回 200 但 contract 只声明 201；新增
  200/201 路由断言并同步 lock/生成类型。Alembic CLI 随后发现 fresh process
  未注册 privacy models，补 `migrations/env.py` import 后零漂移检查通过。
- 定向证据：privacy API 真实 MySQL 6 passed；rev33 upgrade→downgrade→upgrade
  →head/check 2 passed；OpenAPI lock 5 passed。完整 Service **970 passed**，
  line **93.03%** / branch **80.36%**；OpenAPI 双跑 SHA-256
  `565c899a30db1ccd397eba51dc800c18948732630c46a03faf92e4b519d73895`。
- API Client **50 passed**、Admin **257 passed**、`pnpm check`、Ruff、mypy
  160 文件、Alembic head/check 和 Compose 通过。首次全量使用的默认私有目录
  属于 `nobody:nogroup 700`，导致导出 fixture 无法落盘；改用专用 `/tmp`
  可写目录后同一失败域 2 passed，再从干净 MySQL 完整复跑通过。
- 真实 Chrome 使用合成 `acme-f2103a`：两条申请均 pending/零 Job；另一审批人
  批准后只有一个 pending `privacy_erase` Job `aee78027-140a-4409-91a2-8a9b65248dee`；
  驳回零 Job；stale 409、self 403、visitor 409、跨租户 404、
  reader/restricted 403，秘密值缺席。
- 证据见 `docs/delivery/F21.03A-PRIVACY-REQUEST-REVIEW-TEST.md`、
  `docs/delivery/artifacts/f21.03a/acceptance-result.json` 和 Chrome 截图。
  F21.03-A 转 connected；F21.03 实际 export/erase execution、worker、
  visitor/site identity、平台请求、缓存/对象/备份处理和恢复演练仍未完成。
  REV-032 独立复查 pending，不合并 `main`。

## 2026-10-28 F21.03-B1 Contact 隐私导出执行

- 用户要求完成 F21.03-B1。先冻结 JSON 数据范围、上限、24 小时 File、
  requester/approver 下载和通用 File 隐藏，再按 TDD 拆分 rev34、报告、
  worker、状态/票据、前端和 Chrome。
- rev34 `d9e4f1a2b603` 扩展 `export_jobs.dataset=privacy_contact` 并回填
 既有 approved export。批准导出时同事务创建 privacy Job 和唯一 ExportJob；
  擦除仍不创建导出工件。
- 新增 `contact-privacy-export-v1` 报告：Contact 资料、identities、同意、
  会话、文本消息和关键词命中；排除附件字节、其他租户、成员内部信息、
  审计/账单/备份。上限 1,000 会话、10,000 消息、10,000 命中、10 MiB，
  超限失败且不截断。
- 独立 `privacy_worker` 以 lease/generation 领取 `privacy_export`，执行前
  核对 approved 请求、Job、ExportJob、Contact 和 approver 当前
  `privacy.approve`；生成私有 JSON File 并写 complete/fail 审计。
- 新增 `GET /privacy-requests/{id}/export` 与
  `POST /privacy-requests/{id}/download-tickets`。状态要求
  `privacy.review`；ticket 还要求 CSRF，只允许原 requester/approver，
  仍绑定 60 秒 tenant/member/M session。通用 `/files` 和 File detail
  隐藏隐私导出产物。
- 现有 retention worker 扩展识别 succeeded `privacy_export` owner；到期
  隐私导出 File 使用同一 file_delete 链路，未到期或失败 owner 保留。
- `/privacy`、API Client 和 OpenAPI 同步状态、文件大小/hash/到期和下载入口；
  页面轮询 pending/running/retrying，终态停止。
- 真实 Chrome 在干净 `acme-f2103b1` 生成请求
  `d81cd873-3409-4ec7-a72d-d220f1189035`、Job
  `65704de4-7fad-438f-bb7a-cd3f616c4d60` 和 2,692-byte
  `contact-privacy-d81cd873.json`；包含 2 条消息、1 个关键词命中，排除
  另一租户 secret。requester/approver 下载 200，其他 reviewer 和跨会话
  复用 ticket 403，通用 File 与跨租户 404。
- 全量首跑发现本地容器遗留的 `Service/runtime/private-files` 为
  `nobody:nogroup`/`0700`，导致既有 exports 组 3 failed + 14 errors；
  隔离 `FILES_PRIVATE_DIR` 后该组 31/31，当时通过真实 MySQL 全量 991 passed。
  coverage line 93.02% / branch 80.22%；OpenAPI lock/TypeScript 双跑、
  API Client 51/51、Admin 259/259、`pnpm check`、Ruff、mypy 163 files、
  Alembic `d9e4f1a2b603 (head)`/check 和 Compose 均通过。
- 证据见 `docs/delivery/F21.03B1-CONTACT-PRIVACY-EXPORT-TEST.md`、
  `docs/delivery/artifacts/f21.03b1/acceptance-result.json` 和 Chrome 截图。
  F21.03-B1 转 connected；erase、附件字节、visitor/site identity、平台
  请求、缓存/对象/备份处理和恢复演练仍未完成。独立复查 pending，
  不合并 `main`。
- 验收提交 `ab8667d` 已推送到
  `origin/feat/f21.03b1-contact-privacy-export`；分支保留供独立复查，
  未合并 `main`。
- REV-033 本地二次复查发现：rev34 downgrade 在 privacy File 已生成时会删除
  ExportJob 元数据但无法清理私有字节，遗留不可追踪 PII。新增真实 MySQL
  RED→GREEN：存在 `privacy_contact.file_id` 时拒绝 downgrade 并保留工件；
  先清理文件后方可降级。修复后 Service 全量 992 passed，coverage
  line 93.02% / branch 80.22%，Ruff 和 mypy 通过。

## 2026-10-28 F21.03-B2 设计与计划

- 用户确认采用本地生命周期完成口径：数据库可识别内容、正文及当前本地派生
  文件完成清理后才算成功；备份按 DEC05 30 天保留淘汰，恢复重放归 T14；
  不声称删除 WhatsApp/Evolution 远端副本。
- 冻结数据清单：Contact 只保留无 PII tombstone；删除 identities、consent、
  会话、消息和消息子记录；Import 行清 PII；provider Inbox 保留 dedupe 并
  抹除 payload；隐私/联系人/Import 派生 File 进入删除清单；审计、Job、
  额度与金额事实保留。
- append-only consent 将 privacy erase 定为唯一已批准生命周期例外；
  PrivacyRequest reason 完成后脱敏，最小计数与 hash 写入专用 erase receipt。
- 已创建 proposed design 与完整 TDD implementation plan；设计审阅前未写
  B2 产品代码。
- 用户确认开始实施。Task 1 新增 rev35 `b7e2c4d6f8a1`
  `privacy_erase_receipts` / `privacy_erase_files`，冻结合法 phase、File
  reason/status、无 PII counts、tenant-bound 唯一/FK 和有成功 receipt 时拒绝
  downgrade。真实 MySQL 往返 3 passed，Ruff、mypy 163 files 和 Alembic
  head/check 通过。
- Task 2 新增 tenant-bound erase preflight：汇总 identity/consent/会话/消息/
  关键词/Import 行与 File 清单；未知外发、非文本媒体、active Import、
  active privacy export、跨租户主体和超过 200 Files fail-closed；Inbox
  仅按 remote JID/external message ID 精确匹配。真实 MySQL 5 passed。
- Task 3 新增 tenant+receipt 双绑定 File 清理：成功删除字节、File 迁
  `deleted`、撤销同 File ticket；FileNotFound 幂等，存储失败保留 ready 并写
  稳定错误；跨租户或错误 receipt 不处理。真实 MySQL 4 passed，ruff 和
  mypy 165 files 通过。
- Task 4 实现单事务数据库擦除：按子表/父表顺序删除 keyword、消息子表、
  消息、成员会话状态、同意和 identity；Import 行清空 PII，精确匹配 Inbox
  payload 替换为固定 redaction，所有同主体 PrivacyRequest reason 脱敏；
  Contact 只保留无 PII tombstone。其他联系人/租户和审计事实保留。真实
  MySQL 场景、ruff、mypy 166 files 通过。
- Task 5 新增独立 privacy erase worker：lease/generation、approved/approver
  权限复核、receipt 分阶段、File 内部重试、最终数据库事务、成功/失败审计和
  Compose 服务。权限撤销、陈旧 generation、pending cancel 和审计失败回滚
  真实 MySQL 5 passed；审计注册 privacy_erase.complete/fail。
- Task 6 新增 `GET /privacy-requests/{id}/erase`、API Client
  `getPrivacyErase` 和 `/privacy` 擦除状态/计数/远端副本提示；页面不提供
  retry/cancel。API+OpenAPI 8 passed、API Client 52 passed、Admin 260
  passed，Ruff 和 mypy 168 files 通过。
- Task 7 在干净 `acme-f2103b2`、MySQL、独立 worker、Admin 5175 和 Chrome
  19226 完成真实验收：请求
  `49480204-a7a8-44e2-ab0d-3d66c426c961` 成功；删除 2 个派生 File，
  Contact 404，reason/Import/Inbox 脱敏，非主体 File/Inbox 保留，跨租户
  404，页面无 retry/cancel。Receipt evidence SHA-256
  `dc789ce41e21f137e311860689f448f9d247173cbbf8b26c47614a0675994957`。
- 最终门禁：Service 完整 1012 passed；完整套件另加 2 个 File 分支回归后
  coverage line 92.87% / branch 80.07%；API Client 52、Admin 260、
  `pnpm check`、Ruff、mypy 168 files、Alembic rev35 零漂移和 Compose
  通过。OpenAPI lock/TypeScript 双跑 SHA-256 分别为
  `35b4a7e7c90c9aa66194c56d549d398c2c9c875a270fa65f7aeda2135aad6fff`
  和 `18f657a32978ea949027b4286115d19387fb19c50ba6c4e7499a91b3f7c74925`。
  F21.03-B2 转 connected；provider 远端副本、备份改写、visitor/site
  identity 和 T14 恢复重放仍未完成，REV-034 pending，不合并 `main`。
- 验收提交 `17ef226` 已推送到
  `origin/feat/f21.03b2-contact-privacy-erase`；分支保留供独立复查，
  未合并 `main`。

## 2026-10-28 F21.02-E unknown 消息对账

- 用户要求先做漂移评估再开始。漂移结论是原“把 unknown 发送当 Job”方向
  错误：已有 `dispatch_generation`、`delivery_attempts`、`message_receipts`
  和 quota reservation 已构成完整机件，本切片应收敛为 stale submitting
  恢复与可信回执对账，不新增 migration、Job kind、表或 retry API。
- Task 1 新增 `message_reconciliation_worker`、Compose 独立服务、默认 120 秒
  `message_recovery_delay_seconds` 和批量恢复。只处理 stale same-generation
  未完成 attempt；Message/Attempt 原子转 `unknown/worker_lease_lost`，
  reservation 转 `reconciliation_required`，bucket reserved 保持占用，
  重复扫描和 provider 调用均为零。
- Task 2 接受同 tenant+connection 的精确 external ID，或合法 UUID 精确匹配
  `client_message_id` 的 correlation。accepted/delivered/read 消耗预留，
  confirmed failed 释放；submitting 在途回执会封口 attempt；迟到 failure
  不覆盖 read、不重复释放。跨 connection/tenant、queued 误推进、非法 UUID
  和 replay 均有真实 MySQL 回归。
- `/conversations` 将 `submitting` 显示为“提交中”，`unknown` 显示为
  “待对账”；说明“不会自动重发，等待可信回执或 external ID”，页面没有
  retry/重发入口。
- 真实 Chrome 使用 `acme-f2102e-77aedc` 创建两条回复，暂停真实 message
  worker 后制造 stale submitting，再由独立 CLI `--once` 对账为两个待对账。
  注入一条可信 UUID correlation `READ` 回执后，一条为 read/consumed，
  另一条保持 unknown/reconciliation_required；最终 bucket
  `reserved=1 / consumed=1`，receipt 1、attempt 2、重试按钮 0。
- 浏览器首轮暴露两个环境/实现问题并修复：原生 8101 必须由 5175 Vite 代理
  才能通过开发态 Origin 校验；独立 CLI 原先未注册
  `business_connections` 外键元数据，现由 `message_reconciliation` 显式导入，
  并新增独立进程回归。
- 完整 Service **1030 passed**；新增边界回归 **3 passed**，累计 **1033**；
  聚合 coverage **line 92.73% / branch 80.02%**，门禁通过。Ruff、mypy
  **170 source files**、Alembic check、`pnpm check`、Compose 和 diff check
  通过。
- 证据见 `docs/delivery/F21.02E-MESSAGE-RECONCILIATION-TEST.md`、
  `docs/delivery/artifacts/f21.02e/acceptance-result.json` 和 Chrome 截图
  SHA-256 `dc923eaa4f4ef30ee996c354cec4d70f241a11e6bd7a3f2ad1d4ad4090cfbaf6`。
  F21.02-E 转 connected；REV-035 独立复查 pending，不合并 `main`。
- 实现与验收提交：`62eaf40`、`5be7e15`、`af382ca`、`e53f0e0`；分支推送到
  `origin/feat/f21.02e-message-unknown-reconciliation`，不合并 `main`。

## 2026-10-28 F21.02-F-A 本地 Job 恢复证据

- 用户要求先做漂移与影响分析，再回复“开始”。分析确认原 F21.02-F 若扩成
  五域 runtime 硬化会重复已有机制并改变未经冻结的重试语义，因此收敛为
  AC21.02 本地证据收口，不新增 migration、API、权限、状态、worker 或统一
  五次重试。
- 新增真实双 Session 并发测试：`file_scan`、Contact validation/apply、
  `export_generate`、`keyword_scan` 各自竞争同一过期 Job，均只有一个 claim
  成功，最终 attempt/generation 只递增一次。
- 新增 Contact validation/apply 与 Export stale-generation 回归：新
  generation 接管后，旧 worker 返回 false，不写 ready/completed，也不生成
  Export File。
- 已有权限撤销、cancel-requested、过期租约、replay、retry lineage 和终态
  不可领取测试纳入证据矩阵，没有复制生产分支。目标本地 Job 文件 **20 passed**。
- 真实 Chrome 在 `acme-f2102fa-f4d553` 读取五类 succeeded Job；API
  `private, no-store`，状态/计数/ID 来自服务端，succeeded 行无取消/重试
  控件，页面无口令、TOTP、Cookie 或 CSRF。
- 完整 Service 首跑 **1038 passed + 1 failed**；唯一失败是审核台账仍期待旧
  分支。更新当前分支与 REV-036 后该断言复跑通过。Coverage
  **line 92.75% / branch 80.15%**。
- 证据见 `docs/delivery/F21.02FA-LOCAL-JOB-RECOVERY-TEST.md`、
  `docs/delivery/artifacts/f21.02fa/acceptance-result.json` 和 Chrome 截图
  SHA-256 `57e49d2ba0813ca562c80de3fbb65e2d429117cc5858d7a191dba7db8a2bb186`。
  F21.02-F-A 转 connected；REV-036 pending，不合并 `main`。
- 提交 `f3876f0`、`63a327c` 推送到
  `origin/feat/f21.02fa-job-recovery-evidence`；分支保留供独立复查。

## 2026-10-28 F21.01-B 权限变更审计

- 用户明确要求“F21.01-B开始 superpower”。设计冻结为复用现有租户审计表，
  审计 `role.create/update`、`member.roles_changed/status_changed`；
  不新增 migration、API、权限、页面或通知能力。
- Task 1 扩展审计 action/resource allowlist。角色和成员审计继续使用现有
  JSON 深度、字符串长度和秘密键拒绝规则。
- Task 2 接入角色创建/修改：HTTP 路由显式传当前 M actor；role.name、
  permission_codes、enabled 的实际变化写安全 before/after；空 PATCH 不写；
  审计故障回滚角色、权限码和版本。
- Task 3 接入成员角色/状态变化：同一 PATCH 同时改 role_ids/status 时写两条
  审计并共享 request trace；空 PATCH、仅 display_name/organization 变化不写；
  审计故障回滚成员版本、authz_version 和 member_roles。
- 独立复查发现邀请接受也会创建 member_roles：补 `member.roles_changed`，
  actor 为接受后的成员本人；审计故障时邀请消费、成员、用户和角色绑定整体回滚。
- 角色/成员完整集成 **77 passed**；新增 action、角色、成员和回滚场景均先
  RED 后 GREEN。既有授权天花板、CAS、SM02 和改权即掉线行为保持。
- 真实 Chrome 在 `acme-f2101b-384c00` 清除目标角色 `files.write` 并停用，
  `/audit-logs?action=role.update` 展示 actor、角色 UUID、trace 和安全差异；
  before/after 权限码与 enabled 精确，页面无口令、TOTP、Cookie 或 CSRF。
- 完整 Service **1048 passed**；coverage **line 92.77% / branch 80.28%**；
  Ruff、mypy 170 files、Alembic、`pnpm check`、Compose、JSON 和 diff check
  通过。
- 证据见 `docs/delivery/F21.01B-PERMISSION-AUDIT-TEST.md`、
  `docs/delivery/artifacts/f21.01b/acceptance-result.json` 和 Chrome 截图
  SHA-256 `1ff6ac12ace543f64047f91dbb4f29d9f827f4d87f08ca08682a43a7759f8a88`。
  F21.01-B 转 connected；REV-037 pending，不合并 `main`。
- 提交 `4a0ea86`、`2d175cf`、`7f1e3c0`、`05f575d`、`2f82ca1` 推送到
  `origin/feat/f21.01b-permission-audit`；分支保留供独立复查。

## 2026-10-29 F21.01-C 登录与 MFA 失败审计

- 用户要求继续未完成计划并开始。设计与实现收敛为复用
  `platform_audit_logs`：租户/P 密码失败、MFA 失败和锁定后拒绝写
  `auth.login_failed`、`auth.mfa_failed`、`auth.rate_limited`。
- audit writer 固定 system actor，只接受 realm/stage/reason；不接收原始
  identity、密码、TOTP、Cookie、CSRF 或身份哈希。租户只在已解析时写入
  `target_tenant_id`。
- 租户/P 登录 throttle、challenge attempts 与审计同一事务。真实 MySQL
  覆写 writer 故障，确认失败计数/challenge attempts 和审计均回滚，外部
  401/403/409/429 文案保持不变。
- rev36 `e2101c8f4a2b` 增加 `platform_audit_logs(action,created_at,id)`，
  隔离库完成 head→rev35→head 与 Alembic zero drift。
- P `GET /platform-audit-logs` 使用独立 Cookie 与
  `platform.audit.read`，实现 action/target tenant/time/result/cursor、
  白名单 DTO、读侧敏感键二次过滤和 `private, no-store`；M/S/K 均 401。
- API Client 新增 `listPlatformAuditLogs`，Admin 新增 P 专用
  `/platform-audit-logs` 页面和 P MFA 登录面板；页面只读，无删除、清空、
  导出或登录重试。
- 结构门禁暴露认证服务超过 320 行；将 challenge 签发、过期和 audience/
  purpose 守卫拆到 `services/challenges.py`，保留原导入面与共享行为。
- 真实 Chrome/MySQL：租户密码 401、租户 MFA 401、P 未知主体连续五个
  401 后 429；页面内完成 P MFA 登录，按 MFA 失败和目标租户过滤并看到
  服务端 trace。页面/API 无原始账号、密码、TOTP、Cookie、CSRF 或哈希，
  清 Cookie 后 401。
- 证据见 `docs/delivery/F21.01C-AUTH-FAILURE-AUDIT-TEST.md`、验收 JSON
  和截图 SHA-256
  `e2bce266bdf319931df22913cc77d0bd6364e4211e9d75390e8f4e819803f009`。
- 最终 Service **1067 passed**；coverage **line 92.77% / branch 80.30%**；
  Ruff、mypy 174 source files、Alembic、`pnpm check`、Compose、JSON 与
  diff check 通过。F21.01-C 转 connected；AC21.01 仅剩通知重试/通知日志；
  REV-038 pending，不合并 `main`。

## 2026-10-29 F21.01-D 通知记录与受控重试

- 用户回复“开始，注意漂移”，批准 DEC07-A/F21.01-D。漂移审计将原单表
  notification log 修正为可变 delivery + 不可变 attempts，并停止把未投递的
  密码重置 Job 写成 succeeded。
- rev37 新增两表和租约/到期索引；邀请、密码重置与 AES-GCM 短时载荷同事务
  入队，失败整体回滚。rev38 新增 MFA 管理员权限与通知菜单。
- 独立 notification worker 区分 accepted/failed/unknown；有界三次自动尝试，
  unknown 和过期载荷不重发；M-only 查询和 CAS/幂等受控 retry 已接入。
- `/notification-logs` 替换演示页，新增忘记密码/重置密码入口；真实 SMTP
  边界用 stdlib SMTP 实现，未提供凭证故真实 SMTP smoke not_run。
- capture provider 真实 Chrome：accepted、failed、unknown 三类可见；
  failed 重试后为 pending，unknown `retryable=false`，API
  `private, no-store`，页面无明文载荷。
- 证据见 `docs/delivery/F21.01D-NOTIFICATION-LOGS-RETRY-TEST.md`、验收 JSON
  和截图 SHA-256
  `9bf2bb8d09753f6619124c97b5b60234036a37c48d0cf16710c2c839ae41c27f`。
- F21.01-D 转 connected，AC21.01 本地通过；REV-039 pending，不合并
  `main`。最终 Service **1103 passed**；聚合 coverage line 92.76% / branch
  80.01%；Ruff、mypy 184 source files、Alembic、`pnpm check`、Compose、
  JSON 和 diff check 通过。

## 2026-10-29 T14-A 本地备份与隔离恢复

- 用户批准 T14-A。新增 test-only MySQL/私有文件备份、排序 SHA-256 manifest
  和分块 AES-256-GCM 认证加密。
- 源状态在 dump 前后不一致时 backup 失败；restore 只允许新 `_test` schema、
  空目录和显式 `--workers-stopped`，失败时删除新建目标 schema。
- 恢复比较 migration head、关键表计数、external state、文件集合/大小/hash；
  不启动 worker、SMTP 或 Evolution，unknown 通知保持不可重放。
- 真实 Docker MySQL/文件验收：两个租户、2 会话/2 消息、1 个 FileRecord 与
  私有字节、1 个 pending Job、`accepted=1`、`pending=1`、`unknown=1`；
  unknown next attempt 为空，文件 storage key/size/SHA-256 保持；源写入停止
  为显式人工确认，本地往返 2.296 秒。
- 截断密文和已存在目标被拒绝；生产备份调度、对象存储、告警、跨区域 RPO/RTO
  和 T02-T12 冻结后的最终演练继续归 OPS-001/T14。
- 证据见 `docs/delivery/T14A-LOCAL-BACKUP-RESTORE-TEST.md`、
  `docs/delivery/BACKUP-RESTORE-RUNBOOK.md` 和 acceptance JSON。
  T14-A local accepted；REV-040 pending，不合并 `main`。
- 漂移修复后 Service 1142 passed；审核/备份定向 38 passed；聚合 coverage
  line 92.70% / branch 80.11%；Ruff、mypy 186、Alembic、
  `pnpm check`、Compose、JSON 和 diff check 通过。

## 2026-10-29 F21.02-G 外部连接 Job 恢复

- 用户批准外部连接 Job 恢复与并发硬化。`connection_check/revoke` 使用
  60 秒租约、generation 围栏和单连接 live-lease 串行化；旧 worker 不得提交
  结果，provider 调用窗口内的 connection version 变化同样阻止 stale check。
- worker 在外部 I/O 前复核发起成员 active 与当前
  `connections.update/revoke`。check 最多五次且 4xx 终止；revoke 的网络、
  5xx、408/429、无效响应和 running worker 死亡均落 unknown，不自动重放
  logout。
- Evolution `open/active` 归一到 active，`connecting/close` 归一到
  verifying/degraded；webhook 与 worker 的实际状态变化均推进 connection
  version。`/jobs` 只显示安全错误文案，不开放外部 cancel/retry。
- 真实 MySQL：并发 claim 1/1、unknown revoke 单次外部调用、权限撤销零调用、
  check 恰好五次耗尽、跨租户隔离。真实 Evolution v2.3.7 smoke 完成只读
  connection check，provider 写操作 0。
- 真实 Chrome：unknown 文案/错误码可见，外部 Job 只有详情按钮，cancel/retry
  直调均 409，跨租户 Job 不出现；截图 SHA-256
  `9f4c65a1717beb876c6ea8f47ae8fc5f11db646da971c6b5753bb4a701c2b1de`。
- 最终 Service 1162 passed；connection 集成 37 passed、JobsView 13 passed；
  coverage line 92.68% / branch 80.20%；Ruff、mypy 186、Alembic、
  `pnpm check`、Compose、JSON 和 diff check 通过。F21.02-G local
  accepted/connected；完整 AC21.02、平台 Job 和主动对账仍开放，
  REV-041 independent review pending；不合并 `main`。

## 2026-10-29 F21.02-H1A Platform Job 只读基础

- 用户要求加快功能推进。H1A 新增 global `platform_job_runs`，严格使用当前
  DATA-MODEL 字段，不加入 tenant、retry 或 cancel 列，并新增三个只读索引。
- 新增 P-only `platform.jobs.read`、`GET /platform-jobs` 和
  `/platform-jobs/{id}`。P/M/S/K 隔离、cursor 绑定、DTO 白名单和
  `private, no-store` 已测。
- tenant/platform Job 使用同一 UUID 仍按物理表隔离；资源 URL 在真实
  P-readable 路由存在前保持 null；命令端点未挂载，H1B/worker 保持后续。
- 真实 MySQL `wa_f2102h1a_acceptance_test` 验证 rev39、权限 grant、分页和
  同 UUID 隔离。OpenAPI/TypeScript 仅新增两条 P GET。
- 全量产品测试 1166 passed；唯一旧审核分支断言修复后，最终
  审核/Platform-Job/契约定向 37 passed。Coverage line 92.72% / branch
  80.20%；Ruff、mypy 191、Alembic、`pnpm check`、Compose、JSON 和 diff
  check 通过。H1A backend local accepted；REV-042 pending；不合并 `main`。

## 2026-10-29 F21.02-H1B Platform 任务页面

- API Client 新增 `listPlatformJobs/getPlatformJob`，完整 Client 55 passed。
- 新增 P-only `/platform-jobs` 页面，使用 `platformAuthStore` 与
  `platform.jobs.read`；列表、筛选、cursor、详情和 trace 错误已接入。
- catalog/router/registry 注册“平台任务”；页面无创建、取消、重试或删除，
  null resource URL 只显示文本。
- 真实 Chrome：P MFA 登录、列表/详情、P Cookie 访问 tenant `/jobs` 401、
  无权限提示和无 mutation 控件通过。截图 SHA-256
  `555239ffa62cd4c9a6321e8e17bcebbbebc8b88b3e74074610734926e1be0c02`。
- API Client 55、页面/registry/route 24、全 workspace `pnpm check`、Ruff、
  mypy 191、Alembic、Compose、JSON 和 diff check 通过。F21.02-H1B
  connected；H1C worker/commands、provider 主动对账和完整 AC21.02 仍开放；
  REV-042 pending；不合并 `main`。

## 2026-10-29 F21.02-I Provider 主动消息对账

- 用户要求加快后直接进入 F21.02-I。真实 Evolution v2.3.7 探测确认
  `findMessages` 可按精确 provider message key ID 返回
  `DELIVERY_ACK/READ`；空条件会返回最近 50 条，因此 adapter 拒绝空外部 ID
  并校验唯一 `key.id/fromMe` 匹配。
- Evolution `sendText` DTO 不存在客户端 correlation 字段，范围因此冻结为
  “已有 external ID 的 unknown outbound 文本”；发送响应丢失且无外部 ID
  的消息不得按号码、正文、时间或 provider DB 行 ID 猜测。
- adapter 只投影状态，丢弃正文、JID、姓名和 context。worker 复用
  `next_attempt_at` 做 bounded claim/backoff，无 migration/API/权限/Job kind；
  正向证据 consume，纯 failed release，空结果/故障/连接失效保持
  reconciliation_required，永不重发。
- 受影响域回归 91 passed；定向门禁 63 passed，coverage line 93.58% /
  branch 88.78%；Ruff、mypy 191 通过。完整 coverage 插桩运行曾到 152
  passed，因本机 MySQL 预计超过 20 分钟而中止，未写成全量通过。
- 真实 Evolution：已知 ID -> read/consumed，未知 ID ->
  unknown/reconciliation_required，bucket `reserved=1 / consumed=1`，
  provider write 0。真实 Chrome 显示“已读/待对账”，无 retry/重发控件；
  截图 SHA-256 `fc1eab8a97993d4e83034d06b417ca6a8bc77827bbbeea8d404c5999a55e844c`。
- 证据见 `docs/delivery/F21.02I-PROVIDER-ACTIVE-RECONCILIATION-TEST.md` 和
  `docs/delivery/artifacts/f21.02i/acceptance-result.json`。F21.02-I
  connected；人工补账、H1C、无 external ID 响应丢失恢复仍开放；REV-043
  已于 2026-11-01 经当前 GPT 修正复查关闭为 passed；不合并 `main`。

## 2026-10-29 F21.02-H1C-A 域名验证 Platform Job worker

- 用户要求继续并回复“开始”。verify 从租户 `job_runs` 占位行切到 global
  `platform_job_runs`；domain 行锁内复用同域同版本 active Job，已验证域 409，
  `status_url` 指向 `/platform-jobs/{id}`，现有 Client 保持兼容。
- 增加标准库 UDP DNS TXT adapter，只查询精确 host；nameserver fallback、
  timeout、4096-byte response、100 records、1024-char value 均有界，不访问
  用户 HTTP URL。独立 `platform_job_worker` 以 60 秒 lease/generation 执行，
  DNS I/O 前后分事务，成功才启用 domain。
- 真实验收发现生产库保存的是 token SHA-256，不带展示前缀；worker 修复为先
  剥离 `wa-domain-verification=`，再做 constant-time hash 比较。
- 定向 72 passed，coverage line 90.60% / branch 83.33%；Admin 全量 281 passed；
  Ruff、mypy 195、Compose 通过。
- 真实回环 UDP DNS + Chrome：success Job/domain 完成，五次无目标后 failure Job
  `DNS_RETRY_EXHAUSTED` 且 domain 保持未验证；截图 SHA-256
  `4ff64fb33ec9a283787959fa6bc4a0af79abf92be8bff7bd7d02b3e763e5d907`。
- 证据见 `docs/delivery/F21.02H1CA-DOMAIN-VERIFICATION-TEST.md` 和
  `docs/delivery/artifacts/f21.02h1ca/acceptance-result.json`。F21.02-H1C-A
  connected；REV-044 已于 2026-11-01 经当前 GPT 修正复查关闭为 passed；
  不合并 `main`。

## 2026-10-29 F05.03-A 连接详情与状态事件

- 复用既有 capabilities/events API，在 `/connections` 增加只读详情抽屉；
  展示号码 mask、状态、最近检查、错误码、version、能力和 cursor 分页事件。
- supported/unsupported/unverified 原值与中文说明同时显示，不泄露
  secret、instanceName、apikey 或 provider payload，不虚构事件总数。
- health check 202 改为 Job 终态轮询，只有 succeeded/failed/cancelled 后刷新；
  failed/unknown 显示 error_code，不把 202 或 Job succeeded 当连接 healthy。
- ConnectionsView/Admin 全量 286 passed。真实 Evolution read-only check Job
  succeeded，provider 当前为 degraded，页面如实显示“异常”；事件 20+5 条。
  截图 SHA-256
  `0a5da63d8a74f9973486f36b7257e1c9cd58cfd99b36b000bff53cd84ea717eb`。
- 证据见 `docs/delivery/F05.03A-CONNECTION-OBSERVABILITY-TEST.md` 和
  `docs/delivery/artifacts/f05.03a/acceptance-result.json`。F05.03-A
  connected；REV-045 已于 2026-11-01 经当前 GPT 修正复查关闭为 passed；
  不合并 `main`。

## 2026-11-01 REV-025–042 技术补审与边界修复

- 用户要求“push 然后开始”，首批 REV-016–024 已推送 main 27ce5fd；本批继续全部剩余 18 项，不将合并状态等同技术复查。
- 当前 GPT 直接审阅公告/字典、审计、Job、隐私、通知、备份和连接/平台 Job。没有有效第二子代理报告，不声称多代理独立一致。
- 对确认问题先观察失败测试再修复：停用 audience、非法 privacy cursor、导出生成期间撤权、擦除旧租约/generation、通知不明投递/失效 capability/幂等，以及备份认证结束缺失。PrivacyView 接通既有分页并阻断卸载后轮询。
- 通知最终 46 passed；Admin 299、API Client 56，lint/typecheck/build、Ruff/mypy 196、OpenAPI 无漂移。最终专用 MySQL 后端 1305 passed（1193.18 秒），line 92.92% / branch 80.93%，398 个冻结源码哈希不变。18 项技术补审通过，合并和推送随后按用户授权执行。
- 新 WABK2 真实 MySQL/私有文件恢复 2.893 秒，精确保存双租户数据、pending Job、accepted/pending/unknown 通知，unknown 无重试时间；无 provider/worker 启动。旧 WABK1 不兼容当前恢复路径，需重新生成。
- 证据：docs/delivery/REV-025-042-TECHNICAL-REVIEW.md、docs/delivery/artifacts/rev025-042/backup-restore-result.json，影响 IMPACT-040。真实 SMTP、生产恢复及未批准 DEC 不因本批补审自动关闭。

## 2026-11-01 REV-025–042 合并与推送

- 修复提交 c6389ac0489227a5999d29b4677861a45d7ac31d 已快进 main；合并后干净 main 67 项回归通过（23.79 秒）。
- push 成功：27ce5fd..c6389ac main -> main。原 27 项债务均完成当前 GPT 技术补审，不声称第二代理结论；产品和生产门槛保持原边界。
- 原 13 个用户修改路径已备份、按路径保存并恢复，未进入本次提交；备份和命名 stash 保留。

## 2026-11-03 F21.02 人工 unknown 消息补账

- 新增 rev42 `message_reconciliation_records` 与 `messages.reconcile`；记录按
  tenant+message 唯一且只追加，message/actor 使用 tenant 复合外键。
- M-only `POST /messages/{id}/reconciliation` 要求 MFA、CSRF/Origin、精确
  If-Match、16-128 ASCII Idempotency-Key；仅 outbound text unknown 且存在
  `reconciliation_required` 预留可执行。K 不暴露资格字段。
- accepted/delivered/read consume、failed release；消息、quota、不可变记录、
  审计和幂等同事务。同 key/hash 重放返回原结果，MySQL REPEATABLE READ 下
  重放使用 locking read；跨租户/并发/撤权/审计失败均 fail-closed。
- API Client、OpenAPI、生成 TypeScript 和 `/conversations` 受控抽屉已接入；
  页面只依据服务器 `reconciliation_required=true` 展示，不显示原始证据，
  不提供重发或 demo fallback。
- 真实 Chrome 155 + 隔离 MySQL：unknown/version 1 -> delivered/version 2，
  reservation consumed，bucket `0/1/20`，记录/审计/幂等各 1；同 key 重放
  成功，跨租户 404、陈旧版本 409，tenant B 零写入，DeliveryAttempt/回执/
  provider 调用均为 0。截图 SHA-256
  `a005a2ca62a7ccd23767f2f7f074158ba263ef214889ca77414e09c698ac0297`。
- 最终 CI 隔离 MySQL 全量后端 1330 passed（1524.05 秒），line 92.89% /
  branch 80.94%；frontend 2m09s；Ruff、mypy 197、compileall、Alembic
  往返/check、`pnpm check`、JSON 和 diff check 通过。CI
  [run 41621249551](https://github.com/BiaogeAI002/whatapp/actions/runs/41621249551)。
- 证据见 `docs/delivery/F21.02-MANUAL-RECONCILIATION-TEST.md` 和
  `docs/delivery/artifacts/f2102-manual-reconciliation/`。人工补账切片
  local accepted/connected；REV-048 independent review pending，不合并 `main`。
