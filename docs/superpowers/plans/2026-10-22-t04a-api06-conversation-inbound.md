# T04-A API06 Conversation Inbound Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans or superpowers:subagent-driven-development. Execute one task at a time and preserve the M-only F06.01 boundary.

**Goal:** Implement F06.01: tenant-scoped contacts, conversations and inbound messages, with Evolution `messages.upsert` normalization, conversation list/detail, message history, assignment, archive/star and per-member read cursors.

**Architecture:** API06 stays inside the FastAPI tenant-M domain. Evolution webhook events already enter `connection_event_inbox`; T04-A adds idempotent normalization into contacts, conversations and messages in the same processing transaction. K identity and all outbound sending remain deferred.

**Tech Stack:** FastAPI, SQLAlchemy 2, Alembic rev9, MySQL 8.4, Evolution v2.3.7 webhook, pytest real MySQL, Vue 3/Element Plus, generated TypeScript API client.

## Global Constraints

- This plan covers F06.01 and AC06.01 only.
- All API06 routes in this slice are M-only with `messages.read`, `conversations.create`, `conversations.update` and `conversations.assign`.
- K API-key access is deferred to T05. POST messages, reply-bases, outbound workers, receipts and unknown reconciliation are deferred to F06.02.
- No outbound message is created by conversation ensure, archive, star, assign or inbound normalization.
- A conversation starts with `external_chat_id=null`; a trusted provider event may fill it later.
- Tenant and resource isolation is mandatory. Cross-tenant conversations, contacts, connections and memberships return 403/404 without body leakage.
- Groups, full history and external profile/online presence remain `unverified` under DEC12 and must not be inferred from null/empty data.
- Inbound text is the required F06.01 path. Unsupported inbound kinds are rejected or retained as explicit unsupported evidence; they are not converted to text.
- `messages.seq` is strictly increasing per tenant+conversation and is the read/unread ordering key.
- Migration must pass downgrade→upgrade. Backend coverage gates remain 80% line and branch.

---

### Task 1: rev9 schema and seed data

**Files:**
- Create: `Service/app/modules/conversations/__init__.py`
- Create: `Service/app/modules/conversations/models.py`
- Create: `Service/migrations/versions/b2d4e6f8a1c3_t04_conversations.py`
- Modify: `Service/migrations/env.py`
- Modify: `Service/tests/conftest.py`
- Create: `Service/tests/integration/conversations/test_rev9_migration.py`

**Interfaces:**
- Produces tables `contacts`, `contact_identities`, `conversations`, `conversation_assignments`, `conversation_reads`, `messages`.
- Produces permissions `messages.read`, `conversations.create`, `conversations.update`, `conversations.assign`.
- Produces menu `menu.conversations`.
- Migration parent: `a1f3c9d7e2b4`.

**Schema details:**

```text
contacts(T): phone_e164 V(16)?, display_name V(80)?, source V(80),
  suppressed Bool=false, erased_at Time?
  UNIQUE(tenant_id, phone_e164)  # phone nullable; stable identity lives in contact_identities

contact_identities(T): contact_id, identity_type lid/msisdn,
  external_id V(255), first_seen_at Time, last_seen_at Time
  UNIQUE(tenant_id, identity_type, external_id)
  # external_id is the provider identity after removing the @lid/@s.whatsapp.net suffix

conversations(T): connection_id, contact_id, external_chat_id V(255)?,
  last_message_at?, last_inbound_at?, last_message_seq BigInt=0,
  archived Bool=false, starred Bool=false
  UNIQUE(tenant_id, connection_id, contact_id)
  UNIQUE(tenant_id, connection_id, external_chat_id)  # MySQL NULL permits local-only rows

conversation_assignments(T): conversation_id, membership_id, assigned_at
  UNIQUE(tenant_id, conversation_id)

conversation_reads(T): conversation_id, membership_id, last_read_seq BigInt=0
  UNIQUE(tenant_id, conversation_id, membership_id)

messages(T): conversation_id, connection_id, seq BigInt,
  direction inbound/outbound, kind text/media/template, body Text(4096)?,
  caption Text(1024)?, file_id?, external_message_id V(255)?, status V(40)?,
  occurred_at, error_code?
  UNIQUE(tenant_id, conversation_id, seq)
  UNIQUE(tenant_id, connection_id, external_message_id)
```

