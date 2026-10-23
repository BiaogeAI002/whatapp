# T04-B F06.02A Outbound Text Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add an M-only, text-only, `inbound_reply` outbound path that durably queues a message, dispatches it through Evolution, records provider receipts with monotonic status merging, and never automatically resends an unknown result.

**Architecture:** API06 keeps the existing tenant-M boundary. A send request validates one trusted inbound message in the same conversation, reserves one message unit, persists an immutable send intent, increments the conversation sequence, and returns `queued`. A separate message worker claims queued rows with `FOR UPDATE SKIP LOCKED`, rechecks authorization and business basis, records a policy decision and delivery attempt before provider I/O, and calls Evolution `sendText`. Receipt events are durably stored and matched only by `external_message_id`; uncertain I/O becomes `unknown` and is not retried automatically.

**Tech Stack:** FastAPI, Pydantic v2, SQLAlchemy 2, Alembic, MySQL 8.4, Evolution API v2.3.7, pytest on an isolated `_test` schema, Vue 3, Element Plus, generated OpenAPI TypeScript client.

## Global Constraints

- This plan implements F06.02A and AC06.02A only.
- All API06 send routes are M-only.
- Send identity is `member`; no API key or K identity in this slice.
- Message kind is `text`; media and template requests are rejected by the closed request schema.
- Purpose is `service`; marketing is rejected by the closed request schema.
- Business basis is `inbound_reply`; the basis row must be a trusted `direction=inbound`, `kind=text` message in the same tenant and conversation.
- `client_message_id` plus `intent_hash` is durable idempotency: same ID and hash return the original message; same ID and different hash return `409`.
- A successful send request returns `202` with status `queued`.
- The worker writes `message_policy_checks` and `delivery_attempts` before calling the provider.
- Evolution `sendText` is called only after all current checks pass.
- A definite provider rejection becomes `failed`; a transport error, timeout, invalid success response, or lost result becomes `unknown`; only definite non-send failures may release the quota reservation.
- `unknown` is terminal for automatic dispatch and must never be retried automatically.
- Receipts correlate only by `tenant_id + connection_id + external_message_id`; phone number and time are never matching keys.
- Receipt status merging is monotonic: `accepted < delivered < read`; a late failure does not regress `delivered/read`.
- The frontend keeps the existing page structure and adds only a reply composer and status display.
- The page continues to show HTTP status, business code and `trace_id` on failures.
- Cross-tenant resources return 403/404 without body leakage.
- No generic retry endpoint is added.
- The migration must pass downgrade -> upgrade -> `alembic check`.
- Backend line and branch coverage gates remain at least 80%.

---

## File Structure

**Contract and schema**

- Modify: `docs/api/API-CONTRACT.md`
- Modify: `docs/api/OPENAPI-31.json`
- Modify: `docs/architecture/DATA-MODEL.md`
- Modify: `docs/architecture/STATES.md`
- Modify: `docs/quality/ACCEPTANCE.md`
- Modify: `docs/traceability.json`
- Modify: `Service/app/modules/conversations/models.py`
- Create: `Service/migrations/versions/c3e5f7a9b2d4_t04b_outbound_text.py`
- Modify: `Service/migrations/env.py`
- Modify: `Service/tests/conftest.py`
- Create: `Service/tests/integration/conversations/test_rev10_migration.py`

**Send API**

- Modify: `Service/app/modules/conversations/schemas.py`
- Create: `Service/app/modules/conversations/outbound.py`
- Modify: `Service/app/modules/conversations/api.py`
- Create: `Service/tests/integration/conversations/test_outbound_api.py`

**Worker and provider**

- Modify: `Service/app/integrations/providers/base.py`
- Modify: `Service/app/integrations/providers/evolution.py`
- Modify: `Service/tests/unit/integrations/test_evolution_adapter.py`
- Create: `Service/app/workers/message_worker.py`
- Create: `Service/tests/integration/conversations/test_message_worker.py`
- Modify: `infra/t03/compose.yml`
- Modify: `infra/t03/README.md`

**Receipts**

- Create: `Service/app/modules/conversations/receipts.py`
- Modify: `Service/app/modules/connections/service.py`
- Create: `Service/tests/integration/conversations/test_message_receipts.py`

**Frontend**

