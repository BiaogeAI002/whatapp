# 前端路由与页面清单（从代码生成）· 2026-11-28

> **本文件由代码生成，不要手工编辑下面的表。** 代码是唯一权威：文档与代码不一致时以代码为准，并重跑脚本刷新本文件。
> 生成口径：路由读 `vue/admin/src/app/router/index.ts`，页面读 `vue/admin/src/features/workspace/catalog.ts`。

## 为什么不再是「一张手写的清单」

`docs/` 里此前的页面清单散在 `docs/delivery/FRONTEND-INTEGRATION-MAP.md` 的 11 个专项小节与
`docs/delivery/FRONTEND-API-INTEGRATION-MATRIX.md` 的「页面」列里，粒度不一致，**也没有任何一份按路由列出**
（2026-11-28 前端FE2 核对：`docs/` 搜 `页面清单|页面表|路由表|菜单清单` 命中 0）。于是「文档说有某页 / 代码里没有」这类差异没有单一权威可对。
本文件把权威定死在代码上，**用脚本而不是表格来回答「现在有哪些路由」**。

## 复跑方式（唯一入口，不是伪代码）

```bash
TMPDIR=/var/tmp python3 scripts/frontend_route_inventory.py              # Markdown 表到 stdout
TMPDIR=/var/tmp python3 scripts/frontend_route_inventory.py --format json # 机读
```

- 退出码：`0` 正常；`2` 无法运行（缺文件或代码结构变到无法解析）——**报错即不输出半截表**，不会静默少几行。
- `generated_by` 三样齐：脚本路径 `scripts/frontend_route_inventory.py`、生成时 commit（脚本输出头 `<!-- commit: … -->`）、可复跑命令（上一段那条）。
- 脚本依赖的代码结构（改代码时注意，结构一变会 exit 2 而不是悄悄漏行）：字面路由写成单行 `{ path: '/x', name: 'x' }`；布局根是单独一行 `path: '/',`；workspace 子路由来自 `...pages.map(...)`；catalog 每页一行 `page('id', '标题', '分组', 'Fxx', …)`，`{ platform: true }` 表示平台专属、`{ conditional: true, reason }` 表示条件启用。

## 脚本失效条件（说明性文字，不是数据快照）

下面的表与计数**只在“静态可解析”的前提下成立**。改前端路由的人要按这几条判断还能不能信脚本输出：

| 变化 | 脚本行为 | 是否可继续信任 |
| --- | --- | --- |
| 删掉 `...pages.map(...)`（改成逐个列出子路由） | `exit 2`（`router 里没有 ...pages.map(...)`） | 报警，但表不会假绿 |
| 删掉布局根 `path: '/',` 那一行 | `exit 2` | 同上 |
| catalog 改成跨行 `page(...)`、或由函数/循环生成条目 | 解析到的页面数会变少，**不报错** | **不可信**：不会报错，只会少行 |
| 出现 `router.addRoute()` / `addRoutes()` / `addRouteRecord()` 动态注册 | 静态解析看不到，**不报错** | **不可信**：漏掉的是运行时才存在的路由 |

**判据**（跑脚本前先跑这一条）：`grep -rn 'addRoute' vue/admin/src` 命中 **0** 处，才可信任表里的条数。
截至 `main@68c3e59` 实测为 0 处；一旦非 0，**以代码为准**，不要引用本文件的表。

这条判据之所以必须写出来：`exit 2` 那道防线只覆盖“把 `pages.map` 删掉”这一种退化；
**改成动态注册不会触发它**。把两者混成一句「结构一变就会报错」，会让下一个人以为有防护。

## 上次生成（快照，绑 commit；现行值请直接跑脚本）

- commit `1658e4f8dfe2a5182734b46decd7f2378ba6433e`
- 命令 `TMPDIR=/var/tmp python3 scripts/frontend_route_inventory.py`
- 合计 **59** 条 = 认证 4 + 布局根 1 + workspace 53 + 404 兜底 1；其中平台专属 6、条件启用 1

<details>
<summary>展开这张快照表（生成物，勿手改）</summary>

<!-- 本表由脚本生成，不要手工编辑 -->
<!-- generated_by: scripts/frontend_route_inventory.py -->
<!-- commit: 1658e4f8dfe2a5182734b46decd7f2378ba6433e -->
<!-- command: TMPDIR=/var/tmp python3 scripts/frontend_route_inventory.py -->

