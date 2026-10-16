# Frontend API Integration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the Vue admin frontend consume the existing API01–API03 backend through one typed API client, establish the reusable transport boundary for later API groups, and leave every unimplemented business area visibly in local demo mode.

**Architecture:** Extend `@wa/api-client` as the only network boundary. Keep generated OpenAPI types authoritative, add small domain methods that return typed envelopes, and keep authentication/session state in an admin auth store that the router and views consume. Replace local demo reads/writes only for endpoints that already exist; for API04–API22, record adapter contracts and preserve the current local state machines without claiming backend integration.

**Tech Stack:** Vue 3, TypeScript, Vite, Vue Router, Element Plus, Vitest, `@wa/api-client`, FastAPI OpenAPI lock artifact.

**Spec:** `docs/api/API-CONTRACT.md` (§1, §2, API01–API03), `docs/api/OPENAPI-31.json`, `Service/contracts/openapi.lock.json`, `docs/delivery/FRONTEND-INTEGRATION-MAP.md`, `vue/README.md`, and `packages/api-client/README.md`.

## Global Constraints

- `packages/api-client/` is the only frontend network boundary; application code must not write bare `fetch` calls.
- `packages/api-client/src/generated/` is generated from `Service/contracts/openapi.lock.json`; never edit it manually.
- Every API method must use the generated DTO types or a type derived from them; do not invent response fields outside the contract.
- Every request carries `credentials: 'include'` and `X-Request-ID`; errors are exposed as `ApiError`.
- Mutating requests that require CSRF must obtain and send the current CSRF token; the client must not silently retry a mutation.
- Mutating resource updates use `If-Match` and surface 428/409 as actionable conflicts; stale local demo data must not overwrite API data.
- Idempotent business commands use an explicit `Idempotency-Key`; the client must not generate a new key while retrying an unknown mutation result.
- 401, 403, 404, 409, 428, 429 and 503 retain their server meaning; the UI must not turn them into generic success or retry blindly.
- API04–API22 remain local demonstrations until their backend contract and implementation are available; F22 remains sandbox-only.
- Existing unrelated changes must remain untouched, including `Service/app/modules/identity/api.py`, `vue/admin/vite.config.ts`, `.playwright-cli/`, and `design/`.
- No real message sending, provider authorization, payment, fulfilment, arbitrary network probing, shell execution or database restore is introduced by this plan.

## Review Focus

- A failed or unknown mutation must keep its original idempotency key and show a reconciliation state instead of issuing a duplicate command.
- A 401 response must clear the local authenticated view and route to login without looping when the login page itself loads.
- A 403 response must preserve the server denial and never fall back to local demo data that looks successful.
- A 409/428 response must keep the editor dirty and require a fresh GET before retrying the write.
- A rotated session or tenant switch must cause the next write to fetch a fresh CSRF token rather than reuse the old one.

---

### Task 1: Freeze the API integration inventory

**Files:**
- Create: `docs/delivery/FRONTEND-API-INTEGRATION-MATRIX.md`
- Modify: `docs/delivery/FRONTEND-INTEGRATION-MAP.md`
- Modify: `docs/progress/whatapp-development-progress.md`
- Test: documentation review commands only

**Interfaces:**
- Produces a single matrix consumed by Tasks 2–6.
- Defines each frontend domain as `connected`, `adapter-ready`, or `demo-only`.
- Records exact API path, client method, current page, demo store, auth requirement, mutation preconditions and stop reason.

- [x] **Step 1: Record the current contract inventory**

Create a matrix with these rows:

| Domain | Current state | First client methods | Frontend state |
|---|---|---|---|
| API01 identity | implemented backend | `loginTenant`, `verifyTenantMfa`, `getMe`, `logout`, `getCsrf`, `listSessions`, `revokeSession` | connect |
| API02 tenants/org/members | implemented backend | `listOrganizations`, `createOrganization`, `updateOrganization`, `disableOrganization`, `listMembers`, `updateMember`, `issueInvitation`, `getInvitation` | connect |
| API03 roles/support access | contract and backend scope available in generated artifacts | `listRoles`, `listPermissions`, `listMenus`, later support methods | adapter-ready until page-specific backend verification |
| API04–API09 | no approved implementation for these pages | no live methods | demo-only |
| API10 contacts/import | contract planned or incomplete | no live methods | demo-only |
| API12–API16 | frontend pages and local stores exist | no live methods | demo-only |
| API17–API20 | frontend pages and local stores exist | no live methods | demo-only |
| API21 logs/jobs/privacy | existing log files/CLI do not equal API21 | no live methods | demo-only |
| API22 sandbox shop | frontend state machine exists | no live methods | demo-only |

