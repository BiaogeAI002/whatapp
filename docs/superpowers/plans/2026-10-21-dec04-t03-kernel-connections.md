# DEC04 T03 Kernel Connections Master Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans per phase. Phase A/B 是硬闸门：A 未通过不得冻结契约，B 未完成不得开工任何后端代码任务。每个 Phase 开工前按本计划的接口定义细化该 Phase 的逐任务 TDD 计划。

**Goal:** 按 2026-10-21 已批准的 DEC04 内核首发路线交付 T03/F05：Evolution API 为首发 provider，实现连接域（provider-configs、connections、onboarding、assignments、生命周期、事件），前端两页真实接入，并完成 AC05 验收。

**Architecture:** 我们的 FastAPI 后端拥有全部状态机与租户隔离（SM03）；Evolution 只作为 provider 适配层的一个实现，通过 HTTP 调用，事件经独立 webhook 入口进入耐久 Inbox 后驱动状态迁移。内核响应不可信，先核验再落库；secret 只存引用与脱敏标志，永不出网。

**Tech Stack:** FastAPI + SQLAlchemy/Alembic rev8（MySQL 8.4）、Evolution API（版本由 Phase A 钉住）、pytest 真实 MySQL、pnpm workspace（@wa/api-client、Vue 3 admin）。

## Global Constraints

- DEC04 批准内容：Evolution API 首发 provider；WAHA 仅作为适配层第二实现候选，本任务不实现；Baileys 不直接引入；适配层保留官方 Cloud API 后续接入位。
- **硬闸门**：具体版本、许可原文、事件合同、扫码收发链路必须先实测钉住（Phase A），然后才允许冻结 API05 契约（Phase B）；Phase B 完成前禁止写任何后端产品代码。
- 状态机以 `STATES.md` SM03 为唯一权威：pending_authorization → verifying → active → degraded；disabled → revoked；error/archived 规则不变。
- 租户隔离：所有表带 tenant 复合键与索引；跨租户一律 404/403，不泄露存在性。
- 秘密安全：`secret_ref`/`secret_configured` 只存引用与布尔；任何 DTO、日志、错误消息不得回显 apikey。
- Evolution `v2.3.7` 许可要求：管理员可见的开源组件使用通知必须可从系统设置或文档入口访问；Phase F/G 必须验收，不能只写在仓库文档。
- 能力语义（AC05.03/DEC12）：`unverified` 不得当 `supported`；上游不可用不得当 `revoked`；不伪造空成功。
- T03 范围不含消息发送：不实现 API06，不暴露 send 接口；Evolution 的 sendText 仅在 Phase A 冒烟脚本中直接调用以验证链路。
- 不做：WAHA 代码、官方 Cloud API 代码、群组/历史、T04 消息、任意 URL 输入（provider 端点只能来自服务端允许清单）。
- 迁移必须可逆（upgrade/downgrade/upgrade 验证）；契约锁工件 `export_openapi.py` 双跑幂等；覆盖率门禁 80%。
- 每阶段只提交本计划明确列出的文件；禁止合并 main（用户另行批准）。

---

## Phase A: Evolution 实测钉版（Gate A）

**产出：** 钉住版本 tag、许可原文、端点行为、事件字段；冒烟证据归档。未全部通过不得进入 Phase B。

### Task A1: 部署隔离实例并钉版本

**Files:**
- Create: `infra/evolution-smoke/compose.yml`
- Create: `docs/delivery/DEC04-EVOLUTION-SMOKE.md`

**Interfaces:**
- Produces: 冒烟环境 `http://127.0.0.1:8201`、全局 apikey（仅本地，不入库）、实例名 `wa-t03-smoke`。

- [ ] **Step 1: 编写隔离 compose（不接入 infra 主网络）**

```yaml
services:
  evolution:
    image: etticao/evolution-api:<PINNED_TAG>
    container_name: wa-evolution-smoke
    ports:
      - "127.0.0.1:8201:8080"
    environment:
      AUTHENTICATION_API_KEY: <LOCAL_SMOKE_KEY>
      SERVER_TYPE: http
      # Phase A 只验证最小链路；数据库/Redis 依赖按镜像文档最小化配置
```

`<PINNED_TAG>` 在拉取时确定并回填本文件；许可原文（LICENSE 链接与摘要）写入 `DEC04-EVOLUTION-SMOKE.md`。