合计 **59** 条：认证 4 · 布局根 1 · workspace 53 · 兜底 1；其中平台专属 6 条、条件启用 1 条。

| 路径 | 页面名 | page.id | 分组 | 能力 | 类型 | 平台专属 | 条件 | 来源 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `/` | （布局根；子路由 = 下方 workspace 页） | — | — | — | layout | — | — | `vue/admin/src/app/router/index.ts:63` |
| `/login` | — | login | — | — | auth | — | — | `vue/admin/src/app/router/index.ts:58` |
| `/register` | — | register | — | — | auth | — | — | `vue/admin/src/app/router/index.ts:59` |
| `/forgot-password` | — | forgot-password | — | — | auth | — | — | `vue/admin/src/app/router/index.ts:60` |
| `/reset-password` | — | reset-password | — | — | auth | — | — | `vue/admin/src/app/router/index.ts:61` |
| `/security` | 账号与安全 | security | 工作空间 | F01 | workspace | — | — | `vue/admin/src/features/workspace/catalog.ts:22` |
| `/sessions` | 登录会话 | sessions | 工作空间 | F01 | workspace | — | — | `vue/admin/src/features/workspace/catalog.ts:23` |
| `/tenants` | 租户管理 | tenants | 组织与权限 | F02 | workspace | 是 | — | `vue/admin/src/features/workspace/catalog.ts:24` |
| `/members` | 成员与邀请 | members | 组织与权限 | F02 | workspace | — | — | `vue/admin/src/features/workspace/catalog.ts:25` |
| `/organizations` | 组织与代理 | organizations | 组织与权限 | F02 | workspace | — | — | `vue/admin/src/features/workspace/catalog.ts:26` |
| `/domains` | 域名验证 | domains | 组织与权限 | F02 | workspace | — | — | `vue/admin/src/features/workspace/catalog.ts:27` |
| `/roles` | 角色与权限 | roles | 组织与权限 | F03 | workspace | — | — | `vue/admin/src/features/workspace/catalog.ts:28` |
| `/menus` | 菜单与资源授权 | menus | 组织与权限 | F03 | workspace | — | — | `vue/admin/src/features/workspace/catalog.ts:29` |
| `/support-access` | 支持访问审批 | support-access | 组织与权限 | F03 | workspace | — | — | `vue/admin/src/features/workspace/catalog.ts:30` |
| `/resource-grants` | 资源授权 | resource-grants | 组织与权限 | F03 | workspace | — | — | `vue/admin/src/features/workspace/catalog.ts:31` |
| `/support-session` | S 支持会话 | support-session | 组织与权限 | F03 | workspace | — | — | `vue/admin/src/features/workspace/catalog.ts:32` |
| `/products` | 功能目录 | products | 工作空间 | F04 | workspace | — | — | `vue/admin/src/features/workspace/catalog.ts:33` |
| `/connections` | 企业连接 | connections | 连接与消息 | F05 | workspace | — | — | `vue/admin/src/features/workspace/catalog.ts:34` |
| `/provider-configs` | 渠道配置 | provider-configs | 连接与消息 | F05 | workspace | — | — | `vue/admin/src/features/workspace/catalog.ts:35` |
| `/conversations` | 消息工作台 | conversations | 连接与消息 | F06 | workspace | — | — | `vue/admin/src/features/workspace/catalog.ts:36` |
| `/customer-service` | 网站客服 | customer-service | 客户运营 | F07 | workspace | — | — | `vue/admin/src/features/workspace/catalog.ts:37` |
| `/quick-replies` | 话术库 | quick-replies | 客户运营 | F07 | workspace | — | — | `vue/admin/src/features/workspace/catalog.ts:38` |
| `/translations` | 翻译任务 | translations | 客户运营 | F07 | workspace | — | — | `vue/admin/src/features/workspace/catalog.ts:39` |
| `/api-keys` | API 密钥 | api-keys | 开发者 | F08 | workspace | — | — | `vue/admin/src/features/workspace/catalog.ts:40` |
| `/api-requests` | 调用记录 | api-requests | 开发者 | F08 | workspace | — | — | `vue/admin/src/features/workspace/catalog.ts:41` |
| `/developer` | 文档与只读测试 | developer | 开发者 | F08 | workspace | — | — | `vue/admin/src/features/workspace/catalog.ts:42` |
| `/keyword-rules` | 关键词规则 | keyword-rules | 客户运营 | F09 | workspace | — | — | `vue/admin/src/features/workspace/catalog.ts:43` |
| `/keyword-hits` | 命中与扫描 | keyword-hits | 客户运营 | F09 | workspace | — | — | `vue/admin/src/features/workspace/catalog.ts:44` |
| `/contacts` | 联系人 | contacts | 客户运营 | F10 | workspace | — | — | `vue/admin/src/features/workspace/catalog.ts:45` |
| `/contact-imports` | 联系人导入 | contact-imports | 客户运营 | F10 | workspace | — | — | `vue/admin/src/features/workspace/catalog.ts:46` |
| `/consents` | 同意与退订 | consents | 客户运营 | F10 | workspace | — | — | `vue/admin/src/features/workspace/catalog.ts:47` |
| `/campaigns` | 营销活动 | campaigns | 营销与内容 | F11 | workspace | — | — | `vue/admin/src/features/workspace/catalog.ts:48` |
| `/message-templates` | 消息模板 | message-templates | 营销与内容 | F11 | workspace | — | — | `vue/admin/src/features/workspace/catalog.ts:49` |
| `/template-market` | 模板市场 | template-market | 页面与发布 | F12 | workspace | — | — | `vue/admin/src/features/workspace/catalog.ts:50` |
| `/template-review` | 模板审核 | template-review | 页面与发布 | F12 | workspace | 是 | — | `vue/admin/src/features/workspace/catalog.ts:51` |
| `/page-configs` | 我的页面配置 | page-configs | 页面与发布 | F13 | workspace | — | — | `vue/admin/src/features/workspace/catalog.ts:52` |
| `/publications` | 发布与版本 | publications | 页面与发布 | F13 | workspace | — | — | `vue/admin/src/features/workspace/catalog.ts:53` |
| `/public-preview` | 公开站点预览 | public-preview | 页面与发布 | F14 | workspace | — | — | `vue/admin/src/features/workspace/catalog.ts:54` |
| `/analytics` | 分析概览 | analytics | 数据分析 | F15 | workspace | — | — | `vue/admin/src/features/workspace/catalog.ts:55` |
| `/visit-records` | 访问明细 | visit-records | 数据分析 | F15 | workspace | — | — | `vue/admin/src/features/workspace/catalog.ts:56` |
| `/pivot` | 数据透视 | pivot | 数据分析 | F15 | workspace | — | — | `vue/admin/src/features/workspace/catalog.ts:57` |
| `/visitors` | 实时访客 | visitors | 数据分析 | F16 | workspace | — | — | `vue/admin/src/features/workspace/catalog.ts:58` |
| `/plans` | 套餐与权益 | plans | 商业管理 | F17 | workspace | 是 | — | `vue/admin/src/features/workspace/catalog.ts:59` |
| `/subscription` | 订阅与用量 | subscription | 商业管理 | F17 | workspace | — | — | `vue/admin/src/features/workspace/catalog.ts:60` |
| `/billing` | 费用与账单 | billing | 商业管理 | F17 | workspace | — | — | `vue/admin/src/features/workspace/catalog.ts:61` |
| `/egress` | 受控网络出口 | egress | 系统与运行 | F18 | workspace | — | 是（网络出口供应商及策略待确认（DEC07）） | `vue/admin/src/features/workspace/catalog.ts:62` |
| `/settings` | 品牌与系统设置 | settings | 系统与运行 | F19 | workspace | — | — | `vue/admin/src/features/workspace/catalog.ts:63` |
| `/files` | 文件资源 | files | 系统与运行 | F20 | workspace | — | — | `vue/admin/src/features/workspace/catalog.ts:64` |
| `/announcements` | 公告 | announcements | 系统与运行 | F20 | workspace | — | — | `vue/admin/src/features/workspace/catalog.ts:65` |
| `/dictionaries` | 字典 | dictionaries | 系统与运行 | F20 | workspace | — | — | `vue/admin/src/features/workspace/catalog.ts:66` |
| `/audit-logs` | 审计日志 | audit-logs | 日志与任务 | F21 | workspace | — | — | `vue/admin/src/features/workspace/catalog.ts:67` |
| `/platform-audit-logs` | 平台认证失败审计 | platform-audit-logs | 日志与任务 | F21 | workspace | 是 | — | `vue/admin/src/features/workspace/catalog.ts:68` |
| `/platform-jobs` | 平台任务 | platform-jobs | 日志与任务 | F21 | workspace | 是 | — | `vue/admin/src/features/workspace/catalog.ts:69` |
| `/runtime-logs` | 运行日志 | runtime-logs | 日志与任务 | F21 | workspace | 是 | — | `vue/admin/src/features/workspace/catalog.ts:70` |
| `/notification-logs` | 通知记录 | notification-logs | 日志与任务 | F21 | workspace | — | — | `vue/admin/src/features/workspace/catalog.ts:71` |
| `/jobs` | 任务调度 | jobs | 日志与任务 | F21 | workspace | — | — | `vue/admin/src/features/workspace/catalog.ts:72` |
| `/privacy` | 隐私与恢复 | privacy | 日志与任务 | F21 | workspace | — | — | `vue/admin/src/features/workspace/catalog.ts:73` |
| `/demo-shop` | 沙箱商店 | demo-shop | 商业管理 | F22 | workspace | — | — | `vue/admin/src/features/workspace/catalog.ts:74` |
| `/:pathMatch(.*)*` | 404 兜底 | — | — | — | fallback | — | — | `vue/admin/src/app/router/index.ts:70` |

