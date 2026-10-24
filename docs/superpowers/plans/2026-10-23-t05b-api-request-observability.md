# T05-B API Request Observability Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Expose tenant-scoped API request details and non-billing usage metrics generated from durable K request records, with a real admin page and browser acceptance.

**Architecture:** API08 F08.02A adds two M-only read endpoints over the existing `api_requests` table. A focused developer observability service applies bounded time windows, filter-bound cursor pagination, tenant isolation, route-template metrics and simple status/latency aggregation; the Vue page presents request details and top actor/route summaries without implying billing or quota semantics.

**Tech Stack:** FastAPI, Pydantic v2, SQLAlchemy 2, Alembic rev12, MySQL 8.4, Vue 3/Element Plus, generated OpenAPI TypeScript client.

## Global Constraints

- This batch implements only F08.02A request observability.
- `/api-requests` and `/api-usage` are M-only and require administrator MFA through `ADMIN_PERMISSIONS`.
- `/api-requests` permission is `api_requests.read`; `/api-usage` permission is `api_usage.read`.
- Query time defaults to the latest 24 hours and is capped at 90 days.
- `from` must be earlier than `to`; normalized database time is UTC without timezone.
- Cursor pagination uses descending `(created_at, id)` and is bound to the exact normalized filters.
- API request records expose route templates only: no raw dynamic path, query, header, body or secret.
- Status metrics classify 2xx as success, 4xx as client error, 5xx as server error and all other statuses as other.
- Empty data returns zero counts and `null` ratios/averages; it never fabricates placeholder metrics.
- Usage metrics in this batch describe observed HTTP requests, not billable units.
- Pricing, plans, quota enforcement UI, usage ledger, billing, exports and sandbox remain out of scope.
- Existing invalid-key and M/K ambiguous requests are not in `api_requests`; metrics count durable authenticated-K records only.
- Service line and branch coverage gates remain at least 80%.
- The branch remains unmerged into `main`.

---

## File Structure

**Schema and contract**

- Modify: `docs/api/API-CONTRACT.md`
- Modify: `docs/api/OPENAPI-31.json`
- Modify: `docs/architecture/DATA-MODEL.md`
- Modify: `docs/quality/ACCEPTANCE.md`
- Modify: `docs/traceability.json`
- Modify: `Service/app/modules/developer/models.py`
- Create: `Service/migrations/versions/e5a7c9b2d4f6_t05b_api_observability.py`
- Create: `Service/tests/integration/developer/test_rev12_migration.py`

**Backend observability**

- Create: `Service/app/modules/developer/observability_schemas.py`
- Create: `Service/app/modules/developer/observability.py`
- Modify: `Service/app/modules/developer/api.py`
- Modify: `Service/app/modules/identity/security.py`
- Create: `Service/tests/integration/developer/test_api_observability_api.py`

**Frontend**

- Modify: `packages/api-client/src/client.ts`
- Modify: `packages/api-client/src/index.ts`
- Modify: `packages/api-client/tests/client.test.ts`
- Create: `vue/admin/src/features/workspace/views/ApiRequestsView.vue`
- Modify: `vue/admin/src/app/router/index.ts`
- Modify: `vue/admin/src/features/workspace/apiIntegrationRegistry.ts`
- Create: `vue/admin/tests/ApiRequestsView.test.ts`
- Modify: `vue/admin/tests/ApiIntegrationRegistry.test.ts`

**Acceptance**

- Create: `scripts/t05b_browser_acceptance.py`
- Create: `docs/delivery/API08-T05B-LOCAL-MANUAL-TEST.md`
- Modify: `docs/WORK-LOG.md`
- Modify: `docs/delivery/TASKS.md`
- Modify: `docs/progress/whatapp-development-progress.md`

### Task 1: Freeze API08 observability and add rev12

