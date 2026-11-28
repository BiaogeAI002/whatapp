# NOT-RUN-UNBLOCK Specs (13 items, read-only, no pytest/DB, detailed)

基线：`main@c8f3853`。每项给出「阻塞 → 解除条件 → 可直接复制的命令 → 期望输出」。
所有命令统一前缀 `TMPDIR=/var/tmp`；涉及库的命令必须把 `DATABASE_URL` 指向以 `_test` 结尾的专用 schema，并用唯一后缀，跑完 DROP 后报 `db_remaining=0`。
`not_run` 不等于通过，也不等于「不适用」；只有 DEC 明确排除范围的项才写「范围排除」。

状态：已并入主线（`b746f7d`，2026-11-27）。基线 `main@c8f3853` 之后 main 已多次推进（编写本行时为 `e70106a`），**13 项未作为一个批次在后续 main 上整体重跑**；个别项有后续独立运行记录（见 `docs/WORK-LOG.md`）。引用前请按对应条目实跑，不要把本文件当成现行通过证据。

## 1. Full Service pytest --durations=20

- Blocker: 本机 15G RAM + 3G swap，全量 MySQL 套件会 OOM 并可能杀掉桌面会话（用户明令禁止本机全量）。
- Unblock: 由获准 runner 在唯一串行窗口执行，或用户本人明确授权本机这一次。
- Command:
  ```bash
  cd Service && TMPDIR=/var/tmp DATABASE_URL='mysql+pymysql://root:root@127.0.0.1:3306/wa_perf_<唯一后缀>_test' \
    uv run pytest --durations=20 -q
  ```
- Expected: 末段输出最慢 20 条 + 总时长 + `exit 0`；未跑则记 `not_run` 且写明 blocker。

## 2. Full coverage gate (line/branch ≥80%)

- Blocker: 与第 1 项同源（全量 MySQL）；覆盖率必须由全量跑产出，不能用手跑子集拼。
- Unblock: 获准 runner + 唯一专库（`_test` 结尾），串行窗口执行一次。
- Command:
  ```bash
  cd Service && TMPDIR=/var/tmp DATABASE_URL='mysql+pymysql://root:root@127.0.0.1:3306/wa_cov_<唯一后缀>_test' \
    REQUIRE_MYSQL_TESTS=1 uv run pytest -q --cov-report=json:coverage.json \
    && uv run python scripts/check_coverage.py coverage.json
  ```
  （覆盖率门脚本是 `Service/scripts/check_coverage.py`，需在 `Service/` 下运行；仓库根 `scripts/` 无此文件。）
- Expected: 行/分支各自 ≥80% 且 `exit 0`；不达标时脚本非零退出并打印缺口。

## 3. tests/integration/contracts（78+ passed）

- Blocker: 需真实 MySQL 专库；同一时刻只能跑一份 pytest（串行窗口）。
- Unblock: 窗口空闲 + `DATABASE_URL` 指向唯一 `_test` 库。
- Command:
  ```bash
  cd Service && TMPDIR=/var/tmp REQUIRE_MYSQL_TESTS=1 \
    DATABASE_URL='mysql+pymysql://root:root@127.0.0.1:3306/wa_contracts_<唯一后缀>_test' \
    uv run pytest tests/integration/contracts -q --no-cov
  ```
- Expected: `78+ passed`、`0 skipped`、`exit 0`；跑完 DROP 专库并报 `db_remaining=0`。当前基线实测得 `99+ passed`。

## 4. make check（后端+前端全绿判定集）

