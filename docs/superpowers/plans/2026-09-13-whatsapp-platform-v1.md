# WhatsApp 管理平台实施方案 V1 / Implementation Plan

> 2026-09-14 状态说明：本文保留为历史总体候选。当前分层评审稿见[文档中心](../../README.md)。S1/S2 是两组技术描述不同的资料，不能据此确认两个独立产品；统一开发与技术栈尚待用户批准。本文阶段性核验数量只反映 2026-09-13 当时的两个文件。

> **For agentic workers:** 本文是待评审的总体实施方案，不是已获批准的代码执行指令。确认范围后，按子系统生成详细任务计划，并使用 `superpowers:subagent-driven-development` 或 `superpowers:executing-plans` 逐项实施。未勾选任务不得视为已完成。

**Goal:** 从现有两份 README 和 66 张产品图片出发，建设具备多租户、管理端、代理端、企业 WhatsApp 接入、客服、模板与数据分析能力的合法授权运营平台。

**Architecture:** 建议采用模块化单体业务后端、独立异步任务进程和三个可分别部署的 Vue 应用。统一身份、租户边界、数据模型与 API；通过提供商适配层连接官方企业消息服务，公开 H5 与管理面隔离。

**Tech Stack:** 建议 Python 3.12、FastAPI、SQLAlchemy 2、Alembic、MySQL 8.4、Redis 7、Celery、Vue 3、TypeScript、Vite、NaiveUI、Pinia、Vue Router、ECharts、pnpm、pytest、Vitest、Playwright、Docker Compose、Nginx。技术选型尚待确认，非当前项目已安装依赖。

## Global Constraints

- 本轮只新增方案文档，不创建产品代码、不安装依赖、不运行 README 部署命令、不访问截图服务。
- 当前没有任何可执行产品代码，所有目录、接口、模型、命令和周期均是建设建议。
- 管理端、代理端和 H5 共用业务服务；不同时维护 Python 和 Java 两套业务后端。
- 不开发账号窃取、仿冒安全中心、诱导关联设备、会话凭据克隆、风控绕过、随机号码枚举或 Apple 身份截获。
- 公开访客联系商家不等于授权控制访客 WhatsApp；企业账号接入仅发生在经过认证的企业管理流程。
- 数据读写、导出、WebSocket、缓存、异步任务和对象存储均必须执行租户及资源级权限校验。
- 外部服务使用测试账号及授权测试联系人；未经真实联调，不宣称官方接入、消息投递、支付或其他渠道已经可用。
- 单元测试、集成测试和端到端测试分层执行；核心业务行覆盖率和分支覆盖率均不低于 80%。
- 本轮保留原 README 和图片；不修改用户主目录父级 Git 仓库，不提交不属于本任务的文件。

---

## 1. 文档定位与阅读顺序

| 属性 | 内容 |
| --- | --- |
| 版本 / 日期 | V1 / 2026-09-13 |
| 状态 | 第一版评审稿，尚未获准进入开发 |
| 输入 | `README.md`、`README.en.md`、全部 66 张本地 PNG |
| 本轮输出 | 本文 + [资料核对与逐图证据附录](../specs/2026-09-13-whatsapp-source-audit.md) |
| 建议先读 | 第 2 节结论、第 3 节范围、第 4 节选型、第 11 节任务、第 15 节决策 |
| 证据索引 | R-CN / R-EN 为 README；A01-A20、D01-D12、B01-B22、H01-H12 为逐图编号 |

用户要求是“先阅读资料，生成实施方案第一版”。因此本稿直接提出建议和决策清单，不把未确认事项假装成已批准规格，也不提前进入逐文件完整代码编写。总体方案确认后，每个子系统单独形成规格和可执行的 TDD 计划，包含完整测试、精确文件、命令和代码变更；不能只凭这份总体稿一次性自动生成整个产品。

### 本轮进度

- [x] 完整盘点与阅读两份 README。
- [x] 逐张核对 66 张图片，记录操作、字段、状态与资料风险。
- [x] 比较冲突资料，提出统一产品范围和技术路线。
- [x] 输出总体架构、模块清单、实施顺序和验收要求。
- [x] 完成文档覆盖与链接校验：66/66 图片、70 个本地链接、22 个功能、15 个工作包、10 项决策均已核对。
- [ ] 用户确认关键决策，冻结 V1 开发基线。
- [ ] 编写第一个子系统详细计划并开始开发。

## 2. 资料结论

### 2.1 项目确实是从零建设

本地只有两份 README 和四组图片。没有 `Service/`、`vue/`、ContiNew 源码、上游服务源码、SQL、依赖锁文件、教程、客户端、测试或可运行 Demo。两张代码编辑器截图不能恢复完整工程。英文 README 引用的一张广告图片不存在，与产品功能无关。

“系统已经功能完整”“启动 main.py”“执行 mvn package”等属于旧资料的描述或示例，并非本项目的事实或本轮指令。不能以“补齐少量代码”估算工作，也不能从截图示例地址连接真实服务。

### 2.2 两组不同实现资料需要明确基线

| 项目 | 中文资料 R-CN + A/D 组 | 英文资料 R-EN + B/H 组 | V1 建议 |
| --- | --- | --- | --- |
| 后端 | Python FastAPI | Java Spring Boot / ContiNew | 选择一套；建议 Python |
| 前端 | Vue 3 + NaiveUI | Vue 3 + Arco Design | 选择一个管理端组件库；建议 NaiveUI |
| 数据库 | SQLite，另列 `pymysql` | MySQL + Redis | 生产和集成测试使用 MySQL，Redis 处理队列/在线状态 |
| 工作入口 | 管理端、代理端、H5 | SaaS 管理端、H5、客户端 | 三个 Web 应用；原恢复客户端不纳入 |
| 权限 | 用户、角色、菜单、代理层级 | 租户、套餐、部门、数据权限 | 统一为租户 + 组织/代理树 + RBAC + 套餐权益 |
| 消息接入 | WAHA / Evolution / Baileys | Baileys / 浏览器 / 恢复 | 首发官方企业接入；原资料接入方式不能默认视为官方 |
| 公共页面 | 模板市场、配置、预览 | PC/手机模板、访客、客服、收银台 | 共用模板模型、发布流程和访客客服 |
| 统计 | 会话、调用、网络代理 | PV/UV、访客、连接趋势 | 区分业务统计、运营统计、系统指标 |
| 付费 | 配额、使用/费用 | 租户套餐、演示收银台 | 先套餐权益与使用账单；真实支付另行决策 |
| 多平台 / AI | 无完整规格 | 只有产品入口和 AI 标签 | 不默认承诺实际接入；列入扩展决策 |

### 2.3 不能原样复刻的部分

部分文件名包含“盗取账号”，多张 H5 图明确冒充 WhatsApp 官方安全中心，通过封号威胁或内容解锁诱导关联设备。不能提供这些流程的实现、接口规划或凭据迁移方案。

替代产品目标是：企业接入其有权管理的企业消息账号，客户主动联系或明确订阅消息，运营人员在授权范围内服务客户。公开页面使用真实商家身份，不索取客户的 WhatsApp 登录验证码、配对码或会话凭据。

WAHA、Evolution、Baileys 名称仅保留为源资料兼容性审阅项；它们不等于 Meta 官方 Cloud API。本稿不设计原图中的设备关联、账号采集或恢复服务。是否存在满足业务和授权要求的其他正规企业服务商，需要后续独立审查，不把“添加适配器”作为默认绕过措施。

## 3. 产品范围与业务边界

### 3.1 目标用户

| 角色 | 主要职责 | 默认边界 |
| --- | --- | --- |
| 平台管理员 | 租户开通、套餐、平台配置、运行维护 | 不因平台身份自动读取所有租户消息内容；跨租户支持需显式授权与审计 |
| 租户管理员 | 企业账号、成员、组织、代理、额度、模板、活动 | 仅所属租户 |
| 代理管理员 | 所属组织、授权下级、配置、统计 | 组织树明确授权范围；不默认获得下级私信读取权 |
| 客服 / 运营 | 指派会话、联系人、话术、活动 | 由具体权限和账号分配决定 |
| 审计 / 财务 | 操作记录、使用量、账单与导出 | 默认只读，不读取无关消息正文 |
| API 调用方 | 经 scope 授权的服务端集成 | 密钥对应固定租户、资源与额度 |
| 网站访客 | 浏览真实商家页面、咨询、主动订阅 | 无管理接口权限，不被创建成可接管的 WhatsApp 账号 |

### 3.2 统一术语

- **租户**：独立企业的数据隔离与合同边界。
- **组织 / 代理商**：租户内部的运营分工和授权关系。不同企业代理若需要独立数据边界，应开独立租户。
- **网络代理**：受控网络出口，与代理商分销关系无关。
- **企业连接**：企业消息账号与提供商的连接记录，替代资料中不规范的账号命名。
- **对话**：客服与某个客户的业务消息线程；**访客会话**为本站匿名/已识别访客的浏览与客服上下文。
- **页面模板**：H5/PC 内容和布局；**消息模板**：发送消息的内容定义及上游审批状态；**套餐**：功能权益与额度。这三类不得共用一张“模板表”。
- **线索 / 订阅者**：同意联系或发起咨询的客户，不等于已关联设备的账号。

### 3.3 范围分层

| 层级 | 交付范围 | 说明 |
| --- | --- | --- |
| 核心闭环 | 身份、租户/RBAC、官方企业连接、收发消息、联系人同意、API、日志 | 第一条可真实验收的纵向链路 |
| 完整业务版 | 管理端/代理端、客服/话术、翻译、关键字、合规群发、模板、H5、访客/统计、套餐/配额、系统设置 | 对资料中可合法实现且明确的功能完成闭环 |
| 条件模块 | 受控网络出口、短信/OAuth、多媒体信息流互动、演示商店与沙箱收银台 | 纳入规划和任务，但必须在对应阶段确认依赖与成本 |
| 扩展立项 | Telegram/TikTok/Zalo/LINE、生成式 AI 自动客服、实际支付/履约、跨租户分销佣金 | 只有局部证据，必须补规格后另排工期 |
| 明确排除 | 盗号、仿冒验证、凭据恢复/克隆、风控绕过、号码枚举、Apple 身份截获 | 不属于任何后续“补齐”阶段 |

“覆盖所有资料”表示每项资料都有纳入、改造、条件或排除的明确结论，不表示把图片中的全部危险行为变成开发承诺。不能把完成核心闭环称为完整业务版；条件模块的取舍必须有书面决策。

## 4. 技术路线与取舍

### 4.1 三种候选路线

