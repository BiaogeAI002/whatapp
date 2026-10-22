# Evolution API 冒烟环境（DEC04 Phase A）

用途：DEC04 已批准的内核 provider 实测钉版环境。镜像钉在 `evoapicloud/evolution-api:v2.3.7`；与主 `infra_default` 网络隔离，仅发布宿主回环 `8201`。

## 启动

```bash
cp .env.example .env.local
# 生成并替换 AUTHENTICATION_API_KEY：
openssl rand -hex 16
docker compose -f infra/evolution-smoke/compose.yml --env-file .env.local up -d
```

Evolution 容器通过 `env_file` 读取 `.env.local`（compose v2 会在项目目录自动读取；显式 `--env-file` 仅为兜底）。真实 apikey 永不提交仓库。

## 健康检查

```bash
curl --noproxy '*' -H "apikey: $EVO_KEY" http://127.0.0.1:8201/
```

## 验收记录

版本、许可、端点行为、扫码收发证据统一记录在 `docs/delivery/DEC04-EVOLUTION-SMOKE.md`。

## 许可义务

Evolution API `v2.3.7` 的许可要求：使用该项目的系统须向管理员显示清晰的使用通知，并可从系统文档或设置页访问。T03 必须实现该通知；不能只写在开发文档里。
