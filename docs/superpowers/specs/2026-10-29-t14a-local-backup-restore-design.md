# T14-A Local Backup and Restore Design

Date: 2026-10-29

## Goal

Provide a repeatable local backup and isolated restore workflow that restores
tenant identity, business data and private files without replaying external
side effects. This slice proves local recoverability only; production RPO/RTO
remain OPS-001 evidence.

## Scope

- MySQL logical dump of one explicitly named test schema.
- Private-file snapshot plus per-file SHA-256.
- Authenticated encrypted archive using chunked AES-256-GCM with a
  passphrase-derived key.
- Manifest with schema version, database hash, file hashes, table counts and
  external-side-effect state.
- Restore into a new `_test` schema and empty private directory.
- Preflight rejects production names, existing targets and workers not
  explicitly stopped.
- Restore verification checks schema head, key row counts, file hashes and
  unknown/pending external states.

No HTTP API, worker command, database migration, production scheduler or
automatic restore button is introduced.

## Backup Format

The encrypted archive contains:

- `manifest.json`;
- `database.sql`;
- `private-files/<relative-path>` for each manifest entry.

Manifest format v1 contains:

- created time and source schema;
- migration revision;
- database dump size/hash;
- deterministic sorted private-file entries;
- selected table row counts;
- external-effect counts for notifications, messages and jobs.

The manifest never contains database passwords, backup passphrases, encrypted
notification payloads, cookies, MFA secrets or file contents.

## Commands

`python scripts/backup_restore.py backup`

- requires a `_test` database URL;
- requires the private-file source directory;
- requires explicit `--source-writes-stopped`; this is an operator attestation,
  with count/state comparison used only as a supplemental sanity check;
- runs an injected `mysqldump` command with no shell;
- writes a temporary staging directory;
- creates and encrypts the archive only after all hashes pass.

`python scripts/backup_restore.py restore`

- requires `--workers-stopped`;
- decrypts to a private temporary directory;
- rejects unsafe archive paths and hash mismatches;
- requires a new `_test` target schema;
- imports the database and verifies it;
- atomically moves the verified private-file directory into place;
- drops the new schema on verification/import failure.

## Replay Safety

- Restore code never starts a worker.
- Notification `unknown` remains unknown with no next attempt.
- Notification `accepted` remains accepted with no payload.
- Message `submitting`/`unknown` and external-job states are counted and
  compared after restore.
- Operators must explicitly confirm workers are stopped; a missing flag
  rejects restore.

## Acceptance

- backup/restore of a seeded schema and private directory;
- cross-tenant row/data-file preservation;
- migration head, row counts and file hashes match;
- notification unknown/accepted and external-side-effect state do not change;
- corrupted archive, missing file, changed file hash, existing target and
  production-looking schema fail closed;
- restored app can be read without enabling SMTP or Evolution;
- measured local duration is recorded, with production RPO/RTO explicitly
  not claimed.

## Stream completion correction (2026-11-01)

The envelope is now WABK2: data chunk AAD is `WABK2`, and an authenticated empty terminal chunk uses `WABK2:end`. Decryption requires that terminal followed by EOF and rejects oversized chunks. Manifest remains v1. The current restore path rejects WABK1; preserve historical packages and regenerate from an available source. See [review](../../delivery/REV-025-042-TECHNICAL-REVIEW.md) for regressions and the fresh real MySQL drill.
