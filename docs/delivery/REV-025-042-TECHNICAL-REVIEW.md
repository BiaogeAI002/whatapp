# REV-025–042 技术补审报告

日期：2026-11-01。输入基线：`27ce5fdaf5fbc3389928162f7ad5633b94fcd1e9`，分支 `fix/rev025-042-review`。REV-016–024 已推送 main；本报告覆盖剩余 18 项技术审核债务。

## 审查性质与当前状态

由当前 GPT 直接审阅实现、权限、状态机、契约、迁移与测试，对确认的问题先补失败回归再修复。未取得有效第二子代理报告，不声称双人或多代理一致。历史浏览器/ClamAV/Evolution 证据按原验收日期引用，不冒充本次重新执行。

结论：REV-025–042 当前 GPT 技术补审 passed。确认问题已修正，最终后端 1305 passed，line 92.92% / branch 80.93%；398 个冻结源码哈希在运行期间不变。用户已授权门禁通过后合入 main，实际合并和推送以 Git 历史为准。技术通过不代表完整 F20/F21、全部 AC21.02/AC21.03、真实 SMTP 或生产 OPS-001 通过。

## 逐项审查

| 审核 | 实际核对对象与边界 | 发现与处理 |
| --- | --- | --- |
| REV-025 公告 | announcements service/API、组织 audience、幂等、CAS、分页、纯文本页面和 rev26 | 原草稿组织停用后，省略 audience 的 PATCH/publish 仍可通过；现在写入前重验现有 audience 同租户、非空且 enabled。回归复现原 200，修复后 422。 |
| REV-026 字典 | dictionaries service/API、固定类别、不可变 code、唯一键、幂等、CAS、cursor 和 rev27 | 未发现本切片阻断问题；不增加伪引用计数、历史编辑或 F13 地区事实源。 |
| REV-027 租户审计 | audit_logs API/service、M/MFA、tenant SQL 过滤、游标、时间范围和读侧脱敏 | 未发现本切片阻断问题；审计保持业务只增，查询不开放删除。 |
| REV-028 Job 读取 | jobs API/read service、jobs.read、tenant-bound 列表/详情和安全 DTO | 未发现本切片阻断问题；原会话范围详情兼容权限不扩大为列表权限。 |
| REV-029 pending 取消 | cancel service、If-Match/CSRF/MFA、pending/no-lease、领取排除和页面入口 | 未发现本切片阻断问题；批准范围只取消 Job，不把关联业务对象假装同步取消，不撤回已发生副作用。 |
| REV-030 本地重试 | retry policy/service、五类本地白名单、原发起人权限、资源指针、源/子 Job、24 小时幂等和真实并发测试 | 未发现本切片阻断问题；外部 provider Job、通知和隐私执行不进入通用重试白名单。 |
| REV-031 在途取消 | local workers 取消检查点、generation、cancel-first/complete-first、过期租约终结和 API 状态 | 未发现本切片阻断问题；running 202 表示停止请求，不能冒充副作用回滚。 |
| REV-032 隐私请求 | privacy service/API、Contact-only、自审批拒绝、单 Job 审批事务、分页和 PrivacyView | 非对象 JSON cursor 原触发 500，改为 400；页面原只呈现首 20 行，接通既有 cursor；卸载/旧列表响应不能修改状态或继续轮询。 |
| REV-033 隐私导出 | report builder/worker、approved/权限/租约、tenant、private File、下载和 retention | 增加执行前租户有效性及最终发布事务的租户/审批成员当前权限复验；生成期间撤权不得发布 File，沿用失败状态与审计。 |
| REV-034 隐私擦除 | erase worker/files、receipt、删除顺序、tombstone、Inbox/Import 脱敏、File 租约和 rev35 | 原文件删除阶段未绑定当前 Job generation/租约和当前授权；现在锁定核对 Job/request/tenant/member，传递 generation，每个文件删除前重验租约。旧 generation、过期、撤权、停用租户回归均保留原字节。 |
| REV-035 unknown 消息 | reconciliation、receipts、dispatch generation、quota 和单调终态 | 结合已完成 REV-043 的同事务结算修复复核，未发现新增阻断问题；精确 ID 关联，不按号码/内容/时间猜测，不自动重发 unknown。 |
| REV-036 本地恢复证据 | 五类 Job 的独立 MySQL Session 竞争、旧 generation、权限撤销、取消和谱系测试 | 实际使用双 Session；未增加 Job kind、统一重试引擎或迁移。 |
| REV-037 权限审计 | role/member/invitation、最小 before/after、authz_version、审计失败回滚 | 未发现本切片阻断问题；空修改不伪造权限变化，邀请授予与消费/成员创建同事务。 |
| REV-038 认证失败审计 | tenant/platform auth、MFA/限流、固定 system actor 与 realm/stage/reason、P-only 读取和 rev36 | 未发现本切片阻断问题；不写密码、验证码、令牌或原始账号输入，失败计数和审计同事务。 |
| REV-039 通知 | provider/service/worker、payload 加密、租约、一次性 capability、CAS/幂等和 rev37/38 | 修复提交开始后的 OSError 被标可重试、processing 租约遗失不终结、旧租约/停用租户仍发送、已消费邀请/重置链接仍发送或手动排队、过期 key 不可复用及竞争重放。未知结果不自动发送。 |
| REV-040 备份恢复 | operations backup/CLI、加密流、manifest、私有路径、隔离 schema、状态保留和真实恢复 | 旧流在完整块边界截断或只剩头时未识别结束缺失；升级 WABK2，要求认证结束块、拒绝尾随字节、限制块长。完成当前 head 的真实双租户恢复。 |
| REV-041 外部连接 Job | claim/execute、单连接租约、generation、check 上限、revoke unknown 和权限复验 | 普通连接 Job 原未统一重验租户；现在全部种类 provider I/O 前拒绝停用/过期租户，回归证明零 provider 调用。 |
| REV-042 平台 Job 读取 | platform_jobs API/service、global 表、P-only platform.jobs.read、精确 DTO、cursor 和 H1B 页面 | 未发现本切片阻断问题；不返回 tenant 正文、秘密、租约、payload，读取页不挂取消/重试/删除。H1C worker 归已审 REV-044。 |

