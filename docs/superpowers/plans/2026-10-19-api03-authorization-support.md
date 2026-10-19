# API03 Authorization and Support Access Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Complete frontend API03 for resource grants, support access approval, and independent S support sessions while preserving M/P/S authorization boundaries and the existing JSON contract.

**Architecture:** Extend `@wa/api-client` with generated DTO methods, add focused grant/support adapters, replace the generic support-access page with boundary-aware views, and keep unsupported actions disabled.

**Spec:** `docs/api/API-CONTRACT.md` API03, `docs/architecture/STATES.md`, `Service/app/modules/identity/api.py`, `platform_tenants_api.py`, and `support_api.py`.

## Global Constraints

- M, P and S use separate cookies and stores; never reuse a tenant M token as P or S authentication.
- Resource grants are tenant scoped and require server permission checks.
- Support approval uses `If-Match`; approved scope must be a subset of the request; self-approval is rejected by the server.
- Support session creation returns a dedicated S session; S only reads registered resources within the approved scope.
- Mutations use CSRF and `Idempotency-Key`; approval also uses `If-Match`.
- 201/202/204 and JSON envelopes follow the existing contract.
- F04–F22 remain demo-only.

## Review Focus

- Stale approval versions preserve the pending request and show conflict.
- Grant scope outside the requested resource is rejected before and after submission.
- M/P cookies cannot create or read an S session through the wrong client method.
- S logout sends S CSRF and only clears the matching support session.
- 202/201 responses are not treated as completed external actions.

### Task 1: API03 client methods and adapters

- Add TDD coverage for grant create/revoke, support request list/create, approval, S session creation, S CSRF, S reads and S logout.
- Implement exact generated-type methods and separate tenant/platform/support CSRF scopes.
- Implement adapters with ready, pending, forbidden, conflict and unavailable states.

### Task 2: Resource grant frontend

- Add a dedicated resource grant page and route.
- Implement grant creation and revocation through the adapter.
- Keep tenant scope and server errors explicit.

### Task 3: Support request and approval frontend

- Add a dedicated support access page and route.
- Implement P request creation and M pending-list/approval/rejection flows.
- Preserve drafts on 409/428 and never infer authorization from demo roles.

### Task 4: S support session and read-only surface

- Add an independent support auth store and S session page.
- Implement S CSRF, registered member/organization reads, wrong-cookie rejection and S logout.
- Disable all S write controls.

### Task 5: API03 acceptance and documentation closure

- Update the integration registry, API matrix, delivery map, progress document and this plan.
- Run generated contract drift, API Client tests, Admin tests, typecheck, lint, build and diff checks.
- Keep F04–F22 demo-only and record the remaining business domains.

## Execution status (2026-10-19)

- Task 1: complete — API Client grant/support methods, scoped CSRF and adapters; focused tests pass.
- Task 2: complete — resource grant page, routing and API03 registry integration.
- Task 3: complete — support request/approval page and conflict-preserving adapter.
- Task 4: complete — independent S support store and read-only support session page.
- Task 5: in progress — focused tests, typecheck, lint and documentation sync pass; full browser/page acceptance remains before marking support flows fully connected.

Current state: resource grants are connected; support access and S session code/tests are complete but remain `adapter-ready` because browser acceptance is blocked by the container: Chrome distribution is absent, installing dependencies requires root, and `libglib-2.0.so.0` is unavailable. F01–F03 are frozen at this boundary.
