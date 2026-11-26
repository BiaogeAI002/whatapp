# 分支归档表（删除前必填，2026-11-26 定稿）

- 基线：`main = 0a27552`（`d2d153e` infra port → `9dcf45e`；归档表入仓库 → `b6341aa`；README 索引+契约计数 → `0a27552`）；**本批共删除 13 支**（11 支 Chief 批 + `fix/debt-d4-d6-d7` 经 `d2d153e` 覆盖后判已合 + `fix/d1-contract-declarations` 判旧尝试后删）；判定用**文件级 diff**（`git diff base..branch` 逐文件 + 反向应用 + 逐行比对 main），**不用 `git cherry`**（squash 会让已合分支全报未合）。
- 原则：归档记录必须写「内容去了哪」，不能只写「判定废弃」——后人要能顺着记录找回它当初做的是什么。
- 规矩：删除前本表必须有记录；**没有记录一律不删**；worktree 先确认干净再移除；不 `git clean`、不推 origin。
- 判定与批准：计划Plan 出表 + 文档Docs 第二双眼睛（4 支死支文件级复核）+ Chief 逐支判定（2026-11-26）。

## 一、已归档删除（内容已在 main，形式不同）

| 分支 | tip SHA | 内容去向（main） | 证据 | 删除日期 |
| --- | --- | --- | --- | --- |
| `fix/debt-d8-online-members` | `bda42eb` | D8 在线成员前端收口 → `f2e2dd8`（`MembersView`/`organizationApiAdapter` 的 helper、错误归一化、缓存 reset） | 反向应用 `git apply --check -R` 退出 0；逐文件缺失行 0 | 2026-11-26 |
| `debt-b-declarations` | `8043fa5` | B 声明层（`Idempotency-Key` pattern + 428 筛查）→ squash `b999e3c` | 21 文件逐行比对缺失 0 | 2026-11-26 |
| `docs/g5-compat` | `344c6b3` | G5 兼容风险台账行 → cherry-pick `5dc2e3e` | 22 文件逐行比对缺失 0 | 2026-11-26 |
| `docs/debt-d` | `2722d3f` | D 文档一致性（10 个 `docs/` 文件）→ squash `53e3216`；README 基线与 traceability scope_note 由后续更新取代 | 仅 2 行被后续文案取代 | 2026-11-26 |
| `docs-adr-index` | `5ef5ef9` | ADR 主文 + ARCHITECTURE §7 索引 → `dd7665c` | tip 是 main 祖先；`git diff --stat main...分支` 空 | 2026-11-26 |
| `docs-readme-status-sync` | `7bb8f69` | TASKS + traceability 同步 G6/G7/B2-a → `2eb5da0` | tip 是 main 祖先；文件级 diff 空 | 2026-11-26 |
| `fix/debt-d5-fixtures` | `f8fd76b` | D5 夹具安全/隔离 → `80389e4`/`75dbf40`；`acceptance_common` 已在 main 的 `scripts/` 下（不在测试目录） | 反向应用退出 0；缺失 0 | 2026-11-26 |
| `fix/debt-d1-declarations` | `7c89807` | D1a 声明层（`minProperties`/pattern/非空）→ `9c68528`；`dependentRequired` → `2c04257`（合并 `136f566`）；测试在 main 的 `tests/integration/contracts/test_d1_declarations.py`（分支旧版 126 行未采用，main 用 9 行增量断言） | 逐文件比对：声明三处已在 main；测试路径不同 | 2026-11-26 |
| `fix/debt-d4-d6-d7` | `4e48d62` | D4 幂等过期 → `65ab5b6`；D6 签名必填 → `2157f3d`；D7 死代码 → `e69bea9`（实现不同）；**唯一未合的 `infra/README`「必需环境变量」段由 `d2d153e` 单独补合进 main（24 行）**，重跑文件级 diff 确认已覆盖 | 15 文件 +436/−139；Docs 复核；`d2d153e` 合入 `main@9dcf45e` 后重比对，残余差异均为旧措辞/t03 旧段，已被 main 新文案取代 | 2026-11-26 |
| `fix/d1-contract-declarations` | `ebcd3f2` | **旧尝试，已被 main 覆盖（BE 认领判定，Chief 2026-11-26 批删）**：暂存的 `campaigns/schemas.py`/lock/`OPENAPI-31.json` 是 main 声明的子集（main 另有 `dependentRequired`、`RecipientFilter` 组件级 `not`、batch2 status/errors 收窄）；新测试 8 条断言中 6 条已被 `test_d1_declarations.py` 覆盖全过，1 条是 `not` 拼法差异（语义等价），1 条「status enum 护栏」已被 batch2 取代。内容去向 `77afe34`（batch1）→ `7eafde3`/`5215ba5`（batch2）→ `2c04257`（`dependentRequired`） | 4 个已暂存文件（+294/−16）整体存档 patch：`plan/evidence/d1-contract-declarations-ebcd3f2-staged.patch`（506 行，sha256 `0dfdebc9…`）；`status --porcelain` 恰 4 行、无未跟踪；worktree 先 `--force` 移除（目录已不存在、`worktree list` 无该条），随后 `git branch -D` | 2026-11-26 |

