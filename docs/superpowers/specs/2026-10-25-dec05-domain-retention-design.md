# DEC05 Domain Retention Cleanup Design

**Status:** approved by the user's request to complete DEC05 domain retention.

## Goal

Implement controlled physical cleanup for terminal identity and support data, tenant/platform audit logs, and keyword hits/scan history while preserving active records, pending approvals, current or referenced rule versions, and exact retention boundaries.

## Scope

- `auth_sessions`, `platform_sessions`, `auth_challenges`: retain 30 days after the applicable terminal timestamp.
- `support_sessions`, `support_access_requests`, `support_access_grants`: retain 90 days after the applicable terminal timestamp.
- `audit_logs`, `platform_audit_logs`: retain 365 days after creation.
- `keyword_hits`: retain 90 days after `matched_at`.
- `keyword_scan_runs`: retain 90 days after a terminal job timestamp.
- `keyword_rule_versions`: delete only after at least 365 days and only when neither the current rule version nor any hit references the version.
- Operational access is a bounded CLI only. No HTTP deletion API is added.

Out of scope: messages, business conversations, backups, deployment region, restore drills, media erasure, and manual retention overrides.

## Approaches considered

1. **Domain-specific bounded functions behind one CLI (selected).** Each domain owns its terminal-time predicates and delete ordering; the CLI supplies run bounds, dry-run, structured output, and domain selection.
2. **One generic table-delete engine.** Less code initially, but cannot express session terminal timestamps, support FK ordering, or keyword version references safely.
3. **Soft-delete flags.** Avoids physical deletion but does not satisfy the approved retention and privacy boundary.

## Terminal timestamps

| Data | Eligible when |
| --- | --- |
| active/expired tenant or platform session | `expires_at < cutoff` |
| revoked tenant or platform session | `status='revoked' AND updated_at < cutoff` |
| consumed challenge | `status='consumed' AND consumed_at < cutoff` |
| pending or expired challenge | `status IN ('pending','expired') AND expires_at < cutoff` |
| locked challenge | `status='locked' AND updated_at < cutoff` |
| active/expired support session | `expires_at < cutoff` |
| revoked support session | `status='revoked' AND updated_at < cutoff` |
| approved/rejected support request | `decision IN ('approved','rejected') AND updated_at < cutoff` |
| revoked support grant | `revoked_at < cutoff` |
| unrevoked expired support grant | `revoked_at IS NULL AND expires_at < cutoff` |
| audit row | `created_at < cutoff` |
| keyword hit | `matched_at < cutoff` |
| keyword scan run | linked job terminal and `job_runs.updated_at < cutoff` |
| keyword rule version | `created_at < cutoff`, not current, and no matching hit |

The predicates are strict `<`; a row exactly on the cutoff remains.

## Cross-domain constraints

- A platform session referenced by any support session cannot be deleted. Identity cleanup skips it until support cleanup removes the terminal child. Its physical lifetime can therefore exceed 30 days when a database FK requires it.
- Support cleanup deletes in `support_sessions`, `support_access_requests`, `support_access_grants` order.
- Pending support requests are never eligible, regardless of age.
- Keyword cleanup deletes hits first, then unreferenced old versions, then terminal scan rows.
- Audit cleanup is maintenance-only and produces a structured result. It does not write a new audit row because that would defeat convergence and create self-retention.

## Architecture

Create `app.modules.retention` with one domain function per data family and shared bounded-id helpers. Each function opens a transaction, selects at most `batch_size` candidates using stable ordering, and deletes exactly those candidates. Functions accept injected `now`, `retain_days`, `batch_size`, and `dry_run`.

`scripts/purge_dec05_retention.py` provides `--domain identity|support|audit|keywords|all`, `--batch-size`, `--max-batches`, `--dry-run`, and `--retain-days`. It stops when a pass deletes zero rows or the batch bound is reached and prints one JSON object.

## Index strategy

rev17 adds indexes for each candidate predicate based on terminal timestamp plus `id`. Existing request, tenant, and audit query indexes remain unchanged.

## Verification

- Real MySQL integration tests cover strict boundaries, active/pending preservation, batch limits, repeatability, support FK order, platform-session references, audit convergence, and keyword version protection.
- Migration tests inspect every new index and run downgrade to rev16, upgrade to head, and `alembic check`.
- CLI tests cover input bounds, dry-run, structured output, and domain selection.
- Full backend coverage, Ruff, mypy, and existing suites must pass.

