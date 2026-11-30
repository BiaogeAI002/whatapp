# scripts/

## 目录作用

仓库根协作脚本目录，纯 Python 标准库实现，不装第三方依赖、不联网安装、不修改业务文件。当前承载 CI 结果核实入口，供本地开发与代理在声称"CI 已绿"之前取回 GitHub Actions 的真实结论；由根 `Makefile` 的 `ci-status` 目标调用。

## 文件列表与功能

| 文件 | 功能 |
| --- | --- |
| `check_documentation_consistency.py` | 读取全部 Markdown/JSON，校验相对链接、JSON、F/Fxx.yy/T 编号、traceability 路径和开发方向门禁 |
| `docs_check.sh` | 文档门禁统一入口：同时跑上面这支脚本与 `tooling/agent-quality` 内置检查，**`status` 不是 `passed` 就 exit 1**（`not_run` 也按失败，堵掉"未注册树 exit 0"的假绿）；未注册的独立树自动生成仓外临时 registry，任意 worktree 都能拿到真结果；`--no-autoreg` 关掉兜底用于验证防线本身 |
| `sha_facts.sh` | 一条命令给出某提交的事实，专堵「基准不同源」：`tip`/`tip^` 全 SHA、**`tip^..tip` 的 numstat 与四个产品面前缀合计**（test-only 判定只认这段，不认 `main..tip`）、`is-ancestor` 结果、`merge-tree` 的 SHA（**同一行带 base 全 SHA**）、工作树 dirty（排除依赖软链）；拒绝短 SHA 与 `--force` |
| `test_impact.py` | 基于变更路径选择受影响后端测试和前端 workspace；共享代码、迁移、契约或未知路径自动回退全量 |
| `openapi_contract.py` | 规范化运行时与手写 OpenAPI 的 path/method/schema 集合，计算缺失 operation、文档多余 operation、schema 闭包和悬空内部 `$ref` |
| `check_openapi_coverage.py` | 只读门禁：要求手写文档覆盖全部已实现 operation 及依赖 schema；发现漂移时退出 1 |
| `sync_openapi_doc_coverage.py` | 开发辅助：只补齐手写文档缺失的运行时 operation/schema，不覆盖已有手写内容；`--check` 只检查是否已同步 |
| `acceptance_browser.py` | 在验收宿主启动、检查或停止固定 `127.0.0.1:19226` Chrome CDP |
| `ci_status.py` | 查询 GitHub Actions 指定分支最近 5 次 run，打印 head_sha/结论/工作流名/时间/URL；可 `--wait` 轮询等待最新 run 结束（每 30s，最长 40 分钟）并按其结论退出 |
| `log_query.py` | 只读查询本地逐实例 `app-<uuid>.jsonl`/`error-<uuid>.jsonl` 及轮转文件（F21.01-H），支持 tail、request、search、check；默认不读旧 `app.jsonl`/`error.jsonl`，`--legacy-layout` 显式读取并逐条标注旧格式；只输出固定安全字段 |
| `cleanup_mysql_test_databases.py` | 默认只读盘点 `*_test`（不假设前缀；`wa_` 之外的命名也曾出现，只认前缀会得到假空）：按文件元数据年龄与 MySQL 连接双条件筛选；仅显式 `--apply` 执行稳定扫描后的受控 `DROP DATABASE`，并输出删除后清单 |
| `check_negative_coverage_428.py` | 只读门禁：统计 `openapi.lock.json` 里声明 `428` 的 operation 有多少被测试行为断言覆盖（断言绑定到承载请求的变量；展开本模块 helper 返回值与 `parametrize`）；输出第 4 行为 `428 <declared> <covered> <uncovered>`，`--json` 给出每个 operation 的归属 nodeid |
| `check_negative_coverage_status.py` | 只读门禁：401/403/404/409/422/428 的**可达基数**与已覆盖缺口。可达性来自 `Service/app` 的 throw/return 点（字面量 + 守卫调用 + 同包闭包 + `Depends` 依赖 + FastAPI 校验条件），不是契约声明；输出 `status reachable covered gap`，428 行须为 `40 40 0` |

日志检索入口：仓库内可复现的是 `python3 scripts/log_query.py`（其 `--help` 的 `prog` 名为 `wa-logs`；本机未安装 `wa-logs` 包装命令，`type -a wa-logs` 与 `find / -maxdepth 5 -name 'wa-logs*'` 均 0 命中，因此不要照抄下文旧写法）。它默认读取开发配置中的 `LOG_DIR`，也支持在任意目录显式传入 `--log-dir`：