| 路线 | 优势 | 代价 / 风险 | 结论 |
| --- | --- | --- | --- |
| A. FastAPI + Vue/NaiveUI 模块化单体 | 与中文资料接近；API 和异步集成直接；三个前台复用业务组件 | 租户、计费、权限需要自行设计并完整测试 | **建议**；适合目前无现成代码、先交付闭环的状态 |
| B. Spring Boot + ContiNew + Vue/Arco | 与英文资料接近；经核实的框架可复用租户、日志、权限能力 | 必须先取得匹配的开源版本、许可并验证二开边界；需要 Java 维护能力 | 团队以 Java 为主时可选；不是同时运行的第二后端 |
| C. Python 与 Java 并行、两套 UI 共存 | 能分别贴近两套旧资料 | 双重权限与模型、统计口径冲突、运维和联调成本高 | 不建议 |

路线 A 是评审建议，不是擅自确认。采用 B 时功能编号、验收和安全边界不变，第 5/8/11 节代码组织与工具链需整体重写。

### 4.2 建议依赖基线

| 层 | 建议 | 选择理由 |
| --- | --- | --- |
| 运行时 | Python 3.12；Node.js 22 LTS 且不低于 22.12；pnpm 10 | 不照搬 Python 3.9 的旧下限；前端满足所选 Vite 兼容要求 |
| API / 校验 | FastAPI、Pydantic 2、Uvicorn、httpx | 清晰的类型合同、OpenAPI 和外部调用超时 |
| 持久化 | SQLAlchemy 2 + Alembic + MySQL 8.4 / InnoDB | 事务、索引和迁移；不让 SQLite 掩盖生产并发差异 |
| 异步 / 实时 | Celery 5 + Redis 7；数据库 Outbox；WebSocket | 长任务持久化、失败可恢复；不依赖单进程内存队列 |
| 身份 / 密钥 | 成熟 Argon2id 库、标准会话或 JWT 库、cryptography；生产密钥管理服务 | 不手写密码算法，不沿用未经审查的旧认证依赖组合 |
| 管理 UI | Vue 3.5、TypeScript、Vite 7、NaiveUI、Pinia、Vue Router 4、UnoCSS | 与中文资料一致，统一组件和样式 |
| 图表 | ECharts；必要时扩展成熟数据透视组件 | 不为“多图表库”同时引入四套体系；甘特图用于任务时间线，透视表用于统计维度 |
| 数据导入 | Python `csv`、`openpyxl`、`phonenumbers` | 格式解析、XLSX 和 E.164 使用成熟工具，不手写号码国家规则 |
| H5 | Vue 3 + Vue Router + vue-i18n + CSS | 资料不证明需要原生 UniApp；首版是响应式 Web |
| 测试 | pytest / pytest-cov、Vitest / Vue Test Utils、Playwright、k6 | 单元、数据库、界面、端到端、压力分开验证 |
| 部署 | Docker Compose + Nginx + TLS；S3 兼容对象存储 | 先保证可重复部署、备份和回滚，不提前引入 Kubernetes |

上述是候选大版本，不是经过本轮联网确认的最新版。M0 必须核查官方支持周期、兼容矩阵、许可和安全公告，锁定精确补丁版本、容器 digest 及依赖锁文件。包括 Meta Graph API 版本和消息政策在内的外部规则，都以该阶段核查结果为准。

## 5. 系统架构与代码边界

### 5.1 逻辑结构

```text
管理端 / 代理端 ----> 管理域 Nginx ----> FastAPI 业务服务
                                              |
H5 / PC 页面 ------> 公共域 Nginx ----> 受限公开 API
                                              |
                                    MySQL: 业务事实 + Outbox
                                              |
                                    Redis + Celery workers
                                              |
                                  官方企业消息提供商 / 翻译

官方回调 ----------> 验签和持久化 ----> 规范化事件 / 对话更新
                                              |
                                    已鉴权的 WebSocket 推送

文件 --------------> 隔离上传 / 扫描 ----> 私有对象存储
```

管理端、代理端、公开 H5 必须分离构建与权限；公开内容域不共享管理登录 Cookie。即使部署在同一台服务器，也使用独立 origin 和最小化 CORS。API 处理业务规则，worker 处理外部发送、导出、聚合、扫描和清理，不把数据库操作责任放进页面。

### 5.2 建议目录

沿用中文 README 的 `Service/`、`vue/admin/`、`vue/daili/`、`vue/moban/vuedemo/` 命名，减少资料切换成本；新增共享工作区，不复制三份业务代码。

```text
Service/
  pyproject.toml
  main.py
  app/
    main.py
    core/                 # 配置、数据库、身份上下文、错误、审计、权限
    modules/
      identity/ tenants/ organizations/ permissions/
      connections/ conversations/ contacts/ campaigns/
      keywords/ customer_service/ translation/ developer_api/
      templates/ publications/ visitors/ analytics/
      plans/ usage/ egress/ settings/ files/ operations/ demo_commerce/
    integrations/
      providers/base.py
      providers/meta_cloud.py
      providers/fake.py
      translation/ storage/ notifications/
    workers/              # 任务调度和分发，不重复领域规则
  migrations/
  tests/unit/
  tests/integration/
  tests/contracts/
vue/
  admin/src/              # 平台和租户管理壳、路由、页面组合
  daili/src/              # 代理入口、所属范围业务页面
  moban/vuedemo/src/      # 公开发布页、站内客服、隐私同意
packages/
  api-client/             # 根据 OpenAPI 生成的 TypeScript 客户端
  ui/                     # 表格、筛选、详情、状态、上传等共享控件
  features/               # 两个管理入口复用的业务视图
  contracts/              # 页面配置 schema、事件类型
tests/e2e/
tests/load/
infra/compose.yaml
infra/nginx/
docs/adr/
docs/runbooks/
docs/superpowers/
pnpm-workspace.yaml
```

每个领域模块按需要建立 `api.py`、`schemas.py`、`service.py`、`models.py`、`repository.py`；小模块不为凑层数创建空文件。`repository` 必须显式接收租户/授权上下文。适配器不直接决定租户归属或更新用户权限。

### 5.3 提供商能力边界

业务层通过 `ProviderAdapter` 表达 `get_capabilities`、`health_check`、`get_business_connection`、`send_message`、`fetch_media`、`normalize_webhook`。所有调用包含受控连接标识和请求追踪信息，不接受客户端传入任意上游地址。

能力清单至少覆盖：文本、多媒体、审批消息模板、回执、联系人资料、历史读取、群组、状态查询。能力值使用 `supported / unsupported / unverified`，不是强行用一个布尔值掩盖未联调状态。

原二维码设备配对、8 位配对码、浏览器恢复、账号凭据导出和号码注册枚举不在此适配器合同内。二维码仅可用于打开本企业公开页面或发起正常联系；不能以官方企业接口名义展示原设备接管能力。

`fake` 提供商仅用于自动化测试/演示，必须有醒目标识且生产禁用。功能测试通过 fake 不能替代真实服务商验收。

## 6. 功能清单与验收边界

以下 F01-F22 是需求追踪单位，T01-T15 是实施工作包，二者通过第 11 节对应。优先级 P0 为核心闭环，P1 为完整业务版，P2 为条件模块；优先级不是删除功能的依据。

| 编号 | 功能与范围 | 主要来源 | 优先级 / 工作包 | 必须验收的结果 |
| --- | --- | --- | --- | --- |
| F01 | 登录/退出、租户识别、记住我、密码重置、会话吊销、验证码/限流；邮箱登录；短信/OAuth 按决策启用；管理员 MFA | R-CN/R-EN、A02、D02、B01 | P0 T02；扩展 T12 | 错误凭据不暴露账号存在性；租户停用和会话撤销立即阻断；重置令牌只能使用一次 |
| F02 | 租户、成员、组织/部门、代理层级、状态/到期、管理员邀请与所属账号分配 | A19、B20/B22 | P0 T02 | 禁止层级循环；跨租户读写/导出拒绝；代理只能管理明确授权的下级 |
| F03 | 角色、权限、菜单、按钮/资源控制、套餐权益交集、受控支持访问 | R-CN、A19/A20、B21 | P0 T02 | 隐藏菜单不是授权；直接请求仍被拒绝；支持访问限时、只读默认、可审计 |
| F04 | 管理/代理首页、最近会话、账号状态、API 排行、产品目录、快捷入口 | A01/A18、D01/D12、B02/B03 | P0 T03/T04；P1 T10 | 数据来自 API；同口径可对明细；未接入平台不显示为可用产品 |
| F05 | 企业连接列表、官方接入/撤销/重新授权、状态同步、分配、详情、连接日志 | A03/A04、D04、B05-B12 | P0 T03 | 完成企业本人官方授权的收发验证；失败可诊断；不建立公开访客关联设备流程 |
| F06 | 多账号聊天、未读/关注/归档、搜索、消息历史、文本/媒体、发送状态、联系人详情 | A05、D06、R-CN | P0 T04 | 真正收发及回执；重复回调不重复消息；发出但未确认投递不能标成已送达 |
| F07 | 网站访客客服、分配/接手/关闭、话术库、未读、联系邀请、人工翻译确认；AI 为独立扩展 | D06、B13、R-EN、R-CN translation | P1 T06/T09 | 网站客服与 WhatsApp 对话渠道清晰；两名客服不重复抢占；翻译失败仍保留原文 |
| F08 | API 密钥、scope、轮换/吊销、调用日志/配额、OpenAPI、沙箱测试、Demo/SDK | A06/A07、D01/D05 | P0 T05 | 密钥只展示一次；不放进公开 H5；测试仅操作自有沙箱资源；调用统计准确 |
| F09 | 关键字规则、启停、命中记录、过滤、Webhook 实时匹配、历史补扫、手动/自动刷新 | A10、D11 | P1 T06 | 相同消息+规则只命中一次；禁用即时生效；只扫描授权且未过保留期的消息 |
| F10 | 联系人、同意证据/退订/屏蔽、标签、CSV/XLSX 导入、E.164 校验、去重、导出错误清单 | A09、D10、A08/D09 | P0/P1 T04/T07 | 格式有效不等于注册或活跃；无同意证据不能加入营销；拒绝号码生成/枚举 |
| F11 | 活动草稿、审批消息模板、变量/媒体、受众、预检、计划发送、暂停/取消、回执和报告 | A08、D09、R-CN | P1 T07 | 暂停/退订对下一次发送生效；预算预留原子化；重试不造成重复营销 |
| F12 | 模板目录/上传、元数据、封面、分类/设备/语言、版本、审核、安装、预览 | A12/A14-A17、D07、B14/B15 | P1 T08 | 非可信脚本不可执行；错误包原子拒绝；预览不触发真实外部操作 |
| F13 | 我的模板/配置、归属、区域、品牌、版本、发布/停用/回滚、分享链接与二维码 | A13、D08、B14/B15 | P1 T08 | 同一发布位置只有一个生效版本；旧版本可追溯；停用后公开入口停止提供内容 |
| F14 | PC/H5 实际页面：品牌帮助浅/深色、服务/联系、信息流、瀑布流；多语言、媒体、隐私、反馈、客服 | A14-A17、H01-H08、B15 | P1 T09；互动为条件 | 不冒充 WhatsApp；手机和桌面可用；内容不以关联账号解锁；点赞/评论若启用须有本站身份、审核和删除流程 |
| F15 | 账号/API/活动/模板数据、PV/UV、国家/设备/来源排行、线索漏斗、日志明细/导出、数据透视、任务时间线 | A18、D12、B05/B16/B17、R-CN | P1 T10 | 去重/时区/分母有定义；未同意访问不构造长期身份；统计可对账；导出遵循数据权限 |
| F16 | 访客实时总览/详情、心跳、在线趋势、搜索、地区汇总、客服邀请、本站连接关闭 | B04/B18/B19 | P1 T10 | 多标签去重；断网超时变离线；不能远控访客设备；设备缺失字段显示未知 |
| F17 | 套餐、功能权益、菜单授权、租户到期、配额、使用流水、费用估算/账单导出 | R-CN/R-EN、B20/B21 | P0 T02/T05；P1 T11 | 并发不超额；金额精确；重放不重复计费；不默认含佣金、钱包或在线收款 |
| F18 | 受控出口配置、网络代理列表、健康测试、所属连接、使用成功/失败统计；Rola 仅适配评估 | A11、D03、R-CN | P2 T12 | 网络策略明确允许才上线；防 SSRF；不提供轮换出口规避限制 |
| F19 | 品牌、域名/服务地址、消息/翻译提供商、邮件/短信/安全/存储配置、连接测试、配置版本 | A20、B09/B22 | P0 T02/T03；P1 T12 | 保存配置校验、密钥不回显、权限隔离、失败不破坏现用配置 |
| F20 | 文件上传、扫描、预览、私有下载、资源引用、配额、删除；公告和字典管理 | R-CN、A20、B22 | P0 T04；P1 T12 | MIME/大小/扩展名一致校验；跨租户 URL 不可读取；被引用文件删除受控 |
| F21 | 登录/操作/系统/短信日志、在线管理用户、任务调度、审计、监控、备份、恢复、部署手册 | R-EN、B18/B22 | P0 T02；P1 T14/T15 | 不记录密钥/完整手机号/敏感正文；任务可追踪；新环境恢复演练通过 |
| F22 | 演示商品、详情、数量、确认订单、沙箱付款方式、倒计时、成功/失败/取消/过期 | H09-H12 | P2 T13 | 服务端算价；沙箱显式标识；假回调不改状态；真实支付及履约不在本项 |

