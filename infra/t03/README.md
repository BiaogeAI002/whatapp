# T03 connection runtime

本编排启动：

- `wa-api-t03-test`：API05 后端，发布 `127.0.0.1:8100`
- `wa-api-t03-worker-test`：常驻 connection worker，每 2 秒领取 check/revoke Job

两个容器同时连接：

- `infra_default`：MySQL 与主基础设施
- `evolution-smoke-net`：Evolution API 冒烟服务

## 启动

```bash
cp infra/t03/.env.example infra/t03/.env.local
# 将 EVOLUTION_API_KEY 填为 infra/evolution-smoke/.env.local 中的 AUTHENTICATION_API_KEY
make t03-up
```

真实 `.env.local` 被根 `.gitignore` 的 `**/.env.local` 覆盖，不进入版本库。

## 验证

```bash
curl --noproxy '*' http://127.0.0.1:8100/health
docker compose -f infra/t03/compose.yml --project-directory infra/t03 ps
docker logs --tail 20 wa-api-t03-worker-test
```

worker 使用 MySQL `job_runs` 的 `FOR UPDATE SKIP LOCKED` 领取机制，不依赖 Evolution 的 Redis。
