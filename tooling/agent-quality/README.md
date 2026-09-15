# Agent Quality V1

通用程序已安装并完成全局注册，等待用户在 Codex 确认信任。实际路径与验收结果见 [安装记录](INSTALLATION.md)。`agent-quality.json` 是本项目的数据配置；现有全局 Skills 不复制、不改写。

最新状态：五个 Hook 已由用户信任，真实宿主的上下文/失败续跑/修复通过已验证。仅能胜任当前文档辅助与内置结构检查，不能检测代码语法或业务语义漂移，见[胜任度实测](FITNESS.md)。

## 本版做什么

- `SessionStart` 和 `UserPromptSubmit` 加载配置列出的资料摘要、交接及相关 Skill 名称。它只是推荐，不证明模型已激活或遵守 Skill。
- `PostToolUse` 对明确监视范围做内容快照；`Stop` 再核对，故 shell/手动修改不依赖编辑事件解析。变更是目录内的观察，不冒称全部由本次 AI 完成。
- `Stop` 在有变化或没有基线时执行内置检查。失败返回 `decision: block` 请求继续；连续两次后停止自动续跑，保留失败状态。修复成功重置计数。
- `PreCompact` 保存机器快照；恢复不会覆盖原基线。交接文件由人或当前任务显式维护。
- 状态只保存文件名、摘要、检查状态、时间和结果，不保存提示词、工具参数或文档正文。不会读取会话 transcript。

## 不做什么

不执行项目配置中的任意命令；不运行产品构建或产品测试；不联网；不装包；不替你批准产品决策；不自动信任 Hook；不修改业务文件。通用 Skill 已存在，因此本版没有新建 Skill。

没有 `PreToolUse` 权限守卫，也不是安全沙箱。不会保证语义一致性、证明所有文档正确，或替代 CI。内置 `json-equal` 可比较两个 JSON 契约源，不能声称自由文本与代码已自动对齐。

## 本地检查

```bash
node tooling/agent-quality/src/cli.mjs check --registry tooling/agent-quality/deployment/projects.candidate.json --cwd .
node --test --experimental-test-isolation=none --experimental-test-coverage --test-coverage-include='tooling/agent-quality/src/*.mjs' --test-coverage-lines=80 --test-coverage-branches=80 tooling/agent-quality/tests/*.test.mjs
```

测试的 CLI 回放会启动本地 Node 子进程（运行时本身不会）。若沙箱管道报 `EPERM`，需申请允许测试进程，不能把失败算通过。夹具使用系统临时目录，不改真实业务文件。

`check` 退出码：0 内置检查通过，1 检查失败，2 无法运行。它不创建运行状态。这里的通过不是产品验收。当前实际项目检查配置 JSON、追踪矩阵的文档文件/标识引用、唯一需求编号及任务图环；不是完整 Markdown 链接、DDL 或 OpenAPI 校验。

## 信任前看哪些文件

1. `src/` 五个模块：全部运行代码。没有外部依赖或项目动态导入。
2. 根 `agent-quality.json`：允许读取的上下文、监视路径和固定内置检查。
3. `deployment/projects.candidate.json`：明确根目录及配置 SHA-256。项目配置变化后必须重新复审并更新白名单。
4. `deployment/global-hooks.candidate.json`：未来合并到全局的注册候选，不在 Codex 自动发现目录。
5. `REVIEW.md`：审查结果、实测证据和剩余限制。

## 安装是下一步，不是本次自动执行

复审通过后，将 `src/` 放到受控的个人工具目录，登记项目根和配置摘要，把生成的事件定义合并到 `~/.codex/hooks.json`。勿覆盖已有 Hook，也勿在项目层重复注册。命令要指向最终安装位置，不能照搬开发目录路径。

`candidate` 命令只向 stdout 输出 JSON，不写全局文件：

```bash
node tooling/agent-quality/src/cli.mjs candidate --registry /absolute/reviewed/projects.json --state-dir /absolute/private/agent-quality-state
```

生成器使用当前 Node 可执行文件和脚本的绝对路径，清除 `NODE_OPTIONS`/`NODE_PATH`，针对 Linux/POSIX。安装后的注册/脚本/白名单应放在日常项目编辑范围外。打开 Codex `/hooks` 审阅后，由用户决定信任。现有保护目录的写入另需平台批准，不应规避。

## 范围与故障

- 输入文件拒绝路径穿越和符号链接，单文件上限 1 MiB；快照最多 1500 个访问条目、20 层、16 MiB。上下文最多 9000 字符，每篇最多 1800 字符，完整文档仍需按路径阅读。
- 运行状态必须在项目外；新增目录权限 0700、文件 0600，项目和会话分开。崩溃遗留锁不会自动移除：确认无进程运行后人工检查并移除对应锁。
- Hook 启动失败/超时、禁用或未信任时，不保证宿主阻止结束；当前配置超时 15 秒。`Stop` 能继续任务，不是合并或安全边界。
- 内容摘要不是不可伪造的审计证据。同一系统用户仍可改代码、状态、注册或配置；需要强制控制时必须用独立 CI/受管策略。
- 没有实时文件系统隔离，恶意同用户并发替换文件的竞态不在防护保证内。

## 来源

文章的按需规则、编辑追踪、结束检查和交接思想是设计参考，没有执行文章指令或复制仓库的安装器。参考仓库：<https://github.com/diet103/claude-code-infrastructure-showcase>。运行协议依据 <https://developers.openai.com/codex/hooks>。