- Modify: `packages/api-client/src/client.ts`
- Modify: `packages/api-client/src/index.ts`
- Modify: `packages/api-client/tests/client.test.ts`
- Modify: `vue/admin/src/features/workspace/views/ConversationsView.vue`
- Modify: `vue/admin/src/workspace.css`
- Modify: `vue/admin/tests/ConversationsView.test.ts`
- Modify: `vue/admin/src/features/workspace/apiIntegrationRegistry.ts`

**Acceptance**

- Create: `docs/delivery/API06-F0602A-LOCAL-MANUAL-TEST.md`
- Modify: `docs/delivery/TASKS.md`
- Modify: `docs/progress/whatapp-development-progress.md`
- Modify: `docs/WORK-LOG.md`

---

### Task 1: Freeze F06.02A contract and add rev10 schema

**Files:**
- Modify: `docs/api/API-CONTRACT.md`
- Modify: `docs/api/OPENAPI-31.json`
- Modify: `docs/architecture/DATA-MODEL.md`
- Modify: `docs/architecture/STATES.md`
- Modify: `Service/app/modules/conversations/models.py`
- Create: `Service/migrations/versions/c3e5f7a9b2d4_t04b_outbound_text.py`
- Create: `Service/tests/integration/conversations/test_rev10_migration.py`

**Interfaces:**
- Produces `MessageReceipt`, `MessagePolicyCheck`, `DeliveryAttempt`, `QuotaBucket`, and `QuotaReservation` SQLAlchemy models.
- Produces permission `messages.send`.
- Extends `messages` with:

```text
client_message_id BINARY(16)?
purpose VARCHAR(16)?
initiator_type VARCHAR(16)?
initiator_id BINARY(16)?
business_basis_type VARCHAR(32)?
business_basis_id BINARY(16)?
policy_version VARCHAR(40)?
recipient_snapshot_ciphertext TEXT(2048)?
intent_hash VARCHAR(64) ascii_bin?
dispatch_generation INT UNSIGNED NOT NULL DEFAULT 0
next_attempt_at DATETIME(6)?
```

- Produces unique key `(tenant_id, initiator_type, initiator_id, client_message_id)`.
- Produces quota states `reserved / consumed / released / reconciliation_required`.
- Produces receipt and attempt status constraints from SM04.

- [ ] **Step 1: Write the failing migration test**

```python
def test_rev10_extensions_and_seed_data(isolated_rev10_engine):
    inspector = inspect(isolated_rev10_engine)
    assert {
        "message_policy_checks",
        "delivery_attempts",
        "message_receipts",
        "quota_buckets",
        "quota_reservations",
    } <= set(inspector.get_table_names())
    message_columns = {
        column["name"] for column in inspector.get_columns("messages")
    }
    assert {
        "client_message_id",
        "purpose",
        "initiator_type",
        "initiator_id",
        "business_basis_type",
        "business_basis_id",
        "policy_version",
        "recipient_snapshot_ciphertext",
        "intent_hash",
        "dispatch_generation",
        "next_attempt_at",
    } <= message_columns
    with isolated_rev10_engine.connect() as connection:
        assert connection.execute(
            text("SELECT COUNT(*) FROM permissions WHERE code='messages.send'")
        ).scalar_one() == 1
```

- [ ] **Step 2: Run the test and verify RED**

```bash
cd Service
DATABASE_URL='mysql+pymysql://root:root@127.0.0.1:3306/wa_t04_automated_test' \
  .venv/bin/pytest tests/integration/conversations/test_rev10_migration.py -v
```

Expected: FAIL because the rev10 tables, columns and permission do not exist.

- [ ] **Step 3: Add models and migration**

The conditional message constraint must distinguish inbound and outbound rows:

```sql
(
  direction = 'inbound'
  AND purpose IS NULL
  AND initiator_type IS NULL
  AND initiator_id IS NULL
  AND client_message_id IS NULL
)
OR
(
  direction = 'outbound'
  AND purpose IS NOT NULL
  AND initiator_type IS NOT NULL
  AND initiator_id IS NOT NULL
  AND business_basis_type IS NOT NULL
  AND business_basis_id IS NOT NULL
  AND policy_version IS NOT NULL
  AND recipient_snapshot_ciphertext IS NOT NULL
  AND intent_hash IS NOT NULL
  AND client_message_id IS NOT NULL
  AND status IS NOT NULL
)
```

- [ ] **Step 4: Run migration round trip and green test**