## 二、已归档删除（被 main 后实现取代；不是“没用”，是历史实现尝试）

| 分支 | tip SHA | 内容去向 / 废弃理由 | 文件级证据（Docs 复核） | 删除日期 |
| --- | --- | --- | --- | --- |
| `tmp/d3h` | `930654c` | D1b 旧版枚举被 `7eafde3` 取代；D3 worker 入口/租约由 `5aafa14`、`b56fc1e` 落地 | 6 文件 +502/−30，分支新增 437 行中 **427 行**在 main 逐步命中（worker 单测 165/165、campaign_worker 55/55、logging 9/9 等）；残余为旧注释/测试文案 | 2026-11-26 |
| `merge/debt-baseline` | `9e93a9e` | 旧 baseline 声明，被 rev003 两批（`d2dfc6d`/`042ff0e`）取代 | 10 文件 +371/−31：5 文件与 main 完全一致（reverse-apply 干净），其余 355/356 行命中；唯一缺口 `API-CONTRACT.md` 1 行被 P4 更新取代 | 2026-11-26 |
| `feat/t04c-media-own` | `dd27f9b` | T04-C 媒体外发由 `227fd42` 正式合入；main 的 probe/outbound 更完整（`dc89ca4`/`d86b764` 含 `--not-run`/`--confirm-live-send`） | 8 文件 +1175/−13：enqueue 测试 217/217 一致；outbound 314/330、worker 测试 122/203、probe 56/135、media_schema 38/50、evolution 单测 68/69 重合 | 2026-11-26 |

## 三、不删（保留）

| 分支 | tip SHA | 原因 | 依据 |
| --- | --- | --- | --- |
| `test/debt-idempotency-expiry` | `a2daefa` | E5 的源分支：7 绿例 + `request_record` helper 尚未移植进 main；2 红例按台账 E5 留债 | E5 未合（`eb858c9` 非 main 祖先）；E5 现候选 `bdfdc97` |
| `e5-idempotency-expiry` | `bdfdc97` | 进行中：候选已齐（3 文件 +186），等 QA 绑 `bdfdc97` 的定向计数 | `git log -1` → `bdfdc97`（原 `eb858c9` 已推进） |

## 四、已在规矩明确前删除（补记）

| 分支 | tip SHA | 去向 | 删除日期 |
| --- | --- | --- | --- |
| `probe-fe-timer` | 与 main 同点（零提交） | 前端FE 验证 fake timers 泄漏的临时探针，无唯一历史 | 2026-11-25（FE 自报） |

## 五、worktree 状态（删除时一并确认）

- 本批删除的 12 支中，7 支有 worktree，删除前均 `git status --porcelain` 为空才 `git worktree remove`：`fix/debt-d8-online-members`、`debt-b-declarations`、`docs/g5-compat`、`docs/debt-d`、`fix/debt-d5-fixtures`、`fix/debt-d1-declarations`、`merge/debt-baseline`。
- 无 worktree：`tmp/d3h`、`feat/t04c-media-own`、`docs-adr-index`、`docs-readme-status-sync`、`fix/debt-d4-d6-d7`（无）。
- 未动：`test/debt-idempotency-expiry`、`e5-idempotency-expiry` 及其余在役 worktree。
- **`fix/d1-contract-declarations`**：worktree 脏（4 个已暂存文件），2026-11-26 先存 patch（`plan/evidence/d1-contract-declarations-ebcd3f2-staged.patch`）再 `git worktree remove --force`，退出 0、目录已不存在、`git worktree list` 无该条；随后按 Chief 批复 **`git branch -D` 删除分支指针**（tip `ebcd3f2` 与 patch 均在本表留档，可按 `git branch <name> <tip>` 恢复）。

## 六、回滚（万一需要）

- 删除的只是分支指针；`git reflog` / `git branch <name> <tip SHA>` 可按上表 tip 恢复。
- 本表保留每支 tip SHA 与内容去向，恢复后可直接对照 main 找回来龙去脉。