## 实际验证

确认的问题均先观察相应失败断言，再应用修复：组织 audience、非法 cursor、导出期间撤权、擦除 generation/租约/权限、SMTP 提交后断连、通知恢复/幂等/消费后重试、停用租户连接调用、备份结束缺失、PrivacyView 分页/卸载。

- 公告、字典、审计、Job、平台读取和迁移组合：128 passed。
- 隐私域修复阶段：56 passed；通知域最终：46 passed，28.63 秒。
- 连接、隐私请求、unknown 消息和备份组合：81 passed。
- Admin：49 个文件，299 passed；lint/typecheck/生产 build 通过，保留现有 bundle 大小警告。
- API Client：56 passed，typecheck 通过。
- Ruff app/tests/scripts、mypy 196 个源码文件通过。
- OpenAPI 再导出无 diff；锁 SHA-256 `b107fdf256c57d3c7e2c05de279be60cd98b4387291ea73470f39f21cbae8d78`；生成类型无变化。本批无新增 HTTP 路由/DTO/权限/表/迁移。
- 最终后端全量：1305 passed，2 项依赖弃用警告，1193.18 秒；独立 line 92.92% / branch 80.93%，均超过 80%；398 个冻结后端文件哈希不变。包含真实 MySQL 迁移往返与 Alembic check。

全量使用专用 MySQL `wa_rev016_024_review_test`；通知补验使用另一专用库 `wa_rev025_042_edges_test`。没有清空正在使用的验收库。中断的中间全量运行不计作通过。

## WABK2 真实恢复

[机器结果](artifacts/rev025-042/backup-restore-result.json)：源 `wa_rev040_wabk2_20261101_test`，目标 `wa_rev040_restore_20261101_test`，head `b8f3d1a6c942`。核对 2 租户、2 用户/成员、2 会话/消息、1 私有文件、1 pending Job、accepted/pending/unknown 各 1 通知；unknown 无 next_attempt，损坏包和已有目标拒绝。恢复耗时 2.893 秒，没有启动 worker/provider。源停止写入为显式运维声明，不声称自动探测全部进程。

