# T05-A API Keys and K Connection Read Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let M administrators issue, rotate and revoke tenant-scoped API keys, then let those keys read only the connections explicitly listed in their resource scope.

**Architecture:** A new developer module owns API-key storage, one-time secret issuance, persistent idempotency and minimal K request records. The existing connection read endpoints accept either an M member session or a valid `X-API-Key`; K requests are filtered by connection IDs in SQL before pagination. Full usage aggregation, quota-management UI, sandbox operations and K message sending remain outside this batch.

**Tech Stack:** FastAPI, Pydantic v2, SQLAlchemy 2, Alembic rev11, MySQL 8.4, pytest real-MySQL integration tests, Vue 3/Element Plus, generated OpenAPI TypeScript client.

## Global Constraints

- This plan implements F08.01A and the K connection-read subset of F05 only.
- Key-management routes are M-only and require CSRF.
- Creating or rotating a key requires `Idempotency-Key`.
- Rotating a key requires `If-Match`.
- Plaintext key secrets are returned exactly once and never stored.
- Key status is `active / revoked / expired`.
- K requests use only `X-API-Key`; M/P/S cookies cannot supplement a K request.
- K authentication failures return the same 401 envelope for malformed, unknown, revoked or expired keys.
- The only supported K scope in this batch is `connections.read`.
- A key must name a non-empty list of same-tenant connection IDs.
- K connection-list and detail queries apply `connection_ids` before pagination.
- K cannot access key management, auth, permissions, conversations, sends, P/S endpoints or unscoped resources.
- Every valid K request writes a minimal `api_requests` record after the response.
- Secret values and hashes never enter logs, API views, idempotency records or error details.
- API-key management is an administrative action and its permissions join `ADMIN_PERMISSIONS`.
- The branch remains unmerged into `main`.
- Backend line and branch coverage gates remain at least 80%.

---

## File Structure

**Schema and contract**

- Modify: `docs/api/API-CONTRACT.md`
- Modify: `docs/api/OPENAPI-31.json`
- Modify: `docs/architecture/DATA-MODEL.md`
- Modify: `docs/architecture/STATES.md`
- Modify: `docs/quality/ACCEPTANCE.md`
- Modify: `docs/traceability.json`
- Create: `Service/app/modules/developer/__init__.py`
- Create: `Service/app/modules/developer/models.py`
- Create: `Service/migrations/versions/d4f6a8b1c3e5_t05a_api_keys.py`
- Modify: `Service/migrations/env.py`
- Modify: `Service/tests/conftest.py`
- Create: `Service/tests/integration/developer/conftest.py`
- Create: `Service/tests/integration/developer/test_rev11_migration.py`

**M key management**

- Create: `Service/app/modules/developer/schemas.py`
- Create: `Service/app/modules/developer/service.py`
- Create: `Service/app/modules/developer/api.py`
- Modify: `Service/app/main.py`
- Modify: `Service/app/modules/identity/security.py`
- Create: `Service/tests/integration/developer/test_api_key_api.py`

**K authentication and connection access**

- Create: `Service/app/modules/developer/auth.py`
- Create: `Service/app/modules/developer/request_log.py`
- Modify: `Service/app/modules/connections/api.py`
- Modify: `Service/app/modules/connections/service.py`
- Create: `Service/tests/integration/developer/test_k_connection_api.py`

**Frontend**

- Modify: `packages/api-client/src/client.ts`
- Modify: `packages/api-client/src/index.ts`
- Modify: `packages/api-client/tests/client.test.ts`
- Create: `vue/admin/src/features/workspace/views/ApiKeysView.vue`
- Modify: `vue/admin/src/app/router/index.ts`
- Modify: `vue/admin/src/features/workspace/catalog.ts`
- Modify: `vue/admin/src/features/workspace/apiIntegrationRegistry.ts`
- Create: `vue/admin/tests/ApiKeysView.test.ts`

**Acceptance**

