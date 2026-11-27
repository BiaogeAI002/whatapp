# 前端覆盖率测量（vue/admin）· 2026-11-27

测量人：前端FE2。**这只是一次单端测量，不是覆盖率门禁，也不代表覆盖率达标。**

口径先写死（任何引用本文件的地方不得改写）：

- 只有 `vue/admin` 单端实测：**lines 91.01%、branches 82.68%**（原始计数见下表），`517 passed`。
- `vue/daili`、`vue/vuedemo` **未测**（`not_run`）；后端整体覆盖率同样 `not_run`。
- 没有加 `coverage.thresholds`，所以**不存在「覆盖率门禁通过」这件事**；本文件里出现的百分比是测量值，不是通过条件。
- 本文只读产物在 `/var/tmp/fe2-coverage/vue/admin/coverage/`（不随仓库分发），报告本身不构成测试证据的复跑入口；复跑方法见下节命令。
- **本文件是 2026-11-27 时点的测量**：其中的 `517 passed` 是测量当时的用例数。此后新增用例不会回头改写本文件（例如 `tests/PlatformAuthPanel.test.ts` 由 3 条扩到 8 条后，admin 的用例数会随之增加），所以「本文件写 517、当前跑出更多」不是矛盾——前者是时点值，后者是现行值，本文件不预测现行总数。要确认现行用例数请跑 vitest 取 `Tests` 行，别拿本文件的数值当门禁。

## 现行值（另起一行，不混入上面的时点测量）——**已作废**（`522` 那组只作历史；按 SHA 绑定的现行值见下方 `5d84e38` 节）

> **已作废（2026-11-27 晚）**：本节前提已被打破——`8ecc490` 改了 `vue/admin/tests/ConversationView.test.ts`（+67/−23，test-only），按本节自己的失效条件（`vue/admin` 或 `packages` 一有改动即作废），`80 files / 522 passed @ f32ba2e` **不再作为现行值引用**。新值必须在改动后的 SHA 上实跑 vitest，记 `Test Files / Tests / exit` 并写明谁跑的、怎么跑的；**不得用算术把 522 补成 523**——多出来的条数属于哪几笔要由实跑说明。

- **截至 `main@f32ba2e5e506842632b3c7fd2982542f5f166310`（2026-11-27）**：`vue/admin` 全量 **Test Files 80 passed (80) / Tests 522 passed (522) / exit 0**；同日单文件 `tests/PlatformAuthPanel.test.ts` = **8 passed**，`pnpm exec vue-tsc --noEmit` **exit 0**。
- 这一行的来源是**测试QA 的独立跑**（检出 detached 在该 SHA、走 `wa-test` 闸门，非作者自测）；文档维护者（文档Docs）没有重跑，只按文件级核对：`git diff --numstat 89a5e61 f32ba2e -- vue/admin/tests/PlatformAuthPanel.test.ts` = **0 行**，两边 blob 同为 `18c93a5c…`。
- **上面时点测量里的覆盖率百分比（lines 91.01% / branches 82.68%）未随之重测**，仍是 `2026-11-27` 那次 `src/` 口径的值，记为 `not_run` 的部分不因本条改变。
- 本条的失效条件是**产品/测试代码变动**，不是「main 一前进」：实测 `main@8c764df` 与 `f32ba2e` 在 `vue/admin` + `packages` 上 `git diff --numstat` = **0 行**（其后数笔全是 docs-only），故本条在 `8c764df` 上仍成立。**一旦这两个目录出现改动就作废**，需要重跑而不是沿用，也不得拿来当覆盖率门禁。该条件**已于 2026-11-27 晚由 `8ecc490` 触发**（`vue/admin/tests/ConversationView.test.ts` +67/−23），见本节开头的作废说明。

### 快照（按 SHA 绑定 · 2026-11-28 06:03 实跑 `682`，两轮独立一致）——**现行值**

- 绑定 **`main@58ac1d1`**（`58ac1d1 → c8bcd3c` 在 `vue/admin` + `packages` 上 **0 行差**，故该数在现行 main 上成立）：`vue/admin` 全量 **Test Files 83 passed (83) / Tests 682 passed (682) / failed 0**。
- **两轮独立运行、数字逐位相同**（不是一次性巧合）：
  - `/var/tmp/fe2-full-58ac1d1.log`（`main@58ac1d1`，Start 06:03:19，98.81s）sha256 `16696b35e6960cc0741870e4bb45d7255670044172a5b3eb27d2bcec78952076`
  - `/var/tmp/fe2-full-1227e03.log`（`main@1227e03`，Start 05:47:34，108.78s）sha256 `75fb4c6a1def2acfb21069c14277be28f6b52a63209552e1b9adc797178a80f9`
  - 两行的 `Test Files` / `Tests` 都是 `83 / 682`；同一个 `main@58ac1d1` 上还有 `vue-tsc` 空输出（exit 0）与 `eslint --max-warnings 0` 无输出（通过），但那是另外两条命令的结果，本文只记用例数。
- **文件数 83 另行核过**：`git ls-tree -r HEAD -- vue/admin/tests | grep -c '\.test\.ts$'` = **83**，与 `Test Files` 一致。
- **百分比这一次仍然没有重测，但前提未变**：`git diff --numstat 5d84e38 58ac1d1 -- vue/admin/src packages` = **0 行**，故 `630` 那节的 lines **93.06%** / branches **85.09%** / functions **75.22%** 继续成立；本节与上面几节一样，**只更新用例数与 `Test Files`**。
- **旧值全部作废，不得混引**：`660`（本轮之前的参考值）、`642 @ 24cdae8`、`630 @ 5d84e38`、`621 @ c3fea12`、`593 @ 3a15411`、`591 @ 104bf6b`、`579 @ f34ae70`、`522 @ f32ba2e` **一律只作历史**；现行只有本节 `682 @ 58ac1d1`。差额（682−642 = 40、682−660 = 22、682−593 = 89）**不得用加法归因**，多出的文件与条数归属以各笔测试提交的合并记录为准。
- **失效条件**：`vue/admin`（含 `tests`）或 `packages` 任一有改动即作废，须重跑；不得据此表述「覆盖率达标」或「门禁通过」。

### 其余 5 个前端包（`72` 例 / `7` 文件）——**2026-11-28 07:55–07:56 五包各自独立复跑**

- 口径：本节只记 `vue/admin` 以外 5 包的用例数，**不改变**上方 `682` 那条现行值；也不构成覆盖率测量（这 5 包的覆盖率仍 `not_run`）。
- 逐包（每包一次独立运行、绑 `d14124a`；`sha256` 按各日志**首行 `--filter`** 与包名对应，**不是**按文件名字母序）：