```bash
python3 scripts/log_query.py tail --lines 20
python3 scripts/log_query.py errors --lines 20
python3 scripts/log_query.py request REQUEST_ID
python3 scripts/log_query.py search --event http_access --status 500
python3 scripts/log_query.py check
# 旧格式（pre-F21.01-H）app.jsonl/error.jsonl：默认不读，必须显式开启；
# 输出会带 legacy_layout:true 且 stderr 注明这些文件可能早于当前进程启动。
python3 scripts/log_query.py tail --legacy-layout
python3 scripts/log_query.py check --legacy-layout
```

逐实例模式的解析与容量规则与 API 读取端一致（文件名 UUID 必须等于记录 `instance_id`，否则整行丢弃；最多 32 实例按 mtime 倒序、全局 20000 行 / 8 MiB、单文件 20 MiB、单行 4096 B）。`log_query.py` 复用 `Service/app/modules/runtime_logs/service.py` 中的文件枚举与容量读取（该模块只依赖标准库），因此仍然不需要第三方依赖。

## 文档门禁

`make docs-check` 只跑 `check_documentation_consistency.py`（没有 `status` 字段）；`tooling/agent-quality` 的 CLI 是**另一条命令**，在未注册的 worktree 里会返回 `status=not_run` 却 exit 0。要一次跑齐、并让 `status` 真正生效：

```bash
scripts/docs_check.sh <tree>        # 任意树；当前树未注册时自动生成仓外临时 registry
scripts/docs_check.sh --no-autoreg  # 不自动注册，专门验证"未注册不会假绿"（应 exit 1）
```

退出码：`0` 两条都过；`1` 任一失败（**含 `status=not_run`**）；`2` 无法运行（缺文件/缺 node/输出不可解析）。

## 必要流程

```bash
# 仓库根执行（等价 python3 scripts/ci_status.py）
make ci-status

# 常用变体
python3 scripts/ci_status.py                      # main 最近 5 次
python3 scripts/ci_status.py --branch feat/t02-x  # 指定分支
python3 scripts/ci_status.py --wait               # 等最新 run 结束再判定

# 鉴权二选一（私有仓库，匿名 API 返回 404）
export GITHUB_TOKEN=<仅本仓库 Actions 只读的 PAT>
# 或：gh auth login 后脚本自动执行 gh auth token 取凭据

# 判定示例：退出码 0 才能声称 CI 通过
python3 scripts/ci_status.py --wait && echo CI_GREEN
```

## OpenAPI 覆盖维护

运行时锁工件由 `Service/scripts/export_openapi.py` 生成，手写文档必须覆盖同一
operation/schema 集合。契约变更后先导出锁工件，再运行：

```bash
python3 scripts/check_openapi_coverage.py
python3 scripts/sync_openapi_doc_coverage.py
python3 scripts/check_openapi_coverage.py
```

`sync_openapi_doc_coverage.py` 只补缺失项，不重写已有手写 operation。任何由它
补入的内容仍需按 API-CONTRACT 核对身份、权限、错误码和 DTO；同步器不是审核器。

## 开发指导规范

- 只用标准库（`urllib`/`json`/`subprocess`/`argparse`）；向本目录新增脚本同样不得引入第三方依赖，也不得写入工作笔记或测试文件。
- 退出码语义固定且不可随意改：`0` 最新 run 成功、`1` 失败或取消、`2` 无法查询（网络/鉴权/限流/该分支无记录）。
- 仓库为私有，无凭据时的退出码 2 是"查不到"，不得被解读成 CI 失败，更不得在查不到时凭推断宣布绿灯。
- 仓库名默认 `BiaogeAI002/whatapp`，可用环境变量 `WA_REPO` 覆盖；不要把仓库名硬编码进其他脚本。
- 声称 CI 验收前必须以本命令（或等价的 Actions 页面证据）核实，结果连同 run URL 记入工作记录。
- 凭据只从 `GITHUB_TOKEN` 或 gh CLI 登录态读取，禁止把 PAT 写进脚本或提交文件。

## 业务逻辑

- 取 token 的顺序是先 `GITHUB_TOKEN`、缺省再回落 `gh auth token`：复用本机 gh 登录态，避免维护第二份密钥。
- 判定只看该分支**最新一次** run 的 `conclusion`；历史 run 一并打印供人核对，但不参与退出码。
- `--wait` 只轮询尚未完成的最新 run，到 40 分钟上限后按当时状态判定并退出，供推送后阻塞等待。
- 该脚本是 CI 证据链入口：`docs/WORK-LOG.md` 中的 CI 结论均应附带由此命令取得的 run URL 与结论。

## 428 负向覆盖门禁

```bash
TMPDIR=/var/tmp python3 scripts/check_negative_coverage_428.py
```

在仓库根执行；只读 `Service/contracts/openapi.lock.json` 与 `Service/tests/`，不建库、不写文件。第 4 行 `428 <declared> <covered> <uncovered>` 即结论；`--json` 打印每个 operation 的归属 nodeid，用于「静态展开 == junit 展开」逐项对账。
