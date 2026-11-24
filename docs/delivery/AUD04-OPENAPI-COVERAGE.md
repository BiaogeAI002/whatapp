# AUD-04 OpenAPI Coverage

Date: 2026-11-23

Status: local connected; local independent review PASS (3 rounds, 0 findings); remote CI not_run; final human/main decision pending.

## Scope

AUD-04 aligns the handwritten OpenAPI document with the currently implemented
runtime lock. It does not add or change product endpoints, permissions, error
codes, runtime DTOs, database models, migrations or frontend behavior.

## Baseline Debt

- Current runtime lock: 203 operations / 293 schemas.
- Handwritten document before the change: 163 operations / 205 schemas.
- Missing runtime operations: 40.
- Missing schema closure: 48.

The missing operations were limited to F10 contact import/export, F20
files/announcements/dictionaries, F21 audit/jobs/notifications/privacy and root
health/version. The two platform-job read routes already existed in the document
but their operationId/parameters were stale against the current runtime lock.

## Implemented Coverage

- Runtime and handwritten operation inventories are compared after normalizing
  the `/api/v1` server prefix and path parameter names.
- Document-only operations, missing operations, missing schema dependencies and
  dangling internal `$ref` values fail `check_openapi_coverage.py`.
- `sync_openapi_doc_coverage.py` fills only missing operations and schema
  closure; existing handwritten operation bodies are preserved.
- A semantic comparison of the old and new documents found 0 changed existing
  paths/operations/schemas other than `GET /platform-jobs` and
  `GET /platform-jobs/{id}`. Those two reviewed operations had stale
  operationId/parameters and response representation; they are now aligned to
  the current runtime lock (inline ErrorBody, Retry-After header). Their old
  Chinese response prose for 200/400/401/403/404/409/422/429/500/503 was
  restored and is locked by `test_platform_job_response_descriptions_preserved`.
  No other existing content changed.
- Final document inventory: 203 operations / 253 schemas.

## Security And DTO Audit

`test_openapi_contract_snapshot.py` locks the 42-operation baseline: the 40
newly covered operations plus the two platform-job reads.

- `/health` and `/version` are public.
- Both platform-job read routes are P-only.
- The other 38 newly covered operations are M-only.
- Success response DTO references are locked for each baseline operation.
- Request schema closures are locked for the ten request-bearing operations.
- Every covered 4xx/5xx response references exactly `ErrorBody`.
- File/export views are checked against storage keys, paths, object URLs and
  upload tokens.
- Platform Job views are checked against tenant/initiator/lease/payload fields.
- Privacy request/export/erase and audit views are checked against credential
  fields.
- Runtime redaction of the free-form `AuditLogView.redacted_diff` object is
  covered by
  `Service/tests/integration/audit_logs/test_audit_logs_api.py::test_cross_tenant_rows_and_sensitive_legacy_values_are_not_returned`
  (sensitive token/cookie/authorization keys are removed); the OpenAPI snapshot
  only locks declared property names.

These tests lock the document surface; route-level permission behavior remains
covered by the existing API integration suites.

## Verification

Executed on 2026-11-23 in
`/home/biaogeai002/desktop/worker-space/whatsapp/.worktrees/aud04-rebaseline-20261123-180445`:

- `python3 scripts/check_openapi_coverage.py`: pass, 203 operations / 253 schemas.
- `python3 scripts/sync_openapi_doc_coverage.py --check`: pass, unchanged.
- `python3 -m unittest scripts.tests.test_openapi_contract scripts.tests.test_openapi_contract_snapshot -v`: 33 passed.
- `make check-contract-coverage`: pass.
- `make check-fast`: pass — OpenAPI coverage 203/253, 59 scripts tests, 357
  backend unit tests, Ruff passed, mypy 229 files, Admin 355 tests, API Client
  63 tests, all workspace lint/typecheck/test jobs exited 0.
- `make check-db` (schema `wa_aud04_rebaseline_20261123_r2_test`): pass —
  migration upgrade→downgrade→upgrade, **1474 passed**, coverage gate line
  **92.82%** / branch **80.44%**, Ruff all checks, mypy 229 files, exit 0.
  The full suite included the MySQL developer artifact tests; no skips.
- Final `make check-db` after the independent review fixes (schema
  `wa_aud04_rebaseline_20261123_r3_test`): pass — **1474 passed**, coverage
  line **92.82%** / branch **80.44%**, Ruff, mypy 229, exit 0. The new
  prose-lock test is scripts-only and is covered by `make check-fast`; the
  backend count is unchanged.
- `python3 -m json.tool docs/api/OPENAPI-31.json`: pass.
- `git diff --check`: pass.
- `make docs-check`: pass — 0 errors, 0 missing traceability paths, 257 paths checked.
- `pnpm --filter @wa/api-client run generate` + `git diff --exit-code
  packages/api-client/src/generated`: no diff.
- `pnpm -r run build`: pass — chunk-size warnings only, no build errors.

Not run in this worktree:

- Remote CI: **not_run** — GitHub Actions account billing/spending limit blocks
  all private-repo jobs at startup. Local `make check-fast` and `make check-db`
  are the current evidence; this is not a code or test failure.

## Local Independent Review

- Round 1 (2026-11-23): CHANGES_REQUESTED — 1 High / 2 Medium / 1 Low.
- Round 2 (2026-11-23): CHANGES_REQUESTED — 1 Medium / 1 Low (ledger wording
  and plan historical counts); fixed.
- Round 3: **PASS** — 0 findings; see [review report](AUD04-REV003-REVIEW.md).

## Residual Boundaries

- FastAPI-generated descriptions are not a substitute for API owner review.
- This does not close REV-003 by itself and does not approve any unimplemented
  product contract.
- AUD-04 changes no product behavior; Chrome acceptance is not applicable.
- Remote CI and independent REV-003 review remain required before a merge
  decision.
- Coverage is a structural gate, not semantic proof of permissions or DTOs.