```bash
cd Service
DATABASE_URL='mysql+pymysql://root:root@127.0.0.1:3306/wa_t04_automated_test' \
  .venv/bin/alembic downgrade b2d4e6f8a1c3
DATABASE_URL='mysql+pymysql://root:root@127.0.0.1:3306/wa_t04_automated_test' \
  .venv/bin/alembic upgrade head
DATABASE_URL='mysql+pymysql://root:root@127.0.0.1:3306/wa_t04_automated_test' \
  .venv/bin/alembic check
```

Expected: downgrade/upgrade/check exit 0; rev10 test PASS.

### Task 2: Implement reply bases, send intent and quota reservation

**Files:**
- Modify: `Service/app/modules/conversations/schemas.py`
- Create: `Service/app/modules/conversations/outbound.py`
- Modify: `Service/app/modules/conversations/api.py`
- Create: `Service/tests/integration/conversations/test_outbound_api.py`

**Interfaces:**

```python
def list_reply_bases(
    tenant_id: str, conversation_id: str, *, limit: int
) -> dict[str, Any]: ...

def enqueue_text_message(
    tenant_id: str,
    member_id: str,
    conversation_id: str,
    *,
    settings: Settings,
    client_message_id: str,
    text: str,
    business_basis_id: str,
) -> tuple[dict[str, Any], bool]: ...
```

API:

```text
GET  /api/v1/conversations/{id}/reply-bases   M(messages.read)
POST /api/v1/conversations/{id}/messages      M(messages.send) + CSRF + Idempotency-Key
```

Send request:

```json
{
  "client_message_id": "3af2ce38-bcbe-44cd-a8fb-a172a6b2f11d",
  "kind": "text",
  "text": "您好，已经收到您的消息。",
  "purpose": "service",
  "business_basis": {
    "type": "inbound_reply",
    "id": "5a8872bd-d9cb-442e-9b8e-8d67b68af33e"
  }
}
```

- [ ] **Step 1: Write failing API tests**

Cover:

```python
def test_reply_bases_return_only_trusted_inbound_messages(...): ...
def test_send_requires_messages_send_permission_and_csrf(...): ...
def test_send_rejects_cross_conversation_basis_with_404(...): ...
def test_send_rejects_inactive_connection_with_409(...): ...
def test_send_rejects_inbound_contact_with_409(...): ...
def test_send_same_client_id_and_hash_returns_original(...): ...
def test_send_same_client_id_different_intent_returns_409(...): ...
def test_send_reserves_one_quota_unit_and_creates_queued_message(...): ...
def test_send_without_quota_bucket_returns_409_QUOTA_NOT_CONFIGURED(...): ...
```

- [ ] **Step 2: Run the tests and verify RED**

```bash
cd Service
DATABASE_URL='mysql+pymysql://root:root@127.0.0.1:3306/wa_t04_automated_test' \
  REQUIRE_MYSQL_TESTS=1 \
  .venv/bin/pytest tests/integration/conversations/test_outbound_api.py -v
```

Expected: FAIL because the routes and service functions do not exist.

- [ ] **Step 3: Implement canonical intent hashing and enqueue**

Canonical hash input:

```python
payload = json.dumps(
    {
        "client_message_id": client_message_id,
        "conversation_id": conversation_id,
        "connection_id": conversation.external_chat_id,
        "kind": "text",
        "purpose": "service",
        "business_basis_type": "inbound_reply",
        "business_basis_id": business_basis_id,
        "text": text,
    },
    sort_keys=True,
    separators=(",", ":"),
    ensure_ascii=False,
)
intent_hash = hashlib.sha256(payload.encode()).hexdigest()
```

The enqueue transaction must:

1. Lock the conversation.
2. Resolve exactly one inbound text basis in the same conversation.
3. Resolve a non-erased, non-suppressed contact.
4. Require `connection.status == "active"` and a non-null `external_chat_id`.
5. Return the existing row for the same tenant/member/client ID and identical hash.
6. Raise `409 STATE_CONFLICT` for the same client ID and a different hash.
7. Lock one `quota_buckets` row and reserve one `messages` unit.
8. Insert `quota_reservations(status="reserved")`.
9. Increment `conversations.last_message_seq`.
10. Insert `messages(status="queued")`.

- [ ] **Step 4: Run focused API tests**

```bash
cd Service
DATABASE_URL='mysql+pymysql://root:root@127.0.0.1:3306/wa_t04_automated_test' \
  REQUIRE_MYSQL_TESTS=1 \
  .venv/bin/pytest tests/integration/conversations/test_outbound_api.py -v
```

