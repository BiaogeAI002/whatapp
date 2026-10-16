# F22 Sandbox Shop Frontend Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the current minimal F22 commerce placeholder with a complete sandbox product, order confirmation, checkout, and result frontend that stops at the API22 integration boundary.

**Architecture:** Add an isolated `shopDemo` local state machine instead of extending F17 billing state. The page consumes immutable product and fictional delivery profile seeds, creates integer-minor-unit order snapshots, and permits only sandbox payment transitions. The view remains one responsive pure-admin/Element Plus workspace page with product, confirmation, checkout, and terminal-result stages.

**Tech Stack:** Vue 3, TypeScript, Element Plus, Vitest, existing pure-admin workspace shell.

**Spec:** `docs/superpowers/plans/2026-09-13-whatsapp-platform-v1.md` (F22/T13/D06), `docs/quality/FLOW-WALKTHROUGHS.md` (F22.01-F22.03), `docs/quality/CONTROL-ACCEPTANCE.md` (BC090-BC094), `docs/architecture/STATES.md` (SM13), `docs/api/API-CONTRACT.md` (API22).

## Global Constraints

- Frontend-only implementation: do not add or call business backend endpoints.
- Every product, merchant, receiver, phone and address is fictional and visibly marked as sandbox data.
- Use integer minor currency units; never accept a client-supplied unit price, shipping amount or total.
- Quantity is an integer from 1 through 99.
- Snapshot product, merchant, specification, purchase notice, delivery profile, unit price and shipping when creating an order.
- Order states are `pending / paying / paid / failed / cancelled / expired`; terminal states never revive.
- Simulated success and failure are the only payment methods; do not collect bank card, wallet, WhatsApp or other external credentials.
- No real charging, refunding, inventory, shipping, fulfilment, third-party logos or external payment requests.
- Keep existing unrelated workspace modifications untouched.

## Review Focus

- Quantity `0`, `100`, decimal and negative values must be rejected without creating an order.
- A stale product version must produce a reconfirmation conflict instead of silently using a new price.
- Reusing one idempotency key with changed input must fail; identical input must return the original order.
- A payment event after cancel or expiry must fail and leave the terminal order unchanged.
- Reopening or rotating the local view must not extend `expiresAt`; countdown derives from the stored expiry.

---

### Task 1: Add the sandbox commerce state machine

**Files:**
- Create: `vue/admin/src/features/workspace/shopDemo.ts`
- Create: `vue/admin/tests/ShopDemo.test.ts`

**Interfaces:**
- Produces: `createShopDemo()` and singleton `shopDemo`.
- Produces: `DemoProduct`, `DemoDeliveryProfile`, `DemoOrder`, `DemoOrderStatus`, `SimulatedPaymentMethod`.
- Produces: `createOrder(input)`, `startPayment(id, expectedVersion, method, operationKey)`, `resolvePayment(id, expectedVersion, outcome, eventKey)`, `cancelOrder(id, expectedVersion)`, `expireOrder(id, expectedVersion)`, `remainingSeconds(id, nowMs)`, and `reset()`.

- [ ] **Step 1: Write failing state-machine tests**

Add tests that assert:

```ts
const order = store.createOrder({
  productId: 'demo-product-service-kit',
  expectedProductVersion: 3,
  quantity: 2,
  deliveryProfileId: 'demo-delivery-north',
  idempotencyKey: 'create-order-1',
})
expect(order.subtotalMinor).toBe(50000)
expect(order.shippingMinor).toBe(8000)
expect(order.amountMinor).toBe(58000)
expect(order.productSnapshot.unitPriceMinor).toBe(25000)
expect(order.deliverySnapshot.fictional).toBe(true)
```

Cover invalid quantities, stale product versions, idempotent duplicate creation, conflicting duplicate creation, payment success/failure, cancellation, expiry, repeated identical events and conflicting events after terminal states.

- [ ] **Step 2: Run the new tests and observe RED**

Run: `pnpm --filter @wa/admin exec vitest run tests/ShopDemo.test.ts --maxWorkers=1 --minWorkers=1`

Expected: FAIL because `shopDemo.ts` does not exist.

- [ ] **Step 3: Implement typed immutable seeds and order snapshots**

Use these public types:

```ts
export type DemoOrderStatus = 'pending' | 'paying' | 'paid' | 'failed' | 'cancelled' | 'expired'
export type SimulatedPaymentMethod = 'simulated_success' | 'simulated_failure'

export interface CreateDemoOrderInput {
  productId: string
  expectedProductVersion: number
  quantity: number
  deliveryProfileId: string
  idempotencyKey: string
}
```

`CreateDemoOrderInput` intentionally contains no client amount or free-form address. Seed one ¥250.00 product with ¥80.00 shipping and at least two fictional delivery profiles. Store all money as CNY minor units.

- [ ] **Step 4: Implement legal state transitions and deduplication**

Rules:

```text
create -> pending
pending -> paying -> paid | failed
pending | paying -> cancelled
pending | paying -> expired
paid | failed | cancelled | expired -> terminal
```

Check `expectedVersion` before every command. An identical `operationKey` or `eventKey` returns the previous result; the same key with different parameters throws a conflict. `remainingSeconds` reads the stored `expiresAt` and never mutates it.

- [ ] **Step 5: Run the focused tests and observe GREEN**

Run: `pnpm --filter @wa/admin exec vitest run tests/ShopDemo.test.ts --maxWorkers=1 --minWorkers=1`