### 6.1 公共页面模板的具体处理

1. “标准/深色 WhatsApp 验证模板”改为企业品牌帮助中心。展示真实主体、联系方式、隐私条款，不宣称官方风控异常，不索取账号登录数据。
2. 信息流/瀑布流保留合法图文与视频呈现，素材必须获授权；若需要登录、点赞、评论，使用本站身份系统，不以 WhatsApp 设备绑定替代身份验证。
3. “商店/服务”作为可配置页面布局；“lucky”只有名字和目录证据，不擅自发明博彩、抽奖或奖励规则。
4. PC/手机共享内容配置与发布版本，布局响应式适配。截图中的端侧分类可用于筛选，不强制复制两份业务逻辑。
5. 公开 H5 不持有管理 API 密钥，不调用企业账号接入或退出接口。

### 6.2 暂不承诺的扩展

| 扩展 | 已知证据 | 进入开发前需要补齐 |
| --- | --- | --- |
| Telegram / TikTok / Zalo / LINE | B03 产品卡片和部分模板目录 | 官方业务 API、账号类型、许可、真实用例、测试账号、各渠道验收合同 |
| 生成式 AI 客服 | B02 入口、B13 页面标题 | 模型供应商、数据出境同意、知识库、成本、人工接管、错误回复责任；先做建议稿，不默认自动发送 |
| 真实支付 | H09-H12 演示页面、R-EN 相关项目链接 | 商户主体、网关合同、币种税务、退款/对账/争议、风控、隐私与履约规格 |
| 原生移动或桌面应用 | README 名称和 B11 安装器截图 | 合法业务目的、目标系统、签名、更新机制和独立产品规格；账号恢复客户端原用途排除 |
| 代理佣金 / 跨租户结算 | README 费用字样、B20 文件名 | 合同关系、分润基数、层级上限、结算周期、退款回冲；不能由截图反推 |

## 7. 关键业务流程

### 7.1 开通租户与授权边界

平台创建租户和套餐 -> 邀请租户管理员 -> 建组织/代理及角色 -> 分配资源 -> 用户登录取得可信上下文 -> API、任务、WebSocket 和文件下载统一校验。

有效权限 = 角色动作权限 ∩ 套餐权益 ∩ 组织/资源授权 ∩ 租户有效状态。租户到期后停止新发送和新发布，保留授权管理员查看账单、导出允许数据和解除企业接入的通道；不立刻删除数据。

### 7.2 企业官方接入

租户管理员在管理域发起官方企业接入 -> 提供商授权结果经服务端核验 -> 绑定可信企业及号码资源 -> 保存加密凭据和授权记录 -> 健康检查 -> 收发白名单测试消息 -> 启用连接。

公开网站的咨询和订阅不参与这条链路。连接失效时提示企业管理员重新授权；不得从浏览器、备份或访客手机搬运凭据恢复。

### 7.3 消息收发与实时推送

入站：验证官方签名/重放约束 -> 持久化原始必要事件 -> 返回成功接收 -> worker 规范化 -> 依据连接映射租户 -> 更新消息/对话 -> 关键字匹配 -> 权限范围内推送。

出站：校验权限、连接、联系人同意、提供商政策、配额 -> 创建消息和 Outbox 同事务提交 -> worker 调用官方 API -> 保存提供商消息 ID -> 回调推进状态。浏览器刷新、任务重试和回调重复不得制造重复发送或重复账单。

### 7.4 合规营销活动

导入已有联系人及同意来源 -> 规范化和去重 -> 选择审批消息模板/允许内容 -> 检查变量、受众、时区、退订、预算和提供商限制 -> 小规模授权测试 -> 提交活动 -> 定时执行 -> 回执归档 -> 可追溯报告。

发送前再次校验联系人同意和退订。暂停停止新领取任务；已被上游接受的消息不能假装撤回。上游明确限流时遵循重试提示，不轮换账号或网络绕过限制。

### 7.5 模板发布与访客客服

平台审核模板包 -> 租户安装固定版本 -> 配置品牌/内容/语言 -> 无副作用预览 -> 发布生成 slug/分享二维码 -> 访客访问并选择隐私选项 -> 主动咨询或订阅 -> 客服接待 -> 统计对应事件。

页面停用、模板撤回和租户停用均检查公开入口。必要客服连接与可选分析同意分开，拒绝分析的访客仍可正常浏览和咨询。

### 7.6 演示收银台

选择测试商品 -> 服务端计算金额/数量 -> 创建沙箱订单 -> 选择模拟支付方式 -> 倒计时内模拟支付事件 -> 展示成功/失败/取消/过期。不能因为点击“支付”就写入真实已付款，也不复用截图商户或第三方品牌标志。

## 8. 数据设计与一致性

### 8.1 核心实体

下表是逻辑模型，不是已存在数据库。所有业务实体使用不可猜测的公开 ID；内部关联、索引和外键在详细规格中固定。时间存 UTC，界面和统计窗口按租户时区转换；手机号按 E.164 存储，界面默认脱敏。

| 领域 | 建议实体 | 关键字段与约束 |
| --- | --- | --- |
| 租户 / 组织 | `tenants`、`organizations`、`tenant_domains` | 租户编码、状态、到期、时区；组织 parent、类型；域名唯一且验证所有权 |
| 身份 | `users`、`memberships`、`auth_sessions`、`identity_links`、`password_reset_tokens` | 用户与租户成员关系分离；会话撤销/到期；外部身份唯一绑定；重置令牌散列存储 |
| 权限 | `roles`、`permissions`、`role_permissions`、`member_roles`、`menus`、`resource_grants`、`support_access_grants` | 动作与资源独立；支持授权记录申请人/批准人/范围/期限/原因 |
| 企业连接 | `provider_configs`、`business_connections`、`connection_assignments`、`connection_events` | provider、企业/号码外部 ID、tenant、状态、授权时间、加密凭据引用、能力快照；禁止跨租户复用同一企业号码授权 |
| 联系人 | `contacts`、`contact_tags`、`consent_events`、`suppression_entries`、`contact_imports` | tenant+规范化号码唯一；同意记录包含用途、渠道、来源、版本、时间、撤回；退订不是删除历史 |
| 对话 / 消息 | `conversations`、`conversation_assignments`、`conversation_reads`、`messages`、`message_receipts`、`media_assets` | channel、connection、外部对话 ID、负责人；消息方向/类型/状态/外部 ID；每成员独立已读游标 |
| 网站客服 | `visitor_conversations`、`visitor_messages`、`quick_replies`、`service_invitations` | 关联公开发布和访客上下文；与 WhatsApp 消息明确区分；领取采用版本/乐观锁 |
| 翻译 / 关键字 | `translation_jobs`、`keyword_rules`、`keyword_hits` | 原文不覆盖；源/目标语言和结果；规则版本；message+rule_version 唯一命中 |
| 开发者接口 | `api_keys`、`api_requests`、`quota_reservations`、`idempotency_records` | key prefix+hash、scope、到期、资源范围；请求 route 模板不含正文；幂等绑定 tenant+主体+动作+key |
| 营销 | `message_templates`、`campaigns`、`campaign_recipients`、`delivery_attempts` | 消息模板上游审批状态/语言/版本；受众快照；campaign+contact+step 唯一；每次发送记录策略校验结果 |
| 页面模板 | `page_templates`、`page_template_versions`、`template_installs`、`page_configs`、`publications` | manifest schema、内容 hash、审核状态；安装固定版本；发布指向不可变配置快照 |
| 内容互动 | `content_items`、`content_reactions`、`content_comments` | 条件启用；使用本站身份；防重复点赞、审核状态、举报/删除；不与 WhatsApp 企业凭据关联 |
| 访客 / 分析 | `visitor_sessions`、`visit_events`、`lead_events`、`daily_metrics` | tenant+publication+访客随机 ID；事件 ID 去重；同意版本；国家/设备粗粒度信息；汇总维度可重建 |
| 套餐 / 账单 | `plans`、`plan_entitlements`、`tenant_subscriptions`、`usage_ledger`、`price_versions`、`billing_statements` | 套餐版本、计费周期、功能/数量上限；不可变使用流水；币种+最小货币单位；调整另写记录 |
| 网络出口 | `egress_profiles`、`egress_checks`、`egress_usage` | 条件启用；类型、允许目标、密钥引用、健康状态；禁止用户控制任意测试地址 |
| 系统 / 文件 | `settings`、`setting_versions`、`files`、`file_references`、`announcements`、`dictionaries` | 平台默认和租户覆盖分离；文件状态、MIME、size、owner；引用关系阻止误删 |
| 运行可靠性 | `webhook_inbox`、`outbox_events`、`job_runs`、`audit_logs`、`notification_logs` | 外部事件唯一键、处理状态、attempt、next_retry；审计主体、动作、脱敏差异和 trace_id |
| 沙箱商店 | `demo_products`、`demo_orders`、`demo_order_items`、`demo_payment_events` | 独立命名与 sandbox 标识；服务端价格快照、过期时间、外部模拟事件去重 |