- [ ] **Step 2: 启动并验证健康**

```bash
docker compose -f infra/evolution-smoke/compose.yml up -d
curl --noproxy '*' -H "apikey: <LOCAL_SMOKE_KEY>" http://127.0.0.1:8201/
```

Expected: 服务可访问；记录版本号/健康字段。

### Task A2: 全链路冒烟（建实例→扫码→收发→登出）

**Files:**
- Create: `scripts/dec04_smoke.sh`（仓库内脚本，key 与号码从环境变量读取）

**Interfaces:**
- Produces: 实测端点清单（create/connect/status/sendText/logout）、事件样例、QR 会话 TTL、失败重试语义，全部写入 `DEC04-EVOLUTION-SMOKE.md`，作为 Phase B 契约的唯一输入。

- [ ] **Step 1: 建实例并出码**

```bash
curl --noproxy '*' -X POST http://127.0.0.1:8201/instance/create \
  -H "apikey: $EVO_KEY" -H "Content-Type: application/json" \
  -d '{"instanceName":"wa-t03-smoke"}'
curl --noproxy '*' -X POST http://127.0.0.1:8201/instance/connect/wa-t03-smoke \
  -H "apikey: $EVO_KEY"
```

Expected: 返回 QR（base64/payload）；人工扫码后 status 变为已连接。记录 TTL 与轮询字段。

- [ ] **Step 2: 收发与登出**

```bash
curl --noproxy '*' -X POST http://127.0.0.1:8201/message/sendText/wa-t03-smoke \
  -H "apikey: $EVO_KEY" -H "Content-Type: application/json" \
  -d '{"number":"<TEST_NUMBER>","text":"DEC04 T03 smoke"}'
curl --noproxy '*' -X DELETE http://127.0.0.1:8201/instance/logout/wa-t03-smoke \
  -H "apikey: $EVO_KEY"
```

Expected: 手机收到测试消息；登出后 status 关闭；webhook 事件样例完整记录。

- [ ] **Step 3: 归档证据并提交**

记录：镜像 tag 与 digest、许可文件 URL 与原文摘要、每个端点的真实请求/响应 JSON（脱 key）、webhook 事件字段表、QR/状态轮询语义。提交：`docs(dec04): pin evolution version and smoke evidence`。

**Gate A 通过标准：** A1+A2 全部真实执行且证据完整。失败则换版本重试或升级给用户，不得编造结果。

---

## Phase B: API05 契约冻结（Gate B）

**产出：** API05 逐端点契约写入 `docs/api/API-CONTRACT.md` 与 `docs/api/OPENAPI-31.json`（手写文档），DTO 白名单冻结。锁工件在 Phase E 代码落地后随路由生成。

### Task B1: 冻结 DTO 与端点

**Files:**
- Modify: `docs/api/API-CONTRACT.md` §API05（按 Phase A 实测细化）
- Modify: `docs/api/OPENAPI-31.json`（新增 API05 路径与 schema）

**冻结的 DTO 白名单（字段以 Phase A 实测校准后不得再改）：**

```text
ProviderConfigView = {id, name, provider, enabled, secret_configured, capabilities}
CreateProviderConfigRequest = {name:V(80), provider:enum(evolution|waha|cloud_api)}
ConnectionView = {id, name, provider, provider_config_id, organization_ids,
                 phone_e164, status, note, authorized_at, last_checked_at,
                 last_error_code, version}
OnboardingIntentView = {intent_id, connection_id, session_handle, expires_at}
ConnectionEventView = {id, occurred_at, from_state, to_state, reason_code}
AssignmentView = {id, connection_id, organization_id, actions, version}
session_handle 语义 = Phase A 钉住的 QR 会话引用（Evolution 实例名+会话票据的服务端不透明句柄）
```

**端点清单（与既有 §API05 一致，细节按实测回填）：**

```text
GET/POST/DELETE /provider-configs[/{id}]
GET/POST /connections；GET/PATCH /connections/{id}
POST /connections/{id}/onboarding
POST /connections/{id}/assignments；POST /connections/{id}/check
POST /connections/{id}/revoke；POST /connections/{id}/archive
GET /connections/{id}/capabilities；GET /connections/{id}/events
POST /webhooks/provider/{connection_id}（独立前缀，apikey/签名按 Phase A 钉住）
```