- [x] Step 1: Write failing migration tests for table/column presence, unique keys, provider identity mapping, seq cursors, permissions and menu.
- [x] Step 2: Run `DATABASE_URL=...wa_t04_automated_test pytest tests/integration/conversations/test_rev9_migration.py -v`; expect missing tables.
- [x] Step 3: Add models and migration.
- [x] Step 4: Verify `alembic downgrade a1f3c9d7e2b4`, `alembic upgrade head`, and `alembic check`.
- [x] Step 5: Commit `feat(t04): add conversation domain schema`.

### Task 2: Conversation and message read APIs

**Files:**
- Create: `Service/app/modules/conversations/schemas.py`
- Create: `Service/app/modules/conversations/service.py`
- Create: `Service/app/modules/conversations/api.py`
- Modify: `Service/app/main.py`
- Create: `Service/tests/integration/conversations/conftest.py`
- Create: `Service/tests/integration/conversations/test_conversation_api.py`

**Interfaces:**
- `ensure_conversation(tenant_id, connection_id, contact_id) -> (view, created)`
- `list_conversations(...) -> (list[view], next_cursor)`
- `get_conversation(tenant_id, conversation_id) -> view`
- `patch_conversation(tenant_id, id, version, changes) -> view`
- `assign_conversation(tenant_id, id, membership_id, version) -> view`
- `mark_read(tenant_id, member_id, id, last_message_id) -> None`
- `list_messages(tenant_id, conversation_id, limit, cursor) -> (list[MessageView], next_cursor)`
- `get_message(tenant_id, message_id) -> MessageView`

**API routes:**

```text
GET    /api/v1/conversations
POST   /api/v1/conversations
GET    /api/v1/conversations/{id}
PATCH  /api/v1/conversations/{id}
POST   /api/v1/conversations/{id}/assign
POST   /api/v1/conversations/{id}/read
GET    /api/v1/conversations/{id}/messages
GET    /api/v1/messages/{id}
```

- [x] Step 1: Write failing tests for 401/403, tenant isolation, 201/200 ensure, archive/star CAS and assign CAS.
- [x] Step 2: Write failing tests for two concurrent ensure requests producing one conversation with `external_chat_id=null`.
- [x] Step 3: Implement service and M routes. Use connection row and membership row validation before writes.
- [x] Step 4: Implement per-member read cursor. Resolve `last_message_id` to `messages.seq`, atomically update `last_read_seq` with max(current, incoming), and count unread only inbound messages with `seq > last_read_seq`.
- [x] Step 5: Export runtime OpenAPI twice, generate TS, and run `test_openapi_lock.py`.
- [x] Step 6: Commit `feat(t04): add conversation read APIs`.

### Task 3: Evolution inbound normalization

**Files:**
- Modify: `Service/app/modules/conversations/service.py`
- Modify: `Service/app/modules/connections/service.py`
- Create: `Service/tests/integration/conversations/test_inbound_webhook.py`

**Interfaces:**
- `ingest_inbound_text(session, tenant_id, connection, event) -> MessageView`
- Existing `ingest_webhook` calls this after durable Inbox insert.

**Provider normalization:**

```text
event = messages.upsert
remoteJid = data.key.remoteJid (@lid or @s.whatsapp.net; groups rejected)
identity_type = lid when remoteJid ends with @lid, msisdn when it ends with @s.whatsapp.net
external_message_id = data.key.id
direction = inbound when data.key.fromMe == false
text = data.message.conversation or data.message.extendedTextMessage.text
occurred_at = data.messageTimestamp
```