`tenant_id` 由可信认证上下文/连接绑定/已验证公开发布映射决定，不能从请求体直接信任。跨表关联使用包含租户维度的约束或服务端校验；对 tenant+时间、tenant+状态、tenant+外部 ID 建覆盖主要查询的索引。

MySQL 本身不能替代应用数据隔离。应用仓储、任务执行和下载网关均显式校验上下文，测试必须覆盖原始查询/批处理/统计遗漏租户过滤的情况。平台全局配置/目录等少数例外由单独接口和权限访问，不使用“tenant_id 为空就能访问全部”的隐式约定。

### 8.2 状态机

| 对象 | 建议状态 | 强制规则 |
| --- | --- | --- |
| 企业连接 | `pending_authorization / verifying / active / degraded / revoked / disabled / error` | 官方企业连接不伪装成浏览器在线会话；外部状态映射留原值以诊断 |
| 出站消息 | `queued / submitting / accepted / delivered / read / failed / unknown` | `accepted` 只说明上游接受；`unknown` 表示外部结果不确定，不盲目重发 |
| 活动 | `draft / validating / scheduled / running / paused / completed / cancelled / failed` | 结束状态不能隐式再次执行；部分失败体现在各收件人结果及汇总 |
| 模板版本 | `draft / reviewing / approved / rejected / withdrawn` | 版本不可原地替换已审核内容 |
| 页面发布 | `draft / published / disabled / archived` | 发布原子切换；回滚产生新发布记录并指向已审版本 |
| 客服对话 | `open / assigned / waiting / resolved / closed` | 接手/转交有权限检查和并发保护；访客发新消息可按明确规则重开 |
| 异步任务 | `pending / running / succeeded / retrying / failed / cancelled` | 任务租约过期可重新领取；取消结果可查询 |
| 演示订单 | `pending / paying / paid / failed / cancelled / expired` | 回调不能把 cancelled/expired 任意变回 paid；模拟异常有独立测试 |

资料出现的 `WORKING / SCAN_QR_CODE / STOPPED / FAILED / UNKNOWN` 仅作为旧资料状态解释保留，不据此假造官方 API 的状态或配对能力。

### 8.3 异步任务与幂等

1. 数据库事务同时创建业务事实与 Outbox。worker 领取失败、重启或 Redis 消息重复时，都依据数据库任务状态和唯一约束处理。
2. 入站 Webhook 先验签并耐久化；数据库写入失败返回非成功响应，让提供商重试。重复合法回调安全返回，不能二次产生消息、关键字命中或使用费用。
3. 外部发送的“不确定结果”与“明确失败”分开。提供商支持幂等键时复用；不支持时发生响应丢失应等待回执/查询/人工核对，不能许诺网络边界上的绝对 exactly-once。
4. 按连接做速率控制、按租户做公平调度。遵循提供商正式限额和 `Retry-After`；采用有上限的退避重试、死信/失败队列和管理员可见告警。
5. 配额预留使用数据库原子事务；接受/计费结果转为使用流水，明确未发送失败释放。失联预留由对账任务处理，不在客户端扣次数。
6. worker 在执行时重新检查租户状态、操作授权、联系人退订和活动暂停。创建任务时通过检查不代表执行时仍有权发送。
7. WebSocket 只传通知与必要数据。重新连接后使用最后事件游标补拉 REST 数据；Redis Pub/Sub 丢消息不能导致永久丢失业务事实。

### 8.4 统计口径与保留建议

| 指标 | V1 口径 |
| --- | --- |
| 企业连接数 | 当前授权范围内未归档企业连接；活跃/异常按同一状态映射查询 |
| API 成功率 | 窗口内 2xx 请求数 / 纳入统计的业务请求数；健康探针不计；失败类型分开，分母为零显示无数据 |
| PV | 同意分析的访问者触发的有效页面加载事件，经 event_id 去重；机器人/压测流量另标 |
| UV | 租户时区日内 tenant+第一方随机访客标识去重；跨天总 UV 不能直接相加；拒绝同意不创建长期标识 |
| 在线访客 | 最近 60 秒收到有效心跳的访客；建议心跳 20 秒一次；同访客多标签合并，不等同在线 WebSocket 数 |
| 线索转化 | 有效同意访问 -> 主动咨询/明确订阅 -> 人工标记有效线索；事件关联依据可解释，不把授权企业账号当作客户 |
| 活动统计 | selected / eligible / suppressed / queued / accepted / delivered / read / failed / unknown 各自计数；不把不可见已读当作零已读 |
| 费用 | 平台价格版本及用量产生的估算/账单；官方供应商实际费用独立列出，未经账单对账不声明一致 |

建议默认：访客明细 30 天，去标识汇总 12 个月，消息正文/媒体 90 天，操作与安全审计 180 天，备份 30 天。它们是评审参数，不是法律结论；部署地区、合同、删除请求和法定保留要求可改变这些期限，必须在上线前确定。删除流程覆盖数据库、索引、缓存、对象存储和备份到期策略。

## 9. API 与事件合同草案

### 9.1 通用约定

- 业务版本前缀 `/api/v1`；管理请求使用安全会话，服务端集成使用 `X-API-Key`。公开 API 使用专用短时能力令牌，不复用管理密钥。
- 分页默认 20、上限 100；历史消息采用游标分页。排序字段白名单，搜索字段和导出范围均服务端验证。
- 错误返回 `error.code / error.message / error.details / trace_id`；响应状态遵循 HTTP 语义。内部堆栈、密钥、完整外部响应不返回用户。
- 代表性错误码：`AUTH_REQUIRED`、`TENANT_DISABLED`、`FORBIDDEN`、`RESOURCE_NOT_FOUND`、`QUOTA_EXCEEDED`、`CONSENT_REQUIRED`、`PROVIDER_UNAVAILABLE`、`PROVIDER_CAPABILITY_UNSUPPORTED`、`IDEMPOTENCY_CONFLICT`。
- 写操作使用请求 ID 和必要的 `Idempotency-Key`；同一 key 不同请求体返回 409。编辑配置/领取对话使用 version 或 ETag 防止覆盖。
- Cookie 方案采用 HttpOnly、Secure、适当 SameSite 和 CSRF 防护。登录态不存 localStorage；具体 token/会话实现由身份规格定稿。

### 9.2 主要资源

下列为统一业务 API 建议，不宣称它们与截图旧接口兼容，也不等于当前官方服务商 API。

| 资源组 | 代表接口 | 鉴权 / 说明 |
| --- | --- | --- |
| 身份 | `POST /auth/login`、`POST /auth/logout`、`GET /auth/me`、`POST /auth/password-resets` | 登录限流；重置回复统一；登录结果包含可用租户/菜单摘要 |
| 租户 / 组织 | `/tenants`、`/organizations`、`/members`、`/roles`、`/menus` | 动作权限、数据范围、套餐权益同时执行 |
| 企业连接 | `/connections`、`POST /connections/{id}/onboarding`、`POST /connections/{id}/revoke`、`GET /connections/{id}/capabilities` | 仅企业管理员；实际官方授权方式在 M0 核查 |
| 消息 | `GET /conversations`、`GET /conversations/{id}/messages`、`POST /conversations/{id}/messages`、`POST /conversations/{id}/assign` | 消息发送异步返回 message_id 和状态；分配有并发保护 |
| 联系人 | `/contacts`、`POST /contact-imports`、`/contacts/{id}/consents`、`POST /contacts/{id}/opt-out` | 同意和退订独立记录；导入返回任务 ID 与行错误报告 |
| API 管理 | `/api-keys`、`/api-requests`、`/api-usage`、`POST /api-tests` | 创建密钥仅展示一次；测试沙箱资源白名单 |
| 营销 | `/message-templates`、`/campaigns`、`POST /campaigns/{id}/validate`、`POST /campaigns/{id}/schedule`、`POST /campaigns/{id}/pause`、`POST /campaigns/{id}/cancel` | 政策/同意/配额预检；不暴露随意收件人发送旁路 |
| 关键字 / 话术 | `/keyword-rules`、`/keyword-hits`、`POST /keyword-scans`、`/quick-replies`、`/translations` | 仅授权消息与当前租户话术 |
| 模板 / 发布 | `/page-templates`、`/template-installs`、`/page-configs`、`/publications` | 上传审核、固定版本、发布快照 |
| 公开页面 | `GET /public/pages/{slug}`、`POST /public/visitor-sessions`、`POST /public/visit-events`、`POST /public/inquiries`、`POST /public/subscriptions` | 发布映射租户；短时限权令牌、来源校验、速率限制；无企业接入权限 |
| 访客客服 | `/visitor-conversations`、`/visitor-conversations/{id}/messages`、`/service-invitations` | 管理用户授权与访客令牌双端隔离 |
| 统计 | `/analytics/overview`、`/analytics/visits`、`/analytics/conversions`、`/analytics/pivot`、`/visitors/online`、`POST /exports` | tenant/组织/时间/维度白名单；大导出异步 |
| 套餐 / 用量 | `/plans`、`/subscriptions`、`/usage-ledger`、`/billing-statements` | 平台定义套餐，租户看自身账单；流水不可覆盖 |
| 配置 / 运维 | `/settings`、`/files`、`/announcements`、`/dictionaries`、`/audit-logs`、`/job-runs`、`/egress-profiles` | 各资源独立权限；出口能力条件开启 |
| 演示商店 | `/public/demo-products`、`POST /public/demo-orders`、`GET /public/demo-orders/{id}` | 订单令牌不能访问其他订单；只有沙箱支付事件入口 |

外部回调独立路径建议 `/webhooks/meta`；校验官方要求的验证挑战和签名，通过可信连接映射确认租户。不得接受 body 中任意 `tenant_id` 将数据写入他人租户。

### 9.3 实时事件

管理 WebSocket 与公开客服 WebSocket 分端点，不允许客户端随意订阅 tenant 或 connection。连接建立、每次订阅、权限变化与会话撤销都重新校验，校验 Origin，限制消息大小与频率。

统一事件包：`event_id`、`event_type`、`schema_version`、`occurred_at`、`resource_id`、`sequence`、`data`。服务端内部包含租户路由信息，公开事件不得暴露管理字段。

事件类型包括：`connection.status_changed`、`conversation.updated`、`message.created`、`message.status_changed`、`campaign.progress`、`keyword.hit`、`visitor.presence_changed`、`visitor.message_created`、`job.completed`、`quota.changed`。所有可恢复状态可通过 REST 重新查询，不把 socket 当作唯一数据源。