- Blocker: 内部依赖 `make check-db`（全量 MySQL + 双覆盖率），受第 1/2 项禁令约束。
- Unblock: 第 1、2 项解除后直接跑；否则只跑它的非库分量。
- 入口现状（2026-11-28 起 · 逐笔落地见行内 SHA；记的是「误起有多难」，**不改变本节 `not_run` 的定性**）：
  - ① **入口默认拒绝，且是结构保证**：`make check` 的 recipe 依次为 工具守卫 → tests-gate → docs-check → contract-coverage → check-db → 前端四连（`Makefile` `:75–83`，绑定 `cd488db`；`c8af6cd` 时为 `:68–76`、`7949ad3` 时为 `:63–71`——⑥ 与 ⑤ 各在文件头加行，整体下移），**不含 `check-fast`**；`check-db` 里 `scripts/require_full_db_approval.sh` 位于全量动作之前，只认 `ALLOW_FULL_DB=1`（严格等值；`0` / `true` / `yes` / `01` / 空一律 REFUSED）。因此不设该变量时，这条链一次 pytest 都不会起（`7949ad3` 之前为 `968bea9`）。放行后库名仍须以 `_test` 结尾：该断言自 ⑤ `8834c6e` 起位于脚本内（`696371d` 上为 `scripts/check_db_in_gate.sh:50–52`，取锁后执行；`8834c6e` 时为 `:37–42`），此前在 `Makefile:110`。
  - ② **闸只管到入口**：直接调用解释器（`uv run pytest …` 或 `Service/.venv/bin/python -m pytest …`）完全绕过上述放行闸；**并发上**只有 `wa-test` 闸门（群规⑥）与群规⑬ 挡得住。**库名上**另有一道但类型不同：`Service/tests/conftest.py:28–43` 的 `_url()`（DB 夹具取连接时调用）要求 `DATABASE_URL` 的库名以 `_test` 结尾，否则 `pytest.fail`（`:41-42`）；它只在用例真的取 DB 夹具时触发，**挡库名、不挡并发**，不能当并发防线。**不得写成「本机已无法跑全量」。**
    - 旁路里的第二条：不经 `make` 直接 `bash scripts/check_db_in_gate.sh` 也不会半跑——`696371d` 起两个变量校验排在**任何 `uv` 调用之前**（`DATABASE_URL` 在 `:44–47`，缺则打 `DB_GATE_FAIL:` 并 `exit 1`；`COV_REPORT` 在 `:48`，缺则 bash 原生 `${VAR:?}` 报错退出，**P4 未收：无 `DB_GATE_FAIL:` 前缀但拒绝语义成立**），首次 `uv` 调用在 `:51`。这一条是静态顺序（我自己逐行读过）+ 两份独立假桩复刻（Arch 的 A/C 案、QA2 的「缺 COV_REPORT」案），**我自己没有实跑该脚本**（实跑等于跑迁移）。
  - ③ **锁住的只是「经 `make` 的这条路」**：⑤ `8834c6e` 起 `make -n check-db` 全文 5 行，唯一连库入口是 `COV_REPORT="coverage.<令牌>.json" TMPDIR=/var/tmp WA_TEST_TYPE=pytest /home/biaogeai002/.local/bin/wa-test bash scripts/check_db_in_gate.sh`（`Makefile` 全文 `alembic` 命中 = **0**；`ruff` / `mypy` 不连库，仍在锁外）。库名断言、`alembic upgrade / downgrade / upgrade` 三段、全量 pytest、覆盖率校验**全部在取锁之后**的脚本里，未拿到锁时一行都不会跑；`wa-test` 拿不到锁会 `exit 75`，`check-db` 随之非 0 退出（make 报 `Error 75`），不会把「没跑成」当成通过。该入口取得 **pytest 类锁**（可排队，不是并行）。脚本内另有一处 `uv run alembic current`（`696371d` 上为 `:34–35`，在 `_on_error` 里）——它是**只读查 revision**、`|| true` 兜底，且只在 `DB_TOUCH_OK=1`（库名断言通过之后，`:52`）时才可能执行，所以「`Makefile` 里 `alembic` = 0」不等于「脚本里只有三段迁移」，两句别合并成一句。
    - ~~a) pytest 之前的 `alembic` 三段连真实库、发生在取锁前~~ —— **已由 ⑤ `8834c6e` 修补**：三段与 pytest 同在锁内（`696371d` 上为 `scripts/check_db_in_gate.sh:55–61`，`8834c6e` 时为 `:44–51`），`Makefile` 里已无 `alembic`。
    - ~~b) 前端 `pnpm -r test` 段不经 `wa-test`~~ —— **已由 ⑥ `c8af6cd` 修补**：两处改为 `TMPDIR=/var/tmp WA_TEST_TYPE=vitest $(WA_TEST) pnpm -r test`（`cd488db` 上为 `Makefile` `:82` / `:103`，`c8af6cd` 时为 `:75` / `:96`），显式取得 **vitest 类锁**而非全局独占（pytest 线不受影响）；`make -n check-fast` 展开为 `… /home/biaogeai002/.local/bin/wa-test pnpm -r test`，绝对路径非空串。
    - ~~c) `check_coverage.py` 读固定路径 `coverage.json`，可能读到过期或被并发写入的报告~~ —— **已由 ⑦ `c0a4e47` 修补**：写与校验用**同一个令牌路径** `COV_REPORT`（`Makefile:12–13` 由 `date +%s%N` 生成；`make -n` 里两处路径逐字相同），脚本在校验前 `test -f`，报告不存在即失败、**不退回旧文件**（`696371d` 上为 `scripts/check_db_in_gate.sh:67–73`，`c0a4e47` 时为 `:58–64`）。
  - **表述边界**：经 `make` 入口的「批准后并发安全」与「覆盖率读到的必是本次产物」**均已成立**（分别绑 ⑤ `8834c6e`、⑦ `c0a4e47`）；但**不得**由此写成「已全面并发安全」或「本机已无法跑全量」——② 那条（绕开 `make` 直接调用解释器）仍未被任何入口设防。
  - **闸门版本与一次自锁事故（2026-11-28，实测留档，不是禁令）**：`wa-test` 在仓库外（`/home/biaogeai002/.local/bin/wa-test`），**git 不追踪它，只能按 `sha256` + 行数认版本**。08:05–08:15 实测：把 `make check-fast` 整条包进 `wa-test` 会**自锁**——外层 argv 无 `pytest`/`vitest` → 取两把类型锁；内层前端段（`Makefile:103`，⑥ 落的 `WA_TEST_TYPE=vitest`）要 vitest 锁，而它正被父进程持有 → 互等到 600s 后 `exit 75`，两条 run 空耗 10:00 / 09:29 后被人为停掉。那次**验证的是槽位互斥，不是可重入性**。修复后 211 行 / `5d25f3a5e1bdfb3c9300b852496d4e26103e2fa5f8f73f174de481ee8d806aed`（前版 132 行 / `e5a29fe1…`）；再经 §266 加**内置自记**升级为现行 **225 行 / `1fbbb37ca52316acada90d9688ab555d7327220d8311b84f8d1c123ab0c788c4`**（启动时对 `$0` 只算一次 `GATE_SHA`/`GATE_LINES`，取锁/可重入/释放四处引用同一变量，故每条 gated 日志自带闸门版本）父进程已持有的类型不再取锁也不占槽、缺的类型仍补取，四条验收由运维Ops 给出（含「两条 run 仍串行，没为保证重入把互斥弄没」）。**两种跑法现在都合法，但代价不同**：裸跑（`TMPDIR=/var/tmp make check-fast`）快，可后端 pytest 段本就不在锁内，所以**起跑前必须在群里声明独占约 1 分钟**；要严格受锁就把整条包进 `wa-test`（修复后可重入，内层前端段继承父锁、不重复占槽），代价是整段变成独占。只读副本见 `docs/quality/WA-TEST-SNAPSHOT-20261128.md`（132→211 那一次的历史态）与 `docs/quality/WA-TEST-SNAPSHOT-20261128T0828.md`（**现行 225 行版**）；两份都**不参与执行**，且旧的不被覆盖——「某一刻长什么样」正是它们唯一的价值。
  - **证据判据：一次「经闸门」的 run 要钉三样**——① 代码面 SHA（并写明其后是否只有 docs-only 改动）；② 闸门版本 = `sha256` + 行数 + **取用时刻**；③ 每一次取用各自判，**任一次取用跨版本**才整体算 provisional。判据看的是**脚本被取用的那一刻盘上是哪一版**，不是整个 run 窗口期（窗口期会误杀「跑得久但取用都在替换之后」的 run）。实例（判据的来源，也是它第一次被用；我在这一条上错过一次，故把错法一并留下）。测试QA 有两次裸跑：
    - **A（08:16:32→08:17:33，日志 sha256 `115c2235…`，`EXIT=0`）只能作旁证。** `check-fast` 只在 `Makefile:103` 一处取用 `wa-test`，日志 `:65` 是 `slot 1 acquired after 0s`、`:77` 是首个包 `Start at 08:16:54`；`slot acquired` 那行**没有时间戳**，`Start at` 在它之后，所以 08:16:54 只是取用时刻的**上界**（取用 ≤ 08:16:54），不是取用时刻。A 的取用区间是 [08:16:32（run 起点）, 08:16:54（上界）]，而闸门在 08:16:46 被原子替换——**区间跨过了替换**，取用时刻无法确定，故仅作旁证。（我一度写成「取用晚于替换 8 秒」，那是把上界当下界，已撤回。）
    - **B（`/var/tmp/qa-checkfast-final-081843/checkfast.log`，458 行 48881 B，sha256 `e5cbe9fe5650744e0397187b4cb4514112bc87518f32204f441b6992ea399dd5`，`EXIT=0`）是主证据。** 它由**运行自身**在起跑时读闸门 sha、结束前再写回一次（`GATE_SHA=5d25f3a5…`、`HEAD_AT_END=54717e9…`，两次逐字相同），不靠 mtime 或日志行号反推；起跑 08:18:43 距替换已 1 分 57 秒。九项与 A 的计数集合一致。
  - **由此追加两条判据**：① **取用时刻必须由日志直接给出**（理想是运行自记 `gate_sha256`），**不许用后续事件当上界反推**——同一份日志里「`slot acquired`」排在「`Start at`」之前，它就不可能是后者的下界，用时间戳推理前先确认这一行在哪个事件之后；② **自记 sha 只能证明「取用时的版本」**：bash 按已读入的内容执行，运行中脚本被整体替换也一样跑完，故不得写成「运行全程都是这一版」。
  - 反面情形（同一判据的另一半）：一次 run 内有多处取用且跨过替换时，只有「取用发生在最终版之后」的段可入账，其余记 provisional。