## 七、已核并删除（内容已在 main / 被取代）

判定口径：`git merge-base --is-ancestor <tip> main` + **文件级 diff**（`git diff <tip> main -- <branch 改过的每个文件>`）＋对 lock/生成物查「main 相对分支的**删除行**是否为 0」（=main 是分支内容的超集）；不用 `git cherry`。判定日 2026-11-26，基线 `main@a552c80`。**删除执行**：2026-11-26，按 Chief 明确覆盖令（「归档齐即可删」为现行纪律）+ 组内删除纪律；删前逐个确认 worktree `status --porcelain` 为空。**恢复**：`git branch <name> <tip SHA>`（5 个 tip 的对象仍可达，`git cat-file -e` 全部 ok）。

| 分支 | tip SHA | 判定 | 内容去向 / 取代者 | 证据 |
| --- | --- | --- | --- | --- |
| `debt-a-idempotency` | `80e7918` | **已在 main（祖先）** | tip 就是 main 祖先，整支内容在 main 历史里 | `git merge-base --is-ancestor 80e7918 main` → yes（12:35 建，13:xx 已被后续合入链包含） |
| `fix/g7-patch-decls` | `9be7715` | **已在 main（squash）** | G7 七份 PATCH 声明 → squash `999c751`；后由 G6/D11 批次继续扩充契约 | 8 个 `schemas.py` + `test_g7_patch_declarations.py` **逐文件 diff 0 行**；`openapi.lock.json` 无删除行（main 是超集，`minProperties` 8 处对 8 处）；`OPENAPI-31.json` 仅 1 行删除 = 端点总数描述串 167→更新值 |
| `fix/g6-messages-bytes` | `41b65fa` | **已在 main（另一笔提交带入）** | 分支 delta 只是**注释措辞 + 迁移 docstring not_run 说明**（3 文件 +11/−6，无逻辑改动）：该 Arch rework 以 `e41370a` 同名提交进 main；迁移文件 `b7d4e9c1a2f3` 与回归测试**逐文件 diff 0 行**，`models.py` 的改写注释在 main:251–252 逐字一致 | `git diff 41b65fa main -- models.py` 的差异全部来自后续 G6-T1/P0 字节精确改动；`git log -S "utf8mb4_0900_ai_ci 是 NO PAD" main` → `e41370a` |
| `fix/d1-mypy` | `54b60b3` | **已被 main 同款修复取代** | 同一 mypy 方差问题由 `b47329c fix(campaigns): annotate preset pair constant to satisfy mypy invariance` 落地：`_PRESET_PAIR_REQUIRED: dict[str, Any]` + 注释、去掉 `JsonValue` 导入 | `git log -S "_PRESET_PAIR_REQUIRED: dict[str, Any]" main` → `b47329c`；main 上该文件即最终形态（本分支 2 行改动被同义实现覆盖） |
| `expiry-tests-port` | `11594d3` | **已被 E5 移植 + E5b 修复取代** | 早期模板同步/campaign 校验过期用例；main 用 E5 移植 `ef850ac`（`request_record`/`verify_retry`/事件计数夹具）+ E5b `2250f31` 的「只重试一次」版本取代 | 分支 40 个 `def test_*` **在 main 全部存在**，main 另多 1 条 `test_template_sync_gives_up_after_one_retry`；同名用例体已被 E5b 语义改写（如 `test_template_sync_request_expiry` 改用 `count_idempotency_events`/`EXPECTED_EVENTS`） |

- **本轮已删 5 支**（2026-11-26，Chief 覆盖旧「全部保留」口径并明确下令；worktree 先 remove 再 `branch -D`，删后 `git branch | wc -l` 120→**115**，`git worktree list` 残留 0）：`debt-a-idempotency`、`fix/g7-patch-decls`、`fix/g6-messages-bytes`、`fix/d1-mypy`、`expiry-tests-port`。恢复：`git branch <name> <tip>`。
- **未动**：`test/debt-idempotency-expiry`、`e5-idempotency-expiry`（`git branch --list` 两支仍在）。
- **已合待归档**（下一批删除对象，均已在 main，删除前仍须按本表逐支留档）：`fix/g6-p0-status-bytes@f038ea5`→`08356b6`、`feat/fe-internal-send-error@b5ca717`→`259fc05`、`feat/fe-generic-failure-copy@bdb497b`→`a552c80`、`fix/g9-skip-detection@4810e89`→`1a2bf3b`、`feat/fe-send-inflight-guard@442b376`→`dad2397`、`fix/g6-p1-remaining-bytes@6eba5d1`→`ca8cd99`。

