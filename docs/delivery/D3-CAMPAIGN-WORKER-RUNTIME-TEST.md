# D3 Campaign worker 运行入口与状态门禁验收

日期：2026-11-25
分支：`chore/d3-worker-runtime`（基于 `main@752c40e`，D3 代码已合）
状态：**代码 + 编排已合入 `main@1d9e57b`；`ok` / `DB 不可达` / `--once` 已复核；healthcheck 命令已用一次性容器等价跑通（`exit 0`）；降级（`exit 1`）已用真实积压（120s pending）复核；`docker compose` 托管 healthcheck 仍 `not_run`（环境限制，非代码缺陷）**

## 冻结范围

- 只做编排与文档：`infra/t03/compose.yml` 的 `campaign-worker` 服务、
  `make worker-status`、`scripts/worker_status.py`、`infra/README.md` 口径、本文件。
- 不改 `Service/` 产品代码，不改 `--status` 契约，不做多副本与心跳续租。
  （2026-11-25 的运行语义硬化是独立分支 `fix/d3-worker-hardening`，改的是 worker 产品代码，见下节。）
- 单副本：worker 启动取 `GET_LOCK('campaign_worker', 30)`；
  compose 明确不配 `deploy.replicas`，也不要 `--scale campaign-worker=2`。

## 运行语义（2026-11-25 硬化）

- **锁冲突不退出**：启动第一次尝试前先记 `worker_singleton_waiting`（INFO，含
  `attempt`、`backoff_seconds`、`lock_timeout_seconds`）——`GET_LOCK` 会阻塞最多
  30s，没有这一行时这段等待是静默的，Ops 分不清「在等锁」和「没启动」。等满
  30s 拿不到再记 `worker_singleton_blocked`（ERROR，含 `attempt`、
  `backoff_seconds`），按 1s→2s→…→30s 退避重试，进程保持存活；拿到锁后记
  `worker_singleton_acquired`。`restart: unless-stopped` 下返回非 0 只会变成
  「重启→仍拿不到→再 exit」的紧循环，所以不再用退出码表达「另一个实例在干活」。
- **配置错误才退出**：缺 `DATABASE_URL` 记 `worker_config_invalid` 并 `exit 1`
  （重试不会自愈）；参数错误由 argparse 处理。
- **启动时 DB 不可达同样退避**：`GET_LOCK` 需要 DB 连接，连不上记
  `worker_db_unavailable`（含 `attempt`、`backoff_seconds`）并按同一退避节奏重试，
  不瞬时退出；DB 恢复后自动接管，不依赖容器重启。
- **长校验续租**：受众循环里约每 20s 用**独立连接**续一次自己的租约
  （`UPDATE job_runs SET lease_until=now()+60s WHERE tenant_id/id/lease_generation/status='running'`，
  提交后才对 `--status` 可见），成功记 `worker_lease_renewed`、失败记
  `worker_lease_renewal_failed`。受众上限 10000，单次校验可能超过 60s 租约；
  续租后 `expired_leases` 才是真正的「worker 死了」信号，健康 worker 跑长作业
  不会被判降级。
- **续期返回值必须看**：瞬时 DB 失败记 `worker_lease_renewal_failed`，20s 后重试；
  CAS 不中（`lease_generation`/`status` 变了）= 丢了单，抛 `_LeaseLost`，立即中止、
  回滚本次物化行并**不写终态**，记 `worker_lease_lost`（`lease_stage=renewal`）。
  否则持续失败会让租约过期，`--status` 又翻成 `expired_leases>0`/`exit 1`，
  这个修复本来要消灭的假降级就回来了。
