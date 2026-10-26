# Review and Approval Register

日期：2026-10-23。本登记区分技术复查、产品批准和外部证据，避免把测试通过或 AI 复查误写成 DEC 已批准。

- GPT/独立技术复查是用户要求的代码、安全、契约和上线前质量门。
- 产品 DEC、任务范围和生产操作仍由对应用户角色批准。
- 供应商版本、许可、费用、法定保留期和真实 RPO/RTO 必须提供外部证据。
- AI 不得把 `pending` DEC 改为 `approved`，也不得以审查意见替代用户批准。

## 当前基线

| 项 | 当前值 |
| --- | --- |
| 当前功能分支 | `feat/t06-a2f-keywords` |
| 当前审核输入 | pushed `79a002f` + REV-001 本地修复；审查基线 `main`=`dff82b4` |
| `main` | `dff82b4` |
| 已接入范围 | T03；T04 F06.01/F06.02A；T05 F08.01A/F08.02A/AC08.01K；T06-A1 F07.02；T06-A2F F09.01–F09.03 |
| 整体状态 | T03 done；T04/T05/T06 in progress；T07+ planned |
| `main` 合并 | 未授权；REV-001 技术复查通过后仍等待用户合并决定 |

## 审核登记

| ID | 触发事件 | GPT/技术复查 | 用户/产品批准 | 外部证据 | 当前状态 |
| --- | --- | --- | --- | --- | --- |
| REV-001 | 当前功能分支合入 `main` 前 | 已复审 `main..当前功能分支` 的代码、迁移、权限、测试、契约和验收；修复 K/P/S 身份混用、连接重试退避、终态 webhook、迁移孤立授权和验收脚本假阳性 | 合并决定仍未授权 | 真实 MySQL 全量、迁移、OpenAPI、前端门禁 | **technical passed 2026-10-25；merge not approved** |
| REV-002 | API 调用观测进入生产前 | 独立技术复查完成；确认租户过滤和最小字段正确，修复 usage-only 页面；识别全租户明细/UUID 可见、无清理、观测不完整和调用方 trace 四项边界 | 确认全租户可见范围、UUID 展示/导出、尽力观测口径；DEC05 决定保留清理 | 无 | **reviewed 2026-10-25；release blocked by product/DEC05** |
| REV-003 | 每次运行时 OpenAPI 变化 | 核对 Markdown 手写契约、`OPENAPI-31.json`、`openapi.lock.json` 与生成 TypeScript 类型一致 | 契约范围变化需批准 | 无 | **required per change** |
| REV-004 | T05-C K 消息正文开放 | 独立技术复查完成；修复 scope 外 cursor、移除原始 JID 与供应商/媒体内部字段、澄清未来候选契约，补轮换保持 scope 回归 | 用户已批准消息正文只读与最小字段范围 | 定向 MySQL 与 OpenAPI/生成类型门禁 | **passed 2026-10-25**；不包含 main 合并 |
| REV-005 | `api_requests` 生产容量与清理前 | 评估索引、90 天查询上限、actor/route 聚合查询计划、基数和慢查询风险 | 选择保留期和查询窗口 | 容量/性能实测 | **blocked by DEC05/perf** |
| REV-006 | F08.03 开发者文档和沙箱前 | 审查固定 scenario、受控连接/联系人、无任意 URL/recipient、Job 副作用和下载内容 | 批准沙箱可执行行为 | DOC04 完整 schema | blocked by DOC04 |
| DEC09 | F08.02B 计费型用量、额度 UI、T11 账单 | 做计量单位、ledger、幂等去重、价格版本和并发预留的结构复核 | 财务/产品批准 | 费用与供应商账单规则 | pending |
| DEC05 | 观测/审计/会话保留、容量、部署地区和 RPO/RTO | 审查清理任务、备份恢复、跨窗口统计和删除语义 | 运维/法务/产品批准 | 容量、地区、备份/恢复实测 | pending |
| REV-007 | T06-A 网站客服、话术和关键词批次 | 审查访客身份、claim/transfer CAS、正文权限和关键词幂等 | 批准 T06-A 分批范围与 AC | DEC07 不阻断无翻译子批 | planned |
| REV-008 | T06 翻译能力 | 审查原文保留、人工确认、失败降级和供应商秘密 | DEC07 批准 | 正规翻译供应商合同 | blocked by DEC07 |
| REV-009 | T07 导入、营销和模板发送 | 审查同意/退订、逐人变量、快照、额度、暂停/unknown/retry | 批准 T07 计划和发送范围 | DEC09；真实 provider 能力 | blocked |
| REV-010 | T08/T09 模板、发布和公开互动 | 审查恶意包、版本固定、上传者不自批、素材许可和本站身份/审核 | DEC08；品牌/素材许可 | DEC10 素材与许可 | blocked |
| REV-011 | T10 分析、实时访客和导出 | 审查同意、Cookie、PV/UV、数据擦除、导出授权和保留窗口 | DEC05 与指标口径 | 容量/保留证据 | blocked |
| REV-012 | T12 邮件、短信、OAuth、翻译和受控出口 | 审查供应商秘密、SSRF、固定目标和配置回滚 | DEC07 | 合同、端点清单和许可 | blocked |
| REV-013 | T13 模拟商店和服务端订单 | 审查服务端算价、快照、过期、模拟支付和 production 禁用 | DEC06 | 固定虚构商品/配送资料 | blocked |
| REV-014 | T06-A1/A1H F07.02 话术库 | 独立技术复查完成；修复并发首建、24h 幂等过期、原 If-Match DELETE 重放和字面搜索；确认租户/组织/草稿副作用边界 | 用户已批准功能计划；新增权限首次授权模型仍待决定 | 定向 MySQL 与全 Admin 门禁 | **reviewed 2026-10-25；release blocked by permission bootstrap decision** |
| REV-015 | T06-A2F F09 关键词规则与本地扫描 | 独立 `gpt-6-sol` 四轮复查完成；发现并修复无效 PATCH 生成规则版本、gap-fill 信任客户端终点、24h 消息 ID 全量载入、超 24h 积压无法恢复、缺少 keyset 索引、未来水位阻断补扫；每项均有 RED→GREEN 回归，第四轮无可执行问题 | 用户已批准 T06-A2F 范围；F07.01 明确暂缓 | 无 | **passed 2026-10-25**；user-approved；implementation accepted |
| OPS-001 | 生产部署、域名、备份恢复 | 审查 TLS/代理、秘密、数据库/Redis、迁移、告警、备份和故障演练 | 发布批准 | DEC05/07/10、T14 真实 RPO/RTO | blocked |