## 10. 前端与交互实施要求

### 10.1 入口与导航

| 应用 | 建议入口 | 主要模块 |
| --- | --- | --- |
| Admin | 独立管理域 | 工作台、企业连接、客服/聊天、联系人/活动、模板/发布、统计、租户/套餐、成员/角色、系统/审计 |
| Daili | 独立代理域或独立构建入口 | 所属工作台、授权连接/聊天、活动、模板配置、调用/用量、下级管理；是否显示由真实权限决定 |
| H5 / PC | 独立公开域 + slug | 发布内容、语言/主题、咨询/订阅、隐私选项、条件启用的演示商店 |

复用截图中的紧凑筛选、表格、分页、三栏客服和模板预览模式；不复制全屏营销说明、硬编码 KPI、假按钮或互相冲突的两套导航。管理工具采用安静的工作界面，主要内容直接可用。

### 10.2 每个页面都必须具备的状态

加载、无数据、筛选无结果、权限不足、网络断开、服务商不可用、配额不足、校验失败、保存成功、重复提交、防误删除、局部失败与重试。状态必须来自真实 API，而不是固定延迟后显示成功。

管理表格对长手机号/名称/URL 使用截断与详情，不挤压操作列；移动端工具栏换行，表格在自身容器滚动。预览、聊天和二维码分享区域保持稳定尺寸，不被异步内容撑开。

### 10.3 视觉与可访问性

- 统一 NaiveUI 主题令牌，白/中性灰作为工作背景，绿色为品牌动作，红/琥珀为语义状态；不以整页紫色、深蓝或米色装饰替代信息层级。
- 图标用现有组件库或 Lucide，提供可访问名称和必要 tooltip；开关、选择、数值使用对应标准控件。
- 页面区块不嵌套装饰卡片；列表项/模板卡片圆角不大于 8px；不使用负字距或随视口缩放字体。
- 中文/英文首发，字典与 API 错误分离；时间和金额按租户设置显示；长英文标签和中文按钮均检查溢出。
- 键盘可完成表单和主要操作，焦点清晰，错误信息关联字段，状态不只靠颜色；目标 WCAG 2.2 AA。
- 真实商品/商家/内容素材必须有授权和清单，不能从截图裁剪第三方品牌或个人照片当正式资产。
- 测试视口至少 357×774、390×844、768×1024、1440×900、2025×840；逐页检查溢出、弹窗遮挡、媒体失败和控件可操作性。

## 11. 分阶段实施与工作包

### 11.1 实施顺序

```text
M0 T01 决策/工程/合同基线
  -> M1 T02 身份/租户/权限
  -> M2 T03 企业接入 -> T04 消息/联系人 -> T05 API/配额
  -> M3 T06 客服/关键字/翻译 + T07 营销任务
  -> M4 T08 模板/发布 -> T09 H5/客服 -> T10 访客/统计
  -> M5 T11 套餐账单 + T12 配置运维界面 + T13 条件沙箱商店
  -> M6 T14 部署恢复 + T15 全流程验收
```

这是依赖关系，不是要求所有工作串行。T08 的模板目录可在 T02 后开发，发布依赖文件能力；T06 与 T07 可以在消息合同稳定后并行；T11 与 T12 可分别实施。共享身份模型、公共 API 合同和数据库迁移必须由明确负责人协调，不能各自生成相互冲突的版本。

每个工作包拆成若干独立可验收的详细任务。详细任务遵循：写失败测试 -> 确认因目标行为未实现而失败 -> 最小实现 -> 单元/集成通过 -> 前端/端到端验证 -> 评审 -> 仅提交本任务具体文件。下列工作包不是一个提交，也不是 2-5 分钟内能完成的步骤。

### T01. 决策、工程与合同基线

**覆盖：** M0，支撑全部 F 模块。**依赖：** 用户确认 D01-D04；产品独立工作目录和 Git 边界获批准。

**拟创建：** `docs/adr/0001-product-scope.md`、`docs/adr/0002-stack.md`、`docs/adr/0003-provider-capabilities.md`、`Service/pyproject.toml`、`Service/app/main.py`、`Service/tests/unit/test_health.py`、`pnpm-workspace.yaml`、`package.json`、`playwright.config.ts`、三个前端入口的 `package.json`、`infra/compose.yaml`。

- [ ] 固定选型与明确排除范围，核实上游官方企业授权/许可/版本/成本和真实测试条件。
- [ ] 固定 OpenAPI/事件/权限命名、工作区包名、测试脚本、数据库迁移和 CI 规则；创建 `scripts/check_coverage.mjs`，读取后端 coverage JSON 与前端 Istanbul 汇总，分别检查核心代码行/分支阈值，任一低于 80% 返回非零。
- [ ] 首个失败测试验证 `/health/live`、`/health/ready` 区分进程存活与数据库/Redis 就绪；建立最小可启动服务和空白工作入口。
- [ ] 建立脱敏 fixtures、fake 提供商和 CI 网络隔离；生产环境拒绝 fake。

**验证：** `Service/.venv/bin/python -m pytest Service/tests/unit/test_health.py -q`；`pnpm typecheck`；`pnpm build`。预期最小测试与三个入口构建通过，生产配置不能启用 fake。上述命令由本包创建工具链后才可运行，本轮不执行。

**交付门槛：** 能从干净环境复现启动；所有外部待验证能力标记准确；不因没有真实企业授权而宣称 M2 已完成。

### T02. 身份、租户、组织与权限

**覆盖：** F01/F02/F03，F17/F19/F21 基础。**依赖：** T01。

**拟创建：** `Service/app/core/security.py`、`Service/app/core/context.py`、`Service/app/core/authorization.py`、`Service/app/modules/identity/api.py`、`Service/app/modules/tenants/service.py`、`Service/app/modules/organizations/service.py`、`Service/app/modules/permissions/service.py`、`Service/migrations/versions/0001_identity_tenancy.py`、`packages/features/src/identity/LoginView.vue`、`packages/features/src/administration/MembersView.vue`、`packages/features/src/administration/RolesView.vue`。

- [ ] 先覆盖两个租户、父子组织、低权限成员、已停用租户的允许/拒绝矩阵，再实现用户与成员关系、登录/退出/MFA/重置及会话吊销。
- [ ] 实现套餐功能初始权益、组织树、角色/菜单/动作权限；平台支持访问独立授权，业务消息不默认对平台管理员开放。
- [ ] 创建管理端和代理端权限导航、成员/角色/组织管理、品牌基础设置和登录/操作审计。

**测试文件：** `Service/tests/integration/test_tenant_isolation.py`、`Service/tests/unit/test_auth_lifecycle.py`、`Service/tests/integration/test_authorization.py`、`tests/e2e/auth-tenancy.spec.ts`。

**验证：** `Service/.venv/bin/python -m pytest Service/tests/unit/test_auth_lifecycle.py Service/tests/integration/test_tenant_isolation.py Service/tests/integration/test_authorization.py -q`；`pnpm exec playwright test tests/e2e/auth-tenancy.spec.ts`。预期 A 租户不能直接读取、修改、导出 B 租户对象，登出和角色撤销后旧会话无法继续使用。

### T03. 官方企业连接与状态同步

**覆盖：** F05/F19、F04 连接概览。**依赖：** T02 + M0 官方能力核实。

**拟创建：** `Service/app/integrations/providers/base.py`、`Service/app/integrations/providers/meta_cloud.py`、`Service/app/integrations/providers/fake.py`、`Service/app/modules/connections/service.py`、`Service/app/modules/connections/api.py`、`packages/features/src/connections/ConnectionsView.vue`、`packages/features/src/connections/ConnectionDetail.vue`。

- [ ] 根据核实的官方企业接入方式建立合同测试，明确 unsupported 能力；先测试未授权、已撤销、重复绑定和错误回调映射。
- [ ] 实现服务端授权核验、企业资源映射、凭据加密/轮换、连接详情/分配/禁用、健康检查和状态事件。
- [ ] 管理端和代理端分别展示可操作范围；公开 H5 无接入、配对或企业凭据操作入口。

**测试文件：** `Service/tests/contracts/test_meta_cloud.py`、`Service/tests/integration/test_connections.py`、`tests/e2e/connections.spec.ts`。

**验证：** `Service/.venv/bin/python -m pytest Service/tests/contracts/test_meta_cloud.py Service/tests/integration/test_connections.py -q`；真实授权测试企业完成接入和撤销，保存脱敏联调报告。无真实凭据时只可交付 mock 合同部分，不通过本包最终验收。

### T04. 消息、联系人同意与文件基础

**覆盖：** F06、F10/F20 核心、F04 实时业务数据。**依赖：** T03。

**拟创建：** `Service/app/modules/conversations/service.py`、`Service/app/modules/conversations/webhooks.py`、`Service/app/modules/contacts/consent_service.py`、`Service/app/modules/files/service.py`、`Service/app/core/outbox.py`、`Service/app/workers/messages.py`、`packages/features/src/conversations/InboxView.vue`、`packages/features/src/conversations/MessageComposer.vue`。

- [ ] 先测试重复/乱序回调、错误签名、未授权联系人发送、过期媒体 URL、发送响应丢失和跨租户对话读取。
- [ ] 实现联系人同意/退订记录、私有媒体、文本/允许媒体收发、回执、历史游标、归档/关注/已读和未读。
- [ ] 实现 Outbox、worker、经鉴权 WebSocket；三个账号/聊天/消息栏由真实 API 驱动。

**测试文件：** `Service/tests/integration/test_message_pipeline.py`、`Service/tests/integration/test_consent.py`、`Service/tests/integration/test_private_media.py`、`tests/e2e/inbox.spec.ts`。

**验证：** `Service/.venv/bin/python -m pytest Service/tests/integration/test_message_pipeline.py Service/tests/integration/test_consent.py Service/tests/integration/test_private_media.py -q`；`pnpm exec playwright test tests/e2e/inbox.spec.ts`。同一回调重放 10 次只产生一条消息；真实白名单联系人发送/接收及支持的回执通过。

### T05. 开发者 API、调用日志与配额

**覆盖：** F08、F17 配额。**依赖：** T04。

**拟创建：** `Service/app/modules/developer_api/keys.py`、`Service/app/modules/developer_api/middleware.py`、`Service/app/modules/usage/quota_service.py`、`packages/api-client/src/index.ts`、`packages/features/src/developer/ApiUsageView.vue`、`packages/features/src/developer/ApiSandboxView.vue`、`docs/api/overview.md`。

- [ ] 先测试密钥过期/吊销/scope 越权、幂等 key 冲突、同租户并发额度预留和只展示一次的密钥行为。
- [ ] 实现生成/轮换/撤销、使用统计、错误脱敏、官方合同映射、沙箱测试与资源清理；从 OpenAPI 生成 TS 客户端。
- [ ] 提供安全 Demo/SDK，不在前端包或公开模板中嵌入长期密钥；测试按钮只允许平台固定的沙箱步骤。