```
sha256(前16)        包               Test Files        Tests            日志尾行
594b4d1fda588a97   @wa/api-client   1 passed (1)      66 passed (66)   [wa-test] slot 1 released (exit 0)
75dd8e5bc9f1c005   @wa/daili        2 passed (2)       2 passed (2)    [wa-test] slot 1 released (exit 0)
8a843d8a925688b1   @wa/features     1 passed (1)       1 passed (1)    [wa-test] slot 1 released (exit 0)
287c36d0df59f12c   @wa/ui           1 passed (1)       1 passed (1)    [wa-test] slot 1 released (exit 0)
1a14a7f36ef0f72c   @wa/vuedemo      2 passed (2)       2 passed (2)    [wa-test] slot 1 released (exit 0)
                     ── 合计 7 文件 / 72 例
```

- **来源与强度（口径变更，保留旧写法对照）**：~~仅 `make check-fast` 一处输出，未单独复跑~~ —— **已由 2026-11-28 07:55–07:56 的五包独立复跑取代**。每包命令为 `TMPDIR=/var/tmp WA_TEST_TYPE=vitest /home/biaogeai002/.local/bin/wa-test pnpm --filter <pkg> run test`，各自取得 vitest 类锁、各自 `released (exit 0)`；产物目录 `/var/tmp/fe-pkg-1795823756/`，每包一个 `.log`（约 600 B）。**数字没变（仍是 7 文件 / 72 例），变的是来源强度**：原先只有一段合并输出，现在每包能各自指到日志。
- 旧的合并输出仍可交叉核对：`/var/tmp/chief-checkfast-final.log`（45233 B，sha256 `2cd94c21c3d5c8556960ba80fe2c3de225be972b8938601da44bf45f63660c90`）里这五行摘要与新日志逐位相同；但**不再**把它当这 72 例的唯一来源。
- **文档维护者（文档Docs）做了什么**：按各日志**首行 `--filter`** 逐份核对包名与 `sha256`（按文件名字母序贴会整体错位一位——作者第一版回执即如此，已更正）；`Test Files` / `Tests` / `released (exit 0)` 三处逐份看过；**没有重跑这 5 包**（复跑属前端 FE 的活）。
- **绑定**：复跑时 `main = d14124a`；`d14124a → cd488db` 在 `vue` + `packages` 上 `git diff --numstat` = **0 行**（该区间只动 `Makefile`、`scripts/*` 与台账），故该读数在现行 main 上成立。
- **不得这样写**：`682 + 72 = 754` **只是相加，不是「754 例各自独立验证过」**；~~`72` 只有一处输出~~——现在 `72` 也有逐包日志了，但 `682`（两轮独立）与 `72`（每包各一次）仍是两种不同强度的证据，引用时必须带粒度。同样不得写成「90 文件 / 754 例的门禁通过」：这些是测试命令的读数，不是门禁结论，也不是覆盖率门禁。
- **失效条件**：这 5 包的 `src` 或 `tests` 任一有改动即作废，须重跑；`/var/tmp` 下的日志重启即失，**复跑入口是命令本身，不是这份路径**。

### 快照（按 SHA 绑定 · 2026-11-28 03:50 实跑 `642`，Chief 门禁窗口实测）——用例数已被上方 `682` 节取代（百分比仍未被任何一轮重测）

- 绑定 **`main@24cdae8`**（该轮实跑时 main 为 `68ee63b`；`68ee63b → 24cdae8` 在 `Service`/`vue`/`packages` 上 **0 行差**，故该数在 `24cdae8` 上成立）：`vue/admin` 全量 **Test Files 82 passed (82) / Tests 642 passed (642) / failed 0 / exit 0**。
- **证据（绝对路径 + sha256）**：`/var/tmp/chief-final-admin.json`，212081 字节，sha256 `63e5a7734bdee5f8c3a5dd5c3575ded4b820bbdaefc52e353b4aa11ae9daada9`，`startTime` = 2026-11-28T03:50:35+08:00。数字由我解析该 json 读出：`numTotalTests 642 / numPassedTests 642 / numFailedTests 0 / numFailedTestSuites 0 / success true`（计划Plan 独立读过同一份，结论一致）。
- **文件数 82 另行核过**：`git ls-tree -r HEAD -- vue/admin/tests | grep -c '\.test\.ts$'` = **82**，与 `Test Files` 一致。注意 vitest json 的 `numTotalTestSuites`（本次 **230**）是 **describe 块**计数，**不是文件数**，别拿它当 `Test Files`。
- **百分比未重测，但前提未变**：`git diff --numstat 5d84e38 68ee63b -- vue/admin/src packages` = **0 行**，故下方 `630` 那节的 lines **93.06%** / branches **85.09%** / functions **75.22%** 仍然成立，只是**用例数**被本条取代。
- **差额不得相加归因**：`642 − 630 = 12`、`642 − 579 = 63`；多出的条数归属以各笔测试提交的合并记录为准，不许用算术把旧值补成新值。
- **失效条件**：`vue/admin`（含 `tests`）或 `packages` 任一有改动即作废，须重跑；不得据此表述「覆盖率达标」或「门禁通过」（本文件仍无 `coverage.thresholds`）。

### 快照（按 SHA 绑定 · 2026-11-28 凌晨 `5d84e38` 实跑 `630`，禁 `singleFork` 的固定命令）——用例数已被上方 `642` 节取代（百分比仍有效）

