# 后端按目录回归耗时归集（2026-11-28）

绑定：`main = 077c4d1`（2026-11-28 07:0x）。本文只使用**已存在的产物**（junit XML 与实跑日志），
不重新跑任何测试；秒数一律取自产物，不估算。

## 1. 来源与口径

| 来源 | 产物 | 绑定 |
| --- | --- | --- |
| 测试QA2 六组 | `/var/tmp/qa2-regr-r6m2/junit-{identity,conversations,files,privacy,platform_jobs,web_support}.xml` | identity/conversations @ `c1579b6`；其余四组 @ `a2d2f1a` |
| 测试QA 五组 | `/var/tmp/qa-regress-2f6d/junit2_{campaigns,exports,settings}.xml`、`junit3_validation.xml`（默认收集模式）、`junit_authorization.xml` | 树 HEAD `788b451`，基座 `c1579b6` |
| Chief 四组 | `/var/tmp/chief-{contracts,migrations,rest,rest2}.xml` | 该轮回执的 `main`（2026-11-28 05:46–05:47 产物） |

口径：

1. **单目录跑**（17 次）：`<testsuite time>` 即整目录 wall，含会话级夹具（Alembic 迁移）。
2. **合并跑**（`chief-rest` 7 目录、`chief-rest2` 5 目录）：没有分目录 wall，按 `<testcase time>` 求和，
   **不含会话级夹具开销**，是该目录的**下界**。
3. `s/例 = 用例时间和 ÷ 例数`；每例固定开销（清库 + TestClient）计入，所以这个数描述的是「每例成本」，
   不是「被测代码快慢」。
4. 全量 = 各次实跑顺序相加，**不是**单次全量回归。

方法自校验（两处独立对照）：

```
合并跑 12 目录：用例时间和 629.9s，两次 suite time 之和 244.22 + 386.20 = 630.42s，差 0.5s
单目录跑对照：identity 用例时间和 487.2s vs suite time 488.30s，差 1.1s（会话夹具）
```

## 2. 全目录表（26 个后端目录，2213 例）

| 目录 | 例数 | 用例时间和 | s/例 | 整目录 wall |
| --- | --- | --- | --- | --- |
| audit_logs | 13 | 41.5s | 3.19 | 下界 |
| runtime_logs | 6 | 15.2s | 2.54 | 下界 |
| dictionaries | 14 | 32.6s | 2.33 | 下界 |
| exports | 45 | 100.6s | 2.24 | 100.75s |
| contacts | 22 | 44.9s | 2.04 | 下界 |
| announcements | 32 | 65.3s | 2.04 | 下界 |
| retention | 9 | 16.9s | 1.88 | 下界 |
| privacy | 66 | 120.8s | 1.83 | 121.01s |
| contact_imports | 45 | 81.8s | 1.82 | 下界 |
| jobs | 83 | 150.5s | 1.81 | 下界 |
| settings | 34 | 61.1s | 1.80 | 61.22s |
| notifications | 29 | 52.1s | 1.80 | 下界 |
| web_support | 29 | 51.9s | 1.79 | 52.03s |
| quick_replies | 21 | 34.8s | 1.66 | 下界 |
| campaigns | 100 | 157.6s | 1.58 | 157.83s |
| conversations | 231 | 354.3s | 1.53 | 354.84s |
| keywords | 56 | 84.7s | 1.51 | 下界 |
| files | 76 | 114.6s | 1.51 | 114.63s |
| validation | 172 | 225.6s | 1.31 | 225.72s |
| platform_jobs | 72 | 88.0s | 1.22 | 88.22s |
| workspace | 8 | 9.7s | 1.21 | 下界 |
| identity | 429 | 487.2s | 1.14 | 488.30s |
| authorization | 75 | 80.2s | 1.07 | 80.31s |
| migrations | 443 | 323.3s | 0.73 | 323.47s |
| contracts | 103 | 16.3s | 0.16 | 16.43s |

合计：**2213 例，顺序实跑 2815.5s（约 47 分钟）**。

