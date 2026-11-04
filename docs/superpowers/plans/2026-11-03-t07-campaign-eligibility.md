# T07 Campaign Marketing Eligibility Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use
> `superpowers:test-driven-development` and `superpowers:executing-plans`.
> Steps use checkbox syntax for tracking.

**Goal:** Make Campaign validation distinguish audience membership from
current marketing eligibility, so a contact without a current marketing grant
can never be counted as eligible for later scheduling or sending.

**Architecture:** Keep `eligible_count` as the final Campaign-ready count.
A recipient is eligible only when it survives the frozen audience filters,
is not suppressed or erased, has a latest WhatsApp marketing consent event
with action `grant`, and renders every required template variable. A contact
without a marketing grant stays in the audience fact table as
`eligibility=pending`, `reason_code=consent_missing`, and contributes one
`CONSENT_MISSING` error.

**Tech Stack:** FastAPI, SQLAlchemy 2, MySQL 8.4, pytest, Vue 3, Vitest.

## Global Constraints

- This work item belongs to existing F11.01, F11.02 readiness, AC11.01 and T07.
  It does not create a new product feature ID.
- Provider template support remains unresolved; this plan must not add
  schedule, send, provider calls, media, content presets or quota consumption.
- Current marketing consent means the latest `ConsentEvent` for the same
  tenant, contact, channel `whatsapp`, purpose `marketing`, ordered by
  `(occurred_at DESC, id DESC)`, has action `grant`.
- The latest `withdraw` and `contacts.suppressed=true` remain suppressed.
- Erased contacts are never eligible.
- The existing response fields remain stable. A consent failure is represented
  as `errors[] = {code: "CONSENT_MISSING", contact_id, variables: []}`.
- `eligible_count` excludes `CONSENT_MISSING`, `VARIABLE_MISSING` and
  suppressed contacts. `suppressed_count` remains the explicit suppression
  count.
- All reads and writes remain tenant-bound; cross-tenant contacts never enter
  recipient materialization.

## Files

- Modify: `docs/api/API-CONTRACT.md`
- Modify: `docs/quality/ACCEPTANCE.md`
- Modify: `docs/traceability.json`
- Modify: `Service/tests/integration/campaigns/conftest.py`
- Modify: `Service/tests/integration/campaigns/test_f11_01a_api.py`
- Modify: `Service/app/modules/campaigns/validation.py`
- Modify: `scripts/f11_01a_acceptance_seed.py`
- Modify: `docs/delivery/F11.01A-CAMPAIGN-VALIDATION-TEST.md`
- Modify: `vue/admin/tests/CampaignView.test.ts`

### Task 1: Freeze the eligibility contract

- [x] Update API11 to state that `eligible_count` requires a current grant,
      that latest withdraw and explicit suppression count as suppressed, and
      that missing grant evidence produces `CONSENT_MISSING`.
- [x] Update AC11.01-A with isolated fixtures for granted, missing-consent and
      withdrawn contacts.
- [x] Update traceability maintenance text without adding a new F ID.
- [x] Commit the contract changes.

### Task 2: Add RED tests and consent fixtures

- [x] Add marketing grant events to the existing campaign fixture for Alice,
      Bob and the missing-variable contact.
- [x] Add a no-consent contact to the fixture.
- [x] Extend the API test to assert:

```python
assert result["eligible_count"] == 3
assert result["suppressed_count"] == 1
assert {
    error["code"] for error in result["errors"]
} == {"CONSENT_MISSING", "VARIABLE_MISSING"}
```

- [x] Run the focused test and confirm it fails because the no-consent contact
      is currently counted as eligible.
- [x] Commit the failing tests and fixtures.

### Task 3: Implement consent-aware recipient materialization

- [x] Query latest WhatsApp marketing `ConsentEvent` rows for the selected
      recipient IDs in one tenant-bound query.
- [x] Treat only latest action `grant` as marketing consent.
- [x] Keep latest withdraw and explicit contact suppression in
      `suppressed_count`.
- [x] Insert a pending recipient row with reason code `consent_missing` for a
      non-suppressed contact without a current grant.
- [x] Add one `CONSENT_MISSING` error per such contact and do not increment
      `eligible_count`.
- [x] Preserve variable fallback and existing `VARIABLE_MISSING` semantics.
- [x] Run the focused API/worker tests and commit.

### Task 4: Update acceptance seed and UI regression

- [x] Seed current marketing-grant events for Alice, Bob and the
      missing-variable contact.
- [x] Seed a latest withdraw for the suppressed contact.
- [x] Add a contact with no consent event.
- [x] Assert the real browser result shows:
      `eligible_count=1`, `suppressed_count=1`, `VARIABLE_MISSING=1`,
      `CONSENT_MISSING=1`.
- [x] Extend `CampaignView.test.ts` to prove consent failure codes are rendered
      through the existing error table.
- [x] Run Admin tests; typecheck, lint and build remain part of Task 5.
- [x] Commit the acceptance/UI update.

### Task 5: Verification

- [ ] Run focused campaign integration tests.
- [ ] Run isolated MySQL full backend and coverage gates.
- [ ] Run Alembic roundtrip/check.
- [ ] Run full workspace frontend gates.
- [ ] Run real Chrome/MySQL acceptance against a clean schema.
- [ ] Confirm no provider call, campaign send, schedule or quota mutation
      occurred.
- [ ] Update F11.01-A test evidence, WORK-LOG, TASKS, IMPACT, REVIEW and
      progress.
