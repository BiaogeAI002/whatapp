# API05/T03 本地浏览器人工验收

日期：2026-10-22。范围：F05 企业连接、Evolution 扫码接入、webhook、检查、撤销与归档。账号密码只保存在本次本地交付记录，不写入版本库。

## 环境

| 项 | 值 |
| --- | --- |
| 前端 | `http://127.0.0.1:5173` |
| 后端 | `http://127.0.0.1:8100` |
| 后端容器 | `wa-api-t03-test` |
| Worker | `wa-api-t03-worker-test` |
| 数据库 | `wa_t03_acceptance_test`（自动化测试使用另一 schema） |
| 租户代码 | `acme-t03` |
| 用户名 | `m-t03` |
| 权限 | `connections.read/create/update/revoke` |

账号无 MFA。F05 页面当前为 `adapter-ready`，完成本轮后才可转 `connected`。

## 步骤

| 编号 | 操作 | 预期 |
| --- | --- | --- |
| MAN01 | `/login` 使用租户账号登录 | 200，无 MFA，进入工作台 |
| MAN02 | `/provider-configs` 新增 Evolution 渠道 | 201，列表显示密钥已配置、能力未验证，页面不出现 apikey |
| MAN03 | `/connections` 新增连接并选择渠道 | 201，行状态为待扫码 |
| MAN04 | 点击“扫码接入” | 显示真实 Evolution 二维码，响应 `Cache-Control:no-store` |
| MAN05 | 手机 WhatsApp 扫描二维码 | Evolution 变为 open；连接页面显示已连接，轮询停止 |
| MAN06 | 断开/恢复一次上游连接或等待状态事件 | 页面状态与服务端事件一致，不显示假在线 |
| MAN07 | 点击“健康检查” | 返回 202 Job，常驻 worker 自动执行，Job succeeded |
| MAN08 | 在另一租户/无权限身份访问连接 ID | 404 或 403，不返回连接数据 |
| MAN09 | 点击“撤销” | 本地先 disabled；worker 调用 Evolution logout 后 revoked |
| MAN10 | 撤销后点击“归档” | 200 archived；迟到 close 事件不能回退终态 |

## 当前准备结果

- Chrome 页面已完成登录、创建渠道、创建连接并打开二维码。
- 数据库和 UI 均显示连接进入 `verifying`。
- 二维码捕获成功，等待用户手机扫码。
- 页面二维码每 30 秒自动刷新；连接 active 后应自动停止轮询。

验收证据：截图 `/tmp/t03-browser-connections.png`，二维码 `/tmp/t03-browser-qr.png`，结果 `/tmp/t03-browser-acceptance.json`。