## 3. 最慢 10 个目录（按 s/例）

`audit_logs 3.19` · `runtime_logs 2.54` · `dictionaries 2.33` · `exports 2.24` · `contacts 2.04` ·
`announcements 2.04` · `retention 1.88` · `privacy 1.83` · `contact_imports 1.82` · `jobs 1.81`。

## 4. 例数少但很慢（最值得查）

| 目录 | 例数 | s/例 | 主因（逐例取证） |
| --- | --- | --- | --- |
| audit_logs | 13 | 3.19 | 1 条 `test_rev28_*` 迁移往返 11.55s |
| runtime_logs | 6 | 2.54 | 1 条 `test_rev*` 10.17s |
| dictionaries | 14 | 2.33 | 1 条 `test_rev27_*` 12.93s |
| retention | 9 | 1.88 | 1 条 `test_rev17_*` 11.77s |

例数多但很快：`migrations 443 例 0.73 s/例`、`identity 429 例 1.14`、`contracts 103 例 0.16`、
`validation 172 例 1.31`、`platform_jobs 72 例 1.22`。

**结论先说**：单例本身不慢，慢在「每例的库准备」。12 目录那组合并跑里，`test_rev*` 迁移往返共
**14 例 / 151.4s，占该组用例时间的 24.0%**（jobs 4 例 42.8s、notifications 2 例 20.4s、
contact_imports 2 例 17.3s，其余 8 个目录各 1 例 10.2–12.9s）。

## 5. 三条优化建议（每条给收益、风险、验证方式）

### 建议 1：合并迁移往返用例

- 内容：把各目录的 `test_rev*`（每条约 10–13s，内部做 `upgrade → downgrade → upgrade`）合并为会话级的
  少数几条用例，每个 revision 用 `pytest.mark.parametrize` 的 id 保住断言粒度。
- 预期收益：**上界 151.4s**（14 条当前耗时之和），占 2815.5s 的约 5.4%。
- 风险：降级链有顺序依赖；DDL 不可回滚的用例（建表后无法回退）会被连带红一片。
- 怎么验证收益：改前/改后跑同一目录，比对 `junit` 的 `tests/skipped/failures/errors` 四数不变、
  `test_rev*` 的 param id 数量不减、`testsuite time` 下降；不需要跑全量。

### 建议 2：降低每例固定开销

- 内容：把「每个用例前全库 TRUNCATE」改为目录级 baseline + 事务回滚，或按用例声明只清自己写的表。
- 预期收益：每例约 **1.1–2.0s** 的固定开销（2213 例里大多如此）；若降到 0.5s/例量级，合计约 1100s。
  **这是推算，须实测确认，不作结论引用。**
- 风险：历史上踩过「静态清表名单漏 7 张表 → 单跑绿、整目录红」；事务回滚对 DDL 与已提交数据无效。
- 怎么验证收益：同一目录改前/后 junit 四数一致、`clean_tables` 四行空，换用例顺序跑两遍结果相同。

### 建议 3：回归模板固定记录单例耗时

- 内容：每目录回归加 `--durations=20`（只加参数，不改用例），把「slowest 20」留在日志里。
- 预期收益：不再需要事后从 junit 反推慢例；本文第 4 节那 12 条慢例就是这样挖出来的。
- 风险：无功能风险；日志体积略增。
- 怎么验证收益：任一目录跑一次，日志出现 `slowest durations` 段，且前 20 条与 junit 的前 20 名一致。

## 6. 边界与未做

- 本文**没有跑任何测试**，也没有重跑全量（用户 11-25 规则：本机不跑全量 MySQL 套件）。
- 合并跑那 12 个目录的 s/例是**下界**（不含会话级夹具），所以它们的 s/例不能与单目录跑严格横比。
- 计时受机器负载影响；同一目录在不同时段实跑的数字不保证逐位复现，本文只保证「取自哪份产物」。
- 前端 682 例与 `check-fast` 的 754 例不在本文范围（JS 侧耗时口径不同，单独归集）。