- [ ] Step 1: 按实测回填契约与 schema（错误码、状态枚举、幂等键、ETag）。
- [ ] Step 2: 文档评审后提交：`docs(api05): freeze kernel connection contract`。

**Gate B 通过标准：** 契约文档完整且与 Gate A 证据一一对应；用户确认后才开工代码。

---

## Phase C: 数据模型与迁移（rev8）

**Files:**
- Create: `Service/migrations/versions/<rev8>_t03_connections.py`（down_revision = `1d2c12068b6a`）
- Modify: `Service/app/modules/identity/models.py` 或新建 `Service/app/modules/connections/models.py`（按模块边界新建）
- Test: `Service/tests/integration/connections/test_models.py`
- Modify: `Service/tests/conftest.py`（表清单与清理顺序）

**表结构（与 DATA-MODEL.md 79-83 行一致）：**

```text
provider_configs(tenant): id, created_at, updated_at, version, provider V(40),
  name V(80), secret_ref V(255)?, capabilities JSON, enabled BOOL=false
onboarding_intents(tenant): id, ..., connection_id!, provider_config_id!,
  initiator_id!, state_hash V(255) UNIQUE, nonce_hash V(255), expires_at,
  consumed_at?  -- state_hash 唯一、单次消费
business_connections(tenant): id, ..., provider_config_id!, provider V(40),
  external_business_id?, external_number_id?, name V(80), note V(500)?,
  phone_e164 V(16)?, status SM03, authorized_at?, last_checked_at?,
  last_error_code V(80)?
  索引: tenant+status；活跃 provider+external_number_id 全局唯一（NULL 不参与）
connection_assignments(tenant): id, ..., connection_id!, organization_id!,
  permissions JSON；UNIQUE(tenant, connection, organization)
connection_events(tenant): id, ..., connection_id!, occurred_at!,
  from_state V(40)?, to_state V(40)!, reason_code V(80)!；只增，tenant+connection+time 索引
```

**关键测试（先写失败）：**

```python
def test_migration_roundtrip(db_engine):
    # upgrade head -> downgrade -1 -> upgrade head；五张表存在/重建
def test_unique_active_connection_binding(db_engine):
    # 同 provider+external_number_id 活跃唯一；NULL external_number_id 不互斥
def test_state_hash_single_consume(db_engine):
    # state_hash 唯一冲突；consumed_at 只能写一次
```

命令：容器内 pytest `tests/integration/connections/test_models.py -v`（沿用 docker 网络跑法）。提交：`feat(t03): add connection domain schema and migration`。

---

## Phase D: Provider 适配层

**Files:**
- Create: `Service/app/integrations/providers/__init__.py`
- Create: `Service/app/integrations/providers/base.py`（Protocol）
- Create: `Service/app/integrations/providers/evolution.py`
- Create: `Service/app/integrations/providers/registry.py`（provider -> adapter 工厂）
- Test: `Service/tests/unit/integrations/test_evolution_adapter.py`

**接口（后续所有任务只依赖这个 Protocol）：**

```python
class ProviderAdapter(Protocol):
    async def create_session(self, cfg: ResolvedProviderConfig,
                             connection_external_id: str) -> SessionHandle: ...
    async def fetch_status(self, cfg, external_id: str) -> ProviderStatus: ...
    async def revoke_session(self, cfg, external_id: str) -> None: ...
    async def verify_webhook(self, cfg, headers, raw_body: bytes) -> ProviderEvent | None: ...
```

**规则：** 只实现 evolution；registry 校验 provider 枚举（Phase B 冻结）；端点 base_url 来自服务端允许清单，不接受请求体传入 URL；apikey 经 secret_ref 解引用，异常与日志不回显。

**测试：** mock httpx（Transport 层），覆盖 create/status/revoke/verify 正反路径 + apikey 不出现在任何异常文本。提交：`feat(t03): add evolution provider adapter`。

---

## Phase E: 后端 API（逐任务 TDD，每任务独立提交）

**Files（按任务逐步创建）：**
- Create: `Service/app/modules/connections/{__init__,schemas,service,api}.py`
- Create: `Service/tests/integration/connections/{conftest.py,test_provider_configs.py,test_connections.py,test_onboarding.py,test_assignments.py,test_lifecycle.py,test_webhook.py}`
- Modify: `Service/app/main.py`（挂载 router）
- Regenerate: `Service/contracts/openapi.lock.json`、`packages/api-client/src/generated`

