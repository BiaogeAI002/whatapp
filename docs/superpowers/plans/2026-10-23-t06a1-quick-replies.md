# T06-A1 Quick Replies Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Implement tenant/organization-scoped quick replies and safe insertion into the existing conversation draft without sending a message.

**Architecture:** Add a focused `quick_replies` backend module with rev13 persistence and M-only CRUD. Reuse the existing idempotency, CSRF, ETag and cursor helpers. Replace the demo quick-replies page with a real Vue page and add a draft-only selector to `/conversations`.

**Tech Stack:** FastAPI, Pydantic v2, SQLAlchemy 2, Alembic/MySQL 8.4, Vue 3/Element Plus, generated OpenAPI TypeScript client, Vitest.

## Global Constraints

- Every endpoint is M-only.
- `organization_id=null` is tenant-wide; non-null is visible only to the same organization.
- `quick_replies.read` is required for list/detail; `quick_replies.write` for mutations.
- PATCH/DELETE require If-Match; POST requires Idempotency-Key.
- Selecting a quick reply only replaces the draft and never calls the send endpoint.
- No locale field is added in this batch because the API/data contract does not define it.
- Translation, visitor chat, keywords, WhatsApp sending and quota/billing remain out of scope.

---

### Task 1: Contract, schema and seed data

**Files:**
- Create: `Service/app/modules/quick_replies/__init__.py`
- Create: `Service/app/modules/quick_replies/models.py`
- Create: `Service/app/modules/quick_replies/schemas.py`
- Create: `Service/migrations/versions/f6b8d0c3e5a7_t06a_quick_replies.py`
- Modify: `Service/tests/conftest.py`
- Create: `Service/tests/integration/quick_replies/conftest.py`
- Create: `Service/tests/integration/quick_replies/test_quick_replies_api.py`
- Modify: `docs/api/API-CONTRACT.md`
- Modify: `docs/api/OPENAPI-31.json`

**Interfaces:**
- Produces: `QuickReply` ORM model with tenant/id/organization/title/category/body/enabled/created_by/version.
- Produces: `QuickReplyView`, `CreateQuickReplyRequest`, `PatchQuickReplyRequest`.
- Produces: migration revision `f6b8d0c3e5a7` after `e5a7c9b2d4f6`.

- [x] **Step 1: Write failing schema tests**

```python
def test_quick_reply_tables_and_permissions_exist(db_engine):
    names = set(inspect(db_engine).get_table_names())
    assert "quick_replies" in names
    with db_engine.connect() as connection:
        codes = set(connection.execute(text(
            "SELECT code FROM permissions WHERE code LIKE 'quick_replies.%'"
        )).scalars())
    assert codes == {"quick_replies.read", "quick_replies.write"}
```

- [x] **Step 2: Run schema test to verify RED**

Run:

```bash
/home/biaogeai002/desktop/worker-space/whatsapp/Service/.venv/bin/python -m pytest -q tests/integration/quick_replies/test_quick_replies_api.py::test_quick_reply_tables_and_permissions_exist
```

Expected: FAIL because `quick_replies` and rev13 do not exist.

- [x] **Step 3: Add model and migration**

Create `quick_replies` with composite tenant/id primary key, nullable organization, title/category/body, enabled, created_by, public timestamps/version, composite tenant FKs and the lookup index. Seed the two permissions and `menu.quick-replies`. Add the table to `_TABLES`.

- [x] **Step 4: Run migration and schema test**

Run migration on an isolated database:

```bash
alembic upgrade head
alembic downgrade e5a7c9b2d4f6
alembic upgrade head
alembic check
```

Expected: all commands exit 0; schema test passes.

### Task 2: Backend CRUD, scope and concurrency

**Files:**
- Create: `Service/app/modules/quick_replies/service.py`
- Create: `Service/app/modules/quick_replies/api.py`
- Modify: `Service/app/main.py`
- Modify: `Service/tests/integration/quick_replies/test_quick_replies_api.py`

**Interfaces:**
- Consumes: `QuickReply` and request/view schemas from Task 1.
- Produces: `list_quick_replies`, `get_quick_reply`, `create_quick_reply`, `patch_quick_reply`, `disable_quick_reply`.
- Produces routes: `GET/POST /api/v1/quick-replies`, `GET/PATCH/DELETE /api/v1/quick-replies/{id}`.

- [x] **Step 1: Write failing authorization and scope tests**

```python
def test_quick_replies_require_m_session_and_permissions(client):
    assert client.get("/api/v1/quick-replies").status_code == 401

def test_organization_scope_hides_other_org_reply(client, quick_reply_setup):
    other = client.get(
        f"/api/v1/quick-replies/{quick_reply_setup['other_org_id']}",
    )
    assert other.status_code == 404
```