</details>

## 三类差异（文档侧口径，属人工判断，不由脚本生成）

### A 类：文档写了、admin 代码里没有

| 项 | 文档位置 | 代码侧核对 | 定性 | 判断人 / 日期 |
| --- | --- | --- | --- | --- |
| F07.01-B 公开访客入口、邀请 | `FRONTEND-API-INTEGRATION-MATRIX.md:86`（该行自标 `demo-only`） | admin 无此路由；`daili` 与 `vuedemo` 搜 `visitor/访客` 命中 0 | `doc_only`（未实现于 admin） | 前端FE2 · 2026-11-28 |
| F08.03 契约文档、沙箱测试 | `FRONTEND-API-INTEGRATION-MATRIX.md:88`（`demo-only`） | 代码只有 `developer` 一页（`catalog.ts:42`），无独立「沙箱测试」页 | `doc_only`（未实现） | 前端FE2 · 2026-11-28 |
| F21 多实例日志聚合、长期保留与告警 | `FRONTEND-API-INTEGRATION-MATRIX.md:129`（该行自标 `planned`） | 无对应页面 | `doc_only`（未实现，文档亦标 planned） | 前端FE2 · 2026-11-28 |

**处理原则**：这三项**不删文档**，保持 `doc_only` 标记等产品侧决定（要做就开任务，不做就明确撤回）。半年后看这一列，能分清「还没做」与「已批准不做」。

