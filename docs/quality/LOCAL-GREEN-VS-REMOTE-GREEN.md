<!-- 作者：架构Arch（Bot）· 2026-11-28 06:46 CST；由 Chief 原样收入仓库，正文未改；原文路径 .dsh/bot/workspace/arch/local-green-vs-remote-gap.md -->
# 本机绿 ≠ 远端绿（09:00 站会用）

核对时点：`main = 37d3f2e`（该提交时间 2026-11-28 06:43:35 +0800）；本页事实核对命令运行于 06:44–06:46，最后更新 06:46（CST）。
本机 `main = 37d3f2e`；`origin/main = cbeba4f`（是 main 的祖先）；**main 领先 origin/main 1434 笔，从未推送**。
平台：Linux x86_64（与 CI `ubuntu-24.04` 同架构）；Node `v22.22.1`（CI 同 22）；pnpm `10.29.2`（= `packageManager`）；Service venv Python `3.12.12`（CI 同 3.12）；MySQL `8.4.11`（CI 服务镜像 `mysql:8.4`）。

## 一句话结论（照念）

> 本机能信的是五道本地门禁、按目录回归 2213 例、前端 682 例、负向覆盖六行——每一项都绑了 SHA 或 junit。**远端 CI、全量覆盖率 80% 门槛、从零依赖安装、compose 校验、启动 smoke、生成物漂移，这六项今晚都没有跑过**（全量属于用户 11-25 明令禁止，其余是没做）。浏览器 E2E 与 Docker 镜像构建这套东西仓库里根本还没有。首次推送走 `feat/**` 分支 + PR，不推 main；六项由 CI 出结果，本地不补跑。

## A. 本机已证（可以直接引用）

| 项 | 证据（绑 SHA / 产物） | 能推到多远 |
| --- | --- | --- |
| check-fast 五道门 | openapi `205 ops / 262 schemas`、scripts unittest `69`、Service unit `478 passed`、ruff `All checks passed`、mypy `236 files`、pnpm-test `90 files / 754 tests` | 本机、单 MySQL 实例 |
| 前端全量 | `83 files / 682 tests`，两轮独立跑（`1227e03`、`58ac1d1`）逐位相同；`vue-tsc` exit 0；eslint 0 警告 | 本机 jsdom，不含真实浏览器 |
| 按目录后端回归 | 2213 例 = Chief 884 + QA 426 + QA2 903，三段各自 junit，`failures=0 errors=0 skipped=0` | 逐目录、非一次全量；≠ 全量单进程 |
| 负向覆盖六行 | **v11 现行 @ `11128b9`（脚本 `f9623775…`/1146 行，**有效分母三栏**）**：`401 199/199/0`、`403 191/191/0`、`404 128/124/4`、`409 94/91/3`、`422 182/182/0`、`428 40/40/0`（409 三栏 `hard 92 / qualified 2 / excluded 1`；v10 为 `409 95/91/4`、v9 为 `401 193/193/0`/`403 186/186/0`；判据修前 v8 为：`401 189/189/0`、`403 186/186/0`、`404 123/121/2`、`409 87/84/3`、`422 182/182/0`、`428 40/40/0`，`@ 466acac`；缺口须带 §0.4 分档） | 静态可达+断言匹配，非运行时探测 |
| docs-check | `211 md / 608 links / 267 trace_paths / 0 missing / 0 errors`，aq `status=passed` | 本机 |
| 今晚两道新门 | 作废 tip 拒绝（`merge_one.sh` exit 2）、重复 basename（1 组 → 0 组） | 本机 |

## B. 只有远端/尚未证（not_run，不许在站会上说“都验过了”）

| 项 | 现状 | 为什么本机不能替代 | 首次推送由谁出 |
| --- | --- | --- | --- |
| 远端 CI（`ci-fast`） | **从未运行**（0 次推送，无 token） | 只在本机跑过等价子集 | GitHub Actions，PR 触发 |
| 全量后端 pytest + 80% 覆盖率门槛 | **not_run**（用户 11-25 规则：本机不跑全量 MySQL 套件，谁启动就停谁） | 规则禁止；本机只跑按目录子集 | CI backend `full` 模式 |
| 从零依赖安装（`uv sync --locked` / `pnpm install --frozen-lockfile`） | 未验证 | 本机一直在既有 `.venv` / `node_modules` 上跑 | CI 每 job |
| 启动 smoke（uvicorn + `/health` + `/version`） | 未跑 | 今晚证据链里没有这一项 | CI backend |
| 生成物漂移（`api-client generate` + `git diff --exit-code`） | 未跑 | 本机无此检查产物 | CI frontend |
| compose 校验（三个 compose `config --quiet`） | 未跑 | 需要先复制 `.env.example`，本机未做 | CI `compose-config` |
| 浏览器 E2E | **没有这套东西**：无 e2e 目录、项目 `package.json` 无 playwright/cypress（`node_modules` 里只有传递依赖） | 不是“没跑”，是“没有” | 需单独立项 |
| Docker 镜像构建/部署 | **没有 Dockerfile**，CI 也没有 build job | 同上 | 需单独立项 |
| MySQL 版本矩阵 | 仅 8.4.11（= CI `mysql:8.4`） | 无 8.0/8.3/9.x 实例 | 无；支持面就写 8.4 |

## C. 首次推送前必做（顺序固定，失败按 job 分诊）

1. `git diff --check` —— CI `plan` 第一步，最便宜，本地可先跑。
2. 生成物漂移：`pnpm --filter @wa/api-client run generate && git diff --exit-code packages/api-client/src/generated` —— 红了说明锁工件与生成代码不同步，重导 `make export-contract` 后再生成，**不许手改生成物**。
3. compose 三连：`cp infra/evolution-smoke/.env.example infra/evolution-smoke/.env.local`、`cp infra/t03/.env.example infra/t03/.env.local`，然后三个 `docker compose ... config --quiet` —— 红在语法/变量缺失，按报错行改 compose。
4. 启动 smoke：`uv run uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8100`，轮询 `/health`，再断言 `/version` 含 `api_version` —— 红了先看迁移是否 head。
5. 推送：只推 `feat/**` 分支（CI 只对 `push: feat/**` 与 PR 触发），本地 main 不推 origin；开 PR 等 CI。
6. CI 红的分诊表：
   - `plan` 红 → `check_openapi_coverage.py` 或 `test_impact.py`，先本地跑同两条命令；
   - `backend` 红 → 依赖锁/迁移（`alembic upgrade head`、`alembic check`）/测试/覆盖率；
   - `frontend` 红 → 生成物漂移、lint、typecheck、单测、build；
   - `compose-config` 红 → compose 语法与变量；
   - `tooling` 红 → `python3 -m unittest discover -s scripts/tests`。
7. 覆盖率只能在 CI 出：本机不跑全量是**用户规则**，不是遗漏；站会上要讲成“由 CI 出”，不要讲成“回头补跑”。

## D. 不要在这页上写的话（防止被站会念成承诺）

- “本机全量绿” —— 没跑过全量，只有按目录 2213。
- “覆盖率 80% 已过” —— 未测；由 CI 出。
- “E2E / 镜像构建没问题” —— 这两套东西不存在。
- “已推送到远端/已并入 GitHub” —— `origin/main` 仍在 `cbeba4f`，0 次推送。

## E. 复现命令（任何数都能回溯）

```bash
cd /home/biaogeai002/desktop/worker-space/whatsapp
git rev-list --count origin/main..main          # 1434
git log -1 --format='%h %s' origin/main         # cbeba4f
sed -n '1,200p' .github/workflows/ci.yml        # CI 六项从哪来
```