- 绑定 **`main@5d84e38a7223b82b26bb21ffd7543fd9b5dd52a0`（2026-11-28 00:55 起跑，墙钟 2min24.1s）**：`vue/admin` 全量 **Test Files 82 passed (82) / Tests 630 passed (630) / failed 0 / exit 0**。
- **为什么是用这条命令测的**：`--poolOptions.forks.singleFork=true` 会让整批测试文件共享同一个 jsdom，前序文件 teleport 到 `document.body` 的弹层文本会残留（TSH-2 已定性，见 `fe-tsh2/REPORT.md`）。自 2026-11-28 起全量与覆盖率**禁用 `singleFork`**，限并发只许 `maxForks=1`；所以现行值只认这条命令的产物，旧 `singleFork` 快照只能作旁证。
- **命令（五个开关显式给出）**：前端FE 实跑，经 `wa-test` 闸门（`TMPDIR=/var/tmp`），systemd 单元 `fe-cov-nosf-5c81`（CPU 3min16.8s、内存 peak **769.7M**、swap 增量 0B）。参数：`--isolate --pool=forks --poolOptions.forks.maxForks=1 --poolOptions.forks.singleFork=false --no-file-parallelism --coverage --coverage.provider=v8 --coverage.reporter=json-summary --coverage.include='src/**/*.{ts,vue}' --coverage.exclude='src/**/*.d.ts' --reporter=json --testTimeout=120000`。
- **覆盖率（`src/` 口径，84 个源文件，`--coverage.include='src/**/*.{ts,vue}'`）**：lines **93.06%**（13829/14859）、statements **93.06%**（13829/14859）、branches **85.09%**（5138/6038）、functions **75.22%**（987/1312）。**整包口径（91 文件）本轮 `not_run`**，不写数；84 与 91 是两个口径，不得混用。
- **证据（绝对路径 + sha256）**：`/home/biaogeai002/.dsh/bot/workspace/fe-cov-nosf-5c81/results.json`，sha256 `3723ba1139d0f20d60152354e2b440c2d20abf73fe7957c04148f73ffcb28b0f`；同目录 `coverage-summary.json`，sha256 `a5f9f06d75e9b77e8da1ea449d35179a1e2fbec5b7208fea26a43f4f8734384a`。数字是我按文件解析这两个 json 读出的（`testResults 82 / numTotalTests 630 / numPassedTests 630 / numFailedTests 0 / numFailedTestSuites 0 / numPendingTests 0 / success true`；覆盖率取 `total`），不是从屏幕摘要抄的。
- **与 `f98ca8d` 那组旧口径的互相印证（旁证，不作现行值）**：`f98ca8d` 上曾用 `singleFork=true` 跑过一轮（单元 `fe-cov-f98-7c3a`，`results.json` sha256 `b8cda2f8…`、`coverage-summary.json` `aa34ca7f…`），四个百分比与本节的 93.06% / 85.09% / 75.22% **逐位相同**；`git diff --numstat f98ca8d 5d84e38 -- vue/admin/src packages` = **0 行**。两组数互相印证，但**只有本节（禁 `singleFork`）可作现行值**。
- **失效条件分两半**：① 百分比——`vue/admin/src` 或 `packages` 一有改动即作废，须重跑；② 用例数与 `Test Files`——`vue/admin/tests` 再新增或改动一笔即过期。两种情况都不得据此表述「覆盖率达标」或「门禁通过」（本文件仍无 `coverage.thresholds`）。
- **`621` 与 `630` 是两个不同 SHA 上的实跑值**，差值不得用加法解释，归属以各笔测试提交的合并记录为准。

### 快照（按 SHA 绑定 · 2026-11-28 凌晨 `c4bbde6` 实跑 `630`）——用例数已由上方 `5d84e38` 节取代（同为 `630`），百分比已重测

- 绑定 **`main@c4bbde63735e95395df93e0b3649b87b3a289566`（2026-11-28；该提交现为 `main@9e465d0` 的祖先，自它到 `9e465d0` 只有 docs 提交）**：`vue/admin` 全量 **Test Files 82 passed (82) / Tests 630 passed (630) / failed 0 / exit 0**。
- **来源是测试QA 的实跑，不是作者自测、也不是群消息转述**：两轮产物都在 `/home/biaogeai002/.dsh/bot/workspace/qa-flake-verify/`，`run1.json`（sha256 `42e286f71eefc3b9d65b22c4ed9184782cd32e5b46e90c9a3c4f115616029da8`）与 `run2.json`（sha256 `c9941a6686bec1ff23a1bf0e9090cf827b9e0d0e5c386ea8a60e501cde247daa`）。我按文件独立解析两份 json，逐项为 `testResults 82 / numTotalTests 630 / numPassedTests 630 / numFailedTests 0 / numFailedTestSuites 0 / numPendingTests 0 / success true`，两轮完全相同——**数字是从 json 读的，不是从屏幕摘要抄的**。
- **json 里没有命令行、也没有 SHA 字段**：绑定到 `c4bbde6` 来自测试QA 的报告（跑在该 SHA 的检出上）；本节可自证的是「两份 json 的 sha256 与所报一致、数字与所报一致」，**不把绑定说成 json 自证**。
- **覆盖率百分比已由上方 `5d84e38` 节取代**：本节原先引用的 `c3fea12` 旧快照（93.03% / 84.63% / 74.35%）只作历史；现行值是在**禁 `singleFork`** 的固定命令下实测的 93.06% / 85.09% / 75.22%。三段产品面都未变，可核：`git diff --numstat c3fea12 c4bbde6 -- vue/admin/src packages` = 0 行、`git diff --numstat f98ca8d 5d84e38 -- vue/admin/src packages` = 0 行、`git diff --numstat 5d84e38 b073545 -- vue/admin/src packages` = 0 行；`c3fea12 → c4bbde6` 变的只有 `vue/admin/tests` 四个文件（`AnalyticsView.test.ts`、`AppRouter.test.ts`、`ConnectionsView.test.ts`、`OrganizationsView.test.ts`）。
- **失效条件照旧分两半**：① 百分比——`vue/admin/src` 或 `packages` 一有改动即作废，需重跑；② 用例数与 `Test Files`——`vue/admin/tests` 再新增或改动一笔即过期，须在新 SHA 上实跑取新值。两种情况都不得据此表述「覆盖率达标」或「门禁通过」（本文件仍无 `coverage.thresholds`）。
- **`621` 与 `630` 是两个 SHA 上的实跑值**：`621 @ c3fea12`、`630 @ c4bbde6`，**差值不得用加法解释**，归属以各笔测试提交的合并记录为准。

### 快照（按 SHA 绑定 · 2026-11-27 夜 `c3fea12` 实跑 `621`）——取代下方 `593` / `591` / `579` 三个历史节