- Create: `docs/delivery/API08-T05A-LOCAL-MANUAL-TEST.md`
- Modify: `docs/delivery/TASKS.md`
- Modify: `docs/progress/whatapp-development-progress.md`
- Modify: `docs/WORK-LOG.md`

### Task 1: Freeze T05-A contract and add rev11 schema

**Files:**
- Modify: `docs/api/API-CONTRACT.md`
- Modify: `docs/architecture/DATA-MODEL.md`
- Create: `Service/app/modules/developer/models.py`
- Create: `Service/migrations/versions/d4f6a8b1c3e5_t05a_api_keys.py`
- Create: `Service/tests/integration/developer/test_rev11_migration.py`

**Interfaces:**
- Produces `ApiKey`, `IdempotencyRecord` and `ApiRequest` ORM models.
- Produces permissions `api_keys.read/create/rotate/revoke`.
- Produces menu `menu.api-keys`.

Schema:

```text
api_keys(T): name V80!, prefix V20 ascii_bin!, secret_hash V64 ascii_bin!,
  scopes JSON!, resource_scope JSON!, status active/revoked/expired,
  expires_at Time?, created_by Id!
  UNIQUE(prefix)

idempotency_records(T): actor_type member/api_key/visitor_tab,
  actor_id Id!, operation V100!, key V128!, request_hash V64 ascii_bin!,
  resource_id Id?, http_status Int?, expires_at Time!
  UNIQUE(tenant_id,actor_type,actor_id,operation,key)

api_requests(T): api_key_id Id?, actor_id Id!, route V255!, method V8!,
  status_code Int!, duration_ms Int!, trace_id V64 ascii_bin!
```

- [x] **Step 1: Write failing migration tests**

```python
def test_rev11_tables_permissions_and_keys(isolated_rev11_engine):
    inspector = inspect(isolated_rev11_engine)
    assert {"api_keys", "idempotency_records", "api_requests"} <= set(
        inspector.get_table_names()
    )
    api_key_uniques = {
        tuple(item["column_names"])
        for item in inspector.get_unique_constraints("api_keys")
    }
    assert ("prefix",) in api_key_uniques
    idempotency_uniques = {
        tuple(item["column_names"])
        for item in inspector.get_unique_constraints("idempotency_records")
    }
    assert (
        "tenant_id",
        "actor_type",
        "actor_id",
        "operation",
        "key",
    ) in idempotency_uniques
```

- [x] **Step 2: Run RED**

```bash
cd Service
DATABASE_URL='mysql+pymysql://root:root@127.0.0.1:3306/wa_t04_automated_test' \
  .venv/bin/pytest tests/integration/developer/test_rev11_migration.py -v
```

Expected: FAIL because rev11 tables and permissions do not exist.

- [x] **Step 3: Add models, migration and permissions**

Migration parent is `c3e5f7a9b2d4`. Hash/prefix columns use `ascii_bin`. Do not add pricing or billing fields.

- [x] **Step 4: Run migration round trip**

```bash
alembic downgrade c3e5f7a9b2d4
alembic upgrade head
alembic check
```

Expected: all commands exit 0; migration tests pass.

### Task 2: Implement M API-key lifecycle

**Files:**
- Create: `Service/app/modules/developer/schemas.py`
- Create: `Service/app/modules/developer/service.py`
- Create: `Service/app/modules/developer/api.py`
- Modify: `Service/app/main.py`
- Modify: `Service/app/modules/identity/security.py`
- Create: `Service/tests/integration/developer/test_api_key_api.py`

**Interfaces:**

```python
def create_api_key(
    tenant_id: str,
    member_id: str,
    *,
    name: str,
    scopes: list[str],
    connection_ids: list[str],
    expires_at: datetime | None,
    idempotency_key: str,
) -> tuple[dict[str, Any], bool]: ...

def rotate_api_key(
    tenant_id: str,
    member_id: str,
    key_id: str,
    *,
    expected_version: int,
    idempotency_key: str,
) -> tuple[dict[str, Any], bool]: ...
```