For each row include the explicit reason a page must not claim backend integration.

- [x] **Step 2: Add the data-flow and fallback rules**

Document this rule in the matrix:

```text
API success -> render API DTO
API loading -> render loading state
API empty -> render empty state
API 401 -> clear auth state and route to /login
API 403 -> render permission denied
API 409/428 -> keep draft and require refresh
API unavailable for a domain -> keep local demo state with “本地演示，等待后端 API” label
```

- [x] **Step 3: Review for contract drift**

Run:

```bash
rg -n "fetch\\(|axios|API[0-9]{2}|demo-only|adapter-ready|connected" docs/delivery/FRONTEND-API-INTEGRATION-MATRIX.md
git diff --check
```

Expected: every domain has one state, every connected path names a generated contract source, and no unfinished placeholder markers remain.

- [x] **Step 4: Commit the inventory**

```bash
git add docs/delivery/FRONTEND-API-INTEGRATION-MATRIX.md docs/delivery/FRONTEND-INTEGRATION-MAP.md docs/progress/whatapp-development-progress.md
git commit -m "docs: map frontend api integration boundaries"
```

---

### Task 2: Add the shared API transport preconditions

**Files:**
- Modify: `packages/api-client/src/client.ts`
- Modify: `packages/api-client/src/index.ts`
- Modify: `packages/api-client/tests/client.test.ts`
- Modify: `packages/api-client/README.md`

**Interfaces:**
- Consumes: generated `components` types and the existing `Envelope<T>`.
- Produces:

```ts
export interface MutationOptions {
  csrf?: boolean
  ifMatch?: string
  idempotencyKey?: string
}

export interface ApiErrorDetails {
  details?: unknown
  traceId?: string
  retryAfterSeconds?: number
}

ApiClient.getCsrf(): Promise<Envelope<components['schemas']['CsrfView']>>
ApiClient.request<T>(path: string, init?: RequestInit, options?: MutationOptions): Promise<T>
```

- [x] **Step 1: Write failing transport tests**

Add tests that assert:

```ts
await client.getCsrf()
expect(capturedHeaders).toMatchObject({
  Accept: 'application/json',
  'X-Request-ID': expect.any(String),
})

await client.request('/resource/1', { method: 'PATCH' }, {
  csrf: true,
  ifMatch: '"7"',
  idempotencyKey: 'operation-123456',
})
expect(capturedHeaders).toMatchObject({
  'X-CSRF-Token': 'csrf-1',
  'If-Match': '"7"',
  'Idempotency-Key': 'operation-123456',
})
```

Also assert that an error envelope preserves `trace_id`, `details` and numeric `Retry-After`.

- [x] **Step 2: Run the tests and observe RED**

Run:

```bash
pnpm --filter @wa/api-client test -- client.test.ts
```

Expected: FAIL because `getCsrf`, mutation options and extended `ApiError` fields do not exist.

- [x] **Step 3: Implement the smallest transport extension**

Keep `request` private only if domain methods can pass the options; otherwise expose a narrow `request` method without exposing response parsing internals. Add headers only when the corresponding option is present. Fetch `/api/v1/auth/csrf` once per client session and cache only the current token; provide `clearCsrf()` for logout or tenant switching.

Do not add automatic retries to POST/PATCH/DELETE. Preserve non-JSON fallback behavior and make `ApiError.traceId`, `ApiError.details` and `ApiError.retryAfterSeconds` optional.

- [x] **Step 4: Run the focused client tests and verify GREEN**

Run:

```bash
pnpm --filter @wa/api-client test -- client.test.ts
pnpm --filter @wa/api-client typecheck
pnpm --filter @wa/api-client lint
```

Expected: all client tests pass and the package checks exit 0.

- [x] **Step 5: Document the request rules**

Update `packages/api-client/README.md` with exact examples for `If-Match`, `Idempotency-Key`, CSRF refresh, 409/428 handling and no-retry unknown mutation results.

---

### Task 3: Complete API01 auth/session client and auth state

**Files:**
- Modify: `packages/api-client/src/client.ts`
- Modify: `packages/api-client/src/index.ts`
- Modify: `packages/api-client/tests/client.test.ts`
- Create: `vue/admin/src/features/auth/authStore.ts`
- Create: `vue/admin/tests/AuthStore.test.ts`
- Modify: `vue/admin/src/features/auth/views/LoginView.vue`
- Modify: `vue/admin/src/features/auth/views/RegisterView.vue`
- Modify: `vue/admin/src/app/router/index.ts`
- Modify: `vue/admin/src/app/layout/LayoutView.vue`