- **这是一份按 SHA 绑定的快照，不是「现行值」**：绑定 **`main@c3fea12f0c994ef92e97e4bc2c9c20427b3a920e`（2026-11-27 夜）**，`vue/admin` 全量 **Test Files 82 passed (82) / Tests 621 passed (621) / failed 0 / exit 0**。
- **用例数 `621` 已被上方 `main@c4bbde6` 的实跑 `630` 取代**：`621` 只属于 `c3fea12` 时点，`630` 是另一个 SHA 上的实跑值，**两者不得互相替换，也不得用加法把 `621` 补成 `630` 或把差值归给某几笔**；差值归属以各笔测试提交的合并记录为准。
- **百分比是 `c3fea12` 的 `src/` 快照，前提是命令行实跑不是推断**：`git diff --numstat 3a15411 c3fea12 -- vue/admin/src packages` → **空输出（0 行）**；其后到 `d81a3ec` 再核一次仍是 **0 行**（`git diff --numstat 3a15411 HEAD -- vue/admin/src packages` 空输出）。所以这组百分比可与 `3a15411` 那组直接对照，并且**只要 `vue/admin/src` 或 `packages` 不出现改动就一直成立**；变的只有 `vue/admin/tests`。
- **覆盖率（`src/` 口径，84 个源文件，`--coverage.include='src/**/*.{ts,vue}'`）**：lines **93.03%**（13824/14859）、statements **93.03%**（13824/14859）、branches **84.63%**（5061/5980）、functions **74.35%**（974/1310）。本轮只跑 `src/` 口径；**整包口径 not_run**（没跑就不写数）。
- **执行者 / 命令 / 单元**：前端FE 实跑，经 `wa-test` 闸门（`TMPDIR=/var/tmp`），systemd 单元 `fe-cov-c3fea12`（首轮，墙钟 61.94s、内存 peak 2.1G、swap 0）与 `fe-cov2-c3fea12`（复跑，57.31s、peak 1.9G）。命令：`vitest run --coverage --coverage.provider=v8 --coverage.reporter=json-summary --coverage.reporter=text --coverage.include='src/**/*.{ts,vue}' --coverage.exclude='src/**/*.d.ts' --coverage.reportsDirectory=<workspace> --testTimeout=120000 --no-file-parallelism --pool=forks --poolOptions.forks.singleFork=true`。
- **证据（绝对路径 + sha256）**：`/home/biaogeai002/.dsh/bot/workspace/fe-cov-c3fea12/coverage-summary.json`，sha256 `c952f844b9e6301851b6fa5bfd51b86315d14102f2c3c21984c16402490e7618`（两次跑逐字节相同，可复核）；同目录 `results.json`（vitest json reporter，2796079 字节）sha256 `27c1a2dc5db89fe14d3ce274d7a11cf636a39d9d713fc3768524ef3a96aefcf8`——**`Test Files 82 / Tests 621 / failed 0` 就是从这个 json 的 `testResults.length`、`numTotalTests`、`numFailedTests` 读的**，不是从屏幕摘要抄的。
- **三个数不是一件事**：`84` 是 `src/` 口径源文件数，`82` 是本轮 `Test Files`，`80` 是上一版（`3a15411` 时点）的 `Test Files`。**`621` 与 `593` 的差不得用算术解释**：`AppRouter.test.ts` 新增 9 条是其中一笔，其余归属以各笔合并记录为准，本节只报实跑值。
- functions 由 `3a15411` 的 `69.16%`（906/1310）到本轮 `74.35%`（974/1310），这是**两个时点的实跑值**；与 `src/app/router/index.ts` 从 0/55 到 55/55 的改动方向一致，但因果以各笔合并记录为准。
- **失效条件分两半，别再混**：① 百分比——`vue/admin/src` 或 `packages` 一有改动即作废，需重跑；② 用例数与 `Test Files`——**只要 `vue/admin/tests` 新增或改动一笔就过期**（现已因 `0f9fd75`、`96c3b23` 过期），不必等产品代码变。两种情况都不得据此表述「覆盖率达标」或「门禁通过」（本文件仍无 `coverage.thresholds`）。
- 本文件下半部分「四个总数」「行/分支最低 10 个组件」等表仍是 `70ac92e` 时点的**历史时点值**（91.01% / 82.68% / 67.00% / 517 passed），保留作对比，**不再作为现行值引用**；现行数只认按 SHA 绑定的最新快照节。

### 历史值（2026-11-27 夜 · `3a15411` 实跑 `593`）——**已作废**（被上面 `c3fea12` 那节取代）

- 绑定 **`main@3a15411`（树 `0acf5125`，2026-11-27 夜）**：`vue/admin` 全量 **Test Files 80 passed (80) / Tests 593 passed (593) / exit 0**，耗时 **36.61s**（仓库内 `vitest 3.2.7`）。
- **来源是测试QA 的独立实跑**（不是转述、也不是从 `591` 推算）：systemd 单元 `qa-cov-5e83`，走 `wa-test` 的 vitest 槽、`TMPDIR=/var/tmp`；产物 `/home/biaogeai002/.dsh/bot/workspace/qa-cov-5e83/cov-noall/coverage-summary.json`（29552 字节，sha256 `c48e536542025b5add0deee847b7d36d77e4431c6b972782c4470a002fc13b97`），日志同目录 `cov-noall.log`。前端FE 又独立按该 json 复算过两套口径（源文件 84 个、全部 91 个），与 QA、Chief 三方数字逐位一致。
- **覆盖率必须连 `include` 范围一起引用，离开范围的数字不算数**。同一份 json 的两套口径：
  - **`src/` 口径（84 个源文件，`--coverage.include='src/**/*.{ts,vue}'`，与下方「怎么跑的」命令一致）**：lines **92.85%**（13797/14859）、statements **92.85%**（13797/14859）、branches **83.94%**（4927/5870）、functions **69.16%**（906/1310）。
  - **整包口径（91 个文件，未加 `src` include）**：lines/statements **87.66%**（13797/15738）、branches **83.89%**（4930/5877）、functions **69.02%**（909/1317）。与 `src/` 口径相差的 **879 行**全部是覆盖 0 的非源文件：`media-picker-harness/` 6 个（`api-stub.ts`、`auth-store-stub.ts`、`main-real.ts`、`main.ts`、`run.mjs`、`vite.real.config.mjs`）+ `uno.config.ts`。
  - **分母差异不是 `--coverage.all` 造成的**：测试QA 另跑了一份带 `--coverage.all` 的对照，产物 sha256 与不带时**完全相同**（都是 `c48e5365…`），在 `vitest 3.2.7` + 当前配置下该开关对产物零影响。跨轮比较只能对齐 `provider / include / exclude`。
