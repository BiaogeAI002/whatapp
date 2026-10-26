# F10-A Contact and Consent Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or executing-plans. Steps use checkbox syntax.

**Goal:** Implement the tenant-facing contact and consent core without imports, campaigns or external sends.

**Architecture:** A dedicated `contacts` backend module owns contact projections and append-only consent facts. Existing conversation tables remain the contact source of truth. The M session guard and permission helpers protect all routes.

**Tech Stack:** FastAPI, SQLAlchemy, Alembic, MySQL 8.4, phonenumbers, pytest, Vue 3, TypeScript, Vitest.

## Global Constraints

- Mask phone unless `contacts.pii.read`.
- Never infer WhatsApp account validity from phone parsing.
- Consent rows are append-only.
- Re-import/contact update cannot clear suppression.
- All tenant queries filter tenant before pagination.
- PATCH requires If-Match and CSRF.
- No file import, export, campaign, provider or message-send route in this batch.

---

### Task 1: rev19 schema, dependency and permissions

**Files:**
- Modify: `Service/pyproject.toml`, `Service/uv.lock`
- Modify: `Service/app/modules/conversations/models.py`
- Create: `Service/app/modules/contacts/__init__.py`
- Create: `Service/app/modules/contacts/models.py`
- Create: `Service/migrations/versions/e6b9c1d3f5a7_f10a_contact_consent.py`
- Create: `Service/tests/integration/contacts/test_rev19_migration.py`

- [ ] Add a failing isolated migration test for contact tags, consent_events indexes/FKs, four permissions and two menus.
- [ ] Add `phonenumbers` and verify RED.
- [ ] Implement rev19/model/env registration.
- [ ] Verify downgrade→upgrade→check.
- [ ] Commit.

### Task 2: contact service and API

**Files:**
- Create: `Service/app/modules/contacts/schemas.py`
- Create: `Service/app/modules/contacts/service.py`
- Create: `Service/app/modules/contacts/api.py`
- Modify: `Service/app/main.py`
- Create: `Service/tests/integration/contacts/test_contacts_api.py`

- [ ] Add failing tests for auth, permissions, masked/full phone, normalization, duplicate create, cross-tenant 404, tags and CAS patch.
- [ ] Verify RED.
- [ ] Implement list/detail/create/patch.
- [ ] Verify GREEN.
- [ ] Commit.

### Task 3: consent history and opt-out

**Files:**
- Modify contact backend files and tests.

- [ ] Add failing tests for grant/withdraw ordering, future timestamp rejection, append-only history, suppression and opt-out.
- [ ] Verify RED.
- [ ] Implement consent APIs.
- [ ] Verify GREEN.
- [ ] Commit.

### Task 4: API Client and Admin pages

**Files:**
- Modify: `packages/api-client/src/client.ts`, `src/index.ts`, generated schema
- Modify: `vue/admin/src/features/workspace/views/ContactsView.vue`
- Modify: `vue/admin/src/features/workspace/views/ConsentsView.vue`
- Modify registry and tests
- Update runtime/documentary OpenAPI and generation.

- [ ] Add failing client/component tests.
- [ ] Verify RED.
- [ ] Implement methods/pages and permission controls.
- [ ] Regenerate types and verify lock hash.
- [ ] Verify GREEN.
- [ ] Commit.

### Task 5: browser acceptance and docs

- [ ] Seed synthetic tenant/roles/contacts.
- [ ] Browser create/edit/search, consent grant/withdraw and opt-out.
- [ ] Record effective state and screenshots.
- [ ] Update contract/model/acceptance/tasks/impact/traceability/work log.
- [ ] Commit.

### Task 6: full gate and review

- [ ] Run real-MySQL backend, coverage, Ruff, mypy and migration check.
- [ ] Run API Client/Admin test/typecheck/lint/build.
- [ ] Run final branch review and finishing workflow.
