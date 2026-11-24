# AUD-04 REV-003 Local Independent Review

Date: 2026-11-23

Reviewer: fresh Codex read-only sessions (three rounds). This is a local
independent technical review, not human/main approval.

- Branch: `feat/aud04-rebaseline-20261123-180445`
- Base: `8f7ef00` (main)
- Final reviewed HEAD: `92a4cfb`
- Scope: `git diff 8f7ef00..92a4cfb` — handwritten OpenAPI coverage,
  checker/sync tooling, snapshot tests, Makefile/CI gates, delivery ledgers.

## Rounds

| Round | Verdict | Findings |
| --- | --- | --- |
| 1 | CHANGES_REQUESTED | 1 High / 2 Medium / 1 Low: platform-job response prose/representation and delivery-record claim; `redacted_diff` free-object evidence; stale `docs/README` coverage note |
| 2 | CHANGES_REQUESTED | 1 Medium / 1 Low: TASKS/IMPACT still omitted response-representation alignment; frozen plan kept pre-rebaseline counts and `ci-fast.yml` historical name |
| 3 | **PASS** | **0 findings** |

Raw review outputs:

- [Round 1](artifacts/aud04-rev003/round-1.json)
- [Round 2](artifacts/aud04-rev003/round-2.json)
- [Round 3](artifacts/aud04-rev003/round-3.json)

## Final Verified

- `check_openapi_coverage.py`: 203 operations / 253 schemas; no missing
  operations, document-only operations, missing schema closure or dangling
  internal `$ref`.
- Handwritten document: 166 paths / 203 operations / 253 schemas; baseline was
  163 / 205 with 40 missing operations and 48 missing schemas.
- `GET /platform-jobs` and `GET /platform-jobs/{id}`: operationId, parameters
  and response representation (inline `ErrorBody`, 429 `Retry-After`) match the
  runtime lock; old Chinese response prose for 200/400/401/403/404/409/422/429/
  500/503 restored and locked by a snapshot test.
- Sync tool does not rewrite existing operations/schemas; the only existing
  operations changed are the two platform-job reads.
- 42-operation baseline snapshot still checks operationId, parameters,
  requestBody, responses and security; public/P-only/M-only auth groups,
  success DTOs, request schemas and `ErrorBody`-only errors are locked.
- `AuditLogView.redacted_diff` free-object redaction is covered by
  `Service/tests/integration/audit_logs/test_audit_logs_api.py::test_cross_tenant_rows_and_sensitive_legacy_values_are_not_returned`;
  the OpenAPI snapshot only locks declared property names.
- `check-contract-coverage` is wired into `make check` / `make check-fast`,
  `.github/workflows/ci.yml` and `.github/workflows/ci-full.yml`.
- No product endpoints, permissions, runtime DTOs, migrations or frontend
  behavior changed relative to `8f7ef00`.

## Not Independently Verified

- The reviewer did not rerun the full `make check-db` suite. A separate final
  `make check-db` after the review fixes passed: 1474 passed, coverage line
  92.82% / branch 80.44%, Ruff, mypy 229, exit 0; see the delivery record.
- Remote GitHub Actions: **not_run** — account billing/spending limit blocks
  private-repo jobs at startup.
- Chrome/routing-level permission integration and all 203 operations'
  runtime DTO/error behavior were not executed.

## Residual Risks

- The coverage gate verifies the operation inventory, missing schema closure
  and dangling internal `$ref`; it does not prove every existing operation's
  runtime auth/error behavior.
- The 42-operation snapshot covers the 40 newly covered operations plus the two
  platform-job reads, not all 203 operations.
- `AuditLogView.redacted_diff` remains a free-form object; runtime filtering
  uses a predefined forbidden-key set and does not scan sensitive values or
  unknown composite keys.
- The two platform-job inline response descriptions duplicate the
  `components.responses` `Err*` prose; future edits must keep them aligned.
- Remote CI and the final human/main REV-003/merge decision remain pending.