Routes:

```text
GET    /api/v1/api-keys
POST   /api/v1/api-keys
POST   /api/v1/api-keys/{id}/rotate
DELETE /api/v1/api-keys/{id}
```

- [x] **Step 1: Write failing lifecycle tests**

Cases:

```text
401 without M session
403 without api_keys permissions
403 without CSRF
create returns 201 once with secret and Cache-Control:no-store
same Idempotency-Key+hash returns same key metadata with secret=null
same Idempotency-Key different hash returns 409
list never returns secret/hash
connection outside tenant returns 404
scope outside current actor permissions returns 403
rotate requires If-Match and revokes old secret immediately
revoke is idempotent and old key is rejected afterward
expired key reports expired
```

- [x] **Step 2: Run RED**

```bash
cd Service
DATABASE_URL='mysql+pymysql://root:root@127.0.0.1:3306/wa_t04_automated_test' \
  REQUIRE_MYSQL_TESTS=1 \
  .venv/bin/pytest tests/integration/developer/test_api_key_api.py -v
```

Expected: FAIL because routes and service do not exist.

- [x] **Step 3: Implement secret generation and idempotency**

```python
prefix = secrets.token_urlsafe(6).replace("-", "").replace("_", "")[:8]
secret = f"wak_{prefix}_{secrets.token_urlsafe(32)}"
secret_hash = hashlib.sha256(secret.encode()).hexdigest()
```

Canonical create hash covers name, sorted scopes, sorted unique connection IDs and normalized expiry. Replay with same key/request returns metadata and no secret; different hash returns 409.

- [x] **Step 4: Run GREEN**

Expected: lifecycle tests pass; `GET /api-keys` never contains `secret` or `secret_hash`.

### Task 3: Implement K authentication and scoped connection reads

**Files:**
- Create: `Service/app/modules/developer/auth.py`
- Create: `Service/app/modules/developer/request_log.py`
- Modify: `Service/app/modules/connections/api.py`
- Modify: `Service/app/modules/connections/service.py`
- Create: `Service/tests/integration/developer/test_k_connection_api.py`

**Interfaces:**

```python
@dataclass(frozen=True)
class ReaderActor:
    actor_type: Literal["member", "api_key"]
    tenant_id: str
    actor_id: str
    resource_connection_ids: tuple[str, ...] | None

def resolve_connection_reader(
    request: Request,
    m_session: str | None,
    api_key: str | None,
) -> ReaderActor: ...
```

- [x] **Step 1: Write failing K tests**

Cases:

```text
unknown/malformed/revoked/expired key -> same 401
wrong scope -> 403
K lists only resource_scope connection_ids
K detail outside scope -> 404
K cannot call POST/PATCH/revoke/onboarding
K cannot read provider-configs
K request writes api_requests with route template and trace_id
api_requests never contains X-API-Key/secret
M behavior on GET /connections remains unchanged
ambiguous M cookie+K header rejected
```

- [x] **Step 2: Run RED**

```bash
cd Service
DATABASE_URL='mysql+pymysql://root:root@127.0.0.1:3306/wa_t04_automated_test' \
  REQUIRE_MYSQL_TESTS=1 \
  .venv/bin/pytest tests/integration/developer/test_k_connection_api.py -v
```

Expected: FAIL because K authentication is absent.

- [x] **Step 3: Implement resolver and SQL scope filtering**

`list_connections` gains `allowed_connection_ids`. It adds an SQL `IN` condition before `created_at_cursor_page`. `get_connection` applies the same scope.

- [x] **Step 4: Implement minimal request logging middleware**

After a valid K response:

```python
ApiRequest(
    tenant_id=request.state.api_key_tenant_id,
    api_key_id=request.state.api_key_id,
    actor_id=request.state.api_key_id,
    route=request.scope["route"].path,
    method=request.method,
    status_code=response.status_code,
    duration_ms=duration_ms,
    trace_id=get_request_id(),
)
```