**测试文件：** `Service/tests/integration/test_api_keys.py`、`Service/tests/integration/test_quota_concurrency.py`、`tests/e2e/developer-api.spec.ts`。

**验证：** `Service/.venv/bin/python -m pytest Service/tests/integration/test_api_keys.py Service/tests/integration/test_quota_concurrency.py -q`；`pnpm exec playwright test tests/e2e/developer-api.spec.ts`。额度为 10 时并发 100 次申请最多成功 10 次，失败请求不制造额外费用。

### T06. 客服工作流、话术、翻译与关键字

**覆盖：** F07/F09。**依赖：** T04。本包以客服后端合同、管理端和模拟访客测试完成验收；网站访客客户端及双端联调属于 T09，不构成 T06 的前置依赖。

**拟创建：** `Service/app/modules/customer_service/service.py`、`Service/app/modules/customer_service/quick_replies.py`、`Service/app/modules/translation/service.py`、`Service/app/modules/keywords/service.py`、`packages/features/src/customer-service/ServiceInboxView.vue`、`packages/features/src/keywords/KeywordRulesView.vue`。

- [ ] 先测试两客服并发接手、话术越权、翻译超时、规则停用、相同消息重复命中与历史补扫边界。
- [ ] 实现分配/接手/转交/关闭、快捷回复 CRUD、可选正规翻译供应商、人工确认译文、关键字精确/包含匹配及补扫任务。
- [ ] 翻译/关键字不引入无人审批 AI 自动发送；前端区分网站客服和 WhatsApp 通道。

**测试文件：** `Service/tests/integration/test_customer_service.py`、`Service/tests/unit/test_keyword_matching.py`、`Service/tests/unit/test_translation_failure.py`、`tests/e2e/customer-service.spec.ts`。

**验证：** `Service/.venv/bin/python -m pytest Service/tests/integration/test_customer_service.py Service/tests/unit/test_keyword_matching.py Service/tests/unit/test_translation_failure.py -q`。客服抢占只有一个成功，翻译失败不覆盖原文，禁用规则后新消息不再命中。

### T07. 联系人导入与合规营销

**覆盖：** F10/F11。**依赖：** T04/T05。

**拟创建：** `Service/app/modules/contacts/import_service.py`、`Service/app/modules/campaigns/service.py`、`Service/app/modules/campaigns/policy.py`、`Service/app/workers/campaigns.py`、`packages/features/src/contacts/ContactImportView.vue`、`packages/features/src/campaigns/CampaignEditor.vue`、`packages/features/src/campaigns/CampaignReport.vue`。

- [ ] 先测试重复号码、Excel 科学计数/前导加号、缺区号、公式注入、超大文件、无同意、退订、变量缺失和模板未审批。
- [ ] 实现 CSV/XLSX 导入预览/确认/错误下载、受众快照、内容/媒体/变量预览、发送计划、取消/暂停、额度预留和报告。
- [ ] 对运行中退订、worker 重启、上游限流、请求结果不确定逐一演练，不做“自动换号/防封”。

**测试文件：** `Service/tests/unit/test_contact_import.py`、`Service/tests/integration/test_campaign_lifecycle.py`、`Service/tests/integration/test_campaign_recovery.py`、`tests/e2e/campaigns.spec.ts`。

**验证：** `Service/.venv/bin/python -m pytest Service/tests/unit/test_contact_import.py Service/tests/integration/test_campaign_lifecycle.py Service/tests/integration/test_campaign_recovery.py -q`；`pnpm exec playwright test tests/e2e/campaigns.spec.ts`。退订后下一次发送被拒绝，暂停不再领取新任务，恢复任务不重复发送已确认消息。

### T08. 模板目录、审核、安装与发布

**覆盖：** F12/F13。**依赖：** T02/T04 文件能力。

**拟创建：** `packages/contracts/src/page-template.schema.json`、`Service/app/modules/templates/package_validator.py`、`Service/app/modules/templates/service.py`、`Service/app/modules/publications/service.py`、`packages/features/src/templates/TemplateMarketView.vue`、`packages/features/src/templates/PageConfigView.vue`、`packages/features/src/templates/TemplatePreview.vue`。

- [ ] 先测试压缩包路径穿越/炸弹、不可信 HTML/JS、错误 manifest、失效素材、未审核发布和跨租户预览。
- [ ] V1 模板包仅允许版本化 JSON 内容/配置和静态素材，布局来自审核过的代码注册表；不加载任意远程脚本或运行包内安装命令。
- [ ] 实现目录/搜索/安装/版本固定、配置、预览、原子发布/停用/回滚、访问链接和分享二维码；预览与正式数据分离。

**测试文件：** `Service/tests/unit/test_template_package.py`、`Service/tests/integration/test_publications.py`、`tests/e2e/template-publishing.spec.ts`。

**验证：** `Service/.venv/bin/python -m pytest Service/tests/unit/test_template_package.py Service/tests/integration/test_publications.py -q`；`pnpm exec playwright test tests/e2e/template-publishing.spec.ts`。恶意包零落地执行，启用/回滚结果与发布快照一致，停用后的公开访问返回明确不可用状态。

### T09. H5/PC 页面与访客客服

**覆盖：** F14、F07 公开客户端。**依赖：** T06/T08。

**拟创建：** `vue/moban/vuedemo/src/router/index.ts`、`vue/moban/vuedemo/src/views/PublishedPage.vue`、`vue/moban/vuedemo/src/templates/BrandHelp.vue`、`vue/moban/vuedemo/src/templates/ContentFeed.vue`、`vue/moban/vuedemo/src/templates/MediaGallery.vue`、`vue/moban/vuedemo/src/components/ConsentSettings.vue`、`vue/moban/vuedemo/src/components/CustomerChat.vue`、`Service/app/modules/visitors/public_api.py`。

- [ ] 先测试未发布/已停用/其他租户 slug、拒绝分析仍能浏览咨询、过期访客 token、手机弹窗与客服按钮遮挡。
- [ ] 实现浅/深品牌帮助、服务联系、信息流、瀑布流，语言、内容/媒体、隐私/反馈以及实际双向网站客服。
- [ ] 根据 D08 决策实现或正式排除本站账号/点赞/评论；启用时增加内容审核、反滥用和隐私删除测试，不接 WhatsApp 配对登录。

**测试文件：** `Service/tests/integration/test_public_pages.py`、`Service/tests/integration/test_visitor_chat.py`、`tests/e2e/h5-templates.spec.ts`、`tests/e2e/visitor-chat.spec.ts`。

**验证：** `pnpm exec playwright test tests/e2e/h5-templates.spec.ts tests/e2e/visitor-chat.spec.ts`。五种目标视口均无遮挡/横向页面溢出，客服消息真实往返，公开包扫描不包含密钥或关联设备入口。

### T10. 访客监控、分析和导出

**覆盖：** F04/F15/F16。**依赖：** T05/T07/T09。

**拟创建：** `Service/app/modules/visitors/presence.py`、`Service/app/modules/analytics/metrics.py`、`Service/app/modules/analytics/aggregations.py`、`Service/app/modules/analytics/exports.py`、`Service/app/workers/analytics.py`、`packages/features/src/analytics/OverviewView.vue`、`packages/features/src/analytics/VisitorMonitorView.vue`、`packages/features/src/analytics/PivotView.vue`。

- [ ] 先用固定事件验证 PV/UV、时区边界、零分母、多标签在线去重、过期心跳、重复事件、拒绝同意和跨租户导出。
- [ ] 实现概览、排行、趋势、访客明细、必要设备信息、可选粗粒度地图、透视/导出和活动任务时间线。
- [ ] 关键业务指标可追溯明细；大查询和导出异步；清空/删除遵循保留与审计规则。

**测试文件：** `Service/tests/unit/test_metrics.py`、`Service/tests/integration/test_presence.py`、`Service/tests/integration/test_analytics_scope.py`、`tests/e2e/analytics.spec.ts`。

**验证：** `Service/.venv/bin/python -m pytest Service/tests/unit/test_metrics.py Service/tests/integration/test_presence.py Service/tests/integration/test_analytics_scope.py -q`；`pnpm exec playwright test tests/e2e/analytics.spec.ts`。固定数据集聚合值精确匹配，多标签只计一位在线访客，超过 60 秒无心跳变离线。

### T11. 套餐、使用账单与费用报表

**覆盖：** F17。**依赖：** T02/T05/T07。

**拟创建：** `Service/app/modules/plans/service.py`、`Service/app/modules/usage/ledger.py`、`Service/app/modules/usage/billing.py`、`packages/features/src/billing/PlansView.vue`、`packages/features/src/billing/UsageView.vue`、`packages/features/src/billing/StatementsView.vue`。

- [ ] 先测试到期/续期、降级超额、价格版本切换、币种混算拒绝、重复计费事件、退款式调整和周期边界。
- [ ] 实现套餐权益/菜单树、订阅期、用量查询、平台费用估算、不可变流水、账单和导出；已消费记录不因改价回写。
- [ ] 明确无在线充值、分销佣金或真实支付；降级不足不删除已有数据，按明确规则限制新增。

**测试文件：** `Service/tests/integration/test_subscriptions.py`、`Service/tests/unit/test_usage_billing.py`、`tests/e2e/billing.spec.ts`。

**验证：** `Service/.venv/bin/python -m pytest Service/tests/integration/test_subscriptions.py Service/tests/unit/test_usage_billing.py -q`；`pnpm exec playwright test tests/e2e/billing.spec.ts`。同一使用事件重放账单不变，金额使用整数最小货币单位或定点数计算，不使用浮点金额。

### T12. 系统配置、文件与条件服务

**覆盖：** F01 扩展、F18/F19/F20、F21 管理界面。**依赖：** T02/T04；邮件/短信/出口/外部身份依赖 D07。

**拟创建：** `Service/app/modules/settings/service.py`、`Service/app/modules/files/retention.py`、`Service/app/modules/egress/service.py`、`Service/app/integrations/notifications/base.py`、`packages/features/src/settings/SystemSettingsView.vue`、`packages/features/src/files/FilesView.vue`、`packages/features/src/operations/JobsView.vue`、`packages/features/src/egress/EgressView.vue`。

- [ ] 先测试密钥不回显、非法 URL/SSRF、配置失败回滚、文件越权、邮件/短信超时、通知重试、日志脱敏和权限变化。
- [ ] 实现系统品牌/安全/邮件/短信/存储/翻译配置、字典、公告、文件引用/保留、审计查询、任务管理。
- [ ] 条件通过后接入正规短信/邮箱/OAuth 或受控企业网络出口；Rola 不因 README 提到就默认启用，未接入项界面明确不可用。

**测试文件：** `Service/tests/integration/test_settings_security.py`、`Service/tests/unit/test_egress_policy.py`、`Service/tests/integration/test_files_retention.py`、`tests/e2e/system-settings.spec.ts`。