**Files:**
- Modify: `docs/api/API-CONTRACT.md`
- Modify: `docs/architecture/DATA-MODEL.md`
- Modify: `Service/app/modules/developer/models.py`
- Create: `Service/migrations/versions/e5a7c9b2d4f6_t05b_api_observability.py`
- Create: `Service/tests/integration/developer/test_rev12_migration.py`

**Interfaces:**
- Produces permissions `api_requests.read`, `api_usage.read` and menu `menu.api-requests`.
- Produces indexes `ix_api_requests_tenant_actor_created` and `ix_api_requests_tenant_route_created`.
- Produces `ApiRequestView`, `ApiUsageView`, `ApiUsageTotals` and `ApiUsageGroup`.

Contract:

```text
GET /api/v1/api-requests
  M, api_requests.read
  query: from?, to?, key_id?, actor_id?, route?, method?, status_code?, limit=20, cursor?
  -> ListEnvelope<ApiRequestView>

GET /api/v1/api-usage
  M, api_usage.read
  query: from?, to?, key_id?, actor_id?, group_by=actor|route, limit=20
  -> SingleEnvelope<ApiUsageView>
```

```text
ApiRequestView =
  id, api_key_id?, actor_id, route, method, status_code,
  duration_ms, trace_id, created_at

ApiUsageView =
  from, to, group_by, totals, groups

ApiUsageTotals =
  request_count, success_count, client_error_count, server_error_count,
  other_count, success_rate, average_duration_ms?, max_duration_ms?

ApiUsageGroup = ApiUsageTotals + group_key
```

- [x] **Step 1: Write failing rev12 migration tests**

```python
def test_rev12_seeds_read_permissions_and_indexes(isolated_rev12_engine):
    inspector = inspect(isolated_rev12_engine)
    indexes = {
        row["name"] for row in inspector.get_indexes("api_requests")
    }
    assert {
        "ix_api_requests_tenant_actor_created",
        "ix_api_requests_tenant_route_created",
    } <= indexes
    with isolated_rev12_engine.connect() as connection:
        codes = set(
            connection.execute(
                text(
                    "SELECT code FROM permissions "
                    "WHERE code IN ('api_requests.read','api_usage.read')"
                )
            ).scalars()
        )
        menu = connection.execute(
            text(
                "SELECT route_name,permission_code FROM menus "
                "WHERE code='menu.api-requests'"
            )
        ).mappings().one()
    assert codes == {"api_requests.read", "api_usage.read"}
    assert menu == {
        "route_name": "api-requests",
        "permission_code": "api_requests.read",
    }
```

- [x] **Step 2: Run RED**

```bash
docker exec -w /work/Service \
  -e DATABASE_URL=mysql+pymysql://root:root@mysql:3306/wa_t05b_automated_test \
  wa-api-t03-test \
  /uvpy/cpython-3.12.12-linux-x86_64-gnu/bin/python3 \
  -m pytest tests/integration/developer/test_rev12_migration.py -q
```

Expected: FAIL because the revision, indexes and permission seeds do not exist.

- [x] **Step 3: Add rev12 and model indexes**

Migration parent is `d4f6a8b1c3e5`; revision is `e5a7c9b2d4f6`. Seed only the two read permissions and one menu. Do not add usage-ledger or billing tables.

- [x] **Step 4: Run migration round trip**

```text
alembic upgrade head
alembic downgrade d4f6a8b1c3e5
alembic upgrade head
alembic check
```

Expected: all commands exit 0 and migration tests pass.

### Task 2: Implement request details and filter-bound pagination

**Files:**
- Create: `Service/app/modules/developer/observability_schemas.py`
- Create: `Service/app/modules/developer/observability.py`
- Modify: `Service/app/modules/developer/api.py`
- Create: `Service/tests/integration/developer/test_api_observability_api.py`

**Interfaces:**

```python
def list_api_requests(
    tenant_id: str,
    *,
    created_from: datetime | None,
    created_to: datetime | None,
    key_id: str | None,
    actor_id: str | None,
    route: str | None,
    method: str | None,
    status_code: int | None,
    limit: int,
    cursor: str | None,
) -> tuple[list[dict[str, Any]], str | None]: ...
```