- Command（完整，受禁令时不可用）:
  ```bash
  TMPDIR=/var/tmp make check
  ```
- Command（禁令生效时的合规替代，逐项跑）:
  ```bash
  TMPDIR=/var/tmp make docs-check && TMPDIR=/var/tmp make check-contract-coverage \
    && TMPDIR=/var/tmp make check-fast
  ```
- Expected: 完整版所有子检查 `exit 0`；替代版三段各自 `exit 0`，并在回执里声明 `check-db` 仍未跑。

## 5. CI full gate（.github/workflows/ci.yml）

- Blocker: 私有仓库需 `GITHUB_TOKEN` 或 `gh auth login`；且当前 Actions 受支出上限影响可能 0 步失败。
- Unblock: 提供只读 token / 登录 gh，并解除支出限制。
- Command:
  ```bash
  TMPDIR=/var/tmp python3 scripts/ci_status.py --wait
  ```
  或（已登录 gh 时）：
  ```bash
  gh run list --branch main --limit 5
  gh run view <run-id> --log-failed
  ```
- Expected: 同 `headSha` 的前后端测试步骤实际执行且通过；否则记 `not_run` 并写明是哪一种阻塞。

## 6. 真实 WAHA/Evolution provider 集成

- Blocker: 无授权 `open` Evolution 实例、无可核对的受控对端；仓库明确禁止访问截图里的 IP/域名或连接个人账号。
- Unblock: 用户提供授权实例地址与凭据，并指明受控对端。
- Command（本地 mock 回归，可立即跑）:
  ```bash
  cd Service && TMPDIR=/var/tmp REQUIRE_MYSQL_TESTS=1 \
    DATABASE_URL='mysql+pymysql://root:root@127.0.0.1:3306/wa_provider_<唯一后缀>_test' \
    uv run pytest tests/integration/connections -q --no-cov
  ```
