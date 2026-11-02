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
3. Choose a new unused `_test` database and empty private directory.
4. Run:

```bash
PYTHONPATH=Service \
BACKUP_PASSPHRASE='<temporary secret>' \
Service/.venv/bin/python Service/scripts/backup_restore.py restore \
  --encrypted /secure/path/snapshot.waenc \
  --target-url 'mysql+pymysql://root:<password>@127.0.0.1:3306/<target>_test' \
  --private-dir /path/to/restored-private \
  --mysql-command 'mysql' \
  --workers-stopped
```

5. Compare manifest table counts, migration head and file hashes.
6. Verify accepted notifications have no payload and unknown notifications have
   no next-attempt time.
7. Do not enable workers until database/file checks, tenant isolation and
   external-side-effect reconciliation are complete.

## Abort

On archive/authentication/hash failure, do not import any data. On import or
verification failure, the tool drops the newly created target schema. Never
repair a restore by editing manifest hashes.