- [x] **Step 2: Run tests to verify RED**

Run:

```bash
pytest -q tests/integration/quick_replies/test_quick_replies_api.py -k "require_m_session or scope_hides"
```

Expected: FAIL because routes/model service are absent.

- [x] **Step 3: Implement guarded CRUD**

List/detail filter by tenant and `(organization_id IS NULL OR organization_id = actor.organization_id)`. Create organization-bound rows only when the actor belongs to that organization. PATCH/DELETE resolve through the same visible scope, apply `If-Match`, increment version and update `updated_at`.

- [x] **Step 4: Run GREEN**

Run the two tests again.

Expected: PASS.

- [x] **Step 5: Write failing idempotency/CAS/soft-delete tests**

```python
def test_create_replay_and_hash_conflict(client, quick_reply_setup):
    first = create_reply(client, quick_reply_setup, key="quick-reply-idem")
    replay = create_reply(client, quick_reply_setup, key="quick-reply-idem")
    conflict = create_reply(client, quick_reply_setup, key="quick-reply-idem", title="changed")
    assert (first.status_code, replay.status_code, conflict.status_code) == (201, 200, 409)

def test_patch_and_delete_require_current_version(client, quick_reply_setup):
    reply = create_reply(client, quick_reply_setup, key="quick-reply-cas").json()["data"]
    path = f"/api/v1/quick-replies/{reply['id']}"
    missing = client.patch(path, json={"title": "更新"}, headers=quick_reply_setup["csrf_headers"])
    stale = client.patch(
        path,
        json={"title": "更新"},
        headers={**quick_reply_setup["csrf_headers"], "If-Match": '"99"'},
    )
    current = client.patch(
        path,
        json={"title": "更新"},
        headers={**quick_reply_setup["csrf_headers"], "If-Match": '"1"'},
    )
    disabled = client.delete(
        path,
        headers={**quick_reply_setup["csrf_headers"], "If-Match": '"2"'},
    )
    assert (missing.status_code, stale.status_code, current.status_code, disabled.status_code) == (
        428,
        409,
        200,
        204,
    )
```

- [x] **Step 6: Implement idempotency and ETag behavior**

Use `IdempotencyRecord` with operation `quick_reply.create`, canonical SHA-256 request hash and 24h expiry. Add `Location` and quoted `ETag` headers for create/detail/patch. DELETE sets `enabled=false`, increments version and is idempotent for already disabled rows.

- [x] **Step 7: Run backend tests**

Run:

```bash
pytest -q tests/integration/quick_replies
```

Expected: PASS.

### Task 3: OpenAPI and shared API client

**Files:**
- Modify: `Service/app/modules/quick_replies/api.py`
- Regenerate: `Service/contracts/openapi.lock.json`
- Regenerate: `packages/api-client/src/generated/schema.d.ts`
- Modify: `packages/api-client/src/client.ts`
- Modify: `packages/api-client/src/index.ts`
- Modify: `packages/api-client/tests/client.test.ts`

**Interfaces:**
- Produces API client methods: `listQuickReplies`, `getQuickReply`, `createQuickReply`, `patchQuickReply`, `disableQuickReply`.
- Create consumes `idempotencyKey`; PATCH/DELETE consume `ifMatchVersion`.

- [x] **Step 1: Write failing API client tests**

```typescript
it('manages quick replies with exact headers', async () => {
  const list = await client.listQuickReplies({ q: '欢迎', enabled: true })
  await client.createQuickReply(
    { title: '欢迎', body: '您好', enabled: true, organization_id: null },
    'quick-reply-idempotency',
  )
  await client.patchQuickReply('quick-1', { title: '更新' }, 2)
  await client.disableQuickReply('quick-1', 3)
  expect(list.data[0]?.title).toBe('欢迎')
  expect(inputs).toEqual([
    '/api/v1/quick-replies?q=%E6%AC%A2%E8%BF%8E&enabled=true',
    '/api/v1/quick-replies',
    '/api/v1/quick-replies/quick-1',
    '/api/v1/quick-replies/quick-1',
  ])
})
```

The mocked fetch must also assert `Idempotency-Key: quick-reply-idempotency` on POST and `If-Match: "2"` / `"3"` on PATCH/DELETE.

- [x] **Step 2: Run RED**

```bash
pnpm --filter @wa/api-client test
```

Expected: FAIL because methods do not exist.

- [x] **Step 3: Export OpenAPI and implement client methods**

```bash
cd Service && .venv/bin/python scripts/export_openapi.py
cd .. && pnpm --filter @wa/api-client run generate
```

Add typed methods using generated schemas and the existing CSRF-aware mutation helper.

- [x] **Step 4: Run GREEN**