- **终态写条件化**：成功终态改成
  `UPDATE job_runs ... WHERE tenant_id/id/lease_generation/status='running'`，
  `rowcount != 1` 抛 `_LeaseLost`（`lease_stage=terminal`）；失败路径也先复检
  generation/status，不是自己的作业就不写。定界：这**不是双计算**（campaign 行锁 +
  「campaign changed」挡住了重算），而是**终态污染**——旧持有者盲写会把赢家的
  有效结果覆盖成「failed 但 `result_resource_id` 指向有效结果」，`get_validation`
  因 `job.status != 'succeeded'` 返 409。它只在 `GET_LOCK` 失效
  （`wait_timeout` 静默掉锁、部署重叠）时出现，单副本下不触发。
- **续租要求长事务不锁 job 行**：`_process_claimed_validation` 刻意去掉了
  `SELECT ... FOR UPDATE`。实测持有该行锁时，独立连接的续期 UPDATE 会阻塞到
  `innodb_lock_wait_timeout`（`BLOCKED after 2.0s` + `OperationalError`），续期永远
  落不了地。作业归属仍用领取时递增的 `lease_generation` 做 CAS；单实例
  （`GET_LOCK`）下本次处理期间不会有别的进程改 generation。`GET_LOCK` 与租约回收
  必须同存的耦合不变。

## 环境口径

- `infra/t03/compose.yml` 是**唯一受支持的本地集成/验收编排环境**；生产清单不在本仓，
  D3 的 worker 运行入口只以 t03 为准，不依赖任何未入库的部署清单。
- 日志：worker 只写 stdout（JSON 一行一条，不落文件）；容器日志由 compose 顶层
  `x-default-logging` 截断（json-file，`max-size: 10m`、`max-file: 3`）。
- **已知限制（不是缺陷，是单副本边界）**：`GET_LOCK` 由一条长连接持有。MySQL
  `wait_timeout`（默认 8h）或网络抖动断开这条连接时，锁会被释放；不续这条锁连接
  （作业租约另有续期，见上节）。
  进程存活时锁通常有效；跨 8h 重连、或进程卡死但连接断开的场景，需要人工复核
  `--status` 与容器健康状态，不能只凭「容器在跑」判定 worker 活着。

## 启动

```bash
make t03-up
docker compose -f infra/t03/compose.yml --project-directory infra/t03 ps campaign-worker
```

只起一个副本。第二个实例**不会退出**：它等锁重试（日志 `worker_singleton_blocked`，
`backoff_seconds` 递增），前一个实例释放锁后接手，期间不领 Job。

## 状态门禁

```bash
export DATABASE_URL=mysql+pymysql://root:root@127.0.0.1:3306/<本切片专用 _test 库>
make worker-status
```

输出形态（本轮真实结果，campaign 指向不存在的 schema 时的降级路径）：

```text
connection_worker: 未接入（源码无 --status 入口）
...
campaign_worker: 失败（DB 不可达（exit 2））
汇总: 0 ok, 0 降级, 1 失败, 14 未接入
```

判定表：

| 情形 | 判定 |
| --- | --- |
| `exit 0` + 一行合法 JSON + `db_ok=true` | `ok` |
| **`exit 0` 但没有一行合法 JSON** | **不合格**（旧 `campaign_worker` 就是 import 完 `exit 0` 的假绿） |
| `exit 0` 但 JSON 里 `db_ok=false` | 不合格（自相矛盾） |
| `exit 1` | 降级：最老 pending > 60s 或存在过期租约（阈值口径见下节「降级阈值」） |
| `exit 2` | DB 不可达 |
| 其他非 0 / 超时 | 失败 |

- Makefile 退出码：任一降级或失败即非 0；全部 `ok` 或「未接入」为 0。
- **降级条件只看「最老 pending > 60s」和「存在过期租约」；刚入队的 pending 仍算健康**，
  不要用 `pending > 0` 判降级。
- 「未接入」只表示该模块尚未实现 `--status`，不计失败，但会在逐行与汇总行显式计数，
  不允许静默跳过——避免「1 个健康 + 14 个没接入」被看成 15 个都健康。

## 降级阈值（`DEGRADED_PENDING_SECONDS=60`）

