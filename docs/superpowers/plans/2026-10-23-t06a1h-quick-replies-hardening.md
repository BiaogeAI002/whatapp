# T06-A1H Quick Replies Hardening Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Bind quick reply cursors to filters, make more than 100 replies reachable, and prevent quick reply failures from blocking the conversation workbench.

**Architecture:** Keep the existing API surface. Encode the anchor and a canonical filter fingerprint in the opaque cursor, paginate the management page, add server-side quick reply search to the composer, and isolate the optional quick reply request from core conversation loading.

**Tech Stack:** FastAPI, SQLAlchemy, Vue 3/Element Plus, Vitest, pytest.

## Global Constraints

- No database revision is added in this hardening batch.
- Cursor changes must preserve tenant isolation and reject malformed/stale/filter-mismatched tokens with 400.
- Quick reply text still never triggers message send.
- Permission/MFA policy, audit, and retention remain REV-014/DEC05 decisions.

### Task 1: Filter-bound cursor

**Files:**
- Modify: `Service/app/modules/quick_replies/service.py`
- Modify: `Service/tests/integration/quick_replies/test_quick_replies_api.py`
- Modify: `docs/api/API-CONTRACT.md`

- [x] Write tests for valid cursor continuation, changed q/enabled/organization filters, malformed cursor, and anchor outside the filter.
- [x] Run tests and confirm they fail because the cursor is still a raw UUID.
- [x] Encode `{v,anchor,filters}` as URL-safe base64; fingerprint tenant, visible organization, q, enabled, and requested organization.
- [x] Revalidate the anchor under the current tenant and filter conditions.
- [x] Run quick reply tests and confirm GREEN.

### Task 2: Quick reply management pagination

**Files:**
- Modify: `vue/admin/src/features/workspace/views/QuickRepliesView.vue`
- Modify: `vue/admin/tests/QuickRepliesView.test.ts`

- [x] Write a failing test for loading a second page with `cursor` and appending rows.
- [x] Add `nextCursor`, `loadingMore`, reset-on-filter, and `loadMore` behavior.
- [x] Run the focused component test and confirm GREEN.

### Task 3: Composer search and failure isolation

**Files:**
- Modify: `vue/admin/src/features/workspace/views/ConversationsView.vue`
- Modify: `vue/admin/tests/ConversationsView.test.ts`

- [x] Write failing tests for searching quick replies with `q` and for messages rendering when quick reply loading fails.
- [x] Fetch quick replies separately from the core conversation `Promise.all`.
- [x] Add a non-blocking warning, server-side search input, and search button.
- [x] Run focused conversation tests and confirm GREEN.

### Task 4: Acceptance and documentation

**Files:**
- Modify: `docs/delivery/API07-T06A1-LOCAL-MANUAL-TEST.md`
- Modify: `docs/delivery/IMPACT-REGISTER.md`
- Modify: `docs/delivery/REVIEW-APPROVAL-REGISTER.md`
- Modify: `docs/delivery/TASKS.md`
- Modify: `docs/WORK-LOG.md`
- Modify: `docs/progress/whatapp-development-progress.md`

- [x] Add browser acceptance for a filter-bound cursor and quick reply search.
- [x] Run focused backend and frontend tests, full Service, migration check, OpenAPI lock, Ruff, mypy, Admin test/typecheck/lint/build.
- [x] Update impact status from open risks to closed or explicitly deferred with evidence.
- [x] Commit and push the hardening batch.