- **三个数不是一件事，不得混写**：`84` 是 `src/` 口径的源文件数，`91` 是整包口径的文件数，`80` 是 `Test Files` 的测试文件数。
- **`593` 与 `591` 的差是实跑出来的**：`f2a2ee5` 合入的 `fed90e53` 把 `tests/ForgotPasswordView.test.ts` 的 `it(` 从 3 提到 5（`42 0`，产品面 0 行），正好 +2；**不得用算术把 591 补成 593**。
- **两路独立来源都在正文里**：① 前端FE @ `104bf6b` = `591`（单元 `fe-cov-104bf6b-9a3c`，53.79s，json `/var/tmp/fe-cov-104bf6b-summary.json`，sha256 `da83f958…`）；② 测试QA @ `3a15411` = `593`（本节，单元 `qa-cov-5e83`，36.61s，json `c48e5365…`）。两组在 `src/` 口径下 lines/statements/functions **一字不动**，只 branches 由 `83.91%`（4925/5869）变为 `83.94%`（4927/5870）——新增用例顺带覆盖了 2 个分支，与「只改测试文件」自洽，不是产品代码变化。
- **绑定关系**：`3a15411` 之后 main 只前进 docs 提交，`git diff --numstat 3a15411 HEAD -- vue packages Service` = **0 行**（写本节时 HEAD 为 `7d92345`），故这组数在该代码面上成立；若 `vue/admin/src` 或 `packages` 再出现改动，**百分比整节作废**，须重跑；若只有 `vue/admin/tests` 变动，则**用例数过期**、百分比不受影响但仍须写明「`3a15411` 时点、`src/` 口径」。无论哪种都不得据此表述「覆盖率达标」或「门禁通过」（本文件仍无 `coverage.thresholds`）。
- 本文件下半部分「四个总数」「行/分支最低 10 个组件」等表仍是 `70ac92e` 时点的**历史时点值**（91.01% / 82.68% / 67.00% / 517 passed），保留作对比，**不再作为现行值引用**，以本节为准。

### 历史值（2026-11-27 夜 · `104bf6b` 实跑 `591`）——**已作废**（被上面 `3a15411` 那节取代）

- 绑定 **`main@104bf6b858bc98d3982be5ed4aa6447d59827003`（2026-11-27 夜）**，合并树 `bb3ee3fcb1f673d6fcd67f08a2df1e93fa3d2a15`：`vue/admin` 全量 **Test Files 80 passed (80) / Tests 591 passed (591) / exit 0**，耗时 **53.79s**（vitest 3.2.7 / node v22.22.1）。
- **覆盖率（`src/` 口径，v8 provider）**：lines **92.85%**（13797/14859）、statements **92.85%**（13797/14859）、branches **83.91%**（4925/5869）、functions **69.16%**（906/1310）。该 json 里**源文件 84 个**，与 `Test Files` 的 **80 个测试文件**不是同一个数，不得混用。
- 来源是**前端FE 的实跑**（不是转述）：systemd 单元 `fe-cov-104bf6b-9a3c`（`--collect`），墙钟 **54.87s**、内存 peak **1.8G**、swap 0；产物 `/var/tmp/fe-cov-104bf6b-summary.json`，sha256 `da83f958c00f4aa6ebe8e77acebcb30b89cc044c47b0699ec97a34ae38302f20`；工作树内 `coverage/` 已删、`git status` 0 行。
- 命令与「怎么跑的」一节的 `src/` 口径逐字相同（`--coverage.provider=v8`、`--coverage.include='src/**/*.{ts,vue}'`、`--coverage.exclude='src/**/*.d.ts'`、单 fork、`--testTimeout=120000`）。
- 用例数 591 与旧值 579 的差**不是算出来的**：`LoginView.test.ts` 2→8（+6）、`DeveloperView.test.ts` 3→9（+6），两条 +6 都由本次实跑与单文件计数证明；**不得再用 579+12 当证据**。
- **绑定关系（2026-11-27 夜补正，勿删）**：`git diff --numstat 104bf6b 944032c -- vue packages Service` = **0 行**（`944032c` 只有 §55 的 docs 提交），故这组数在 `944032c` 上成立。
- **⚠️ `Tests 591` 这半截已过期，本节按自己的失效条件作废**：其后的 `f2a2ee5` 合入了 `fed90e53`，改的是 **`vue/admin/tests/ForgotPasswordView.test.ts`（`42 0`，`it(` 3 → 5）**；`git diff --numstat 104bf6b f2a2ee5 -- vue packages Service` = `42 0`（非 0）。按上一句写死的「`vue/admin` 或 `packages` 一有改动即作废」，**用例数必须在新的 SHA 上实跑回填**；**不得用算术把 591 补成 593**（本节原有规则同样是「多出来的条数要由实跑说明」）。
- **百分比这半截不受该笔影响，但仍以 `104bf6b` 为时点**：lines/statements/branches/functions 是 `src/` 口径（`--coverage.include='src/**/*.{ts,vue}'`），`fed90e53` 只改测试文件，`src/` 一行未动；因此百分比可继续引用，但**不得据此说「现行 main 的覆盖率」**，要说「`104bf6b` 时点、`src/` 口径」。
- 若 `vue/admin/src` 或 `packages` 再出现改动，整节（含百分比）即作废，须重跑而不是沿用，也不得据此表述「覆盖率达标」或「门禁通过」（本文件仍无 `coverage.thresholds`）。
- 本文件下半部分「四个总数」「行/分支最低 10 个组件」等表仍是 `70ac92e` 时点的**历史时点值**（91.01% / 82.68% / 67.00% / 517 passed），保留作对比，**不再作为现行值引用**，以此节点为准。

### 现行值（2026-11-27 晚实跑，取代上面 522）——**已作废**（被上面 591 那节取代，2026-11-27 夜）

- 绑定 **`main@f34ae7088f830be8d779c4067523d5877aa54d2d`（2026-11-27）**：`vue/admin` 全量 **Test Files 80 passed (80) / Tests 579 passed (579) / exit 0**，耗时 **28.96s**（vitest 3.2.7 / node v22.22.1，起跑 21:01:45）。
- 来源是**测试QA2 的独立整包跑**（systemd 单元 `qa2-vitest-9f3c`，日志 `/var/tmp/qa2-vitest-9f3c.log`；依赖只软链不复制，跑后临时树已按全名清理）。文档维护者（文档Docs）**没有重跑**，只做文件级核对：`git diff --name-status 3213b36 f34ae70 -- vue/admin/tests` = **5 个 M、0 个 A/D**，故 `Test Files` 仍是 80 而不是 81；用例数相对 `3213b36` 上的 574 **净增 5 条**（574 这个基线记在 `docs/delivery/BRANCH-ARCHIVE.md`，以那边为准）。
- 净增 5 条的归属（QA2 逐文件 diff）：`ApiKeysView.test.ts` **+3**（原 1 条「rotates and revokes…」拆成 4 条独立用例）、`PublicView.test.ts` **+2**（新增 `javascript:` 页脚链接、带凭据页脚链接两条拒绝用例；原那条 RED 改名成「纯空白时按钮 disabled」，净 0）；`ConsentsView` / `MembersView` / `SettingsView` 只在既有用例内改断言，条数不变。
- **覆盖率百分比一行未动**：lines 91.01% / branches 82.68% / functions 67.00% 仍是 `70ac92e` 时点的 `src/` 口径值，**未随本条重测**。本条只更新**用例数**与**绑定 SHA**；`not_run` 的部分不因本条改变，也不得据此表述「覆盖率达标」或「门禁通过」。
- 失效条件与上一条相同：`vue/admin` 或 `packages` 一有改动即作废，须重跑后重新绑 SHA；不得拿本条当门禁。