- **本批待归档新增（2026-11-26 核，均已合入 main、**尚未删除**；删除前仍需按本表逐支留档）**：
  - `fix/g6-b3a-session-status-bytes@c519e7c` → `691dee6`（G6 3a 八列；证据 `git diff c519e7c 691dee6 -- Service/` **0 行**）
  - `fix/g6-b3b-provider-file-bytes@c02afbe` → `fc89674`（G6 3b 七列；证据 `git diff c02afbe fc89674 -- Service/` **0 行**）
  - `docs-branch-archive-fe-guards@eb2d374` → `0d6a6cf`（归档表第八节；证据 `git diff eb2d374 0d6a6cf -- docs/delivery/BRANCH-ARCHIVE.md` **0 行**）
  - `docs-g6-3b-runbook-tasks@409e665` → `191a331`（RUNBOOK 累计 38 列 + TASKS 3a/3b 批次；证据 `git diff 409e665 191a331 -- docs/delivery/MIGRATION-RUNBOOK.md docs/delivery/TASKS.md` **0 行**）
  - 说明：两支产品分支与各自合并提交之间，`git diff` 全文出现的差异只来自主线并行合并的 docs 文件（3a 侧 `TASKS.md` +92、3b 侧三份 docs +190/−67），`Service/` 路径 **0 行**；因此判定以「产品文件 diff 0」为准，不看全树 diff。

## 八、作废归档（未合入 main，2026-11-26 删除）

前端「运行期枚举大小写静态守卫」三版全部作废，Chief 止损裁定不再迭代第四版；结论由 Docs 记入 `docs/delivery/TASKS.md` §6：**运行期枚举大小写未覆盖**，静态只靠 TS 生成的字面量联合类型在编译期约束，运行期风险由 G6 字节精确 CHECK + 请求 `Literal` 拒绝（422）兜底，不再产生「raw 大写入库 → 响应反序列化 500」。根因是**无法机械锚定真实出站请求字段**：`JobsView` 走 `api.listJobs(requestQuery(cursor))`，字段在 helper 里而不在调用字面量内；退回到「按属性名扫」则会误伤展示对象与展示赋值。

本批三支 **均未合入任何提交**（`git merge-base --is-ancestor` 三支全否，Docs 复核基线 `main@0b1300a`，2026-11-26）；删除前两个 worktree `status --porcelain` 全空。

| 分支 | tip SHA | 作废理由（Arch/QA 判定） | 内容去向 | 删除日期 |
| --- | --- | --- | --- | --- |
| `test/fe-enum-case-guard` | `aec0d78` | 按属性名在全文扫：展示对象 `{ status: 'Pending' }` 与 `label="EMAIL"` 误红；真实请求体带引号键 `{ 'status': 'Pending' }`、`payload.status = 'Pending'` 漏放。既误伤又漏放 | **未合入任何提交**；tip 对象仍在本地对象库，`git branch test/fe-enum-case-guard aec0d78` 可恢复 | 2026-11-26 |
| `test/fe-outbound-enum-case` | `d3734c9`（中间版 `d8cb935` 亦作废） | 机制改为按属性名定位 `api.<method>(...)` 与赋值，但赋值扫描仍在全文件跑、不确认对象是否出站（`display.status = 'Pending'`、`display.status === label.toUpperCase()` 误报）；真实调用 `api.listJobs(requestQuery(cursor))` 的字段不在调用字面量内，候选声明覆盖不到，190 处 `api.*` 命中不等于覆盖到请求字段 | **未合入任何提交**；`git branch test/fe-outbound-enum-case d3734c9` 可恢复（`d8cb935` 为同一分支中间版） | 2026-11-26 |

- **已删除（2026-11-26）**：删前确认两个 worktree 干净（`status --porcelain` 0 行）→ `git worktree remove` 两支各退出 0 → `git branch -D test/fe-enum-case-guard test/fe-outbound-enum-case`，输出「已删除分支 …（原为 `aec0d78`）/（原为 `d3734c9`）」；删后 `git worktree list | grep -c enum` → 0、`git branch --list "test/fe-*enum*"` → 空。**删除当时** main 分支数 125 → 123（此后 FE 新建 `feat/d8-online-members-refresh`，计数随时间变化，本行只记删除当时口径）。
- **仍成立的口径**：守卫撤掉不等于枚举问题无防护——出站字段由 TS 生成联合类型在编译期约束，运行期大写/混合大小写由 G6 字节精确 CHECK 拒绝入库、请求侧由 `Literal` 校验返回 422；三层缺一才复现原缺口。
