# 安装与验收记录

日期：2026-09-14。用户已明确复审通过并要求开始安装测试。

## 当前状态

安装及全局注册完成。Codex v0.153.4 实际启动界面显示 `5 hooks are new or changed`。未授予信任，未修改信任记录，未使用绕过信任参数。安装后事件回放通过；信任后由 Codex 自动执行的完整回合仍 not_run。

后续更新：用户已确认五个 Hook 的信任；本轮真实 Codex 回合验证上下文注入、自动 Stop 失败续跑与修复通过。完整结果与能力缺口见[胜任度实测](FITNESS.md)。下文保留初次安装记录。

## 安装位置

| 内容 | 路径 |
| --- | --- |
| 通用程序 | `/home/biaogeai002/.local/share/agent-quality/v1/src/` |
| 项目白名单 | `/home/biaogeai002/.local/share/agent-quality/projects.json` |
| 全局注册 | `/home/biaogeai002/.codex/hooks.json` |
| 运行状态 | `/home/biaogeai002/.local/state/agent-quality/` |
| 摘要及回放证据 | `/home/biaogeai002/.local/share/agent-quality/installation-receipt.json` |
| 临时演示项目 | `/tmp/agent-quality-live-k8TPHM` |

原 hooks.json 不存在，无旧注册被覆盖。安装代码逐文件 SHA-256 与复审版本一致。未主动修改 config.toml、Skills、产品源码或父 Git 元数据。白名单仅登记本产品与临时演示目录；演示结束后移除临时条目，不扩大到主目录。

## 已执行验证

- 重跑 31 项测试全部通过；行覆盖率 100%、分支 93.54%。
- 正式安装路径下回放 SessionStart/UserPromptSubmit，确认上下文和交接标记存在。
- 仅破坏临时 JSON：Stop 两次请求继续，第三次停止自动续跑；修复后重新通过。
- 回放压缩/恢复，确认交接保留；未登记目录返回空结果。
- 正式程序检查本产品配置 JSON 与追踪结构，两项通过，不代表产品验收。
- 实际启动 Codex 确认五个 Hook 已发现，选择不信任继续；演示目录信任提示被拒绝。
- 将 `/hooks` 作为 CLI 位置参数会被当作初始提示。该次短会话在读取 Skill 后已中断退出，不算 Hook 生效验收；应在交互输入框执行 `/hooks`。

## 剩余一步

在当前项目目录正常启动 `codex`，审阅启动提示中的五个 Hook 后确认信任；或进入交互界面再输入 `/hooks`。命令都应指向上面的固定安装目录。不要把 `/hooks` 附在 shell 启动命令后。

信任后重开会话，再完成宿主实际触发验收。临时演示目录没有产品数据，可用于真实失败/修复回合。工具建设在此收口，不增加新能力；本次安装不批准产品 DEC。
