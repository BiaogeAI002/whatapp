# 前端完整占位实施计划

Goal：以当前 Element Plus 后台和 pure-admin 模板资产构建完整前端，完成后停在后端对接前。

用户 2026-10-14 授权：先铺齐所有应有前端功能，后端可先不实现，前端完整到剩后端调度/对接后停止。

Architecture：模块目录作为菜单、路由和功能映射的唯一来源。通用业务页共享列表/筛选/详情/编辑/状态组件；对话、活动编辑、品牌设置、公开页与沙箱订单使用专项页面。所有数据放内存演示仓储，接口边界可替换，不向未实施业务 API 发请求。

边界：覆盖 F01–F22 纳入和条件功能；危险排除项无入口。保留现有真实登录；新增独立前端演示入口，不将其作为真实身份或服务端授权。公开内容使用固定结构，不执行动态 HTML。

## 文件与任务

- [ ] `src/features/workspace/catalog.ts`：模块、页面字段、操作、角色可见性、F/API 映射。
- [ ] `src/features/workspace/demo.ts`：内存数据、搜索、创建、修改、状态与重置；无远程副作用。
- [ ] `tests/Workspace.test.ts`：F01–F22 覆盖、唯一地址、条件禁用、CRUD/筛选、路由专项视图映射。
- [ ] `src/app/layout/LayoutView.vue`：分组导航、搜索、标签页、角色视角、折叠、主题、退出演示。
- [ ] `src/features/workspace/views/ResourceView.vue`：不同模块字段表格、筛选、分页、详情、编辑、空/错误/加载/权限状态。
- [ ] `src/features/workspace/views/ConversationView.vue`：对话/网站客服、草稿、话术插入、本地发送、翻译待接入。
- [ ] `src/features/workspace/views/CampaignView.vue`：内容、模板、受众、变量、时间及本地预览验证。
- [ ] `src/features/workspace/views/SettingsView.vue`：品牌与分类设置候选、预览、待接入说明。
- [ ] `src/features/workspace/views/PublicView.vue`：帮助、服务、画廊、隐私及站内咨询演示。
- [ ] `src/features/workspace/views/CommerceView.vue`：虚构商品、数量、模拟订单及终态。
- [ ] 认证占位页：MFA绑定/验证码/重置，真实操作待接入，演示不接触真实凭据。
- [ ] pure-admin 来源资产、ReCol 组件与 MIT 声明；记录采用范围，不声称整仓上游迁移。
- [ ] admin lint/typecheck/test/build，浏览器遍历路由、搜索、新增、编辑、对话、活动、公开页、订单、窄屏。
- [ ] 编写前端功能覆盖与后端对接清单、私有静态预览；然后停止。

停止条件：所有纳入功能有页面或明确的子页面位置，条件入口说明依赖，页面状态和本地交互能检查，后端调度和真实副作用仍未实施。
