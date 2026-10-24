# T05-C K Conversation Read Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let a tenant K API key with `messages.read` read conversations and message history only inside its explicit connection scope.

**Architecture:** Extend the existing developer K authentication to select a required scope per route. Conversation reads accept M or K through a shared reader actor, while K views omit member-specific unread/assignment fields and apply `resource_scope.connection_ids` in SQL before pagination.

**Tech Stack:** FastAPI, Pydantic v2, SQLAlchemy 2, MySQL 8.4, Vue 3/Element Plus, generated OpenAPI TypeScript client.

## Global Constraints

- Add only the `messages.read` API-key scope in this batch.
- K may call GET `/conversations`, `/conversations/{id}`, `/conversations/{id}/messages`, and `/messages/{id}`.
- K cannot call POST/PATCH/assign/read/ensure/reply-bases/send/archive/star or API-key/auth routes.
- K requires explicit `messages.read`; `connections.read` alone is insufficient.
- K list/detail message reads require the conversation/message connection to be in `resource_scope.connection_ids`.
- K search matches only contact display names; phone numbers and external JIDs are never searchable. M behavior remains unchanged.
- K does not receive member-specific `unread_count` or `assigned_membership_id`.
- K conversation DTO may expose `phone_masked`, never full phone.
- `unread` filtering is M-only; K requesting it returns 403.
- `api_requests` logs the new route templates and statuses without query/body/secret.
- No K send or write capability is introduced.

## File Structure

- Modify: `docs/api/API-CONTRACT.md`
- Modify: `docs/quality/ACCEPTANCE.md`
- Modify: `docs/traceability.json`
- Modify: `docs/delivery/REVIEW-APPROVAL-REGISTER.md`
- Modify: `Service/app/modules/developer/service.py`
- Modify: `Service/app/modules/developer/auth.py`
- Modify: `Service/app/modules/developer/request_log.py`
- Modify: `Service/app/modules/conversations/schemas.py`
- Modify: `Service/app/modules/conversations/service.py`
- Modify: `Service/app/modules/conversations/api.py`
- Modify: `Service/tests/integration/developer/conftest.py`
- Modify: `Service/tests/integration/developer/test_api_key_api.py`
- Create: `Service/tests/integration/developer/test_k_conversation_api.py`
- Modify: `packages/api-client/src/generated/schema.d.ts`
- Modify: `packages/api-client/src/client.ts`
- Modify: `vue/admin/src/features/workspace/views/ApiKeysView.vue`
- Modify: `vue/admin/tests/ApiKeysView.test.ts`
- Create: `scripts/t05c_browser_acceptance.py`
- Create: `docs/delivery/API08-T05C-LOCAL-MANUAL-TEST.md`
- Modify: `docs/WORK-LOG.md`
- Modify: `docs/delivery/TASKS.md`
- Modify: `docs/progress/whatapp-development-progress.md`

### Task 1: Extend API-key scopes and K auth

**Interfaces:**

```python
SUPPORTED_API_KEY_SCOPES = frozenset({"connections.read", "messages.read"})

def resolve_message_reader(
    request: Request,
    m_session: str | None,
    api_key: str | None,
) -> ReaderActor: ...
```

- [x] **Step 1: Write failing tests**

Cases:

```text
create API key with messages.read succeeds
connections.read key cannot read conversations
messages.read key cannot read connections
combined key can read both
unknown/malformed/revoked/expired key returns generic 401
K+M cookie ambiguity 401
```

- [x] **Step 2: Run RED**

Expected: `messages.read` is rejected as unsupported and conversation K route is denied.

- [x] **Step 3: Implement scope and auth**

Add `messages.read`; factor K/M reader resolution by required permission; populate request state only after successful K auth.

- [x] **Step 4: Run GREEN**

Expected: scope/auth tests pass.

### Task 2: Add K conversation and message reads

**Interfaces:**

```python
def list_conversations(
    tenant_id: str,
    member_id: str | None,
    *,
    allowed_connection_ids: tuple[str, ...] | None,
    ...,
) -> tuple[list[dict[str, Any]], str | None]: ...
```

- [x] **Step 1: Write failing integration tests**

Cases:

```text
K list returns only conversations in selected connections
K detail outside connection scope -> 404
K message history outside scope -> 404
K message detail outside scope -> 404
K message detail inside scope returns text
K unread filter -> 403
K q never matches by full phone or external JID
M conversation behavior unchanged
OpenAPI marks four GETs as M-or-K and writes M-only
api_requests records conversation K route templates
```

- [x] **Step 2: Run RED**

Expected: K request rejected before handler or scope ignored.

- [x] **Step 3: Implement scoped service reads**

Add `ApiConversationView` without member fields. Add SQL connection restrictions before pagination. Add connection restrictions to message detail and conversation message history.

- [x] **Step 4: Extend K route middleware**

Allow exactly the four GET templates. All other conversation methods remain denied before body parsing.

- [x] **Step 5: Run GREEN**

Expected: all developer and conversation tests pass.

### Task 3: Add multiple scopes to the API-key page

- [x] **Step 1: Write failing page test**

Selecting `connections.read + messages.read` must send both scopes.

- [x] **Step 2: Implement scope controls**

Replace the fixed disabled checkbox with a multi-select group. Require at least one scope. Keep resource connection selection required.

- [x] **Step 3: Run frontend gates**

```bash
pnpm --filter @wa/api-client test
pnpm --filter @wa/api-client run typecheck
pnpm --filter @wa/api-client run lint
pnpm --filter @wa/admin test
pnpm --filter @wa/admin run typecheck
pnpm --filter @wa/admin run lint
pnpm --filter @wa/admin run build
```

### Task 4: Local acceptance and status

- [x] **Step 1: Create a messages-only K key in the browser**
- [x] **Step 2: Read conversation, conversation messages, and message detail through K**
- [x] **Step 3: Verify connection list is 403, out-of-scope conversation is 404, and all write/reply-base routes are 401**
- [x] **Step 4: Verify `/api-requests` contains the new route templates without query/body/secret**
- [x] **Step 5: Revoke the key and verify 401**
- [x] **Step 6: Run full Service, migration, OpenAPI, Ruff, mypy, API Client and Admin gates**
- [x] **Step 7: Mark only F06.01-K and API-key `messages.read` scope connected**

## Explicitly Out of Scope

- K message sending or reply-bases.
- K mark-read, archive, star, assign or ensure.
- Media download.
- Group/history/online capabilities under DEC12.
- Quota/billing changes under DEC09.