**Interfaces:**
- Consumes: Task 2 transport options and generated API01 DTOs.
- Produces:

```ts
export type AuthStatus = 'unknown' | 'checking' | 'authenticated' | 'unauthenticated'
export interface AuthStore {
  status: AuthStatus
  session: SessionView | undefined
  initialize(): Promise<void>
  login(body: LoginRequest): Promise<SessionView | ChallengeView>
  verifyMfa(body: MfaVerifyRequest): Promise<SessionView>
  refresh(): Promise<SessionView>
  logout(): Promise<void>
}
```

- [x] **Step 1: Write failing API01 method tests**

Add client tests for:

```ts
getMe() -> GET /api/v1/auth/me
getCsrf() -> GET /api/v1/auth/csrf
logout() -> POST /api/v1/auth/logout with X-CSRF-Token
listSessions() -> GET /api/v1/auth/sessions
revokeSession(id) -> DELETE /api/v1/auth/sessions/{id} with CSRF
```

Assert response envelopes, credentials, request methods and the absence of session secrets in client return types.

- [x] **Step 2: Run API01 tests and observe RED**

Run:

```bash
pnpm --filter @wa/api-client test -- client.test.ts
```

Expected: FAIL because the methods do not exist.

- [x] **Step 3: Implement API01 methods**

Use generated operation DTOs and exact paths from `Service/contracts/openapi.lock.json`. `logout` and `revokeSession` must call the CSRF-aware mutation helper. `logout` must clear the cached CSRF token after a successful response.

- [x] **Step 4: Write failing auth-store tests**

Cover:

- initial `unknown -> checking -> authenticated` after `/auth/me`;
- 401 from `/auth/me` produces `unauthenticated`;
- login returning `challenge_kind: "mfa"` keeps the store unauthenticated until MFA verification;
- logout clears session and CSRF state;
- a failed API request never creates a fake authenticated session.

- [x] **Step 5: Implement the auth store and router guard**

Initialize the store once before protected navigation. `/login` and `/register` remain public. Routes with `meta.requiresAuth: true` wait for `initialize()` and redirect to `/login` with a return path on 401. The dashboard and routes whose registry state is `demo-only` remain accessible from the existing “进入前端演示” link without a session; they render local demo data and must not mutate auth state. Connected API routes show an explicit login gate when opened in demo mode.

- [x] **Step 6: Integrate login, registration and layout session controls**

Login and MFA views call the store methods. Registration continues to use invitation acceptance. Layout logout calls the store and clears all local demo stores only after successful logout or an already-expired session.

- [x] **Step 7: Run API01 and admin tests**

Run:

```bash
pnpm --filter @wa/api-client test
pnpm --filter @wa/admin exec vitest run tests/LoginView.test.ts tests/RegisterView.test.ts tests/AuthStore.test.ts tests/App.test.ts --maxWorkers=1 --minWorkers=1
```

Expected: all tests pass with no route-loop failures.

---

### Task 4: Connect API02 organizations and members

**Files:**
- Modify: `packages/api-client/src/client.ts`
- Modify: `packages/api-client/src/index.ts`
- Modify: `packages/api-client/tests/client.test.ts`
- Modify: `vue/admin/src/features/workspace/views/OrganizationsView.vue`
- Modify: `vue/admin/src/features/workspace/views/MembersView.vue`
- Modify: `vue/admin/src/features/workspace/organizationDemo.ts`
- Create: `vue/admin/src/features/workspace/organizationApiAdapter.ts`
- Create: `vue/admin/tests/OrganizationApiAdapter.test.ts`

**Interfaces:**
- Consumes: Task 2 mutation options and Task 3 authenticated session.
- Produces:

```ts
type OrganizationListEnvelope = components['schemas']['ListEnvelope_OrganizationView_']
type MemberListEnvelope = components['schemas']['ListEnvelope_MemberView_']
type OrganizationEnvelope = Envelope<components['schemas']['OrganizationView']>
type MemberEnvelope = Envelope<components['schemas']['MemberView']>
type InvitationEnvelope = Envelope<components['schemas']['InvitationView']>

listOrganizations(input?: { limit?: number; cursor?: string }): Promise<OrganizationListEnvelope>
createOrganization(input: CreateOrganizationRequest, idempotencyKey: string): Promise<OrganizationEnvelope>
updateOrganization(id: string, input: PatchOrganizationRequest, version: number, idempotencyKey: string): Promise<OrganizationEnvelope>
disableOrganization(id: string, idempotencyKey: string): Promise<OrganizationEnvelope>
listMembers(input?: { limit?: number; cursor?: string }): Promise<MemberListEnvelope>
updateMember(id: string, input: PatchMemberRequest, version: number, idempotencyKey: string): Promise<MemberEnvelope>
issueInvitation(input: CreateMemberInvitationRequest, idempotencyKey: string): Promise<InvitationIssueEnvelope>
getInvitation(id: string): Promise<InvitationEnvelope>
```