多块本地往返补验通过；尾随数据、超长块及旧格式均被拒绝。当前 CLI 有意拒绝 WABK1。旧包保留为历史工件，使用当前恢复路径前须从可用源重新生成并演练 WABK2；没有旧包转换器。manifest 仍为版本 1。结果不证明生产 RPO/RTO、跨区恢复或密钥托管通过。

## 范围与剩余限制

- 本批只修复现有批准切片，没有新增营销、媒体、公开访客、计费、通用 retry、平台写命令或 provider 远端删除。
- 未重跑真实 SMTP、Evolution 写操作、ClamAV 或 Chrome；原验收仅作历史证据。
- 通知发送前复验 capability；SMTP 提交与后续 capability 消费无法跨系统原子提交，提交后不明保持 unknown，不自动重发。
- 隐私报告遵循冻结数据集及上限，不是全库归档/迁移；附件、provider 与备份副本清除不计入本地擦除结果。
- 公告等页面的全部分页/交互增强未纳入本批；切片技术通过不代表功能域全部完成。
- 新产品 DEC、真实 SMTP 和生产 OPS-001 继续按登记表处理；本报告只关闭本批技术审核债务。


## 可复现命令与工件

后端在 infra 网络的隔离容器中使用专用 MySQL，挂载当前 worktree 与现有 Python 环境后执行：

```text
python -m pytest --cov=app --cov-branch --cov-report=json:coverage-rev025-042-final.json --cov-report=term:skip-covered -q
python scripts/check_coverage.py coverage-rev025-042-final.json
python -m pytest tests/integration/notifications tests/unit/notifications --no-cov -q
python -m pytest tests/unit/delivery tests/unit/contracts --no-cov -q
python -m ruff check app tests scripts
python -m mypy app
pnpm --filter @wa/admin lint
pnpm --filter @wa/admin typecheck
pnpm --filter @wa/admin test
pnpm --filter @wa/admin build
pnpm --filter @wa/api-client typecheck
pnpm --filter @wa/api-client test
```

台账/契约补验 15 passed；features/ui 各 1 passed。features/ui 的独立 worktree 未安装本包依赖，首次命令因找不到 vitest 未运行；随后复用既有依赖运行通过，未将启动失败算作测试通过。备份演练使用现有 t14a_acceptance_seed.py 和 t14a_backup_acceptance.py，口令只在进程内生成，未写入报告。

## 合并与推送结果

修复提交 `c6389ac0489227a5999d29b4677861a45d7ac31d` 已快进合入 main。合并后的干净 main 复验通知、备份、契约和台账共 67 passed（23.79 秒），随后 push 成功：`27ce5fd..c6389ac main -> main`。原有用户未提交改动已按路径备份/保存并恢复，没有进入修复提交。原 27 项债务均完成当前 GPT 技术补审；外部和产品门槛仍按登记表保留。[最终机器汇总](artifacts/rev025-042/verification-result.json)。

## 关联文档同步后的 HTTP 补验（2026-11-01）

- 本次为文档同步收尾复验，使用当前工作区代码与既有 t02-p5b Python 环境，无产品代码变更。
- 沙箱内 HTTP TestClient 卡在 AnyIO BlockingPortal 的跨线程 future；不依赖应用的最小 socketpair.send 也返回 EPERM，portal.call 无法完成，确认是执行环境通信限制。
- 相同测试组在沙箱外执行：Service 目录下 `python -m pytest tests/unit/delivery tests/unit/contracts --no-cov -q -o faulthandler_timeout=10`，**15 passed，2 个依赖弃用警告，0.66 秒**，HTTP 两项均通过。
- 此前中断不计作通过；本次完整退出码为 0。无需为此修改应用、锁定新依赖或增加产品功能，也不构成新的浏览器/MySQL 全量/外部服务验收。