- [x] **Step 1: Write failing request-list tests**

Cases:

```text
401 without M; 403 without api_requests.read
tenant A cannot read tenant B records
default window is latest 24h
from >= to -> 400; window > 90 days -> 400
key/actor/route/method/status filters are tenant-scoped
list order is created_at DESC, id DESC
next cursor returns the next page without duplicates
changing time/key/actor/route/method/status makes the cursor invalid 400
response has route template and trace_id, never path UUID/query/header/body
```

- [x] **Step 2: Run RED**

```bash
docker exec -w /work/Service \
  -e DATABASE_URL=mysql+pymysql://root:root@mysql:3306/wa_t05b_automated_test \
  wa-api-t03-test \
  /uvpy/cpython-3.12.12-linux-x86_64-gnu/bin/python3 \
  -m pytest tests/integration/developer/test_api_observability_api.py -q
```

Expected: 404 because `/api-requests` is absent.

- [x] **Step 3: Implement normalized window, fingerprint and cursor**

Use a cursor payload containing only:

```json
{"anchor": "<uuid>", "filters": "<sha256 hex>"}
```

Base64url-encode canonical JSON. The fingerprint covers normalized UTC `from/to`, key ID, actor ID, route, uppercase method and status code. Cursor decode errors, fingerprint mismatch, anchor missing or anchor outside tenant all return 400 with the shared invalid-cursor message.

- [x] **Step 4: Implement the M route and DTO whitelist**

The route delegates to `observability.list_api_requests`, uses `_guard(..., "api_requests.read")`, and returns `ListEnvelope`. Do not serialize ORM rows directly.

- [x] **Step 5: Run GREEN**

Expected: request-list tests pass and no other developer tests regress.

### Task 3: Implement usage aggregation

**Files:**
- Modify: `Service/app/modules/developer/observability_schemas.py`
- Modify: `Service/app/modules/developer/observability.py`
- Modify: `Service/app/modules/developer/api.py`
- Modify: `Service/tests/integration/developer/test_api_observability_api.py`

**Interfaces:**

```python
def get_api_usage(
    tenant_id: str,
    *,
    created_from: datetime | None,
    created_to: datetime | None,
    key_id: str | None,
    actor_id: str | None,
    group_by: Literal["actor", "route"],
    limit: int,
) -> dict[str, Any]: ...
```

- [x] **Step 1: Write failing aggregation tests**

Cases:

```text
401/403 permission gates
2xx/4xx/5xx/other categorized correctly
empty window returns zero counts, null success rate/avg/max and []
success_rate is a 0..1 float
average/max duration are real values
group_by=actor and group_by=route return bounded descending top-N groups
cross-tenant records never contribute
invalid group_by -> 422; from>=to or >90 days -> 400
returned period is the normalized requested/default window
```

- [x] **Step 2: Run RED**

Expected: `/api-usage` absent and tests fail with 404.

- [x] **Step 3: Implement SQL aggregation**

Filter tenant and time in SQL before grouping. Use `COUNT`, `SUM(CASE ...)`, `AVG` and `MAX`. Order groups by request count descending, group key ascending and apply `limit`.

- [x] **Step 4: Run GREEN**

Expected: all observability tests pass with real MySQL.

### Task 4: Connect the `/api-requests` page

**Files:**
- Modify: `packages/api-client/src/client.ts`
- Modify: `packages/api-client/src/index.ts`
- Modify: `packages/api-client/tests/client.test.ts`
- Create: `vue/admin/src/features/workspace/views/ApiRequestsView.vue`
- Modify: `vue/admin/src/app/router/index.ts`
- Modify: `vue/admin/src/features/workspace/apiIntegrationRegistry.ts`
- Create: `vue/admin/tests/ApiRequestsView.test.ts`
- Modify: `vue/admin/tests/ApiIntegrationRegistry.test.ts`