## 怎么跑的（可复现）

隔离 worktree `/var/tmp/fe2-coverage`（不碰共享检出），只在该 worktree 内临时加 `@vitest/coverage-v8@3.2.7`，提交前已把 `vue/admin/package.json`、`pnpm-lock.yaml` 还原，本报告是唯一提交内容。

```bash
cd vue/admin
TMPDIR=/var/tmp pnpm exec vitest run --coverage --coverage.provider=v8 \
  --coverage.reporter=json-summary --coverage.reporter=json \
  --coverage.include='src/**/*.{ts,vue}' --coverage.exclude='src/**/*.d.ts' \
  --testTimeout=120000 --no-file-parallelism --pool=forks --poolOptions.forks.singleFork=true
```

原始输出（`/var/tmp/fe2-coverage-run3.log`）：

```
 Test Files  80 passed (80)
      Tests  517 passed (517)
   Duration  44.69s
vitest_exit=0
```

**数字绑哪个 main**：测量时的检出去自 `e37f10e`；落文档时 main 为 `70ac92e`。`git diff --stat e37f10e 70ac92e -- vue/admin packages` **空输出**（`git diff --name-only e37f10e 70ac92e -- vue/` 也为空），即测量基点与当前 main 的 `vue/` + `packages/` 无差异，所以上表数字可直接绑 `70ac92e`。

**为什么单 fork**：默认并行跑覆盖率时，本机负载 46（多 Bot 同时压）下有 4 条、6 条用例 5s/30s 超时（`CampaignView`/`ConversationsView`/`DictionariesView`/`JobsView`/`PlatformJobsView`/`TemplateMarketView`），全是插桩后变慢，不是业务红。单 fork + 长超时后 517/517 全绿。以后要重测，机器空闲时并行也能过，但**别在负载高时报「红」**。

## 四个总数

| 指标 | 覆盖率 | 覆盖/总数 |
|---|---|---|
| lines | **91.01%** | 13524 / 14859 |
| statements | **91.01%** | 13524 / 14859 |
| functions | **67.00%** | 871 / 1300 |
| branches | **82.68%** | 4645 / 5618 |

> functions 67% 偏低主要是回调/箭头函数（模板内联、computed、事件处理）大量只被部分执行；单看它排优先级会失真，下面按 lines / branches 排。

## 行覆盖最低 10 个组件

| 组件 | 行 | 行覆盖 | 分支 | 函数 |
|---|---|---|---|---|
| `vue/admin/src/features/workspace/views/ProviderConfigsView.vue` | 43/68 | **63.23%** | 75% | 14.28% |
| `vue/admin/src/features/auth/components/PlatformAuthPanel.vue` | 38/59 | **64.40%** | 89.47% | 28.57% |
| `vue/admin/src/features/workspace/views/SettingsView.vue` | 323/459 | **70.37%** | 61.29% | 70.37% |
| `vue/admin/src/features/workspace/views/MembersView.vue` | 127/172 | **73.83%** | 90.66% | 40% |
| `vue/admin/src/features/workspace/views/CommerceView.vue` | 67/85 | **78.82%** | 93.75% | 50% |
| `vue/admin/src/features/workspace/views/DeveloperView.vue` | 78/98 | **79.59%** | 87.23% | 37.5% |
| `vue/admin/src/features/auth/views/LoginView.vue` | 63/79 | **79.74%** | 85% | 66.66% |
| `vue/admin/src/features/workspace/views/ConnectionsView.vue` | 273/328 | **83.23%** | 87.02% | 55.17% |
| `vue/admin/src/app/layout/LayoutView.vue` | 61/73 | **83.56%** | 85.48% | 16.66% |
| `vue/admin/src/features/workspace/views/ApiKeysView.vue` | 250/299 | **83.61%** | 80.76% | 66.66% |

（`src/main.ts` 0%（0/11）是应用入口，`createApp().mount()` 不在 jsdom 用例里跑，属预期，不计入组件补测目标。）

## 分支覆盖最低 10 个组件

| 组件 | 分支 | 分支覆盖 | 行 | 函数 |
|---|---|---|---|---|
| `SettingsView.vue` | 57/93 | **61.29%** | 70.37% | 70.37% |
| `ProductsView.vue` | 10/16 | **62.50%** | 100% | 100% |
| `ConsentsView.vue` | 52/78 | **66.66%** | 86.51% | 81.25% |
| `RolesView.vue` | 47/67 | **70.14%** | 84.93% | 41.17% |
| `ContactImportView.vue` | 175/242 | **72.31%** | 89.43% | 66.66% |
| `ProviderConfigsView.vue` | 15/20 | **75.00%** | 63.23% | 14.28% |
| `ConversationsView.vue` | 371/491 | **75.56%** | 93.92% | 75.29% |
| `KeywordHitsView.vue` | 62/82 | **75.60%** | 85.36% | 57.14% |
| `NotificationLogsView.vue` | 53/70 | **75.71%** | 89.79% | 58.82% |
| `MessageTemplatesView.vue` | 58/76 | **76.31%** | 88.91% | 66.66% |

另有 3 个非组件模块分支覆盖更低，且都在权限/错误编排上，优先度很高：

- `src/features/workspace/accessApiAdapter.ts` 分支 **54.54%**（6/11），行 73.01%
- `src/features/workspace/authorizationSupportAdapters.ts` 分支 **68.96%**（20/29），行 100%
- `src/features/workspace/tenantDomainApiAdapter.ts` 分支 **72.22%**（13/18），行 71%

## 未覆盖区间里最值得补的（错误分支 / 权限拒绝 / 空状态）