Logging failure must not replace the business response.

- [x] **Step 5: Run GREEN and OpenAPI security tests**

Expected: runtime OpenAPI advertises OR semantics `[{"M":[]},{"K":[]}]` for GET `/connections` and `/connections/{id}`, and K never appears on write routes.

### Task 4: Connect the API-key page

**Files:**
- Modify: `packages/api-client/src/client.ts`
- Modify: `packages/api-client/src/index.ts`
- Modify: `packages/api-client/tests/client.test.ts`
- Create: `vue/admin/src/features/workspace/views/ApiKeysView.vue`
- Modify: `vue/admin/src/app/router/index.ts`
- Modify: `vue/admin/src/features/workspace/catalog.ts`
- Modify: `vue/admin/src/features/workspace/apiIntegrationRegistry.ts`
- Create: `vue/admin/tests/ApiKeysView.test.ts`

- [x] **Step 1: Write failing Client tests**

Cover list/create/rotate/revoke, CSRF, idempotency, If-Match, `Cache-Control:no-store`, and secret-not-returned-on-replay.

- [x] **Step 2: Write failing page tests**

Cover create dialog, connection-scope selection, one-time secret modal, rotate, revoke, empty/no-permission/error states and trace_id display.

- [x] **Step 3: Implement page**

Secret is held only in a local in-memory ref used by the modal. Closing the modal clears it. Never use Pinia, localStorage, sessionStorage, URL or logs.

- [x] **Step 4: Run frontend gates**

```bash
pnpm --filter @wa/api-client test
pnpm --filter @wa/api-client run typecheck
pnpm --filter @wa/api-client run lint
pnpm --filter @wa/admin test
pnpm --filter @wa/admin run typecheck
pnpm --filter @wa/admin run lint
pnpm --filter @wa/admin run build
```

### Task 5: Local acceptance and T05-A decision

**Files:**
- Create: `docs/delivery/API08-T05A-LOCAL-MANUAL-TEST.md`
- Modify: `docs/delivery/TASKS.md`
- Modify: `docs/progress/whatapp-development-progress.md`
- Modify: `docs/WORK-LOG.md`

- [x] **Step 1: Create a key in the browser**

Confirm secret is visible once and absent after modal close/reload.

- [x] **Step 2: Call K endpoints with curl**

```bash
curl -H "X-API-Key: <one-time-secret>" \
  http://127.0.0.1:8100/api/v1/connections
```

Expected: only the selected connection IDs; `api_requests` contains a matching route/status/trace.

- [x] **Step 3: Verify isolation and terminal states**

Wrong scope, out-of-scope connection, revoked key, expired key and ambiguous M+K request must fail. Secret must not appear in logs or response envelopes.

- [x] **Step 4: Run full gates**

Service full suite, coverage gate, migration roundtrip, Ruff, mypy, OpenAPI lock/generation, API Client and Admin gates must pass.

- [x] **Step 5: Mark only F08.01A connected**

`api-requests`, `developer` and `sandbox_send` remain demo/planned. K conversation read/send remains the next T04/T05 follow-up.

### Task 6: Re-review hardening

- [x] **Step 1: Add concurrent identity replay tests**

Two requests using the same create or rotate `Idempotency-Key` and request hash must converge on one resource; exactly one response may expose a secret.

- [x] **Step 2: Record unhandled K failures**

A valid K request ending in an unhandled exception writes status 500 to `api_requests`, then preserves the original exception response.

- [x] **Step 3: Cover endpoint-level security negatives**

Exercise missing permission, missing CSRF, actor scope ceiling and rotate `Cache-Control:no-store` at the T05 routes.

## Explicitly Out of Scope

- API usage aggregation pages and exports.
- Plans, subscriptions, quota-management UI and billing.
- Sandbox send.
- K conversation read/send.
- API-key IP allowlists or rate plans.
- Secret recovery after the one-time response.
