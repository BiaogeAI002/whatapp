# REV-005 API Request Capacity Review

日期：2026-10-25。结论：**passed（本地代表性容量技术审核）**。本审核验证 `api_requests` 的现有查询索引和 DEC05 分批清理实现，不新增产品代码，也不替代 OPS-001 的生产规格确认、慢查询监控和恢复演练。

## 审核基线

| 项 | 实测值 |
| --- | --- |
| Git | `main` / `origin/main` = `58ae02d290b1a4a9fd173911a5e9ecaee31e8080` |
| 数据库 | MySQL 8.4.11，独立库 `wa_rev005_capacity`，Alembic head `b3e16f1a2c45` |
| 主机 | Intel Core i5-14600KF；容器可见 4 CPU；15 GiB RAM |
| InnoDB buffer pool | 128 MiB |
| 慢查询配置 | `slow_query_log=OFF`，`long_query_time=10s`；本次用客户端计时和 `EXPLAIN ANALYZE`，不声称验证生产慢查询采集 |
| 数据集 | 1,000,000 条合成 `api_requests`；10 tenants、100 actors、20 template routes；覆盖 120 天 |
| 初始表体积 | data 约 226 MiB，indexes 约 394 MiB；总量超过 buffer pool |
| 清理边界 | 固定 `now=2026-10-25 12:00:00 UTC`，严格删除 `< 2026-07-27 12:00:00 UTC` |

合成记录只包含 UUID、模板 route、HTTP 状态、耗时和 trace；未使用真实租户、连接、联系人、消息或个人账号数据。

## 查询计划

`ANALYZE TABLE api_requests` 后执行 `EXPLAIN ANALYZE`：

| 路径 | 索引 / 计划 | 单次计划实测 |
| --- | --- | --- |
| 租户明细倒序分页，limit 101 | `ix_api_requests_tenant_created` reverse index lookup | 133 ms 冷态；扫描 8,435 行返回 101 行 |
| route 过滤明细分页 | `ix_api_requests_tenant_created` reverse index lookup + route filter | 13.7 ms；扫描 8,435 行返回 101 行 |
| actor 分组 | `ix_api_requests_tenant_actor_created` index lookup + group aggregate | 193 ms；聚合 75,000 行 |
| route 分组 | `ix_api_requests_tenant_route_created` index lookup + group aggregate | 179 ms；聚合 75,000 行 |
| 清理领取，limit 10,000 | `ix_api_requests_retention_created` covering range scan | 4.15 ms |

计划均命中预期索引，没有出现 `api_requests` 全表扫描。route 明细查询没有选择 route 复合索引，但 20 次热态延迟仍低于本审核观察线；生产分布改变时须由 OPS-001 慢查询监控复核。

## 重复查询延迟

每类查询串行执行 20 次，窗口为单租户 90 天、约 75,000 行。数值为本机观察值，不是生产 SLA。

| 查询 | p50 | p95 | max |
| --- | ---: | ---: | ---: |
| 明细分页 | 1.235 ms | 1.801 ms | 7.422 ms |
| route 过滤分页 | 1.266 ms | 1.639 ms | 2.370 ms |
| totals 聚合 | 22.293 ms | 24.122 ms | 80.826 ms |
| actor 分组 | 90.540 ms | 95.145 ms | 102.790 ms |
| route 分组 | 89.314 ms | 95.942 ms | 151.461 ms |

所有重复查询均低于 500 ms 的历史本地观察线；该观察线不是 DEC05 冻结的承诺。

## 清理、中断恢复和并发影响

- 固定时点共有 241,657 条过期记录。
- `batch_size=10,000`，先执行 5 批后主动停止：删除 50,000，剩余 191,657。
- 重新启动相同现有清理函数后继续 20 批并收敛：删除剩余 191,657，过期行归零。
- 25 批延迟：p50 1,807.629 ms，p95 2,126.919 ms，max 2,182.733 ms；平均约 5,612.8 rows/s。
- 清理过程中持续执行明细分页 20,296 次：p50 1.340 ms，p95 2.491 ms，max 110.964 ms；无超时或死锁。
- 固定 cutoff 的边界行 `created_at == cutoff` 保留；再次调用固定时点清理返回 0。
- 现有 CLI 按数据库实际时钟继续删除 6,937 条刚越过边界的记录，第二次执行返回 `deleted=0 retain_days=90`，证明实际入口可继续执行并收敛。

固定时点测试和实际时钟 CLI 测试刻意分开：前者证明边界语义，后者证明生产入口随时间推进。

## 审核结论

REV-005 技术审核通过：

1. 明细、actor/route 聚合和保留清理均使用现有预期索引。
2. 代表性百万行数据下查询无全表扫描，重复延迟满足当前本地观察线。
3. 10,000 行事务保持有界；中断后可继续，重复运行收敛。
4. 90 天边界严格保留，旧记录最终清零。
5. 清理并发期间查询仍可用，未观察到死锁或超时。

REV-005 的通过不关闭以下事项：

- OPS-001 必须根据真实地区和机器规格重跑容量测试，并启用/验证慢查询采集与告警。
- 生产备份、RPO/RTO 和恢复演练仍需真实证据。
- 除 `api_requests` 外，DEC05 其他数据域的物理清理仍需单独实现与验收。
- 如果生产单租户 90 天数据显著超过本次约 75,000 行，须按真实分布重跑聚合与清理基准。