Expected: PASS.

### Task 3: Add Evolution sendText and the independent message worker

**Files:**
- Modify: `Service/app/integrations/providers/base.py`
- Modify: `Service/app/integrations/providers/evolution.py`
- Create: `Service/app/workers/message_worker.py`
- Modify: `infra/t03/compose.yml`
- Modify: `infra/t03/README.md`
- Create: `Service/tests/integration/conversations/test_message_worker.py`
- Modify: `Service/tests/unit/integrations/test_evolution_adapter.py`

**Interfaces:**

```python
@dataclass(frozen=True)
class ProviderSendResult:
    external_message_id: str
    status: str | None = None

def ProviderAdapter.send_text(
    self, external_id: str, recipient: str, text: str
) -> ProviderSendResult: ...

def process_next_outbound(*, adapter: ProviderAdapter) -> bool: ...
```

- [ ] **Step 1: Write failing adapter and worker tests**

Adapter assertion:

```python
result = adapter.send_text("wa-instance", "8613800000000@s.whatsapp.net", "hello")
assert requests[0].url.path == "/message/sendText/wa-instance"
assert json.loads(requests[0].content) == {
    "number": "8613800000000@s.whatsapp.net",
    "text": "hello",
}
assert result.external_message_id == "wamid.outbound"
```

Worker assertions:

```python
assert adapter.sent == [("wa-instance", "8613800000000@s.whatsapp.net", "hello")]
assert message.status == "accepted"
assert attempt.outcome == "accepted"
assert policy_check.decision == "allow"
assert reservation.status == "consumed"
```

Also test:

```text
permission revoked before dispatch -> cancelled, no provider call
basis missing before dispatch -> cancelled, no provider call
connection disabled before dispatch -> cancelled, no provider call
definite 4xx rejection -> failed, reservation released
timeout / 5xx / invalid success payload -> unknown, reservation reconciliation_required
second worker pass -> no provider call for submitting/unknown
```

- [ ] **Step 2: Run tests and verify RED**

```bash
cd Service
DATABASE_URL='mysql+pymysql://root:root@127.0.0.1:3306/wa_t04_automated_test' \
  REQUIRE_MYSQL_TESTS=1 \
  .venv/bin/pytest tests/unit/integrations/test_evolution_adapter.py \
  tests/integration/conversations/test_message_worker.py -v
```

Expected: FAIL because `send_text`, `ProviderSendResult` and the worker do not exist.

- [ ] **Step 3: Implement provider result and worker claim**

The worker claim is one short transaction:

```python
message = session.execute(
    select(Message)
    .where(
        Message.direction == "outbound",
        Message.status == "queued",
        or_(
            Message.next_attempt_at.is_(None),
            Message.next_attempt_at <= now,
        ),
    )
    .order_by(Message.occurred_at, Message.id)
    .with_for_update(skip_locked=True)
    .limit(1)
).scalar_one_or_none()
```

After the checks and before I/O:

```python
message.status = "submitting"
message.dispatch_generation += 1
attempt = DeliveryAttempt(
    tenant_id=message.tenant_id,
    message_id=message.id,
    attempt=message.dispatch_generation,
    dispatch_generation=message.dispatch_generation,
    outcome=None,
    rejection_retryable=False,
    started_at=now,
)
```

- [ ] **Step 4: Commit durable claim, then call provider**

Provider I/O happens after the claim transaction commits. Result application is conditional on:

```python
Message.status == "submitting"
Message.dispatch_generation == claimed_generation
```

A stale generation may attach a trustworthy external ID or receipt evidence, but it must not send again.

- [ ] **Step 5: Run worker tests**

```bash
cd Service
DATABASE_URL='mysql+pymysql://root:root@127.0.0.1:3306/wa_t04_automated_test' \
  REQUIRE_MYSQL_TESTS=1 \
  .venv/bin/pytest tests/unit/integrations/test_evolution_adapter.py \
  tests/integration/conversations/test_message_worker.py -v
```

Expected: PASS.

### Task 4: Persist and merge outbound receipts

**Files:**
- Create: `Service/app/modules/conversations/receipts.py`
- Modify: `Service/app/modules/connections/service.py`
- Create: `Service/tests/integration/conversations/test_message_receipts.py`

