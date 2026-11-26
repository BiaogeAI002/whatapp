# infra/

## 目录作用

本地开发与固定验收基础设施编排（Docker Compose）。`compose.yml` 提供
MySQL 8.4 开发底座；`evolution-smoke/` 提供固定版本 Evolution；
`t03/` 提供 API、worker、ClamAV、SMTP capture 和持久验收数据库连接。
`acceptance/README.md` 说明如何通过 `make acceptance-up` 一次启动并跨切片
复用。

`t03/` 是**唯一受支持的本地集成/验收编排环境**：生产清单不在本仓，D3 的
worker 运行入口只以 t03 为准，不依赖任何未入库的部署清单。三个 compose
文件都用顶层锚点 `x-default-logging` 给每个服务加日志上限（json-file，
10m×3），避免 docker 默认无上限 json-file 把盘写满。worker 运行入口与
状态门禁见 [D3 验收](../docs/delivery/D3-CAMPAIGN-WORKER-RUNTIME-TEST.md)。

快速 CI 仍使用 GitHub Actions service container，不依赖开发机环境；全量
CI、nightly 和自托管验收 runner 的边界见
`docs/quality/CI-AND-ACCEPTANCE.md`。Redis 已在主 compose 中预留注释位，
待实时通知相位启用。

## 文件列表与功能

| 文件 | 功能 |
| --- | --- |
| `compose.yml` | MySQL 8.4 服务：root/root、开发库 `wa_skeleton`、宿主 3306 端口、`mysqladmin ping` 健康检查（5s×20 次）、持久卷 `mysql-data`；同文件内以注释预留 `redis:7`（6379，未启用） |
| `evolution-smoke/compose.yml` | Evolution `v2.3.7`、Redis、Postgres 和持久实例卷 |
| `t03/compose.yml` | API、各类 worker、ClamAV、私有 SMTP capture 及固定网络 |
| `acceptance/README.md` | 固定验收环境启停、端点、复用和隔离规则 |

## 必要流程

```bash
# 根目录启停（等价 docker compose -f infra/compose.yml up -d / down）
make up
make down

# 创建测试专用 schema（与开发库 wa_skeleton 分离；测试库名必须以 _test 结尾）
docker compose -f infra/compose.yml exec mysql mysql -uroot -proot \
  -e "CREATE DATABASE IF NOT EXISTS wa_local_test"

# 指向测试库后跑后端校验集
export DATABASE_URL=mysql+pymysql://root:root@127.0.0.1:3306/wa_local_test
make check-db        # schema 断言 + 迁移 up/down/up + pytest + 覆盖率 + ruff + mypy
make dev-backend     # 起服务 127.0.0.1:8100

# 手工核验迁移与种子
docker compose -f infra/compose.yml exec mysql mysql -uroot -proot wa_local_test \
  -e "SHOW TABLES; SELECT COUNT(*) FROM permissions;"
```

## 必需环境变量（新克隆第一步）

后端 `Settings`（`Service/app/core/config.py`）读取工作目录下的 `.env`，即
`Service/.env`；该文件与根 `.env.local` 一样已被 `.gitignore` 忽略。新克隆没有它，
必须先复制模板：

```bash
# 仓库根目录执行
cp .env.example Service/.env
```

`SECRET_KEY` **必填**（F11-08 / D6）：`signing_secret` 只接受 `secret_key`，
开发/测试/生产一致，缺少时抛 `ValueError: secret_key is required`，不再回退到
固定字符串。注意进程本身仍能启动，缺少密钥时表现为首个签名操作（登录/CSRF、
签名票据、通知载荷加密）失败，所以本地起服务后要真的走一次登录/CSRF。

生产 profile 另需 `DATABASE_URL`、`MFA_ENCRYPTION_KEYS`、`MFA_ACTIVE_KEY_ID`，
且 `log_dir`/`files_private_dir` 必须为绝对路径，缺失或不合法即拒绝启动；
完整清单见根 `.env.example`。

`infra/t03/` 与 `infra/evolution-smoke/` 各自的 `.env.local` 由各自 README 复制
（`infra/t03/README.md` 的 `cp infra/t03/.env.example infra/t03/.env.local`），
后端不读取 `.env.local`，两套不要混用。

## 开发指导规范

- root/root 与 `wa_skeleton` 只用于本地开发，不得当作生产配置，也不得对外暴露 3306 端口。
- 测试库必须使用 `*_test` 后缀：`Service/tests/conftest.py` 的 `_url()` 与 `Makefile` 的 `check-db` 双重断言，指向开发库会直接失败——避免测试清库 TRUNCATE 掉开发数据。
- CI 不使用本 compose：backend job 起 GitHub service container，库为 `wa_t02_identity_test`（见 `.github/workflows/ci.yml`），两边口径对齐但实例隔离。
- `redis` 服务当前是注释预留，启用前不要删除注释块里的版本与端口约定，避免与后续实时通知接入漂移。
- 3306 被宿主机既有 MySQL 占用时先停既有实例，不要把 compose 指向来路不明的数据库。
- 修改 compose 后须重新 `make up` 验证健康检查通过，再宣称本地环境可用。
- worker 入口与状态门禁：worker 一律用 `python -m app.workers.<name>` 启动
  （t03 里配 `--interval`），不要手搓临时命令；验收前先跑 `make worker-status`，
  它逐个执行 `--status`，把未接入的打印成「未接入」、任一降级/失败即非 0。
  `exit 0` 但没有一行合法 JSON 一律判不合格——旧的 campaign worker 就是
  import 完 `exit 0` 的假绿。
- 日志：worker 只写 stdout（JSON 一行一条，不落文件）；容器日志由 compose 的
  `max-size/max-file` 截断，取证用 `docker logs --since` 拷到仓库外，不进 Git。
- 跨切片浏览器/供应商验收使用 `make acceptance-up`；停止用
  `make acceptance-down`，命名卷会保留，减少 Chrome/Evolution/ClamAV
  重复准备成本。

## 业务逻辑

- 镜像固定 `mysql:8.4`，与 CI service container 同大版本，减少 SQL 方言与行为差异导致的"本地绿 CI 红"。
- 健康检查 `mysqladmin ping -h 127.0.0.1 -proot` 每 5 秒一次、超时 3 秒、最多重试 20 次：`make up` 返回后最多约 100 秒内就绪，连接过早失败属未就绪而非配置错误。
- 数据卷让 `make down` / `make acceptance-down` 保留数据（stop 容器不删卷），本地迁移与测试数据可跨启停复用。
- 验收基础设施复用不等于业务数据复用：所有应用测试库仍必须以
  `_test` 结尾，切片只使用自己的合成租户和允许名单。
- 开发库 `wa_skeleton`、本地测试示例 `wa_local_test`、CI 测试库 `wa_t02_identity_test` 三者分离：开发数据、本地集成测试、流水线验收互不清库。
- Redis 预留位对应架构中队列/缓存/在线状态的职责，明确不作为消息或账单的唯一事实库（`docs/architecture/ARCHITECTURE.md`）。