- [x] **Step 1: Write failing client and adapter tests**

Assert exact paths, query parameters, CSRF headers, If-Match values, idempotency keys, and DTO extraction. Add adapter tests for:

- API list success replacing the local table rows;
- 403 preserving permission denied state;
- 409/428 preserving a dirty editor and requiring refresh;
- invitation 202 exposing only the one-time token returned by the API;
- cursor pagination not being treated as an unbounded list.

- [x] **Step 2: Run tests and observe RED**

Run:

```bash
pnpm --filter @wa/api-client test -- client.test.ts
pnpm --filter @wa/admin exec vitest run tests/OrganizationApiAdapter.test.ts --maxWorkers=1 --minWorkers=1
```

Expected: FAIL because the domain methods and adapter do not exist.

- [x] **Step 3: Implement API02 methods**

Use exact generated request and response types. Send `If-Match: "<version>"` for organization and member updates. Send `Idempotency-Key` for create, invitation and other mutating commands. Preserve the organization disable route exception: it uses server-side row-count CAS and has no client If-Match requirement.

- [x] **Step 4: Implement the API adapter**

The adapter owns loading, empty, error, permission-denied and conflict state. It must never merge a successful API response with stale demo rows. Keep `organizationDemo.ts` as an explicit fallback only when the adapter is constructed in `demo` mode.

- [x] **Step 5: Integrate the two pages**

Default admin behavior uses API mode when an authenticated session exists. Without a session, organization and member pages remain explicitly labeled local demo pages. No separate mode switch is needed: authentication selects API mode, while the existing demo entry remains unauthenticated. Organization and member writes refresh the affected row from the returned DTO and preserve the returned `version`.

- [x] **Step 6: Run focused and full frontend checks**

Run:

```bash
pnpm --filter @wa/api-client test
pnpm --filter @wa/admin exec vitest run tests/OrganizationDemo.test.ts tests/OrganizationApiAdapter.test.ts tests/Workspace.test.ts --maxWorkers=1 --minWorkers=1
```

Expected: connected API mode and explicit demo mode both pass without cross-test state leakage.

---

### Task 5: Define API03 adapter boundary without claiming unsupported integration

**Files:**
- Create: `vue/admin/src/features/workspace/accessApiAdapter.ts`
- Create: `vue/admin/tests/AccessApiAdapter.test.ts`
- Modify: `packages/api-client/src/client.ts`
- Modify: `packages/api-client/src/index.ts`
- Modify: `packages/api-client/tests/client.test.ts`
- Modify: `docs/delivery/FRONTEND-API-INTEGRATION-MATRIX.md`

**Interfaces:**
- Produces:

```ts
type RoleListEnvelope = components['schemas']['ListEnvelope_RoleView_']
type PermissionListEnvelope = components['schemas']['ListEnvelope_PermissionView_']
type MenuListEnvelope = components['schemas']['ListEnvelope_MenuView_']

listRoles(): Promise<RoleListEnvelope>
listPermissions(): Promise<PermissionListEnvelope>
listMenus(): Promise<MenuListEnvelope>
```

- [x] **Step 1: Write failing API03 contract tests**

Assert that methods use the generated API03 paths and that an unavailable endpoint produces an explicit `adapter-ready` state. Do not add fake support-session or role mutation success paths when the page-specific backend implementation is not verified.

- [x] **Step 2: Run tests and observe RED**

Run:

```bash
pnpm --filter @wa/api-client test -- client.test.ts
pnpm --filter @wa/admin exec vitest run tests/AccessApiAdapter.test.ts --maxWorkers=1 --minWorkers=1
```

Expected: FAIL because the API03 client methods and adapter do not exist.

- [x] **Step 3: Implement read-only API03 methods and adapter**

Add only methods whose paths and DTOs are present in the generated contract. Expose `connected`, `permissionDenied`, `unavailable` and `demo` states. Leave role editing and support access in the existing local demo until the backend endpoint behavior is verified by integration tests.

- [x] **Step 4: Update progress records**

Mark API03 as partially connected only for verified reads. Keep unsupported writes and support access dark in Mermaid and the integration matrix.

---

### Task 6: Add the adapter registry for API04–API22

