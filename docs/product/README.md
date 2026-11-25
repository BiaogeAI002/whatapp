# WhatsApp 运营与客服平台

状态更新：2026-11-24。T01/T02/T03 已验收；F01–F03、F05、F09 当前批准范围完成，F04/F06/F07/F08/F10/F11/F20/F21 已有真实切片，F12–F19/F22 的对应真实 API 页面尚未接入。F11.01-A 的 Campaign 草稿/预检、独立消息模板页、营销同意资格与 API11 并发边界，F21 Wave-2 的 Platform Job 命令、运行日志、在线成员和人工 unknown 补账，以及 F19.01-A 与 AUD-04 均已合并 `main`；F06.02B 在 `integration/f06.02b-merge` 完成本地集成，REV-051 二次复审 NEW-1 已修复、窄范围复审 PASS，`main` 合并待完成。REV-016–042 共 27 项已完成当前 GPT 技术补审，修复已合并并推送；无有效第二代理报告。功能域和生产门槛分别跟踪，详见[开发进度](../progress/whatapp-development-progress.md)与[审核登记](../delivery/REVIEW-APPROVAL-REGISTER.md)。

整体工作包仍有 6 个 in progress、6 个 planned；已完成 T01/T02/T03 不代表全产品交付。当前 `main` / `origin/main` 为 `777f631`，F06.02B 只存在于本地集成分支；剩余能力、外部验收和生产门槛见[整体进度](../progress/whatapp-development-progress.md)。

## 项目目的

根据现有产品截图和说明，梳理一套支持企业消息管理、客服、代理协作、模板发布、统计和套餐管理的候选产品规格。先确定所有功能及其边界，再编写代码。

目前有两组不同技术实现资料：

| 资料组 | 组成 | 能确认的事实 |
| --- | --- | --- |
| S1 | 根 `README.md`、`展示/后台`、`展示/代理商` | FastAPI / Vue / NaiveUI；会话、群发、模板、API、代理管理 |
| S2 | 根 `README.en.md`、`展示/admin`、`展示/uinapp前端` | Spring Boot / ContiNew / Arco；租户套餐、客服、访客、H5/PC 页面 |

这不能证明是两个独立产品，也不能证明是同一产品的新旧版本。英文文件不是中文文件的翻译。根目录 README 保留原文作为证据，其“功能完整”和安装命令不代表当前工程状态。

## 候选功能

平台/租户/代理入口、用户角色权限、企业自有 WhatsApp 官方接入、对话收发、联系人同意和退订、API 密钥/配额、关键字、话术/翻译、合规营销、页面模板/发布、网站客服、访客统计、套餐/费用、文件与配置、运行审计。演示商店、内容互动、受控网络出口为条件功能。

不开发账号窃取、仿冒官方安全验证、诱导关联设备、凭据克隆/恢复他人账号、随机号码枚举和风控绕过。合法替代流程与原图差异见 [PRD](PRD.md)。其他渠道、AI 自动客服和真实支付需独立补充规格。

## 当前交付

从[文档中心](../README.md)阅读；先看[功能清单](FEATURE-INVENTORY.md)、[PRD](PRD.md)和[决策](DECISIONS.md)，再看流程/数据/API。每项功能可以沿[追踪矩阵](../traceability.json)找到验收和任务。

## 开始开发的条件

先批准产品基线、租户模式和技术栈，再确认首个子系统的模型/API/状态/测试计划。已批准技术路线为 FastAPI + Vue/NaiveUI + MySQL 8；Spring Boot + Vue/Arco 只保留为原始资料对照，不并行实施。

当前实现和验收范围以 [TASKS](../delivery/TASKS.md)、[DECISIONS](DECISIONS.md) 和[工作记录](../WORK-LOG.md)为准，已包含 P/M/S 身份及后续获批业务切片。真实 MySQL 测试只允许使用隔离 `_test` schema；最新补审已记录 1305 项后端通过、独立 line/branch 门禁和合并后 67 项定向复验。尚未批准能力和生产部署仍依各自门槛推进。