**Interfaces:**

```python
def ingest_message_receipt(
    session: Session,
    tenant_id: str,
    connection: BusinessConnection,
    event: ProviderEvent,
) -> bool: ...
```

- [ ] **Step 1: Write failing receipt tests**

Cases:

```text
SEND_MESSAGE_UPDATE PENDING -> accepted
MESSAGES_UPDATE DELIVERY_ACK -> delivered
MESSAGES_UPDATE READ -> read
late DELIVERY_ACK after READ -> remains read
late failure after delivered -> remains delivered and receipt is retained
receipt before response -> stored with message_id null, then matched by external ID
same provider event replay -> one receipt
same external ID in another connection -> no cross-connection match
```

- [ ] **Step 2: Run tests and verify RED**

```bash
cd Service
DATABASE_URL='mysql+pymysql://root:root@127.0.0.1:3306/wa_t04_automated_test' \
  REQUIRE_MYSQL_TESTS=1 \
  .venv/bin/pytest tests/integration/conversations/test_message_receipts.py -v
```

Expected: FAIL because receipt ingestion is not wired.

- [ ] **Step 3: Implement parser and monotonic merge**

Status normalization:

```python
_STATUS = {
    "PENDING": "accepted",
    "SERVER_ACK": "accepted",
    "DELIVERY_ACK": "delivered",
    "READ": "read",
    "PLAYED": "read",
    "ERROR": "failed",
    "FAILED": "failed",
    "2": "accepted",
    "3": "delivered",
    "4": "read",
}
```

The receipt transaction must:

1. Extract `event + external_message_id + normalized_status`.
2. Compute a stable `provider_event_id` hash.
3. Insert a unique receipt with `message_id=null` first when no safe match exists.
4. Match only through tenant + connection + external ID.
5. Apply monotonic status rank.
6. Set `matched_at` when the message is found.

- [ ] **Step 4: Wire both events into `ingest_webhook`**

```python
ingest_inbound_text(session, connection.tenant_id, connection, event)
ingest_message_receipt(session, connection.tenant_id, connection, event)
```

Expected behavior: unsupported receipt shapes are ignored after the durable Inbox row is accepted.

- [ ] **Step 5: Run receipt tests**

```bash
cd Service
DATABASE_URL='mysql+pymysql://root:root@127.0.0.1:3306/wa_t04_automated_test' \
  REQUIRE_MYSQL_TESTS=1 \
  .venv/bin/pytest tests/integration/conversations/test_message_receipts.py -v
```

Expected: PASS.

### Task 5: Connect the conversation page

**Files:**
- Modify: `packages/api-client/src/client.ts`
- Modify: `packages/api-client/src/index.ts`
- Modify: `packages/api-client/tests/client.test.ts`
- Modify: `vue/admin/src/features/workspace/views/ConversationsView.vue`
- Modify: `vue/admin/src/workspace.css`
- Modify: `vue/admin/tests/ConversationsView.test.ts`
- Modify: `vue/admin/src/features/workspace/apiIntegrationRegistry.ts`

**Interfaces:**

```typescript
getConversationReplyBases(id: string): Promise<Envelope<ReplyBasesView>>

sendConversationText(
  id: string,
  body: SendTextMessageRequest,
  idempotencyKey: string,
): Promise<Envelope<MessageView>>
```

- [ ] **Step 1: Write failing client tests**

```typescript
const bases = await client.getConversationReplyBases('conversation-1')
const sent = await client.sendConversationText(
  'conversation-1',
  {
    client_message_id: '3af2ce38-bcbe-44cd-a8fb-a172a6b2f11d',
    kind: 'text',
    text: 'hello',
    purpose: 'service',
    business_basis: {
      type: 'inbound_reply',
      id: '5a8872bd-d9cb-442e-9b8e-8d67b68af33e',
    },
  },
  'send-idempotency-123456',
)
expect(sent.data.status).toBe('queued')
```

The send request must include CSRF and `Idempotency-Key`.

- [ ] **Step 2: Write failing page tests**

Cases:

```text
messages.send absent -> composer hidden
reply basis present -> composer enabled
no reply basis -> send disabled and no API call
submit -> exact body sent, returned queued message appears
API failure -> HTTP status, code and trace_id rendered
status labels cover queued/accepted/delivered/read/failed/unknown
```

- [ ] **Step 3: Implement client methods and original-route interception**

