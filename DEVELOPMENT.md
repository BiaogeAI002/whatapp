# 本地开发日志

开发环境将应用 JSON 日志写入 `/home/agent/.local/share/wa-dev/app-logs`，`wa-env` 进程托管日志仍位于 `/home/agent/.local/share/wa-dev/logs`。两个目录用途分离，应用日志由后端的 `LOG_OUTPUT=stdout,file` 配置产生。

日志目录和文件权限由后端创建为 `0700` 和 `0600`。文件达到 `LOG_MAX_BYTES` 后按 `LOG_BACKUP_COUNT` 轮转。当前实现面向单进程开发服务；多 worker 部署应使用 stdout，由外部运行时负责收集。

使用 `wa-logs` 读取应用日志（**本机未安装该包装命令**：`type -a wa-logs` 与 `find / -name "wa-logs*"` 均为 0 命中；仓库内可复现的入口是 `python3 scripts/log_query.py`，下面命令已改用该写法）：

```bash
python3 scripts/log_query.py tail --lines 20
python3 scripts/log_query.py errors --lines 20
python3 scripts/log_query.py request REQUEST_ID
python3 scripts/log_query.py search --event http_access --status 500
python3 scripts/log_query.py check
```

命令只读取 `app.jsonl`、`error.jsonl` 及数字轮转文件，输出固定安全字段，不输出原始消息、请求正文、认证信息或异常文本。`--log-dir DIR` 可覆盖默认目录；坏 JSON 行会跳过并计数，`check` 会以非零状态报告坏行或权限问题。