### B 类：代码有、旧清单没写

从代码生成后这一类**自动消失**（本文件就是覆盖面）。旧清单漏掉的页在快照表里都在：`template-review`、`page-configs`、`forgot-password`、`reset-password`，以及 F20/F21 整批页名（`files`、`announcements`、`dictionaries`、`audit-logs`、`notification-logs`、`jobs`、`privacy`）。
`FRONTEND-API-INTEGRATION-MATRIX` 的「页面」列是否要补齐，属该文件的事，本笔不动它。

### C 类：名字不一致（并列，不擅自统一）

| 代码名（权威） | 代码位置 | 文档写法 | 文档位置 |
| --- | --- | --- | --- |
| 品牌与系统设置 | `catalog.ts:63` | 系统设置 | `FRONTEND-API-INTEGRATION-MATRIX.md:102` · `FRONTEND-INTEGRATION-MAP.md:105` |
| 文档与只读测试 | `catalog.ts:42` | 契约文档、沙箱测试 | `FRONTEND-API-INTEGRATION-MATRIX.md:88` |
| 我的页面配置 | `catalog.ts:52` | 无名称对应（仅 MAP:18 的「配置」二字） | `FRONTEND-INTEGRATION-MAP.md:18` |

**处理原则**：并列展示、以代码名为准，**不擅自改文档措辞**——改哪一份、改成叫什么，需要产品侧拍板，而不是文档维护者顺手统一。

## 与「append-only 台账」的区别

`docs/WORK-LOG.md` 与 `docs/delivery/BRANCH-ARCHIVE.md` 的历史条目**只追加不回改**（它们记录「当时读到什么」）；
**本文件相反：必须随代码重建**。同一份仓库里这两种文档的寿命规则不同，别把「不改旧条目」套到这里。
