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

- [x] Add a failing isolated migration test for contact tags, consent_events indexes/FKs, four permissions and two menus.
- [x] Add `phonenumbers` and verify RED.
- [x] Implement rev19/model/env registration.
- [x] Verify downgrade→upgrade→check.
- [x] Commit.

### Task 2: contact service and API

**Files:**
- Create: `Service/app/modules/contacts/schemas.py`
- Create: `Service/app/modules/contacts/service.py`
- Create: `Service/app/modules/contacts/api.py`
- Modify: `Service/app/main.py`
- Create: `Service/tests/integration/contacts/test_contacts_api.py`

- [x] Add failing tests for auth, permissions, masked/full phone, normalization, duplicate create, cross-tenant 404, tags and CAS patch.
- [x] Verify RED.
- [x] Implement list/detail/create/patch.
- [x] Verify GREEN.
- [x] Commit.

### Task 3: consent history and opt-out

**Files:**
- Modify contact backend files and tests.

- [x] Add failing tests for grant/withdraw ordering, future timestamp rejection, append-only history, suppression and opt-out.
- [x] Verify RED.
- [x] Implement consent APIs and out-of-order latest-state derivation.
- [x] Verify GREEN.
- [x] Commit.

### Task 4: API Client and Admin pages

**Files:**
- Modify: `packages/api-client/src/client.ts`, `src/index.ts`, generated schema
- Modify: `vue/admin/src/features/workspace/views/ContactsView.vue`
- Modify: `vue/admin/src/features/workspace/views/ConsentsView.vue`
- Modify registry and tests
- Update runtime/documentary OpenAPI and generation.

- [x] Add failing client/component tests.
- [x] Verify RED.
- [x] Implement methods/pages and permission controls.
- [x] Regenerate types and verify lock hash.
- [x] Verify GREEN.
- [x] Commit.

### Task 5: browser acceptance and docs

- [x] Seed synthetic tenant/roles/contacts.
- [x] Browser create/edit/search, consent grant/withdraw and opt-out.
- [x] Record effective state and screenshots.
- [x] Update contract/model/acceptance/tasks/impact/traceability/work log.
- [x] Commit.

### Task 6: full gate and review

- [x] Run real-MySQL backend, coverage, Ruff, mypy and migration check.
- [x] Run API Client/Admin test/typecheck/lint/build.
- [x] Run local final branch review and finishing workflow; REV-016 independent GPT review remains pending until quota recovers.