## 当前立即需要提交的审核包

### REV-001 当前分支

审阅入口：

- `docs/api/API-CONTRACT.md`
- `docs/architecture/DATA-MODEL.md`
- `docs/delivery/IMPACT-REGISTER.md`
- `docs/delivery/API08-T05A-LOCAL-MANUAL-TEST.md`
- `docs/delivery/API08-T05B-LOCAL-MANUAL-TEST.md`
- `docs/delivery/API08-T05C-LOCAL-MANUAL-TEST.md`
- `docs/delivery/API07-T06A1-LOCAL-MANUAL-TEST.md`
- `docs/delivery/API09-T06A2F-LOCAL-MANUAL-TEST.md`
- `docs/superpowers/plans/2026-10-23-t05a-api-keys-k-connection-read.md`
- `docs/superpowers/plans/2026-10-23-t05b-api-request-observability.md`
- `docs/superpowers/plans/2026-10-23-t05c-k-conversation-read.md`
- `docs/superpowers/plans/2026-10-23-t06a1-quick-replies.md`
- `docs/superpowers/plans/2026-10-23-t06a1h-quick-replies-hardening.md`
- `docs/superpowers/plans/2026-10-23-t06-a2f-keywords.md`
- `docs/superpowers/specs/2026-10-23-t06a1-quick-replies-design.md`
- `docs/superpowers/specs/2026-10-23-t06-a2f-keywords-design.md`
- `main..当前功能分支 HEAD` 全部代码、迁移、测试和文档；T05-C 产品实现基线为 `c28934b`

