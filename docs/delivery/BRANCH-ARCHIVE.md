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