Expected: all F22 state-machine tests pass.

---

### Task 2: Replace the placeholder with the complete F22 page

**Files:**
- Modify: `vue/admin/src/features/workspace/views/CommerceView.vue`
- Modify: `vue/admin/src/workspace.css`
- Modify: `vue/admin/src/app/layout/LayoutView.vue`
- Test: `vue/admin/tests/ShopDemo.test.ts`

**Interfaces:**
- Consumes: the `shopDemo` singleton and types from Task 1.
- Produces: a four-stage local flow: `catalog -> confirmation -> checkout -> result`.

- [ ] **Step 1: Add failing source-contract tests for the page**

Read `CommerceView.vue` as text and assert it contains the explicit sandbox warning, fictional delivery selection, amount snapshot, countdown, simulated success/failure choices, cancel action, terminal result, and customer-service entry. Assert it does not contain card number, CVV, real payment provider branding, `v-html`, `innerHTML`, or external checkout URLs.

- [ ] **Step 2: Run focused tests and observe RED**

Run: `pnpm --filter @wa/admin exec vitest run tests/ShopDemo.test.ts --maxWorkers=1 --minWorkers=1`

Expected: FAIL because the existing page lacks the complete staged experience.

- [ ] **Step 3: Build the product and confirmation stages**

The catalog stage shows a licensed placeholder, fictional merchant, fixed specification, delivery area, description, purchase notice and integer-formatted price. The confirmation stage allows quantity 1-99 and selection only from seeded fictional profiles, then shows subtotal, shipping and total before order creation.

- [ ] **Step 4: Build checkout and terminal-result stages**

Checkout displays the immutable order number, snapshots, stored expiry countdown and two clearly named simulated methods. Disable payment once expired or terminal. Success, failure, cancellation and expiry each render a distinct result and offer “create a new sandbox order”; no action revives the old order.

- [ ] **Step 5: Add safe customer-service and responsive behavior**

The floating customer-service entry opens an in-page drawer explaining that support is for this fictional order and never asks for payment or WhatsApp credentials. On small screens it must not cover quantity, create-order, payment or cancel controls.

- [ ] **Step 6: Reset local state from the existing global demo reset**

Import `shopDemo` in `LayoutView.vue` and call `shopDemo.reset()` alongside the other demo stores.

- [ ] **Step 7: Run focused tests and observe GREEN**

Run: `pnpm --filter @wa/admin exec vitest run tests/ShopDemo.test.ts --maxWorkers=1 --minWorkers=1`

Expected: all state and source-contract tests pass.

---

### Task 3: Mark F22 as a dedicated page and update delivery records

**Files:**
- Modify: `vue/admin/src/features/workspace/catalog.ts`
- Modify: `vue/admin/src/app/router/index.ts`
- Modify: `vue/admin/tests/Workspace.test.ts`
- Modify: `docs/delivery/FRONTEND-INTEGRATION-MAP.md`
- Modify: `docs/progress/whatapp-development-progress.md`

**Interfaces:**
- Consumes: the F22 page and state machine from Tasks 1-2.
- Produces: catalog kind `demo-shop`, a dedicated lazy route mapping, green F22 frontend progress, and an unchanged dark API22 backend block.

- [ ] **Step 1: Add failing workspace mapping assertions**

Assert that `demo-shop` uses the dedicated `demo-shop` kind and that `workspaceViews['demo-shop']` maps to `CommerceView.vue`.

- [ ] **Step 2: Run workspace tests and observe RED**

Run: `pnpm --filter @wa/admin exec vitest run tests/Workspace.test.ts --maxWorkers=1 --minWorkers=1`

Expected: FAIL because the catalog still uses the generic `commerce` kind.

- [ ] **Step 3: Update catalog, router and documentation**

Replace the `commerce` kind with `demo-shop`. Document the page behavior, state machine, money snapshots and safety boundary. Mark F22 frontend green in Mermaid, keep API22 dark, and state that the frontend shell phase is complete while real business APIs remain pending.

- [ ] **Step 4: Run focused tests and observe GREEN**

Run: `pnpm --filter @wa/admin exec vitest run tests/Workspace.test.ts tests/ShopDemo.test.ts --maxWorkers=1 --minWorkers=1`

Expected: all F22 and workspace mapping tests pass.

---

### Task 4: Verify the completed frontend-shell boundary

**Files:**
- Verify all modified F22 files and existing F01-F21 frontend tests.

- [ ] **Step 1: Run the full frontend suite**

Run: `pnpm --filter @wa/admin exec vitest run --maxWorkers=1 --minWorkers=1`

Expected: every test file passes with zero failures.

- [ ] **Step 2: Run static and production checks**

Run:

```bash
pnpm --filter @wa/admin typecheck
pnpm --filter @wa/admin lint
git diff --check
pnpm --filter @wa/admin build
```

Expected: all commands exit 0; the existing bundle-size warning may remain documented.

- [ ] **Step 3: Perform the final safety review**

Confirm there are no real payment SDKs, external checkout URLs, credential fields, arbitrary address inputs, client total inputs, terminal-state revival paths, `v-html`, `innerHTML`, or claims that API22/real fulfilment is implemented.

- [ ] **Step 4: Report the stopping point**

Report F22 as a complete local frontend demonstration and stop further feature implementation. The next engineering phase requires separately authorized backend API integration; it is outside this plan.