**验证：** `Service/.venv/bin/python -m pytest Service/tests/integration/test_settings_security.py Service/tests/unit/test_egress_policy.py Service/tests/integration/test_files_retention.py -q`。公网输入不能访问云元数据/内网；明确批准的固定服务网段采用独立允许清单，不接受任意用户地址。

### T13. 条件模块：演示商店与沙箱收银台

**覆盖：** F22。**依赖：** T09 + D06 明确选择沙箱展示范围。

**拟创建：** `Service/app/modules/demo_commerce/service.py`、`Service/app/modules/demo_commerce/payments.py`、`vue/moban/vuedemo/src/views/demo/ProductView.vue`、`vue/moban/vuedemo/src/views/demo/OrderView.vue`、`vue/moban/vuedemo/src/views/demo/CheckoutView.vue`、`packages/features/src/demo-commerce/DemoProductsView.vue`。

- [ ] 先测试负数量、客户端改价、重复创建、越权订单、过期付款、重复/伪造事件和倒计时刷新。
- [ ] 实现商品配置、PC/手机详情、订单确认、服务器有效期、模拟方式选择、成功/失败/取消/过期状态及客服入口。
- [ ] 所有页面显式为沙箱，不收真实款、不采集真实银行卡、不冒用商户品牌；真实网关另立规格。

**测试文件：** `Service/tests/integration/test_demo_orders.py`、`tests/e2e/demo-checkout.spec.ts`。

**验证：** `Service/.venv/bin/python -m pytest Service/tests/integration/test_demo_orders.py -q`；`pnpm exec playwright test tests/e2e/demo-checkout.spec.ts`。金额由服务端决定，重放只处理一次，过期订单不能继续成功支付。

### T14. 部署、监控与恢复演练

**覆盖：** F21；所有模块上线条件。**依赖：** T01 基础可提前开展，完整演练依赖 T02-T12。

**拟创建：** `infra/compose.yaml`、`infra/nginx/admin.conf`、`infra/nginx/public.conf`、`infra/monitoring/alerts.yaml`、`docs/runbooks/deployment.md`、`docs/runbooks/backup-restore.md`、`docs/runbooks/incident-response.md`、`tests/load/core-workflows.js`。

- [ ] 建立 readiness/liveness、TLS、秘密注入、结构化日志、trace_id、队列延迟、失败/回调/配额/存储告警。
- [ ] 完成干净环境部署、迁移、灰度/回滚、worker 优雅退出、数据库和媒体备份及恢复演练。
- [ ] 用 fake 上游压测系统自身；真实上游只在授权额度内做联调，报告区分两者。

**验证：** `docker compose -f infra/compose.yaml config --quiet`；`k6 run tests/load/core-workflows.js`；独立恢复环境执行备份恢复手册并核对行数/媒体 checksum/权限。预期无公开数据库/Redis 端口、无明文秘密、压测和恢复达到第 12/13 节经批准目标。

### T15. 集成验收、资料交付与发布

**覆盖：** F01-F22 中全部获批项。**依赖：** 相应工作包完成，条件项已有纳入/排除记录。

**拟创建/更新：** `tests/e2e/full-journey.spec.ts`、`docs/acceptance/v1-matrix.md`、`docs/acceptance/provider-report.md`、`docs/acceptance/security-report.md`、`docs/runbooks/operator-guide.md`、`docs/PROJECT-STRUCTURE.md`、`docs/WORK-LOG.md`、`README.md`、`README.en.md`。两份 README 在此阶段重写为同一真实工程的双语说明；本轮不修改。

- [ ] 按 F 编号逐项填写已实现路径、测试、截图、真实服务商结果和残余风险，不以“页面已做”代替验收。
- [ ] 执行跨租户安全、生产配置、隐私删除、恢复、桌面/手机和全流程回归；必须关闭严重及高危缺陷。
- [ ] 交付源码/锁文件/迁移/种子数据/测试/部署配置/操作手册/故障手册/版本说明，核对版权与第三方依赖许可。
- [ ] 获得验收确认后发布；只提交当前任务明确文件，不自动 push、合并或部署到用户未指定的生产服务器。

**验证：** 执行第 12.3 节完整验证命令和第 13 节恢复门槛；预期全部获批功能可从新环境复现，fake 与真实上游验证记录明确分开。

### 11.2 人力与周期粗估

假设 2 名后端 + 2 名前端 + 1 名测试，产品/设计/运维兼职支持；采用路线 A；不含被排除能力、其他社交渠道、生成式 AI 自动客服或真实支付。以下是粗估，不是交付承诺。

| 阶段 | 工作包 | 估计工程人日 | 阶段出口 |
| --- | --- | ---: | --- |
| M0 | T01 | 5-8 | 范围/技术/上游合同、工程骨架 |
| M1 | T02 | 12-18 | 可验证的身份和租户隔离 |
| M2 | T03-T05 | 25-40 | 一个真实企业号、收发、API、配额闭环 |
| M3 | T06-T07 | 20-32 | 客服、关键字、翻译、营销任务 |
| M4 | T08-T10 | 25-40 | 模板发布、H5、网站客服、访客统计 |
| M5 | T11-T13 | 18-30 | 套餐/费用、设置、获批条件模块 |
| M6 | T14-T15 | 15-25 | 部署、恢复、安全和最终验收 |
| 总计 | T01-T15 | 120-193 | 不包含审批等待与额外范围 |

考虑交叉联调、测试修复、依赖等待和缓冲，建议以 **12-18 个自然周**作为该团队规模的初始预算窗口；第一条核心闭环目标约 4-6 周。单人串行完成通常需要约 7-11 个月，取决于外部集成与验收深度，不能照搬团队并行周期。

可缩减范围：先只支持一种官方企业提供商、一个简洁公开模板、基础图表和人工客服，将条件互动/网络出口/沙箱商店从当前发布移至后续已记录版本。不得以缩工期为由取消租户隔离、同意检查、消息幂等、密钥保护或恢复测试。

## 12. 测试与验收策略

### 12.1 分层测试

| 层级 | 范围 | 要求 |
| --- | --- | --- |
| 单元 | 权限判定、号码/文件解析、模板 schema、关键字、状态机、金额和指标 | 公共函数、边界和错误条件覆盖；核心代码行/分支均至少 80%，例外逐项说明 |
| 数据库集成 | 真实 MySQL 的事务、唯一约束、租户过滤、配额竞争、迁移、Outbox | 不仅在 SQLite 上测试；并发测试必须真实并发，不是循环串行 |
| 外部合同 | 消息供应商、翻译、邮件/短信、对象存储 | mock 外部依赖与固定脱敏 fixtures；另做真实授权环境联调，不混合结果 |
| 前端单元 | 表单、分页、权限状态、API 错误、消息列表、模板预览 | Vitest + Vue Test Utils；状态变更不依赖真实网络 |
| 端到端 | 三入口的真实 API 工作流、权限、公开客服、发布、营销、账单 | Playwright；覆盖五种目标视口，关键场景留截图/trace |
| 安全 | 越权、CSRF、XSS、SSRF、上传、重放、配额绕过、日志泄露 | 高危写操作、私有媒体、WebSocket、导出和异步任务都测 |
| 性能 / 故障 | Webhook 突发、队列积压、重启、DB/Redis 中断、慢供应商 | k6 + 故障演练；只对已授权环境执行 |
| 部署恢复 | 新环境、迁移、回滚、备份恢复、到期清理 | 有可复现运行记录，而不是只有命令文本 |

覆盖率不能被生成客户端、空文件或无风险样板稀释；核心服务单独配置阈值。新功能必须同时有允许和拒绝路径。集成/e2e 通过不免除公共函数单元测试，反之亦然。

### 12.2 必测验收清单

1. 租户 A 无法以 API、ID 猜测、筛选、统计、导出、文件 URL、WebSocket 或队列参数接触租户 B 的数据。
2. 代理父子层级不可成环；父代理不能仅凭层级读取下级私信；授权变更后已打开页面和连接及时失效。
3. 企业账号的官方接入、读取必要资源、收发白名单消息及撤销授权均有真实联调证据。
4. 同一 Webhook 重放 10 次只写入一次业务事件；晚到的 delivered 不让 read 状态倒退。
5. 发送响应丢失进入 unknown 核对流程，不自动多次发送同一营销消息。
6. 活动开始后客户退订、租户到期、权限撤销和活动暂停均在下一次发送前生效。
7. 10 个剩余额度面对 100 个并发申请最多成功 10 次；账单事件重放不重复扣费。
8. 恶意 XLSX/CSV、超大文件、路径穿越和不可信模板内容被拒绝；导出防公式注入。
9. 模板安装、配置、无副作用预览、发布、手机访问、停用、回滚形成完整闭环。
10. 访客拒绝分析后仍可咨询；不采集验证码、输入内容、完整 Cookie 或未经同意的持久指纹。
11. 两位客服同时接手只有一位成功；网站客服与 WhatsApp 对话不会混发。
12. UV 不用日 UV 简单相加；多标签访客在线去重，心跳超时正确离线，未知设备数据不伪造。
13. 翻译、供应商、Redis、对象存储故障有可见降级与恢复；业务事实不因进程重启丢失。
14. 条件沙箱商店通过改价、越权、过期、重复回调测试；不会产生真实收费。
15. 新环境部署和备份恢复可以复现；三应用构建成功；五视口无不合理重叠/溢出；全部获批 F 编号完成证据登记。

### 12.3 拟建立的验证命令

本节是 T01/T14 应创建的工具链合同，**当前不能运行，也没有声称已通过这些测试**。

T01 约定根工作区脚本：`lint` 检查所有手写前端代码，`typecheck` 检查所有 Vue/TS，`test:unit` 运行全部 Vitest 工作区，`build` 构建 Admin/Daili/H5 和所需共享包。T01 同时配置根 Playwright 项目和后端测试发现路径，使以下命令在项目根执行。Vitest 生成根目录 `coverage/frontend/coverage-summary.json`，后端生成 `coverage/backend.json`；覆盖率门禁分别检查行和分支，不仅检查合并百分比。

```bash
Service/.venv/bin/python -m pytest Service/tests --cov=Service/app --cov-branch --cov-fail-under=80 --cov-report=json:coverage/backend.json
pnpm lint
pnpm typecheck
pnpm test:unit -- --coverage
node scripts/check_coverage.mjs
pnpm build
pnpm exec playwright test
docker compose -f infra/compose.yaml config --quiet
k6 run tests/load/core-workflows.js
```

预期：命令退出码均为 0；核心覆盖率达到门槛；三个应用全部构建；端到端无意外跳过项；假服务环境和真实供应商测试结果分别记录。自动化测试中的凭据只来自专用测试秘密，不能使用截图或个人生产账号。

### 12.4 性能目标草案