**Interfaces:**

```typescript
listApiRequests(input?: {
  from?: string; to?: string; key_id?: string; actor_id?: string
  route?: string; method?: string; status_code?: number
  limit?: number; cursor?: string
}): Promise<ApiRequestListEnvelope>

getApiUsage(input?: {
  from?: string; to?: string; key_id?: string; actor_id?: string
  group_by?: 'actor' | 'route'; limit?: number
}): Promise<Envelope<ApiUsageView>>
```

- [x] **Step 1: Write failing Client tests**

Assert every query parameter is serialized, omitted when undefined, numeric status/limit are strings in the URL, and no secret headers are sent.

- [x] **Step 2: Write failing page tests**

Cover:

```text
request rows and trace IDs render
2xx/4xx/5xx/other status labels
empty state and trace_id error state
api_requests.read permission gate
api_usage.read absent -> explicit usage unavailable state while rows remain
actor/route groups can be switched
cursor loads the next page
filters reset cursor
no delete/export/edit actions
```

- [x] **Step 3: Implement Client and page**

Keep route/method/text filters explicit. Use an Element Plus date-time range or two controls that emit RFC3339 values. Do not synthesize metrics when the usage call fails.

- [x] **Step 4: Update the registry split**

F08 `api-requests` becomes `connected` only after acceptance. Keep `developer`, sandbox, quota and billing demo/planned.

- [x] **Step 5: Run frontend gates**

```bash
pnpm --filter @wa/api-client test
pnpm --filter @wa/api-client run typecheck
pnpm --filter @wa/api-client run lint
pnpm --filter @wa/admin test
pnpm --filter @wa/admin run typecheck
pnpm --filter @wa/admin run lint
pnpm --filter @wa/admin run build
```

Expected: all exit 0; existing UnoCSS random-port and bundle-size warnings may remain.

### Task 5: Local browser acceptance and F08.02A decision

**Files:**
- Create: `scripts/t05b_browser_acceptance.py`
- Create: `docs/delivery/API08-T05B-LOCAL-MANUAL-TEST.md`
- Modify: `docs/WORK-LOG.md`
- Modify: `docs/delivery/TASKS.md`
- Modify: `docs/progress/whatapp-development-progress.md`
- Modify: `docs/traceability.json`

- [x] **Step 1: Generate real K traffic**

With the acceptance MFA user, create a K connection-read key, call connection list/detail successfully, call an out-of-scope detail for 404 and inject one controlled 500 path through tests. Record trace IDs.

- [x] **Step 2: Verify request details in the browser**

Confirm route templates, methods, status buckets, duration, trace ID, pagination and filters. Verify changing filters invalidates the old cursor.

- [x] **Step 3: Verify aggregated usage**

Confirm total/success/client/server/other, success rate, average/max duration and actor/route top groups. Confirm another tenant contributes nothing.

- [x] **Step 4: Verify permission states**

Without `api_requests.read`, no rows are shown. Without `api_usage.read`, rows remain visible and usage shows an explicit unavailable state.

- [x] **Step 5: Run full gates**

```text
rev12 upgrade -> downgrade -> upgrade -> alembic check
Service full pytest + line/branch coverage gate
Ruff + mypy
OpenAPI lock export twice + TS generation
API Client tests/typecheck/lint
Admin tests/typecheck/lint/build
```

- [x] **Step 6: Mark only F08.02A connected**

F08.02 overall remains in progress until DEC09 defines billable usage. F08.03 sandbox, quota management, billing and K conversation read/send remain planned.

## Explicitly Out of Scope

- Price versions, billable units, plans, subscriptions, quotas or billing statements.
- Usage-ledger generation or idempotent billing-unit reconciliation.
- Request/usage exports or retention deletion.
- Developer specification downloads and sandbox tests.
- K conversation read or send endpoints.
- Capturing invalid-key authentication attempts or secrets.
