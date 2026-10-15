# 前端改造与下一步计划复查

日期：2026-10-14。范围：当前未提交 admin 改造、API client、开发代理与身份守卫。结论：先整改当前实现，再推进认证闭环；不能称已采用 vue-pure-admin 或已完成浏览器登录验收。

## 已确认发现

1. P1 开发/测试 Origin 信任边界：identity/api.py same_origin 在非 production 信任任意 x-wa-origin-host。构造 Host=127.0.0.1:8100、Origin=http://attacker.invalid、x-wa-origin-host=attacker.invalid，development/test 均返回 True。生产不受本条件影响；CSRF token 检查仍存在。应移除任意头信任，核实 Vite 保留 Host、TLS 终止与受信代理方案并增加正负例。
2. P1 模板选择未落实：当前 admin 是自写 Element Plus 页面与 CSS；未发现 pure-admin 布局/路由/配置代码接入。用户指定模板与当前交付不一致。需使用指定模板的实际基础组件，记录来源版本及许可；不要同时再做自定义风格探索。
3. P2 会话与导航缺失：router 无守卫，API client 无 me/logout，未认证可访问控制台。后端授权仍有效，不等于 API 越权。先完成会话恢复、退出、401处理、服务端权限与可用路由映射。
4. P2 展示错误：普通演示账号无角色权限，控制台仍硬编码“管理员”、林经理、ACME、连接数与业务活动；多个业务路由均显示 DashboardView，按钮无实际动作。身份来自 SessionView，未实施业务用未启用/空状态，移除虚构统计。
5. P2 认证路径不全：MFA enrollment 只提示，无可操作绑定流程；重复登录未清 challengeId；MFA 回车仍提交密码登录表单；邀请 UI 仅支持新用户 new_password，未处理已有 user 的 current_password 分支。
6. P2 验收缺口：历史 HTTP 200 为 urllib 本地 HTTP 测试，无浏览器/Workspace HTTPS证据。代理自定义头只处理 host，scheme 仍严格比较，不能推定 HTTPS可用。既有测试主要是挂载和 mock 提交，缺路由保护、会话失效、logout/CSRF、MFA完整流程、已有账号接受邀请与浏览器布局检查。

## 调整后的顺序

1. 固化当前工作区差异，先修代理信任与开发进程启动配置。
2. 落实指定 pure-admin 模板基座，保留当前 monorepo 和真实业务 API。
3. 认证闭环：me、会话恢复、路由守卫、logout/CSRF、401、MFA验证与绑定、邀请新旧身份分支。
4. 服务端身份/权限导航，移除虚构数据及伪业务页面；首页仅使用已有契约，无统计接口时标未接入。
5. 浏览器验收：Workspace HTTPS登录、刷新、退出、错误密码、MFA/邀请失败、无权访问、窄屏样式；完成对应单测/集成/构建与文档同步后整理提交。
6. 对接已验收 T02 后端的成员、组织、角色与邀请页面，可在 DEC04 未定时推进。共享逻辑仅在两端确有复用后抽取。
7. T03 连接先确定 DEC04 并冻结相应合同和计划，再推进；后续按 T04 等既有依赖执行。

## 本轮验证

- identity API 单元测试：6 passed，2 条依赖弃用警告（--no-cov）。
- same_origin 构造请求实验：development/test 接受上述自定义头跨源请求。
- git diff --check：通过。
- 本轮未修改产品代码，未运行完整后端数据库门禁、前端构建或浏览器验收，未提交/推送。