**任务切分（每个任务 = 红灯测试 → 实现 → 绿灯 → 导出锁 → 提交）：**

1. **provider-configs**：401/403 门（`connections.create/read` 权限码按 Phase B）；创建只存 secret_ref+布尔；删除有连接依赖时 409；列表脱敏键集断言。
2. **connections 基础**：POST 创建 pending_authorization + `connection_events` 首条（reason=created）；GET 租户隔离；PATCH 仅 name/note + If-Match。
3. **onboarding 状态机**：POST onboarding → 行锁 intent（state_hash 唯一、未过期）→ adapter.create_session → 返回 `session_handle`；重复 onboarding 对同一 pending 连接返回现有意图（409 或幂等 200，按 Phase B 冻结）；webhook 事件驱动 pending→verifying→active；迟到/过期/已消费事件拒绝且不改状态。
4. **webhook 入口**：独立前缀；大小/速率限制；raw body 验签（Phase A 钉的 apikey/签名）；Inbox 幂等键；核验 connection 归属后才落 `connection_events`。
5. **assignments**：tenant+connection+org 唯一；actions 白名单；跨租户 org 404。
6. **check/revoke/archive**：check=202 Job（写 job_runs，禁新发送立即生效）；revoke 先 disabled→Job→adapter.revoke→revoked，失败保持 disabled+错误码；archive 无活动依赖 409/200 语义按契约。
7. **capabilities/events 读**：脱敏事件列表；capability map 只回 supported/unsupported/unverified，不编造。

**每任务的通用测试命令：**

```bash
docker run --rm --network infra_default -v <repo>:/work -v <uvpy>:/uvpy:ro \
  -e DATABASE_URL='mysql+pymysql://root:root@mysql:3306/wa_t03_test' \
  -e REQUIRE_MYSQL_TESTS=1 -w /work/Service infra-backend:latest \
  /uvpy/cpython-3.12.12-linux-x86_64-gnu/bin/python3 -m pytest tests/integration/connections/<file> -v
```

**提交序列：** `feat(t03): add provider-configs API` → `feat(t03): add connections API` → `feat(t03): add kernel onboarding state machine` → `feat(t03): add provider webhook ingestion` → `feat(t03): add assignments` → `feat(t03): add connection lifecycle jobs` → `feat(t03): add capabilities and events`。

---

## Phase F: 前端接入

**Files:**
- Modify: `packages/api-client/src/client.ts`（Phase B 冻结的全部 API05 方法与类型）
- Create: `vue/admin/src/features/workspace/views/ProviderConfigsView.vue`
- Create: `vue/admin/src/features/workspace/views/ConnectionsView.vue`（含 onboarding QR/状态对话框）
- Modify: `vue/admin/src/features/workspace/catalog.ts`、`router/index.ts`
- Test: `vue/admin/tests/ProviderConfigsView.test.ts`、`ConnectionsView.test.ts`

**规则：** 页面不渲染 apikey；`unverified` 无启用按钮；错误显示 HTTP 码+业务码+trace_id（沿用 API03/04 模式）；连接页轮询状态必须带 AbortController，换页丢弃旧响应。

提交：`feat(t03): wire provider and connection pages`。

---

## Phase G: 验收与收口

1. AC05.01：真实扫码接入成功/state 错误/已撤销三态，证据含 trace_id 与状态机事件行。
2. AC05.02：代理/组织越权 404/403；归档不删消息费用。
3. AC05.03：内核断开/恢复/degraded 真实转换；secret 不回显；不伪造空成功。
4. 全量门禁：Service 全套（隔离 MySQL）、API Client、Admin、typecheck/lint/build、锁工件双跑幂等、`git diff --check main`。
5. 文档：`FRONTEND-API-INTEGRATION-MATRIX.md` F05 转正、进度/WORK-LOG/`API05-LOCAL-MANUAL-TEST.md` 归档。
6. 推送功能分支，不合 main。

## 不跑偏清单（Negative Scope）

- 不实现 WAHA/官方 Cloud API 代码（仅保留枚举与适配层接口）。
- 不实现 API06/消息发送/模板/营销。
- 不允许前端或 API 请求体传入 provider URL。
- 不把 Evolution 事件直接写业务表，必须经 Inbox 核验。
- 不在 T03 里预写 T10 指标。
- 不合并 main；不改 F01–F03 冻结行为。