从 `coverage-final.json` 逐 statement/branch 取 `count=0` 再按语义筛，共命中 permission 149 处、error 537 处、empty 41 处（含重复分支臂）。按「补了能挡真实回归」排序，取前 8 组：

1. **权限拒绝编排（403/409/428 → 状态机）** — `accessApiAdapter.ts:42,55,68,69`、`authorizationSupportAdapters.ts:9,13,20`、`tenantDomainApiAdapter.ts:28,29`。这些分支把 `403` 映射成 `permissionDenied`/`forbidden`、`409/428` 映射成 `conflict`，目前**一条都没执行过**。补一组「无权限租户 → 页面进入 permissionDenied、不发数据请求」的用例，能同时抬高 4 个文件的分支覆盖。
2. **页面级权限闸门** — `AnnouncementsView.vue:107-109`、`ApiKeysView.vue:82-84`（`缺失 announcements.read / api_keys.read` 时抛 `ApiError('FORBIDDEN',…,403)`）。现在只测了有权限路径。
3. **认证错误态** — `PlatformAuthPanel.vue:18-19,31,41`（会话检查失败 / 登录失败 / MFA 失败三处 catch），`LoginView.vue:38-39,51-52`（登录失败、MFA 失败），`RegisterView.vue:25-26`、`ResetPasswordView.vue:24`、`ForgotPasswordView.vue:23`。这正是该组件行覆盖只有 64.40% 的原因。
4. **服务端错误展示** — `DashboardView.vue:23-24`（`HTTP ${status} · ${code} · ${message} · trace_id=` 拼装 + 兜底文案），trace_id 分支未走。
5. **空状态** — `tenantDomainApiAdapter.ts:33`（`count ? 'ready' : 'empty'`）、`ConsentsView.vue:290`（该联系人无同意事件）、`AnalyticsView.vue:79`（empty 状态 el-empty）、`LayoutView.vue:70`（菜单无匹配）。
6. **表单校验错误** — `ApiKeysView.vue:119-120`（名称/连接/权限缺失）、`ContentPresetPanel.vue:108`（名称和正文不能为空）、`ContactImportView.vue:206`（文件为空 / 超 10 MiB）。
7. **设置页多分支** — `SettingsView.vue` 分支 61.29%（57/93），是全项目分支覆盖最低的页面级组件，值得单独开一条：按设置项分块补，优先各分块的保存失败/校验失败分支。
8. **模板与审批分支** — `MessageTemplatesView.vue` 76.31%、`ConversationsView.vue` 75.56%（371/491 分支未覆盖，绝对缺口最大），后者虽然行覆盖 93.92%，但分支基数大，补一个「筛选/转交/标记已读的失败路径」组合用例收益最高。

## 建议的补测顺序（按性价比，未获派工、未开工）

1. `accessApiAdapter` + `authorizationSupportAdapters` + `tenantDomainApiAdapter` 的 403/409/428 映射（一组用例，覆盖 3 个模块、4 个最低分支文件）。
2. `PlatformAuthPanel` 三处错误 catch + `LoginView` 两处错误 catch（组件级，补齐 64.40% / 79.74%）。
3. `SettingsView` 分支补测（单文件 57/93 未覆盖分支，最大单点）。
4. `ConversationsView` 失败路径组合（绝对分支缺口 120 处）。
5. 空状态 5 处（`ConsentsView`/`AnalyticsView`/`LayoutView`/`ContactImportView`/`ContentPresetPanel`），可与上面几点合并写。

## 未做 / 边界

- 只测 `vue/admin`；`vue/daili`、`vue/vuedemo` **未测（`not_run`）**；后端整体覆盖率 **`not_run`**。
- 未做 thresholds 门禁（本次只测量，不加 `coverage.thresholds`），因此**不得表述为「覆盖率门禁通过」或「覆盖率达标」**。
- 复跑需要临时安装 `@vitest/coverage-v8`（版本 3.2.7），该依赖未进仓库、未进 lockfile；安装与还原本地发生过，仓库锁文件无改动。
- 本报告不是测试结果证据，不替代 `docs/quality/ACCEPTANCE.md` 的验收记录。

## 另一个口径（整包）为什么会出现 85.93%

若统计范围改成**整个 `vue/admin` 包**而非 `src/`，同一批用例会得到 lines **85.93%** / functions **66.87%**；差异全部来自被算进分母且覆盖率为 0% 的 `uno.config.ts`、`main.ts`、`media-picker-harness`、`api-stub.ts`、`auth-store-stub.ts` 等入口、配置与测试替身。该次测量（`/var/tmp/fe2-coverage-full.log`，241.22s）的 Vite root 在共享检出上，**无法绑定 SHA，故不作证据、不写入看板**；对外只用上文 `src/` 口径的 91.01% / 82.68% / 67.00%（绑定 `70ac92e`）。

> **这是历史解释，不是现行整包值**：上一次实测的整包口径（91 个文件）是 **lines 87.66% 13797/15738 / branches 83.89% 4930/5877 / functions 69.02% 909/1317**，绑 `3a15411`（现已进历史节）；`c3fea12` 那轮**没有跑整包口径，记 `not_run`**，不拿这组旧数顶替。85.93% 那次既无 SHA 也无同口径对照，不再引用。

## 后续更新记录

- 2026-11-28 06:1x（文档Docs · 现有值再更新）：`642 @ 24cdae8` 之后前端又加了一批（`Main.test.ts` 等），用例数改为 **`Test Files 83 / Tests 682`**，绑 **`main@58ac1d1`**（`58ac1d1 → c8bcd3c` 在 `vue/admin`+`packages` 上 0 行），证据是两轮独立日志（`/var/tmp/fe2-full-58ac1d1.log` 06:03:19、`/var/tmp/fe2-full-1227e03.log` 05:47:34，sha256 均记在上文），两轮数字逐位相同。**覆盖率百分比未重测**（`5d84e38 → 58ac1d1` 的 `src`+`packages` 仍 0 行，故 `630` 那节的百分比继续成立）。旧值 `660` / `642` / `630` / `621` / `593` / `591` / `579` / `522` 全部标注为历史，现行只有 `682`。
- 2026-11-27：本文件从 `plan/fe-coverage-20261127.md`（提交 `c904692`，未合入）迁到 `docs/quality/FE-COVERAGE-20261127.md`。原因：main 里没有 `plan/` 目录，`plan/` 下的文件不会随仓库发布，也与质量类文档的唯一位置 `docs/quality/` 不符。内容未变，仅补「口径」与「绑哪个 main」两节。
- 2026-11-27 夜（前端FE）：全量覆盖率重跑并新增「现行值（覆盖率实跑）」一节，绑 `main@104bf6b`（代码面与当时的 `944032c` 相同，`git diff` 0 行）：lines 92.85% / branches 83.91% / functions 69.16% / statements 92.85%，`Test Files 80 / Tests 591 / exit 0`。旧「579 @ f34ae70」整节保留但标为已作废；下半部分的时点表（91.01% / 82.68% / 67.00%）原样保留作历史对比，不再作现行值引用。本次只改本文件，未改产品、测试或锁文件。
- 2026-11-27 夜（前端FE，第二次）：因 `fed90e53` 改 `vue/admin/tests` 使 `591` 过期，改用**测试QA 在 `3a15411` 上的独立实跑**作为现行值：`Test Files 80 / Tests 593 / exit 0`，`src/` 口径 lines 92.85% 13797/14859、branches 83.94% 4927/5870、functions 69.16% 906/1310，整包口径 lines 87.66% 13797/15738；json `c48e5365…`（`qa-cov-5e83/cov-noall/coverage-summary.json`）。原 `104bf6b` 节整节改标题为「历史值」保持正文；补「两个口径的分母差异来自 include 范围、`--coverage.all` 实测零影响」与「84/91/80 三个数不是一件事」。本次只改本文件。

