# F21 Wave-2 集成交付验收

日期：2026-11-03
分支：`integration/f21-wave2`
状态：**integration local accepted；REV-049 reviewed/connected；未合并 `main`**

## 集成范围

以 `origin/main=722a0da` 为基线，按以下顺序合并：

1. `fix/f21-h1c-closeout-batch` / `f1705cf`
2. `feat/f21.01-observability-batch` / `d84db82`
3. `feat/f2102-manual-unknown-reconciliation` / `f73752a`

最终迁移链：

```text
b8f3d1a6c942
  -> d4a1b7c9e2f0 (H1C)
  -> f21_01e_runtime_logs_read (E/F)
  -> c9e2f4a7b615 (manual reconciliation)
```

合并提交：

- `affef5e`：H1C
- `4481a12`：F21.01-E/F
- `4b90738`：人工 unknown 补账
- `dc2c0d6`：独立复查修复

## 独立复查与修复

组合 Chrome 前的独立审查结果为 **0 Critical / 3 Important / 2 Minor**。
以下问题均已先写失败回归再修复：

1. Runtime logs 查询预算原从文件头消费，旧日志可能挤掉最新日志。
   现在按文件 mtime 从新到旧扫描，并从每个文件尾部读取所需行；全局预算
   下优先保留最新记录。
2. Online members 原未比较 `AuthSession.authz_version` 与
   `Membership.authz_version`，撤权后失效会话仍可能显示在线。现已在查询中
   强制两者相等。
3. Platform Job runtime OpenAPI 原只声明 path `id`。cancel 现声明
   `If-Match`，retry 现声明 `If-Match` 与 `Idempotency-Key`，并重生成锁定
   OpenAPI 和 TypeScript。
4. Platform Job cancel/retry 错误现在显示在仍打开的确认对话框内，不再被
   遮罩层挡住。
5. 手写 OpenAPI 路径总数按真实对象修正为 116，并加入一致性断言。

修复定向回归：

- runtime log parser：**8 passed**
- online members MySQL：**8 passed**
- 完整 OpenAPI contract：**12 passed**
- PlatformJobsView：**12 passed**

全量门禁：

- CI 隔离 MySQL 后端：**1408 passed**，耗时 **36 分 31 秒**
- line **92.79%** / branch **80.77%**
- Admin：**318 passed**
- API Client：**59 passed**
- 全 workspace lint/typecheck/test/build：通过
- 组合验收 harness helper：**3 passed**
- 代码 HEAD CI：
  [run 41642739119](https://github.com/BiaogeAI002/whatapp/actions/runs/41642739119)；
  frontend `2m52s`。
- 最终 docs HEAD CI：
  [run 41648824369](https://github.com/BiaogeAI002/whatapp/actions/runs/41648824369)。

## 真实 Chrome / MySQL

环境：隔离 MySQL `wa_f21_wave2_acceptance_final_test`、FastAPI `8101`、
Vite `5177`、Chrome `155.0.8059.84` / CDP `19226`。

| 功能 | 实际结果 |
| --- | --- |
| Platform Jobs | pending=`详情/取消任务`，running=`详情/请求取消`，failed=`详情/重试任务`，succeeded 只读 |
| 取消/重试 | pending 取消成功；failed 创建唯一 retry child |
| 通用命令面 | `POST /platform-jobs` 405；`DELETE /platform-jobs/{id}` 405 |
| Runtime logs | P 页面 200 + `private, no-store`；3 条安全摘要可见；原始 path/message/栈/secret 不出现 |
| Online members | M 页面 200；最近 5 分钟 active 2 人；disabled 成员不出现；无 demo fallback |
| 人工补账 | unknown version 1 → delivered version 2；quota consumed；记录/审计/幂等各 1 |
| 补账边界 | 同 key replay 200；跨租户 404；陈旧版本 409；tenant B 零写入 |
| 外发副作用 | provider 调用、attempt、receipt 和重发控件均为 0 |

证据：

- `docs/delivery/artifacts/f21-wave2/acceptance-result.json`
- `observability-result.json`
- `manual-result.json`
- `01-platform-jobs.png`
- `02-runtime-logs.png`
- `03-online-members.png`
- `04-manual-reconciliation.png`

截图 SHA-256：

| 截图 | SHA-256 |
| --- | --- |
| Platform Jobs | `2759490b63dc3a61fff4a371a0ca1152a22e759d1ebcd2e3719c9d8ceb523869` |
| Runtime logs | `aa0e2fbb29040a45254168d91b493fa346e68671ffa9b4856b494c701f302da0` |
| Online members | `e773f9e46cf5143c66c08bed383dd8a2649e053fccadd286379dbff123e31529` |
| Manual reconciliation | `ef246ac091be3d1a2a92df8986fa6cea1500a35b21cb36c69f1aa1e8c02e98f5` |

## 边界

- 本分支只做累计集成与审查修复，不新增上述功能之外的产品能力。
- 通用 Platform Job 创建、网页物理删除 Job、provider 远端删除、批量补账
  和备份回写保持不开放。
- 不合并或推送 `main`；`REV-049` 只批准集成分支，后续 `main` 合并仍按
  当前 GPT 审查与用户授权执行。
