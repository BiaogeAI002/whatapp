# Local Backup and Restore Runbook

This runbook accepts only isolated `_test` schemas. It does not authorize a
production restore.

## Backup

1. Stop application writes or use a controlled maintenance window.
2. Set a strong temporary `BACKUP_PASSPHRASE`; do not place it in shell history
   or logs.
3. Run:

```bash
PYTHONPATH=Service \
BACKUP_PASSPHRASE='<temporary secret>' \
Service/.venv/bin/python Service/scripts/backup_restore.py backup \
  --database-url 'mysql+pymysql://root:<password>@127.0.0.1:3306/<source>_test' \
  --private-dir /path/to/private-files \
  --output /secure/path/snapshot.waenc \
  --dump-command 'mysqldump' \
  --source-writes-stopped
```

`--source-writes-stopped` is an operator attestation. Count/state comparison is
a supplemental sanity check and does not detect every possible UPDATE.

## Restore

1. Stop and keep stopped every connection, message, notification, privacy,
   import/export and retention worker.
2. Remove Evolution, SMTP and other provider credentials from the restore
   environment.
3. Choose a new unused `_test` target database, a `_test` control database
   (defaults to `DATABASE_URL`; the restore job row is written there) and an
   empty private directory.
4. Run:

```bash
PYTHONPATH=Service \
BACKUP_PASSPHRASE='<temporary secret>' \
Service/.venv/bin/python Service/scripts/backup_restore.py restore \
  --encrypted /secure/path/snapshot.waenc \
  --control-url 'mysql+pymysql://root:<password>@127.0.0.1:3306/<control>_test' \
  --target-url 'mysql+pymysql://root:<password>@127.0.0.1:3306/<target>_test' \
  --private-dir /path/to/restored-private \
  --mysql-command 'mysql' \
  --workers-stopped \
  --record-job
```

5. Read the `ops_restore` platform job (`GET /platform-jobs/{id}`) and its
   `evidence`; compare manifest table counts, migration head and file hashes.
6. Verify accepted notifications have no payload and unknown notifications have
   no next-attempt time.
7. Independently re-check the restored target and decide success only by the
   exit code of:

```bash
PYTHONPATH=Service Service/.venv/bin/python Service/scripts/backup_restore.py restore-verify --job-id <job-id>
```

A `succeeded` log line, a running job or a missing evidence file is not proof.
8. Do not enable workers until database/file checks, tenant isolation and
   external-side-effect reconciliation are complete.

## Abort

On archive/authentication/hash failure, do not import any data. On import or
verification failure, the tool drops the newly created target schema. Never
repair a restore by editing manifest hashes.

## WABK2 technical review (2026-11-01)

Current encrypted streams use `WABK2` with an authenticated terminal block. Missing terminal blocks, trailing bytes and oversized chunks are rejected. The manifest remains version 1. The current CLI rejects historical `WABK1` packages; preserve them and regenerate a WABK2 snapshot from an available source before relying on the current restore path. There is no legacy converter.

The fresh isolated MySQL drill at revision `b8f3d1a6c942` restored two tenants and private bytes in 2.893 seconds without starting workers/providers. See [machine result](artifacts/rev025-042/backup-restore-result.json) and [review](REV-025-042-TECHNICAL-REVIEW.md). Production RPO/RTO remains outside this command’s authorization.