重点结论必须回答：

- K/M/P/S 身份边界是否闭合。
- API key 创建、轮换、撤销、过期和并发重放是否安全。
- `resource_scope.connection_ids` 是否在 SQL 分页前生效。
- API 请求审计、异常路径和观测指标是否可能泄露秘密或 PII。
- rev8–rev12 迁移链在已有数据和非空库上的回退风险。
- 静态契约、运行时契约和生成类型是否存在语义漂移。

技术复查结果：

- K 请求现在拒绝 M、P、S 任一会话 Cookie，保持单一身份来源；已有 API key 生命周期、SQL 范围过滤和最小请求记录边界未改变。
- connection worker 只领取到期的 retrying Job，并用 tenant+connection 复合范围处理；provider 迟到的 open/connecting/close 事件仍落 Inbox，但不能让 revoked/archived 连接离开终态。
- rev8–rev14 downgrade 在移除权限目录前同步删除角色授权；随机隔离 MySQL 库逐级 downgrade、重新 upgrade 和 `alembic check` 通过。
- T05-A 浏览器脚本现在硬校验 M/K 状态、混合身份、管理/写入拒绝、轮换和撤销结果；F06.02A 发送脚本只有在幂等 202 且目标消息到达 delivered/read 时成功，failed/unknown/超时不能伪装真实发送验收通过。
- 运行时 OpenAPI 锁、手写 JSON、生成 TypeScript 类型和前端接入状态未发现语义漂移；connected/demo 状态没有扩大。
- 尝试调用独立代理复查时模型通道返回 402/404，未产生可采信报告，也未计作独立复查证据；REV-001 结论来自当前代理逐项代码审查和实际门禁。

最终门禁：Service 670/670，line 94.55% / branch 82.94%；真实 MySQL 定向 18/18；验收判定 20/20；Ruff、91 个源码文件 mypy 通过；Alembic upgrade/check 和 rev8–rev14 往返通过；OpenAPI 锁 4/4；API Client 33/33；Admin 191/191，typecheck/lint/build 通过。REV-002 的产品/DEC05 阻塞和 REV-014 的首次授权决策阻塞保持不变。技术通过不授权合并 `main`。

### REV-002 观测数据访问与隐私

需要补的明确批准项：

- 有 `api_requests.read` 的管理员是否可以看到同一租户全部 key 的调用记录。
- 有 `api_usage.read` 但无 `api_requests.read` 的用户是否可以看到 actor/key UUID 分组。
- `trace_id`、API key UUID 和 actor UUID 是否允许进入页面与导出。
- `api_requests` 是否只用于运行观测，不作为完整安全审计或计费事实。
- K 无效/歧义/未授权路由不写入 `api_requests` 的口径是否接受。

技术复查结果：tenant 条件、M-only 权限、模板 route、无 header/body/secret 均正确；`api_usage.read` 现可在没有 `api_requests.read` 时独立使用。`api_requests` 已明确为尽力运行观测，未知/撤销/过期/缺 scope/资源越权/混用/禁止路由不写入，写入失败不影响业务响应；`trace_id` 可由有效 UUID 格式的 `X-Request-ID` 指定和复用。以上事实已文档化，列表中的产品可见范围和 DEC05 保留期仍未批准，因此 REV-002 不转 passed。

### REV-003 OpenAPI 一致性

每次 API 变更至少执行：

```text
runtime OpenAPI 导出两次并核对哈希
文档 OPENAPI-31 与 runtime 锁定工件引用检查
openapi-typescript 重新生成
API Client typecheck/test
```

只有完成 REV-003，F08.03 才可开始 SDK/Demo 下载。

### REV-004 T05-C K 消息读取最终复查

