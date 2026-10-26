# REV-002 / REV-014 / DEC05 Closure Design

Date: 2026-10-25. Status: approved by the user's instruction to complete REV-014, REV-002 and DEC05. This design closes production review boundaries without merging `main`.

## Outcomes

1. New tenant permissions can be granted for the first time through an operations-only, idempotent CLI. Normal role APIs keep the existing permission ceiling.
2. API request details remain tenant-wide operational diagnostics for members with `api_requests.read`. A member with only `api_usage.read` receives route-level aggregates and cannot filter or group by actor or API key identifiers.
3. DEC05 freezes executable defaults for current data domains, deployment topology and recovery objectives. Targets remain targets until a restore exercise supplies evidence.

## REV-014 permission bootstrap

`scripts/bootstrap_tenant_role_permissions.py` accepts a tenant code, an existing role name and repeated permission codes. It has no HTTP route. The service resolves all three resource types inside one transaction, rejects an unknown tenant, role or permission without partial writes, inserts only missing role-permission links and increments `authz_version` for members bound to the role only when the effective permission set changes. Repeating the command returns zero additions and does not invalidate sessions again.

The CLI prints a structured result containing tenant, role, requested permissions, newly added permissions and invalidated member count. The same transaction appends a `platform_audit_logs` event with `actor_type=system`, target tenant and redacted permission metadata. This uses the existing nullable platform system actor rather than inventing a tenant member identity for an operator.

The documented T06 bootstrap set is `quick_replies.read`, `quick_replies.write`, `keyword_rules.read`, `keyword_rules.write`, `keyword_hits.read` and `keyword_scan.run`. Operators may grant a smaller explicit set.

## REV-002 visibility boundary

`api_requests` is best-effort operational telemetry for authenticated K requests. It is neither a complete security audit nor a billing ledger. Unknown, revoked, expired, insufficient-scope, resource-denied, mixed-identity and forbidden-route attempts remain outside this table. A valid UUID `X-Request-ID` is correlation metadata and may be caller supplied.

Members with `api_requests.read` may read all matching K request details within their current tenant, including full internal request, key, actor and trace identifiers. There is no export in this batch. The page resolves selectable API keys to name and prefix when `api_keys.read` is also present; raw identifiers remain visible in the technical detail table for support correlation.

Members with only `api_usage.read` may query totals and `group_by=route`. `key_id`, `actor_id` and `group_by=actor` require both `api_usage.read` and `api_requests.read`; otherwise the API returns 403. The UI hides those controls when detail permission is absent. This keeps the useful service-health view independent without exposing stable identity dimensions.

## DEC05 defaults

| Data / operation | Frozen default | Implementation status |
| --- | --- | --- |
| `api_requests` raw telemetry | 90 days | bounded cleanup CLI in this batch |
| terminal M/P sessions and auth challenges | 30 days | policy frozen; cleanup deferred until identity job design |
| terminal support grants/sessions/requests | 90 days | policy frozen; cleanup deferred until support audit dependencies are mapped |
| tenant and platform audit logs | 365 days | policy frozen; immutable retention cleanup deferred |
| keyword hits and scan runs | 90 days | policy frozen; cleanup deferred until rule/version references are preserved |
| keyword rule versions | at least 365 days and never before their rule/hit references | policy frozen |
| messages and business conversations | no automatic time deletion | privacy/export/erasure flow must decide deletion |
| backups | daily snapshot or equivalent, 30-day backup retention | operational target; requires deployment evidence |
| deployment | one explicitly configured region per environment | no legal region is hard-coded |
| recovery | RPO <= 24 hours, RTO <= 8 hours | target only until isolated restore drill passes |

Cleanup uses a daily scheduler or operations command. Each transaction selects at most the configured batch size in `(created_at, id)` order, deletes exactly those identifiers and commits. Repeated execution is safe. Jobs stop at a caller-supplied batch/run bound so cleanup cannot monopolize the database. Cross-window metrics must return unavailable when raw data or a non-identifying daily aggregate does not exist; daily aggregates are not introduced here.

DEC05 approval does not approve production release. OPS-001 still requires environment selection, backup configuration, monitoring and a measured restore drill, including database/object-store consistency checks.

## Verification

- MySQL integration tests for permission bootstrap success, failure, idempotency and session invalidation.
- API tests for usage-only route aggregation and rejection of identifier dimensions.
- Cleanup tests for the 90-day boundary, batch bound and repeatability.
- Frontend tests proving usage-only users do not send or display identity filters/grouping.
- Full backend, OpenAPI, API client and admin quality gates.