**Files:**
- Create: `vue/admin/src/features/workspace/apiIntegrationRegistry.ts`
- Create: `vue/admin/tests/ApiIntegrationRegistry.test.ts`
- Modify: `docs/delivery/FRONTEND-API-INTEGRATION-MATRIX.md`
- Modify: `docs/delivery/FRONTEND-INTEGRATION-MAP.md`
- Modify: `docs/progress/whatapp-development-progress.md`

**Interfaces:**
- Produces:

```ts
export type IntegrationState = 'connected' | 'adapter-ready' | 'demo-only'
export interface IntegrationRecord {
  feature: string
  apiGroup: string
  state: IntegrationState
  pageIds: string[]
  demoStore?: string
  apiMethods: string[]
  reason: string
}
export const frontendIntegrationRegistry: readonly IntegrationRecord[]
```

- [x] **Step 1: Write failing registry tests**

Assert:

- F01 is `connected`;
- verified API02 reads are `connected`;
- F04–F22 do not claim `connected` without a corresponding generated method and backend verification;
- F21 and F22 retain `demo-only` behavior;
- every catalog page is covered by exactly one registry record.

- [x] **Step 2: Run tests and observe RED**

Run:

```bash
pnpm --filter @wa/admin exec vitest run tests/ApiIntegrationRegistry.test.ts --maxWorkers=1 --minWorkers=1
```

Expected: FAIL because the registry does not exist.

- [x] **Step 3: Implement the registry and replace scattered labels**

Use the registry as the source for integration status labels in the Dashboard and integration matrix. Preserve feature-specific safety copy already present in F18–F22 pages.

- [x] **Step 4: Verify no unsupported page is presented as live**

Run:

```bash
rg -n "API.*✅|已接入|connected" vue/admin/src docs/delivery/FRONTEND-API-INTEGRATION-MATRIX.md docs/progress/whatapp-development-progress.md
```

Expected: every positive integration claim maps to a registry entry and a generated API method.

---

### Task 7: Complete the integration boundary verification

**Files:**
- Verify all files changed by Tasks 1–6.
- Modify: `docs/progress/whatapp-development-progress.md` with final evidence.

- [x] **Step 1: Run API client checks**

```bash
pnpm --filter @wa/api-client run generate
git diff --exit-code packages/api-client/src/generated
pnpm --filter @wa/api-client lint
pnpm --filter @wa/api-client typecheck
pnpm --filter @wa/api-client test
```

Expected: generated types have no drift and all API client checks pass.

- [x] **Step 2: Run admin checks**

```bash
pnpm --filter @wa/admin typecheck
pnpm --filter @wa/admin lint
pnpm --filter @wa/admin exec vitest run --maxWorkers=1 --minWorkers=1
pnpm --filter @wa/admin build
git diff --check
```

Expected: all commands exit 0. The existing bundle-size warning may remain documented.

- [x] **Step 3: Perform the final boundary audit**

Confirm:

- no application view contains a bare `fetch` or `axios`;
- no API04–API22 page claims real backend integration;
- 401/403/409/428/429/503 behaviors remain distinct;
- mutation unknown results do not auto-retry;
- F22 still has no real payment or fulfilment call;
- F21 still has no web shell, database upload or blind replay action;
- existing local demo stores remain resettable and isolated.

- [x] **Step 4: Record the stopping point**

Update the progress document to state:

```text
前端 API 接入基础层、API01 和已验证 API02 读取/写入已完成；
API03 仅标记已验证读取；
API04–API22 保留专项页面、本地状态机和适配器边界；
下一阶段需要独立批准后端业务 API 实现与真实联调。
```

Do not claim that the whole product is backend-connected.

## Execution status (2026-10-16)

All seven tasks are complete and recorded in the SDD ledger:

- `66e8139` — integration matrix and JSON contract boundary.
- `da38d81` — contract-aware API transport.
- `c50b5b7` — API01 authentication/session state.
- `367c524` — API02 organization/member flows.
- `fc69f70` — API03 verified read adapters.
- `36f208c` — integration registry and Dashboard labels.
- `d4f5054` — final progress record and verification.

Implementation rulings:

- API02 connected pages are `members` and `organizations`; `tenants` and `domains` remain `demo-only` because their Client methods and page adapters were not implemented.
- API03 remains `adapter-ready`: roles, permissions and menus have read adapters; role writes, resource grants and support access remain local/demo.
- Authentication selects API mode for organization/member pages; an unauthenticated page uses the existing local demo entry instead of exposing a separate mode switch.
- Browser acceptance remains unavailable in the current environment because Chromium lacks `libglib-2.0.so.0`.
