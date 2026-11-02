# T03 connection runtime

本编排启动：

- `wa-api-t03-smtp-capture-test`：固定 SMTP capture，宿主
  `127.0.0.1:1025`
- `wa-api-t03-test`：API05 后端，发布 `127.0.0.1:8100`
- `wa-api-t03-worker-test`：常驻 connection worker，每 2 秒领取 check/revoke Job
- `wa-api-t03-message-worker-test`：独立 outbound message worker，每 1 秒领取 queued 文本消息
- `wa-api-t03-message-reconciliation-worker-test`：独立 F21.02-E worker，每 10 秒把租约丢失的 stale submitting 消息收敛为待对账
- `wa-api-t03-keyword-worker-test`：独立 F09 keyword worker，每 2 秒领取最长 24 小时的本地关键词扫描 Job
- `wa-api-t03-clamav-test`：固定 ClamAV 服务，病毒库使用命名卷

两个容器同时连接：

- `infra_default`：MySQL 与主基础设施
- `evolution-smoke-net`：Evolution API 冒烟服务

运行时使用独立 schema `wa_t03_acceptance_test`。自动化测试应使用另一个以 `_test` 结尾的 schema，例如 `wa_t03_automated_test`，避免清库删除浏览器验收账号和连接。

worktree 没有本地 `Service/.venv` 时，可在启动命令前设置 `SERVICE_VENV=/path/to/main-checkout/Service/.venv`；Compose 默认使用当前 checkout 的 `../../Service/.venv`。

## 启动

```bash
cp infra/t03/.env.example infra/t03/.env.local
# 将 EVOLUTION_API_KEY 填为 infra/evolution-smoke/.env.local 中的 AUTHENTICATION_API_KEY
make t03-up
```

跨切片浏览器验收应从仓库根执行 `make acceptance-up`，它会按依赖顺序启动
MySQL、Evolution、API/worker、ClamAV、MailHog，并在固定 `19226` 端口启动
host Chrome CDP。完整说明见 `infra/acceptance/README.md`。

真实 `.env.local` 被根 `.gitignore` 的 `**/.env.local` 覆盖，不进入版本库。

## 验证

```bash
curl --noproxy '*' http://127.0.0.1:8100/health
docker compose -f infra/t03/compose.yml --project-directory infra/t03 ps
docker logs --tail 20 wa-api-t03-worker-test
```

worker 使用 MySQL `job_runs` 的 `FOR UPDATE SKIP LOCKED` 领取机制，不依赖 Evolution 的 Redis。