```bash
pnpm --filter @wa/api-client test
pnpm --filter @wa/api-client run typecheck
pnpm --filter @wa/api-client run lint
```

Expected: all pass.

### Task 4: Real quick-replies page

**Files:**
- Create: `vue/admin/src/features/workspace/views/QuickRepliesView.vue`
- Modify: `vue/admin/src/app/router/index.ts`
- Modify: `vue/admin/src/features/workspace/catalog.ts`
- Modify: `vue/admin/src/features/workspace/apiIntegrationRegistry.ts`
- Create: `vue/admin/tests/QuickRepliesView.test.ts`

- [x] **Step 1: Write failing page tests**

Cover list render, create request, edit with ETag, disable with ETag, permission failure and trace_id display.

- [x] **Step 2: Run RED**

```bash
pnpm --filter @wa/admin test -- QuickRepliesView.test.ts
```

Expected: FAIL because component does not exist.

- [x] **Step 3: Implement real page**

Use `authStore.initialize()`, require `quick_replies.read`, expose write actions only with `quick_replies.write`, and show errors without local demo fallback. Scope choices are tenant-wide and current organization when present.

- [x] **Step 4: Run GREEN**

Run the focused test.

### Task 5: Conversation draft insertion

**Files:**
- Modify: `vue/admin/src/features/workspace/views/ConversationsView.vue`
- Modify: `vue/admin/tests/ConversationsView.test.ts`

- [x] **Step 1: Write failing insertion tests**

```typescript
it('inserts a quick reply into the draft without sending', async () => {
  api.listQuickReplies.mockResolvedValue({
    data: [{ id: 'quick-1', title: '欢迎语', body: '您好，感谢咨询。', enabled: true }],
  })
  const wrapper = await mountConversation()
  await wrapper.find('[aria-label="选择话术"]').setValue('quick-1')
  expect((wrapper.find('[aria-label="消息草稿"]').element as HTMLTextAreaElement).value)
    .toBe('您好，感谢咨询。')
  expect(api.sendConversationText).not.toHaveBeenCalled()
})

it('asks before replacing a non-empty draft', async () => {
  api.listQuickReplies.mockResolvedValue({
    data: [{ id: 'quick-1', title: '欢迎语', body: '新草稿', enabled: true }],
  })
  const wrapper = await mountConversation({ initialDraft: '已有草稿' })
  await wrapper.find('[aria-label="选择话术"]').setValue('quick-1')
  expect(ElMessageBox.confirm).toHaveBeenCalledWith(
    '当前草稿非空，确定替换为所选话术吗？',
    '替换草稿',
    expect.any(Object),
  )
})
```

- [x] **Step 2: Run RED**

```bash
pnpm --filter @wa/admin test -- ConversationsView.test.ts
```

Expected: FAIL because the selector and insertion behavior are absent.

- [x] **Step 3: Implement draft-only insertion**

Load enabled quick replies when the member has read permission. Selection sets the draft; never call `sendConversationText`. Use `ElMessageBox.confirm` when replacing non-empty text.

- [x] **Step 4: Run GREEN**

Run the focused test.

### Task 6: Documentation and acceptance

**Files:**
- Create: `docs/delivery/API07-T06A1-LOCAL-MANUAL-TEST.md`
- Modify: `docs/quality/ACCEPTANCE.md`
- Modify: `docs/quality/FLOW-WALKTHROUGHS.md`
- Modify: `docs/traceability.json`
- Modify: `docs/delivery/TASKS.md`
- Modify: `docs/delivery/FRONTEND-API-INTEGRATION-MATRIX.md`
- Modify: `docs/delivery/IMPACT-REGISTER.md`
- Modify: `docs/WORK-LOG.md`
- Modify: `docs/progress/whatapp-development-progress.md`

- [x] **Step 1: Add acceptance record**

Record CRUD, org isolation, idempotency, CAS, disabled selection and Network evidence that insertion makes no send request.

- [x] **Step 2: Run full gates**

```bash
cd Service && .venv/bin/ruff check app tests scripts
cd Service && .venv/bin/mypy app
cd Service && REQUIRE_MYSQL_TESTS=1 pytest -q tests --cov-report=json:/tmp/t06a1-coverage.json
pnpm --filter @wa/api-client test
pnpm --filter @wa/api-client run typecheck
pnpm --filter @wa/api-client run lint
pnpm --filter @wa/admin test
pnpm --filter @wa/admin run typecheck
pnpm --filter @wa/admin run lint
pnpm --filter @wa/admin run build
```

- [x] **Step 3: Verify migration and OpenAPI twice**

Expected: `alembic check` reports no new operations; two OpenAPI exports have the same SHA-256.

- [x] **Step 4: Commit**

```bash
git add <explicit T06-A1 files>
git commit -m "feat(t06): add scoped quick replies"
```