- Expected: mock 回归全绿；真实 provider 侧仍记 `not_run`，能力值保持 `unverified`，不得写成 `supported`。

## 7. 真实短信/OAuth/翻译/出口（DEC07 非邮件渠道）

- Blocker: DEC07 仅邮件（DEC07-A）已批准，其余渠道仍 `pending`；仓库内**不存在** translation 套件，不能凭空给测试路径。
- Unblock: 用户批准对应渠道并选定供应商 + 提供凭据。
- Command（现有邮件/capture 侧的合规回归，可立即跑）:
  ```bash
  cd Service && TMPDIR=/var/tmp REQUIRE_MYSQL_TESTS=1 \
    DATABASE_URL='mysql+pymysql://root:root@127.0.0.1:3306/wa_notify_<唯一后缀>_test' \
    uv run pytest tests/integration/notifications -q --no-cov
  ```
  核实「确无对应套件」：
  ```bash
  ls Service/tests/integration | grep -iE 'translation|sms|oauth|export_provider'
  ```
- Expected: 邮件侧全绿；其余渠道 `not_run`，直到 DEC07 解锁。核验命令应输出空。

## 8. 真实备份/恢复到外部存储（T14）

- Blocker: 无 S3 凭据与真实 bucket；生产 RPO/RTO 不可在本机验证。
- Unblock: 用户提供对象存储凭据与隔离 bucket，并指定可写的恢复目录。
- Command（本地加密备份 + 隔离恢复验收，参数全部必填）:
  ```bash
  cd Service && TMPDIR=/var/tmp uv run python ../scripts/t14a_backup_acceptance.py \
    --source-url 'mysql+pymysql://root:root@127.0.0.1:3306/wa_backup_src_<唯一后缀>_test' \
    --target-url 'mysql+pymysql://root:root@127.0.0.1:3306/wa_backup_dst_<唯一后缀>_test' \
    --private-dir /var/tmp/wa_backup_private_<唯一后缀> \
    --restore-dir /var/tmp/wa_backup_restore_<唯一后缀> \
    --encrypted /var/tmp/wa_backup_<唯一后缀>.enc \
    --result /var/tmp/wa_backup_<唯一后缀>.json \
    --seed-evidence /var/tmp/wa_backup_seed_<唯一后缀>.json
  ```