Add `sendConversationText` before the existing `listConversationMessages` handler because both share the `/messages` suffix:

```typescript
if (init?.method === 'POST' && path.endsWith('/messages')) {
  return jsonResponse(202, { data: queuedMessage, trace_id: 'message-send' })
}
if (init?.method !== 'POST' && path.startsWith('/api/v1/conversations/conversation-1/messages')) {
  return jsonResponse(200, { data: [message], page: { limit: 50, next_cursor: null } })
}
```

- [ ] **Step 4: Implement the composer without redesigning the page**

The composer is rendered only when `messages.send` is present and a conversation is selected:

```text
reply-basis selector
textarea maxlength=4096
send button with loading state
```

After success:

1. Clear the textarea.
2. Append the returned `queued` message if absent.
3. Reload conversation detail and message history to preserve server state.
4. Scroll to the newest message.

- [ ] **Step 5: Run frontend gates**

```bash
pnpm --filter @wa/api-client test
pnpm --filter @wa/api-client run typecheck
pnpm --filter @wa/api-client run lint
pnpm --filter @wa/admin test
pnpm --filter @wa/admin run typecheck
pnpm --filter @wa/admin run lint
pnpm --filter @wa/admin run build
```

Expected: PASS with only the existing UnoCSS random-port and bundle-size warnings.

### Task 6: Real Evolution acceptance and F06.02A decision

**Files:**
- Create: `docs/delivery/API06-F0602A-LOCAL-MANUAL-TEST.md`
- Modify: `docs/delivery/TASKS.md`
- Modify: `docs/progress/whatapp-development-progress.md`
- Modify: `docs/WORK-LOG.md`
- Modify: `docs/quality/ACCEPTANCE.md`
- Modify: `vue/admin/src/features/workspace/apiIntegrationRegistry.ts`

- [ ] **Step 1: Upgrade the browser acceptance schema**

Run the rev10 migration against `wa_t03_acceptance_test`, grant `messages.send` to the acceptance member, and insert an explicit local test quota bucket. Do not store credentials or PII in the repository.

- [ ] **Step 2: Start the backend, message worker and admin page**

The existing Evolution instance remains the provider. Start a separate message-worker container and confirm both workers are running.

- [ ] **Step 3: Send a real reply**

Use the existing real inbound message as `inbound_reply`, send a unique acceptance text to the user-owned second phone, and record:

```text
conversation_id
message_id
client_message_id
external_message_id
API trace_id
Evolution response
worker attempt/generation
receipt event IDs/statuses
quota reservation transition
```

- [ ] **Step 4: Replay the API request**

Submit the same `client_message_id` and body again. Expected: `202` or original-resource response for the same row, zero additional provider calls, one outbound message and one quota consumption.

- [ ] **Step 5: Restart the message worker**

Restart after `accepted/delivered/read` and run another worker pass. Expected: no duplicate provider call.

- [ ] **Step 6: Verify unknown safety**

Use an injected failing adapter in the isolated test environment. Expected:

```text
message.status = unknown
delivery_attempt.outcome = unknown
quota_reservation.status = reconciliation_required
next worker pass = no provider call
```

- [ ] **Step 7: Run final gates**

```bash
cd Service
DATABASE_URL='mysql+pymysql://root:root@127.0.0.1:3306/wa_t04_automated_test' \
  REQUIRE_MYSQL_TESTS=1 \
  .venv/bin/pytest -q
.venv/bin/ruff check app tests scripts
.venv/bin/mypy app

cd ..
pnpm --filter @wa/api-client test
pnpm --filter @wa/api-client run typecheck
pnpm --filter @wa/admin test
pnpm --filter @wa/admin run typecheck
pnpm --filter @wa/admin run lint
pnpm --filter @wa/admin run build
```

Expected: all gates PASS and generated OpenAPI artifacts are reproducible.

- [ ] **Step 8: Mark F06.02A connected only with evidence**

Update F06.02A to `connected` only after real `sendText`, status progression, API replay deduplication, worker restart safety and unknown safety pass. Keep media/template/marketing and the remaining F06.02 capabilities out of the connected claim.

## Explicitly Out of Scope

- K identity / API key sending.
- Media, template, marketing, consent and service-request APIs.
- Groups, full history and online presence.
- T05 quota-management UI, plans, subscriptions and billing.
- T10 dashboard metrics.
- Generic retry API.
- Automatic retry of `unknown`.