资料没有吞吐、租户数和服务器预算，不能据“高并发”文案作承诺。以下为容量验证的初始假设，M0/D05 可调整：

| 项目 | 初始验收假设 / 目标 |
| --- | --- |
| 环境 | 应用+worker：8 vCPU / 16GB；MySQL：4 vCPU / 8GB；Redis 和存储单独计量；仅为压测基线 |
| 数据集 | 100 个测试租户、1,000 个模拟企业连接、100,000 联系人、1,000,000 消息 |
| 并发 | 100 个管理用户、1,000 个网站访客连接，持续 30 分钟 |
| 普通 API | 不含上传/导出/外部供应商等待时，50 RPS 下 p95 不超过 500ms；无权限泄露、无 5xx 持续增长 |
| Webhook | fake 合法事件 100 次/秒，耐久化应答 p95 不超过 300ms；停机重启不丢已确认持久化事件 |
| 实时通知 | 从业务事务提交到已在线客户端显示，p95 不超过 2 秒；断线后可补拉 |
| 公开 H5 | 390×844、受控移动网络测试下 LCP 不超过 2.5 秒、CLS 不超过 0.1；素材大小预算随模板规格固定 |
| 可用性 | 初期建议目标 99.5%/月；生产环境上线后监测，不能用单次测试证明月可用率 |

外部发送吞吐、封禁风险、消息费用、历史可读范围和实际投递时延由官方服务能力与政策限制，不纳入本平台“无限发送”或“零封号”的承诺。

## 13. 安全、隐私与上线运维

### 13.1 上线前安全要求

- 企业凭据、翻译/邮件密钥加密保存；生产密钥管理与应用数据库分离；管理 API 只回传配置是否存在和脱敏标识。
- 密码强散列，管理员 MFA，登录限流，重置令牌短时且单次；移除演示账号/默认密码；支持访问需授权和完整审计。
- 对公开页面、下载、管理域配置 CSP、CORS、CSRF、Cookie 安全和速率限制；任意模板内容不与管理应用同源执行。
- Webhook 按官方合同验签，使用原始请求体，持久去重；秘密轮换和撤销有运行手册。
- 用户输入 URL 不能访问 loopback、私网、云元数据或重定向后的危险目标；官方/自管固定内网服务通过运维批准的精确允许清单配置，不允许普通租户随意扩大。
- 上传文件限大小、数量、MIME 和扫描状态；媒体/导出采用短时签名访问；导出动作、条件和接收主体可审计。
- 日志默认不包含消息正文、完整手机号、访问令牌、授权码、Cookie 或未经筛选的上游响应；界面错误仅显示可公开信息和 trace_id。
- 访客统计最小化：必要数据以外需明确同意；默认不采电池、精确定位、键盘输入、屏幕录制和持久设备指纹；IP 地区只是近似，不显示成精确位置。
- 同意事件保留用途/版本/来源；退订无需登录管理端；提供联系数据导出、删除和撤回流程。部署地区适用规则由法务/业务负责人确认。
- 不因 WhatsApp 原生传输加密而宣称后台存储也端到端加密；企业平台可读取哪些消息必须如实告知。
- 依赖安全和许可审查、素材版权审查、危险模板内容审查在发布前完成。不得从旧资料品牌水印推导拥有商用许可。

### 13.2 环境与部署

开发、测试、预生产、生产四套配置分离，数据与凭据不得混用。Docker Compose 至少包含 API、worker、单实例调度器、MySQL、Redis、Nginx，按需对象存储/扫描组件。生产对公网仅暴露 HTTPS 与必要官方回调，数据库/Redis 不公开端口。

建议本地端口：API 8100、Admin 5173、Daili 5174、H5 5175；实际启动前检查端口占用并选空闲端口。它们是建议，不是本轮已经运行的地址。

初始化使用明确的管理员邀请/一次性初始化流程；数据库 migration 自动检查但破坏性变更需批准。发布流程：备份 -> 兼容性迁移 -> 部署 API/worker -> 发布三前端 -> smoke test -> 观察错误/队列 -> 放量。采用兼容的 expand/contract 迁移，不假设退回旧镜像就能撤销破坏性数据库变化。

### 13.3 备份、恢复与告警

| 项目 | 建议目标 / 方式 |
| --- | --- |
| 数据库 | 每日全量 + 连续或至多 15 分钟间隔的 binlog 归档；加密、异机保存 |
| 对象存储 | 版本化、删除保护、与数据库文件引用协调备份；权限和密钥配置有安全备份 |
| RPO | 目标不超过 15 分钟，依赖已启用并验证的增量归档；仅每日备份不能宣称达到此值 |
| RTO | 目标不超过 4 小时；根据真实数据规模在独立环境演练 |
| 恢复验证 | 行数/关键业务记录、租户权限、媒体 checksum、账单、任务状态一致；不自动重放未知的外部发送 |
| 告警 | 5xx、回调验签异常、队列年龄、死信、供应商健康、配额异常、磁盘、备份失败和过期证书 |

数据库与媒体恢复必须配套；恢复后对账 Outbox/发送状态，不能把所有“未完成”任务无条件重新发给客户。恢复演练记录数据范围、开始/结束、错误和处理方式。

## 14. 风险与依赖清单

| 风险 | 影响 | 应对 / 负责人角色 |
| --- | --- | --- |
| 两组资料历史关系未确认，且描述不同实现 | 范围、技术、账号概念和估算失真 | M0 产品负责人签认范围和技术 ADR，不把来源差异当独立产品事实 |
| 原图存在盗号/仿冒流程 | 安全、法律和信任风险 | 明确排除；企业官方接入与公开访客彻底分离 |
| 官方企业服务未开通或能力不足 | 核心功能不能真实联调 | 先做能力核查；企业提供合法测试账号与审批；不以 fake 冒充真实完成 |
| 资料称“API”但并非官方 API | 群组、状态、历史、配对行为无法等价 | capabilities 标记；拒绝假能力；逐项变更验收范围 |
| 租户/代理/账号归属设计错误 | 越权和泄露 | 多租户默认安全测试、资源授权和事件/队列隔离 |
| 消息队列重复/网络不确定 | 重复消息和重复费用 | Outbox/Inbox、幂等、未知状态对账、原子配额 |
| 公众号码批量导入/营销滥用 | 骚扰和隐私侵犯 | 必须同意证据、退订、额度、审核和审计；不做号码生成/注册枚举 |
| 模板上传与访客数据 | XSS、恶意脚本、过度追踪 | schema 化模板、域隔离、扫描、最小化和可撤回同意 |
| 计费与真实支付边界不清 | 财务错误、额外开发范围 | 首先平台用量和账单；支付/分润另立规格 |
| 仅有截图，无原始素材/协议 | 外观和行为无法准确复刻 | 保留证据等级；取得授权素材；具体未知项通过产品确认解决 |
| 当前不是独立 Git 仓库 | 误提交用户主目录其他项目 | 先批准隔离仓库位置；本轮不操作父级索引 |
| 人员、预算、部署地区未知 | 工期和合规目标不可靠 | 粗估标注假设；M0 更新人员/容量/地区/数据保留决策 |

## 15. 需要确认的决策

下列是明确的决策事项，不是空白占位。V1 已给默认建议，只有影响当前工作包的事项必须在其开工前确认；不要求一次性回答所有问题。

| 编号 | 决策 | 当前建议 | 最迟确认 |
| --- | --- | --- | --- |
| D01 | 最终产品边界 | 两套资料的合法业务功能并集；全部危险流程排除；其他平台/AI/真支付独立立项 | M0 前 |
| D02 | 技术路线 | FastAPI + Vue/NaiveUI + MySQL + Redis，三个前端一套后端 | M0 前 |
| D03 | 企业提供商与授权资源 | 官方 WhatsApp 企业渠道；提供企业主体、测试号码、回调域名和授权联系人；不接原盗号链路 | T03 前 |
| D04 | 租户与代理模式 | 企业为租户，内部代理为组织树；父代理不默认读下级私信；独立企业代理分租户 | T02 前 |
| D05 | 团队、部署区域、容量与保留期 | 采用第 11/12 节粗估与第 8 节保留建议；按真实预算和地区政策修订 | M0 / T14 前 |
| D06 | 收银台是否需要 | 首版只含明确标识的演示沙箱；若要真实收款，补商户/退款/履约规格和预算 | T13 前 |
| D07 | 外部可选服务 | 邮件优先；短信/OAuth/翻译供应商/网络出口按合同和成本启用；Rola 不默认集成 | T06/T12 前 |
| D08 | 模板与内容互动 | 品牌帮助浅/深、服务联系、信息流、瀑布流；若需点赞/评论，采用本站身份与审核流程 | T08/T09 前 |
| D09 | 费用计算规则 | 套餐权益 + 平台用量流水 + 费用估算/账单；无自动佣金、钱包和真实收款 | T11 前 |
| D10 | 项目仓库与品牌素材 | 使用本产品专用仓库；确认正式品牌、域名、Logo、图片/视频授权，不提交父级主目录仓库 | T01 / T09 前 |

建议首先审阅 D01/D02/D04，这三项决定整个工程模型。其余外部条件可以按阶段收集，但真实企业接入不能在缺少授权资源时通过验收。

## 16. 完成定义与下一步

### 16.1 产品完成定义

某个功能完成必须同时满足：可见入口和完整状态 -> 真实业务 API -> 数据持久化 -> 权限/租户隔离 -> 异常/重试 -> 自动化测试 -> 操作/运行文档 -> 验收证据。涉及外部供应商时再增加真实授权联调。只有页面、静态数字、fake 响应或按钮提示不算完成。

完整业务版完成必须满足 F01-F22 中所有获批项的交付矩阵，条件项必须有明确纳入/延期/排除记录。多平台、AI、真实支付不因出现在菜单中就算已实现；也不能未经书面调整，声称删掉条件模块后完成了原有全部范围。

### 16.2 下一步交付

1. 用户审阅本稿与逐图附录，确认 D01/D02/D04，修订为 V1.1 冻结范围。
2. 输出身份/租户、消息/企业接入、模板/访客、营销、计量/运维五个子系统规格及各自 API/数据合同。
3. 为 T01/T02 编写小粒度可执行 TDD 计划；每项含实际测试代码、明确失败原因、精确文件、实现步骤、运行命令和提交范围。
4. 在获批的产品独立仓库中增量开发，逐包验收；前端开始可运行后提供真实本地访问地址。

### 16.3 本轮文档核验

已检查全部 66 张图片在附录中各有唯一记录、70 个本地链接存在、22 个功能编号/15 个工作包/10 项决策无重复或缺号，且文档无未闭合代码块、尾随空白和未填写标记。由于本轮没有代码与测试工具链，没有运行产品单元测试、构建、端到端测试或真实提供商联调；这些是后续阶段的验收事项。

本轮止于第一版方案与资料审阅，不启动服务、不安装任何供应商组件、不开发原图危险流程，也不作“产品功能已经完成”的声明。