60s 是运维口径，不是代码缺陷，结论是**保留不改数**：

1. **与租约同一把尺**：`running` 的租约也是 60s 一档，积压与租约用同一个数，
   看日志和告警不用换单位，口径统一成“一个周期没有进展”。
2. **与探测周期相配**：compose healthcheck 是 `30s`×3，要 90–120s 才翻
   `unhealthy`；`exit 1` 在 60s 就翻，比 docker 早 30–60s 给出可见信号，
   顺序是“先可见、再升级”，不会等 docker 才后知后觉。
3. **与重启策略相配**：硬化后锁冲突、DB 不可用都退避不退出，`unhealthy` 本身
   也不重启容器，`exit 1` 是唯一软信号——设得太迟钝就只剩“进程死了才知道”。
4. **与正常值相比**：单副本 2s 轮询，正常领取约 2s，60s 是正常值的 30 倍，
   不是噪声带。

**判定口径**：`degraded`（`exit 1`）= “该看一眼”，不是故障。判 worker 真死看
`expired_leases > 0` 或进程退出，不看 `pending > 0`。

**已知误报面**：单线程 worker 跑长校验时，后续作业排队可能超过 60s（受众上限
10000、时长未实测），这是正常的排队滞后，不是 worker 卡死；验收环境接受这条
告警。若长校验稳定触发误报，再按实测 p95 处理时长把阈值调到 300s——那要改
`Service/app/workers/status.py` 的常量，属代码变更，另开一轮，不在本文档内偷改。

## 健康检查口径

compose 的 `healthcheck` 就是同一条 `--status` 命令（`30s`/`10s`/`3`）：

```bash
docker inspect --format '{{.State.Health.Status}}' wa-api-t03-campaign-worker-test
```

- `exit 0` → `healthy`；`exit 1`（降级）/ `exit 2`（DB 不可达）→ `unhealthy`。
  docker 把 `2` 视为保留码，实际按 `unhealthy` 处理，与我们的语义一致：DB 不可达就该不健康。
- `unhealthy` **不会重启容器**；真正的自愈是进程异常退出后由 `restart: unless-stopped`
  拉起。worker 连续 5 次迭代异常会 `exit 1`，这是设计内的重启触发点。
- 不要把 worker 状态塞进 API 的 `/health`：那里只证明 API+DB，worker 积压不该误杀 API 探针。

## 日志取证三件套

1. 状态门禁输出（含汇总行）；
2. 容器健康状态；
3. 运行日志（自验收开始时间起）。

```bash
E=/home/biaogeai002/qa-evidence/<sha>/d3-worker   # 仓库外，不写产品仓库
mkdir -p "$E"
make worker-status | tee "$E/worker-status.txt"
docker inspect --format '{{.State.Health.Status}}' wa-api-t03-campaign-worker-test > "$E/health.txt"
docker logs --since "$(date -u +%Y-%m-%dT%H:%M:%SZ)" wa-api-t03-campaign-worker-test 2> "$E/worker.log"
sha256sum "$E"/* > "$E/SHA256SUMS"
```

日志字段白名单：`event/worker/job_id/tenant_id/error_code/interval_seconds/consecutive_failures`
以及组件名；**不写手机号、display_name、contact_id、令牌或请求体**。取证文件落仓库外，
不进 Git。

## 本轮验证记录

