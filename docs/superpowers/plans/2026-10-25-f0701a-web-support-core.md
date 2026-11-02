# F07.01-A Web Support Management Core Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: use superpowers:subagent-driven-development or executing-plans. Steps use checkbox syntax.

**Goal:** Implement and accept the internal tenant-member web-support conversation core.

**Architecture:** A dedicated `web_support` backend module owns conversation state, message sequence, and per-member views. Existing M session/CSRF/permission helpers guard every route. API Client and Admin consume the same envelopes and ETags.

**Tech Stack:** FastAPI, SQLAlchemy 2, Alembic, MySQL 8.4, pytest, Vue 3, TypeScript, Vitest.

## Global Constraints

- No public visitor routes in this batch.
- `publication_id` and `visitor_session_id` are not public-domain foreign keys in A.
- Every tenant query includes tenant scope before pagination.
- Read and hidden cursors are per membership.
- `If-Match` is required for transitions.
- Message bodies are 1-4096 trimmed characters.
- Missing permission 403; cross-tenant resource 404; stale version 409.
- No OpenAPI/client type change is complete until runtime and static artifacts agree.

---

### Task 1: rev18 schema and permissions

**Files:**
- Create: `Service/migrations/versions/d5a8b0c2e4f6_f0701a_web_support_core.py`
- Create: `Service/app/modules/web_support/__init__.py`
- Create: `Service/app/modules/web_support/models.py`
- Create: `Service/tests/integration/web_support/test_rev18_migration.py`

- [x] Write the isolated migration test for three tables, composite tenant FKs, unique keys, indexes, permissions and menu.
- [x] Verify RED.
- [x] Implement the migration and ORM models.
- [x] Verify GREEN with downgrade→upgrade→`alembic check`.
- [x] Commit.

### Task 2: schemas, listing and detail

**Files:**
- Create: `Service/app/modules/web_support/schemas.py`
- Create: `Service/app/modules/web_support/api.py`
- Create: `Service/app/modules/web_support/service.py`
- Modify: `Service/app/main.py`
- Create: `Service/tests/integration/web_support/test_web_support_api.py`

- [x] Add failing tests for auth, read permission, cross-tenant 404, status/assignee filters and cursor.
- [x] Verify RED.
- [x] Implement list/detail DTOs and routes.
- [x] Verify GREEN.
- [x] Commit.

### Task 3: claim, transfer and lifecycle transitions

**Files:**
- Modify: `Service/app/modules/web_support/api.py`
- Modify: `Service/app/modules/web_support/schemas.py`
- Modify: `Service/app/modules/web_support/service.py`
- Modify: `Service/tests/integration/web_support/test_web_support_api.py`

- [x] Add failing tests for two-member claim CAS, If-Match, transfer target validation, wait/resolve/close and terminal rejection.
- [x] Verify RED.
- [x] Implement row-locked CAS transitions.
- [x] Verify GREEN.
- [x] Commit.

### Task 4: idempotent messages and per-member read/hide

**Files:**
- Modify all web-support backend files.
- Add integration test file: `Service/tests/integration/web_support/test_web_support_messages.py`

- [x] Add failing tests for message replay/conflict, sequence increment, independent member unread, read monotonicity, hide-only behavior and closed rejection.
- [x] Verify RED.
- [x] Implement message and view transactions.
- [x] Verify GREEN.
- [x] Commit.

### Task 5: API Client and Admin page

**Files:**
- Modify: `packages/api-client/src/client.ts`
- Modify: `packages/api-client/src/index.ts`
- Modify: `packages/api-client/tests/client.test.ts`
- Replace behavior in: `vue/admin/src/features/workspace/views/ConversationView.vue`
- Modify: `vue/admin/src/features/workspace/apiIntegrationRegistry.ts`
- Modify/add tests under `vue/admin/tests`.
- Export runtime OpenAPI, update `docs/api/OPENAPI-31.json`, lock and generated types.

- [x] Write failing API Client/Admin tests.
- [x] Verify RED.
- [x] Implement methods and real page.
- [x] Regenerate OpenAPI/types twice and verify hash.
- [x] Verify GREEN.
- [x] Commit.

### Task 6: real MySQL/browser acceptance and documentation

**Files:**
- Create: `docs/delivery/API07-F0701A-LOCAL-MANUAL-TEST.md`
- Modify: API contract, data model, states, acceptance, walkthrough, task, impact, decisions/review, work log, traceability.

- [x] Seed two internal visitor conversations and two members.
- [x] Verify claim CAS, independent read, hide, transfer, wait/resolve/close and message idempotency through real browser.
- [x] Record exact traces, screenshots and cleanup.
- [x] Update F07 split status: F07.01-A connected; F07.01-B/T09 still planned.
- [x] Commit.

### Task 7: full gate and review

- [x] Run full backend with real MySQL and separate line/branch coverage gates.
- [x] Run API Client/Admin test/typecheck/lint/build.
- [x] Run Alembic roundtrip/check, Ruff and mypy.
- [x] Run final code review.
- [x] Finish branch with `superpowers:finishing-a-development-branch`.
