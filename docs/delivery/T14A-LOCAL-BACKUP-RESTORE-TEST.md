# T14-A Local Backup and Restore Acceptance

Date: 2026-10-29
Branch: `feat/t14a-local-backup-restore`

## Result

Local T14-A passed. Production RPO/RTO and OPS-001 remain open.

The real acceptance backed up `wa_f2101d_acceptance_test`, restored it into a
new `wa_t14a_restore_test` schema and restored one private capture file.

## Evidence

- migration revision `f2101d5e8b02` matched;
- two tenants and all user/membership/audit/notification counts matched;
- notification states restored as accepted 1, pending 1, unknown 1;
- unknown `next_attempt_at` remained null;
- one private file hash matched;
- encrypted archive was 19,116 bytes;
- backup + restore took 2.239 seconds locally;
- truncated encrypted archive was rejected;
- restoring over an existing target was rejected;
- no worker or provider was started during restore.

Machine evidence:

- [acceptance-result.json](artifacts/t14a/acceptance-result.json)

## Failure Coverage

- manifest version and file-set mismatch;
- changed file hash;
- archive path traversal;
- truncated/authenticated ciphertext;
- existing target schema;
- missing explicit worker-stop confirmation;
- non-`_test` schemas.

## Residual Gates

- real production database/object-storage backup and encryption-key custody;
- production scheduler and alerting;
- cross-region restore and measured production RPO/RTO;
- final restore drill after T02-T12 feature scope is frozen.

REV-040 independent review pending; do not merge `main`.

## Gate Note

The full suite first run had **1111 passed + one stale review-register
assertion**. After updating the register assertion, the current review/backup
targeted set passed **22 tests**. Appended coverage passed the gate at
**line 92.72% / branch 80.05%**; Ruff, mypy 186 source files, Alembic,
`pnpm check`, Compose, JSON and diff checks passed.