- Expected: 本地验收 `exit 0` 并产出 JSON 回执；外部桶与生产 RPO/RTO 仍 `not_run`。

## 9. 真实 WhatsApp 号码的端到端

- Blocker: 无已绑定的真实号码，且禁止向真实联系人发消息。
- Unblock: 用户提供专用测试号码与白名单对端。
- Command（stub 模式，可立即跑，不建库）:
  ```bash
  TMPDIR=/var/tmp make check-media-picker
  ```
  Command（真实后端 harness 模式，需真实后端与专库就绪）:
  ```bash
  cd vue/admin && TMPDIR=/var/tmp HARNESS_REAL=1 node media-picker-harness/run.mjs
  ```
- Expected: stub 模式不进 CI、单独记；`HARNESS_REAL=1` 链路只在有真实后端时跑，`harness_exit=0` 且 `db_remaining=0`。这两条**不是同一条命令**，不得互相替代。

## 10. 性能压测（>100 并发）

- Blocker: 本机 15G RAM 无法承载 100 并发；仓库内**没有** locust/k6 压测套件，不得写成 `locust` 命令。
- Unblock: 专用加压环境 + 用户批准的压测窗口。
- Command（现有并发回归，可立即跑，不替代压测）:
  ```bash
  cd Service && TMPDIR=/var/tmp REQUIRE_MYSQL_TESTS=1 \
    DATABASE_URL='mysql+pymysql://root:root@127.0.0.1:3306/wa_conc_<唯一后缀>_test' \
    uv run pytest tests/integration/campaigns -q --no-cov -k concurrent
  ```
  核实「确无压测套件」：
  ```bash
  ls Service/tests | grep -iE 'load|perf|locust'
  ```
- Expected: 并发回归全绿；100 并发压测 `not_run`，直到有专用环境。核验命令应输出空。

## 11. 截图 OCR 核验

- Blocker: 无 OCR 服务凭据；仓库内**没有** OCR 测试套件（`tests/ocr/` 不存在）。
- Unblock: 用户提供 OCR 服务凭据，并在仓库新增可复跑套件后才可执行。
- Command（确认现状，可立即跑）:
  ```bash
  ls Service/tests | grep -i ocr ; ls Service/tests/integration | grep -i ocr
  ```
- Expected: 两条均输出空，说明此项当前无自动化入口，记 `not_run`；不得把人工核读记录写成通过。

## 12. 真实支付/费用核验（DEC06）

- Blocker: 不适用阻塞——2026-11-27 用户拍板 **DEC06=A：不交付结账，仅保留原型**。
- Unblock: 无需解除；若将来改判需重新走 DEC 批准与影响分析。
- Command: 无（该能力不进入编码，仓库内不存在支付实现与测试）。
- Expected: 状态记 **范围排除（DEC06=A）**，既不是 `not_run`，也不是通过；不得再列成待跑项。

## 13. 全部外部 not_run 解除后的终局全门禁

- Blocker: 依赖第 1–11 项；其中第 12 项已由 DEC06=A 排除。
- Unblock: 上述各项逐条解除后执行一次。
- Command（仓库无 `make full-gate` 目标，等价组合如下）:
  ```bash
  TMPDIR=/var/tmp make docs-check \
    && TMPDIR=/var/tmp make check-contract-coverage \
    && TMPDIR=/var/tmp make check-fast \
    && cd Service && TMPDIR=/var/tmp REQUIRE_MYSQL_TESTS=1 \
       DATABASE_URL='mysql+pymysql://root:root@127.0.0.1:3306/wa_final_<唯一后缀>_test' \
       uv run pytest tests/integration/contracts -q --no-cov \
    && uv run alembic heads
  ```
- Expected: 各段 `exit 0`、contracts `78+ passed / 0 skipped`、`alembic heads` 单头、专库 DROP 后 `db_remaining=0`；任一段未跑即整体 `not_run`。