| 项 | 结果与依据 |
| --- | --- |
| compose 渲染 | `docker compose config -q` 通过；`campaign-worker` 渲染为 18 个服务之一，`command` 为 `… -m app.workers.campaign_worker --interval 2`，`healthcheck` 30s/10s/retries 3，`logging` json-file 10m×3，无 `deploy` |
| 日志上限覆盖 | 18 个服务全部 `driver=json-file`，`uncapped=[]` |
| 门禁判定逻辑 | 桩解释器覆盖 6 条路径：`ok`→0、`exit 0 无 JSON`→1、`降级`→1、`DB 不可达`→1、`exit 0 + db_ok=false`→1、`超时`→1；真实 14 个未接入模块走「未接入」分支且不执行 |
| 真实 MySQL `ok` 分支 | **已复核（合并后由 Chief 执行）**：临时库完成迁移，`--status` 打出一行 JSON `db_ok:true, pending:0, oldest_pending_seconds:null, expired_leases:0`，`exit 0` |
| `DB 不可达` 分支 | **已复核**：`DATABASE_URL` 指向不存在的 schema，stdout 一行 JSON `{"worker":"campaign_worker","db_ok":false,…,"version":"0.3.0"}`，`exit 2`，stderr 空 |
| `--once` 入口 | **已复核（合并后由 Chief 执行）**：`exit 0`，stdout 一条 `worker_started` INFO JSON |
| `降级（exit 1）` 分支（真实积压） | **已用真实积压复核**（批准的一次性临时行）：在 `wa_t03_acceptance_test` 复用已有 `tenant_id`，插入一条 `kind='campaign_validate'`、`status='pending'`、`created_at=UTC_TIMESTAMP(6)-INTERVAL 120 SECOND` 的临时作业行；`--status` 返回 `pending:1, oldest_pending_seconds:120, expired_leases:0`、`exit 1`。随后按 `id` 精确删除，复查 `pending_all=0`、`campaign_rows=2`、`tenants=40` 与插入前一致 |
| `降级` 的真实过期租约（硬化分支补测） | **已用真实 MySQL 复核**：领取作业后把 `lease_until` 改到 5 秒前，`status.collect_status` 报 `expired_leases=1` 且 `status_exit_code=1`（与 `--status` 同一函数）；同一次运行内续租后 `expired_leases=0`、`exit 0`。见 `test_campaign_validation_renews_its_lease_during_a_long_run` |
| 丢单 / 终态污染 | **已用真实 MySQL 复核（硬化分支第 4 个提交）**：①续期 CAS 不中（处理中途 generation +1）→ `_process_claimed_validation` 返回 False，作业保持赢家的 `running`/新 generation，`campaign.status` 仍 `validating`、`campaign_recipients` 0、`validation_token_hash` 仍 NULL；②终态写遇 generation 变化 → 拒绝写（同一组断言）。两条用例在 `53cd544` 上先失败（`assert True is False`，即盲写成功），改后转绿；瞬时续期失败返回 False 时重试后仍正常写字（第 3 条用例） |
| healthcheck 命令的容器内等价运行 | **已跑（一次性容器，非 compose 托管）**：`docker run --rm --network infra_default`，挂载 `/work`、`Service/.venv`、`/uvpy`，用 `infra/t03/.env.local`，以 `<uvpy python> -m app.workers.campaign_worker --status` 执行 → 一行 JSON `db_ok:true, pending:0, oldest_pending_seconds:null, expired_leases:0`，`exit 0`；证明容器上下文里 `mysql` 别名可解析、venv/uvpy/PYTHONPATH 与 env 均正确 |
| `docker compose` 托管的 healthcheck 状态机 | **`not_run`（环境限制，非代码缺陷）**：`infra-backend:latest` 镜像在清磁盘时被删除（`docker image inspect` → `No such image`），仓内没有任何 Dockerfile（`git ls-files` 无匹配），`docker compose create` 卡在拉同名镜像，t03 栈起不来。重建镜像需先补构建配方，不在本轮范围；healthcheck 命令本身已用上面的等价方式跑通 |

## 回滚

- 整体：`git revert` 本分支提交。
- 只回退编排：删 `infra/t03/compose.yml` 的 `campaign-worker` 服务、`Makefile` 的
  `worker-status` 目标与 `.PHONY` 项、`scripts/worker_status.py`，并撤回 `infra/README.md`
  的口径段落；产品代码与已合 D3 入口不受影响。
- 已启动的栈用 `make t03-down` 停容器；不删卷、不删库。