- 2026-11-27 夜（前端FE，第三次 · 批量重绑）：绑 `main@c3fea12`（已验 `git diff --numstat 3a15411 c3fea12 -- vue/admin/src packages` = 0 行）：`Test Files 82 / Tests 621 / failed 0 / exit 0`，`src/` 口径 lines/statements 93.03% 13824/14859、branches 84.63% 5061/5980、functions 74.35% 974/1310；证据为本文件「现行值」节所列 `coverage-summary.json`（`c952f844…`）与 `results.json`（`27c1a2dc…`）。执行经 `wa-test` 闸门 + systemd（`fe-cov-c3fea12` / `fe-cov2-c3fea12`）；整包口径本轮 not_run。原 `3a15411` 节改标题为「历史值」并标作废，`:13` 的 `522` 节标题同标作废。本次只改本文件。
- 2026-11-28 00:1x（前端FE，第五次 · **更正，`fd2b005` 作废**）：先前新增的「`main@2da3b6e` / `Tests 630`」一节**已整节删除**。原因是那两处硬伤：① `630` **没有任何实跑产物**（机器上只有 `fe-cov-c3fea12/results.json`=621 与更早的 579 两份），它来自群消息里的转述，被我写成了“实跑”；② 我又把它归成「Chief 的实跑」，**把没有发生的执行写到别人名下**——数字写错可以改，这种归因会让文件失去可信度，特此留更正。
- 2026-11-28 00:1x（前端FE，第六次 · 补做真跑，**读数不是全绿**）：在 `main@2da3b6e` 上经 `wa-test` 闸门 + systemd（单元 `fe-cov-2da3b6e`）实跑全量，产物 `/home/biaogeai002/.dsh/bot/workspace/fe-cov-2da3b6e/results.json`（sha256 `dd556de68c6174387c2201b573abaf8cbd0f28b94ddec7675f2402cea3ac9b7d`）：`testResults 82 / numTotalTests 630 / numPassedTests 629 / numFailedTests 1`，**unit exit 1，不是全绿**；失败为 `ConnectionsView.test.ts > shows capability trace errors without demo fallback`（`expected … not to contain '演示'`）。该文件隔离复跑 `9 passed / exit 0`（`conn-iso.json`，sha256 `f5b79152…`），故属**全量单 fork 下的顺序/状态相关失败**，不是产品回归，但这一轮同样不能当“全绿快照”。结论：本文件**不为此轮新增用例数快照**，现行用例数仍以「`621 @ c3fea12` 且已过期」表达，须在新 SHA 上跑出全绿后重绑；覆盖率百分比仍是 `c3fea12` 的 `src/` 快照（`vue/admin/src`+`packages` 自 `c3fea12` 起 0 行改动）。本轮未产出 `coverage-summary.json`（该单元在测试失败后结束），故不提供新百分比。

- 2026-11-28 凌晨（前端FE，第八次 · 覆盖率按新口径重测并设为现行值）：新增「快照（按 SHA 绑定 · `5d84e38` 实跑 `630`，禁 `singleFork` 的固定命令）——现行值」一节：`Test Files 82 / Tests 630 / failed 0 / exit 0`，`src/` 口径（84 文件）lines/statements 93.06% 13829/14859、branches 85.09% 5138/6038、functions 75.22% 987/1312；证据 `fe-cov-nosf-5c81/results.json`（sha256 `3723ba11…`）与 `coverage-summary.json`（`a5f9f06d…`），unit `fe-cov-nosf-5c81`（2min24.1s、peak 769.7M、swap 增量 0B）。命令显式写死 `--isolate --pool=forks --poolOptions.forks.maxForks=1 --poolOptions.forks.singleFork=false --no-file-parallelism`。`c4bbde6` 节的百分比改为指向本节并保留旧 `c3fea12` 数字作历史；`:13` 指针同步指向本节。本次只改本文件。

- 2026-11-28 凌晨（前端FE，第七次 · 用例数改用有产物的实跑）：新增「快照（按 SHA 绑定 · `c4bbde6` 实跑 `630`）」一节，绑定 `main@c4bbde6`，证据为测试QA 的两份 json（`qa-flake-verify/run1.json` sha256 `42e286f7…`、`run2.json` sha256 `c9941a66…`），我独立解析两份均为 `82 files / 630 tests / 630 passed / 0 failed / success true`。`c3fea12` 节降为「用例数被上节取代」，只保留其 `src/` 百分比（已核 `git diff --numstat c3fea12 c4bbde6 -- vue/admin/src packages` = 0 行）。`:13` 的「最新快照」指针同步指向 `c4bbde6` 节。本次只改本文件。

- 2026-11-27 夜（前端FE，第四次 · 按 Chief 裁定改语义）：该节标题去掉「现行值」改为「快照（按 SHA 绑定）」；百分比明确为 `c3fea12` 的 `src/` 快照（失效条件仅 `src`/`packages` 改动），用例数明确为**已过期**（`0f9fd75`、`96c3b23` 两个测试提交已改 `vue/admin/tests`），要求在新 SHA 重跑，**不写 630、不用加法**。整包口径改写成「上一次实测 87.66% 属 `3a15411` 历史、本轮 `not_run`」。本次只改本文件。