- [x] Step 1: Write failing webhook tests for `@lid` and `@s.whatsapp.net` inbound text. Expect contact identity upsert, conversation creation, message seq=1 and unread_count=1.
- [x] Step 2: Send the exact same event twice. Expect one Inbox row, one conversation and one message.
- [x] Step 3: Reject unsupported `@g.us` group chats and `fromMe=true` events from inbound creation.
- [x] Step 4: Ensure the provider external message ID uniqueness catches races even if raw event timestamps differ.
- [x] Step 5: Commit `feat(t04): ingest evolution inbound messages`.

### Task 4: Conversation page and client methods

**Files:**
- Modify: `packages/api-client/src/client.ts`
- Modify: `packages/api-client/src/index.ts`
- Modify: `packages/api-client/tests/client.test.ts`
- Create: `vue/admin/src/features/workspace/views/ConversationsView.vue`
- Modify: `vue/admin/src/features/workspace/catalog.ts`
- Modify: `vue/admin/src/app/router/index.ts`
- Create: `vue/admin/tests/ConversationsView.test.ts`
- Modify: `vue/admin/src/features/workspace/apiIntegrationRegistry.ts`

**UI behavior:**

- Load conversation list with connection and search filters.
- Show masked phone/display name, unread count, assignment and last activity.
- Select a conversation and load paginated messages.
- Mark read using the latest visible message.
- Archive/star with If-Match.
- Assign to a tenant member.
- Show API errors with HTTP code, business code and trace ID.
- Keep F06 state `adapter-ready` until browser acceptance.

- [x] Step 1: Write failing client transport tests for list/detail/messages/read/assign.
- [x] Step 2: Write failing page test with one conversation and two messages.
- [x] Step 3: Implement client and page.
- [x] Step 4: Run API Client, Admin typecheck/lint/tests.
- [x] Step 5: Commit `feat(t04): wire conversation inbox UI`.

### Task 5: AC06.01 acceptance and F06.01 freeze

**Files:**
- Create: `docs/delivery/API06-LOCAL-MANUAL-TEST.md`
- Modify: `docs/quality/FLOW-WALKTHROUGHS.md`
- Modify: `docs/progress/whatapp-development-progress.md`
- Modify: `docs/WORK-LOG.md`
- Modify: `docs/delivery/TASKS.md`

- [x] Step 1: Create a fresh active Evolution connection in the browser acceptance database.
- [x] Step 2: Send a real message from the linked phone to the WhatsApp account.
- [x] Step 3: Verify conversation and message appear in `/conversations`; record trace/event IDs.
- [x] Step 4: Resend/replay the webhook and confirm no duplicate message.
- [x] Step 5: Verify two different tenant users have independent read cursors and cannot see the other tenant.
- [x] Step 6: Run full Service/API Client/Admin/build/OpenAPI gates.
- [x] Step 7: Mark F06.01 `connected`; keep F06.02/F06.03 statuses unchanged.

## Verification Commands

```bash
cd /home/biaogeai002/desktop/worker-space/whatsapp/Service
export DATABASE_URL='mysql+pymysql://root:root@mysql:3306/wa_t04_automated_test'
export REQUIRE_MYSQL_TESTS=1
.venv/bin/pytest tests/integration/conversations tests/integration/contracts -q
.venv/bin/ruff check app tests
.venv/bin/mypy app

cd ..
pnpm --filter @wa/api-client test
pnpm --filter @wa/api-client run typecheck
pnpm --filter @wa/client run lint
pnpm --filter @wa/admin test
pnpm --filter @wa/admin run typecheck
pnpm --filter @wa/admin run lint
pnpm --filter @wa/admin run build
```

## Explicitly Out of Scope

- Outbound POST messages and SendIntent.
- reply-bases, consent, service window, template send validation.
- API keys/K access.
- Delivery attempts, provider receipts, unknown reconciliation.
- Groups, full history, external profile lookup and presence.
- Message send by Evolution `sendText`.
