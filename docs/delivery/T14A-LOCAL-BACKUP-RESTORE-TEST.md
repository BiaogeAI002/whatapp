# T14-A Local Backup and Restore Acceptance

Date: 2026-10-29
Branch: `feat/t14a-drift-fixes`

## Result

Local T14-A passed. Production RPO/RTO and OPS-001 remain open.

The real acceptance seeded `wa_t14a_final_20261029_test`, backed it up and
restored it into a new `wa_t14a_restore_20261029_test` schema.

## Evidence

- migration revision `f2101d5e8b02` matched;
- two tenants, users, memberships, audit rows and notification counts matched;
- two conversations and two inbound messages matched;
- one pending `job_runs` row remained pending;
- notification states restored as accepted 1, pending 1, unknown 1;
- unknown `next_attempt_at` remained null;
- one `FileRecord` matched exact tenant, storage key, size and SHA-256;
- the restored private bytes matched the `FileRecord` hash and remained inside
  the restored private root;
- encrypted archive was 18,916 bytes;
- backup + restore took 2.296 seconds locally;
- truncated encrypted archive was rejected;
- restoring over an existing target was rejected;
- no worker or provider was started during restore.
- source-write shutdown was explicitly self-attested; no automated process probe
  is claimed.

Machine evidence:

- [acceptance-result.json](artifacts/t14a/acceptance-result.json)
- `scripts/t14a_acceptance_seed.py` creates the two-tenant fixture and evidence
  file used by the restored-object checks.

## Failure Coverage

- manifest version and file-set mismatch;
- changed file hash;
- root-directory symlink, nested symlink and non-regular private entries;
- archive path traversal;
- symlink/hard-link/device archive members and authenticated/truncated
  ciphertext;
- existing target schema;
- missing explicit worker-stop confirmation;
- non-`_test` and non-identifier schemas;
- SQL `NULL` state counts differing between SQLAlchemy and MySQL batch output.

## Residual Gates

- real production database/object-storage backup and encryption-key custody;
- production scheduler and alerting;
- cross-region restore and measured production RPO/RTO;
- final restore drill after T02-T12 feature scope is frozen.

REV-040 independent review pending; do not merge `main`.

## Gate Note

The final Service suite passed **1142 tests**. The review/backup targeted set
passed **38 tests**. Coverage passed at **line 92.70% / branch 80.11%**; Ruff,
mypy 186 source files, Alembic, `pnpm check`, Compose, JSON and diff checks
passed.