用户已批准 K 消息正文只读和最小字段范围，实现已在 `c28934b` 完成并通过本地验收。GPT/独立技术复查需要确认：

- `messages.read` 是否只允许文本消息，还是同时允许媒体元数据。
- 是否返回消息正文、`phone_masked`、`external_chat_id` 和联系人展示名。
- K 是否只能读取 `resource_scope.connection_ids` 内会话。
- `reply-bases`、mark-read、archive/star、assign、ensure 和 send 是否继续禁止。
- key scope 组合、新建 key 后 scope 是否即时生效，以及轮换是否保持原 scope。
- 外部 JID、手机号片段和联系人显示名搜索是否仍构成枚举 oracle。

该复查不自动批准 `main` 合并；REV-001 技术复查已通过，合并仍由用户决定。

技术复查结果：连接授权继续在 SQL `LIMIT` 前过滤，cursor 锚点也重验 connection scope；K 会话不再返回 `external_chat_id`，消息只保留正文/方向/类型/时间/状态/版本，不再返回 caption、file_id、external_message_id。四个 GET、M/K 互斥和全部写面禁用保持不变；key 轮换保持原 scopes/resource scope 有回归证据。后文 K-create/K-send/媒体模板段已标为未来候选，不再冒充 runtime。

### REV-014 话术库最终复查

已完成的技术修复：

- 首次并发创建采用无锁预检、唯一键竞争后锁定重读，避免不存在键上的 InnoDB 间隙锁。
- 24 小时过期幂等记录可删除后复用；同有效 key 的同意图重放和异意图 409 保持不变。
- 第一次 DELETE 成功后，网络重试携原 If-Match 仍返回 204 且不重复递增版本。
- `q` 对 `%`、`_` 和 escape 字符按字面子串匹配。

未关闭项：设计规定不默认授予角色，但角色权限天花板又禁止授予操作者自己没有的权限；当前浏览器验收依赖数据库临时直插，因此新部署无法仅靠产品 API 完成首次授权。需要在“受控部署 bootstrap/系统保留角色”与“已审计的租户 owner 例外”中批准一种，REV-014 在此之前不转 passed。

### REV-015 T06-A2F 关键词与扫描最终复查

本批实现已通过 F09 集成、真实 MySQL 迁移往返、API Client/Admin 门禁和真实浏览器验收。独立 `gpt-6-sol` 四轮复查实际覆盖：

- 规则 phrase/mode 变更只在规则行锁内追加版本，相同值与 enabled-only 更新不制造无意义规则版本。
- hit 唯一键、tenant sequence 行锁和 baseline 捕获是否在所有并发顺序下形成稳定前缀。
- `content_query` 是否始终额外要求 `messages.read`，`%`/`_` 是否保持字面含义。
- 扫描请求时规则快照与执行时 enabled 的双重语义是否满足产品预期。
- worker 租约/generation、逐消息提交、重试唯一键和失败不推进 watermark。
- 24 小时限制覆盖 API 手工参数、页面和 gap-fill；积压由服务端连续分段。
- rev14 六表回退以及 rev15 扫描索引 downgrade/upgrade。

复查共发现并修复 6 项：相同 phrase/mode 仍追加版本、gap-fill 信任客户端终点、24 小时消息 ID 全量载入、超过 24 小时的积压无法恢复、keyset 查询缺少复合索引、未来 range 水位阻断补扫。每项均以真实 MySQL 回归验证 RED→GREEN；第四轮结论为无可执行正确性问题。最终 F09 定向集成 31/31，Service 640/640，REV-015 状态为 passed。

该复查不自动批准 `main` 合并；REV-001 技术复查已通过，合并仍由用户决定。

## 关闭规则

一个审核项只有以下证据齐全才能转 `passed`：

1. 技术审查意见及对应修复/接受理由。
2. 用户或责任角色批准记录。
3. 自动化、人工或外部证据路径。
4. 影响的 F/T/API/AC/DEC 文档同步完成。

测试通过只关闭该次实现验证，不自动关闭上述任何审核或 DEC。
