# T14-A Local Backup and Restore Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL:
> `superpowers:executing-plans`.

**Goal:** Add tested local encrypted backup and isolated restore tooling with
manifest verification and no external-effect replay.

**Architecture:** A Python operations service invokes configured dump/import
commands without a shell, creates deterministic manifests and encrypted
archives, and restores only into new `_test` schemas after explicit worker
shutdown confirmation.

**Tech Stack:** Python, SQLAlchemy, MySQL 8.4, GPG, tarfile, pytest, Docker
local acceptance.

## Global Constraints

- No new business table, API or migration.
- Never log passwords/passphrases or include them in manifests.
- Never auto-start workers after restore.
- Do not claim production RPO/RTO from local acceptance.
- Do not merge `main`.

### Task 1: Manifest and archive safety

**Files:**

- Create: `Service/app/modules/operations/__init__.py`
- Create: `Service/app/modules/operations/backup.py`
- Test: `Service/tests/unit/operations/test_backup_manifest.py`

- [ ] Write failing tests for deterministic file ordering, SHA-256 mismatch,
  archive path traversal, existing target and missing worker-stop flag.
- [ ] Run tests; confirm RED.
- [ ] Implement manifest, safe extraction and archive verification.
- [ ] Run tests; confirm GREEN.
- [ ] Commit.

### Task 2: Dump and restore service

**Files:**

- Modify: `Service/app/modules/operations/backup.py`
- Create: `Service/scripts/backup_restore.py`
- Test: `Service/tests/integration/operations/test_backup_service.py`

- [ ] Write failing tests with fake dump/import command binaries for command
  construction, target creation, failure cleanup and state restoration.
- [ ] Run tests; confirm RED.
- [ ] Implement backup, GPG encryption, restore and verification.
- [ ] Run tests; confirm GREEN.
- [ ] Commit.

### Task 3: Local real MySQL/files acceptance

**Files:**

- Create: `scripts/t14a_backup_acceptance.py`
- Create: `docs/delivery/T14A-LOCAL-BACKUP-RESTORE-TEST.md`

- [ ] Seed two tenants, identity, permissions, conversations/messages,
  audit, private files, notifications and jobs.
- [ ] Back up and restore into a fresh schema/directory with workers stopped.
- [ ] Compare manifest, SQL head, row counts, file hashes and unknown states.
- [ ] Exercise corruption, missing-file and existing-target failures.
- [ ] Record local duration and explicitly leave production RPO/RTO open.

### Task 4: Documentation and gates

**Files:**

- Create/modify WORK-LOG, TASKS, ACCEPTANCE, FLOW, IMPACT, REVIEW, traceability,
  architecture/deployment runbook.

- [ ] Run full backend/coverage, Ruff, mypy, Alembic, pnpm, Compose, JSON and
  diff checks.
- [ ] Commit and push; keep T14 and AC21.03 production status open.
