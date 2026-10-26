# DEC05 Domain Retention Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add bounded, dry-runnable physical cleanup for the remaining DEC05 identity, support, audit, and keyword retention domains.

**Architecture:** Domain-specific functions select stable bounded IDs under strict terminal-time predicates and delete only those IDs. A single CLI orchestrates selected domains and prints structured counts.

**Tech Stack:** Python 3.12, SQLAlchemy 2, Alembic, MySQL 8.4, pytest, Ruff, mypy.

## Global Constraints

- Retention predicates use strict `<`; cutoff rows remain.
- `batch_size` is 1 through 10,000.
- `max_batches` is 1 through 1,000.
- Identity and support defaults are 30 and 90 days; audit is 365 days; keyword hits/scans are 90 days; rule versions are at least 365 days.
- Support deletion order is sessions, requests, grants.
- Pending support requests are never deleted.
- Keyword deletion order is hits, unreferenced versions, scan runs.
- No HTTP deletion API is introduced.
- Every task follows RED→GREEN and ends in its own commit.

---

### Task 1: rev17 retention indexes

**Files:**
- Create: `Service/migrations/versions/c4f7a9b1d2e3_dec05_domain_retention.py`
- Create: `Service/tests/integration/retention/test_rev17_retention_migration.py`

**Interfaces:**
- Produces: Alembic revision `c4f7a9b1d2e3`, down revision `b3e16f1a2c45`.

- [ ] **Step 1: Write the failing migration test**

The test creates an isolated `_test` MySQL database, upgrades to head, and asserts these exact indexes:

```python
EXPECTED = {
    "auth_sessions": {
        "ix_auth_sessions_retention_expiry": ["expires_at", "id"],
        "ix_auth_sessions_retention_status": ["status", "updated_at", "id"],
    },
    "platform_sessions": {
        "ix_platform_sessions_retention_expiry": ["expires_at", "id"],
        "ix_platform_sessions_retention_status": ["status", "updated_at", "id"],
    },
    "auth_challenges": {
        "ix_auth_challenges_retention_expiry": ["expires_at", "id"],
        "ix_auth_challenges_retention_status": ["status", "updated_at", "id"],
        "ix_auth_challenges_retention_consumed": ["consumed_at", "id"],
    },
    "support_sessions": {
        "ix_support_sessions_retention_expiry": ["expires_at", "id"],
        "ix_support_sessions_retention_status": ["status", "updated_at", "id"],
    },
    "support_access_requests": {
        "ix_support_requests_retention_decision": ["decision", "updated_at", "id"],
    },
    "support_access_grants": {
        "ix_support_grants_retention_expiry": ["expires_at", "id"],
        "ix_support_grants_retention_revoked": ["revoked_at", "id"],
    },
    "audit_logs": {
        "ix_audit_logs_retention_created": ["created_at", "id"],
    },
    "keyword_hits": {
        "ix_keyword_hits_retention_matched": ["matched_at", "id"],
    },
    "keyword_rule_versions": {
        "ix_keyword_rule_versions_retention_created": ["created_at", "tenant_id", "id"],
    },
    "keyword_scan_runs": {
        "ix_keyword_scan_runs_retention_updated": ["updated_at", "id"],
    },
}
```

Then downgrade to `b3e16f1a2c45`, assert indexes are absent, upgrade to head, and run `alembic check`.

- [ ] **Step 2: Verify RED**

Run: `pytest tests/integration/retention/test_rev17_retention_migration.py -q`

Expected: failure because revision/indexes do not exist.

- [ ] **Step 3: Implement the migration and matching model indexes**

Add the revision with the exact indexes above. Add matching `Index(...)` declarations to the relevant SQLAlchemy models so `alembic check` has no drift.

- [ ] **Step 4: Verify GREEN**

Run the migration test, then:

```bash
DATABASE_URL=mysql+pymysql://root:root@127.0.0.1:3306/wa_dec05_test \
  python -m alembic upgrade head
DATABASE_URL=mysql+pymysql://root:root@127.0.0.1:3306/wa_dec05_test \
  python -m alembic check
```

Expected: index assertions pass and Alembic reports no new upgrade operations.

- [ ] **Step 5: Commit**

```bash
git add Service/migrations/versions/c4f7a9b1d2e3_dec05_domain_retention.py \
  Service/app/modules/identity/models.py Service/app/modules/keywords/models.py \
  Service/tests/integration/retention/test_rev17_retention_migration.py
git commit -m "feat(dec05): add domain retention indexes"
```

### Task 2: shared bounded cleanup primitives and identity cleanup

**Files:**
- Create: `Service/app/modules/retention/__init__.py`
- Create: `Service/app/modules/retention/core.py`
- Create: `Service/app/modules/retention/identity.py`
- Create: `Service/tests/integration/retention/test_identity_retention.py`

**Interfaces:**
- Produces: `validate_cleanup_args(retain_days: int, batch_size: int) -> None`
- Produces: `purge_identity_retention(*, retain_days: int = 30, batch_size: int = 1000, now: datetime | None = None, dry_run: bool = False) -> dict[str, int]`
- Produces keys: `auth_sessions`, `platform_sessions`, `auth_challenges`.

- [ ] **Step 1: Write failing identity tests**

Create rows exactly at cutoff, one microsecond before cutoff, active future sessions, revoked sessions using `updated_at`, expired sessions using `expires_at`, pending/expired/consumed/locked challenges, and a platform session referenced by a support session. Assert boundary and active/pending rows survive, old terminal rows are counted/deleted, batch size is honored, dry-run deletes nothing, and a referenced platform session is skipped.

- [ ] **Step 2: Verify RED**

Run: `pytest tests/integration/retention/test_identity_retention.py -q`

Expected: import failure because `app.modules.retention.identity` does not exist.

- [ ] **Step 3: Implement shared helpers and identity cleanup**

Use ordered candidate queries, composite `(tenant_id,id)` deletes where required, and `NOT EXISTS` for support-session references. Return per-table counts and leave the cutoff row untouched.

- [ ] **Step 4: Verify GREEN**

Run the new test and the existing identity support/table tests:

```bash
pytest tests/integration/retention/test_identity_retention.py \
  tests/integration/identity/test_support_tables.py -q
```

Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add Service/app/modules/retention Service/tests/integration/retention/test_identity_retention.py
git commit -m "feat(dec05): clean terminal identity records"
```

### Task 3: support terminal cleanup

**Files:**
- Create: `Service/app/modules/retention/support.py`
- Create: `Service/tests/integration/retention/test_support_retention.py`

**Interfaces:**
- Produces: `purge_support_retention(*, retain_days: int = 90, batch_size: int = 1000, now: datetime | None = None, dry_run: bool = False) -> dict[str, int]`
- Produces keys: `support_sessions`, `support_access_requests`, `support_access_grants`.

- [ ] **Step 1: Write failing support tests**

Cover cutoff equality, old pending request preservation, approved/rejected request deletion, revoked versus expired grants, old/new sessions, batch bounds, repeat convergence, and FK-safe deletion ordering in one invocation.

- [ ] **Step 2: Verify RED**

Run: `pytest tests/integration/retention/test_support_retention.py -q`

Expected: module/function missing.

- [ ] **Step 3: Implement support cleanup**

Select and delete sessions first, requests second, grants third. Never include pending requests.

- [ ] **Step 4: Verify GREEN**

Run the support retention test plus existing support acceptance tests.

- [ ] **Step 5: Commit**

```bash
git add Service/app/modules/retention/support.py \
  Service/tests/integration/retention/test_support_retention.py
git commit -m "feat(dec05): clean terminal support access records"
```

### Task 4: audit retention

**Files:**
- Create: `Service/app/modules/retention/audit.py`
- Create: `Service/tests/integration/retention/test_audit_retention.py`

**Interfaces:**
- Produces: `purge_audit_retention(*, retain_days: int = 365, batch_size: int = 1000, now: datetime | None = None, dry_run: bool = False) -> dict[str, int]`
- Produces keys: `audit_logs`, `platform_audit_logs`.

- [ ] **Step 1: Write failing audit tests**

Insert tenant and platform rows at cutoff, older, and newer values. Assert strict cutoff behavior, bounded deletion, dry-run, and convergence.

- [ ] **Step 2: Verify RED**

Run: `pytest tests/integration/retention/test_audit_retention.py -q`

Expected: module/function missing.

- [ ] **Step 3: Implement controlled audit cleanup**

Delete only rows older than cutoff. Do not add an HTTP path or write a cleanup audit row.

- [ ] **Step 4: Verify GREEN**

Run the new test and existing audit tests.

- [ ] **Step 5: Commit**

```bash
git add Service/app/modules/retention/audit.py \
  Service/tests/integration/retention/test_audit_retention.py
git commit -m "feat(dec05): clean expired audit records"
```

### Task 5: keyword retention

**Files:**
- Create: `Service/app/modules/retention/keywords.py`
- Create: `Service/tests/integration/retention/test_keyword_retention.py`

**Interfaces:**
- Produces: `purge_keyword_retention(*, hit_retain_days: int = 90, version_retain_days: int = 365, batch_size: int = 1000, now: datetime | None = None, dry_run: bool = False) -> dict[str, int]`
- Produces keys: `keyword_hits`, `keyword_rule_versions`, `keyword_scan_runs`.

- [ ] **Step 1: Write failing keyword tests**

Cover old/recent hits, old versions referenced by a hit, old versions equal to the current rule version, unreferenced old versions, recent versions, terminal/active scan jobs, cutoff equality, batch bound, dry-run, and delete order.

- [ ] **Step 2: Verify RED**

Run: `pytest tests/integration/retention/test_keyword_retention.py -q`

Expected: module/function missing.

- [ ] **Step 3: Implement keyword cleanup**

Delete hits first, then versions after 365 days only when no current rule or hit references them, then scan runs whose job is terminal.

- [ ] **Step 4: Verify GREEN**

Run the new test and existing keyword migration/API tests.

- [ ] **Step 5: Commit**

```bash
git add Service/app/modules/retention/keywords.py \
  Service/tests/integration/retention/test_keyword_retention.py
git commit -m "feat(dec05): clean expired keyword data safely"
```

### Task 6: bounded dry-runnable CLI

**Files:**
- Create: `Service/scripts/purge_dec05_retention.py`
- Create: `Service/tests/unit/test_purge_dec05_retention.py`
- Modify: `Service/scripts/README.md`
- Modify: `Makefile` only if an existing command needs the new entry point.

**Interfaces:**
- Consumes all four purge functions.
- CLI domains: `identity`, `support`, `audit`, `keywords`, `all`.
- JSON output contains `domain`, `dry_run`, `retain_days_by_domain`, `cutoff`, `batches`, and `deleted`.

- [ ] **Step 1: Write failing CLI tests**

Test invalid batch/run bounds, dry-run propagation, individual and all-domain selection, JSON output, and exit 2 on domain failure.

- [ ] **Step 2: Verify RED**

Run: `pytest tests/unit/test_purge_dec05_retention.py -q`

Expected: CLI module missing.

- [ ] **Step 3: Implement the CLI**

Use `argparse`, repeat at most `--max-batches`, stop on a zero-delete pass, and never expose raw database URLs or secrets.

- [ ] **Step 4: Verify GREEN**

Run the unit tests and invoke:

```bash
DATABASE_URL=mysql+pymysql://root:root@127.0.0.1:3306/wa_dec05_test \
  python scripts/purge_dec05_retention.py --domain all --dry-run
```

Expected: JSON report with no writes and exit 0.

- [ ] **Step 5: Commit**

```bash
git add Service/scripts/purge_dec05_retention.py Service/tests/unit/test_purge_dec05_retention.py \
  Service/scripts/README.md Makefile
git commit -m "feat(dec05): add bounded retention cleanup CLI"
```

### Task 7: documentation, acceptance, and impact

**Files:**
- Modify: `docs/architecture/DATA-MODEL.md`
- Modify: `docs/quality/ACCEPTANCE.md`
- Modify: `docs/quality/FLOW-WALKTHROUGHS.md`
- Modify: `docs/delivery/TASKS.md`
- Modify: `docs/delivery/IMPACT-REGISTER.md`
- Modify: `docs/product/DECISIONS.md`
- Modify: `docs/delivery/REVIEW-APPROVAL-REGISTER.md`
- Modify: `docs/WORK-LOG.md`
- Modify: `docs/traceability.json`

- [ ] **Step 1: Write the acceptance evidence first**

Add an AC entry stating cutoff rows and active/pending records remain, support deletion is FK-safe, audit cleanup is controlled, and referenced rule versions remain.

- [ ] **Step 2: Run the complete DEC05 retention gate**

Run real MySQL migration roundtrip, all four retention test files, CLI dry-run, Ruff and mypy.

- [ ] **Step 3: Record exact test counts and retained gaps**

Document that other business-message erasure, backup expiry, and deployment recovery remain outside this batch.

- [ ] **Step 4: Run documentation structure checks**

Run the Agent Quality built-in checks and `git diff --check`.

- [ ] **Step 5: Commit**

```bash
git add docs/architecture/DATA-MODEL.md docs/quality/ACCEPTANCE.md \
  docs/quality/FLOW-WALKTHROUGHS.md docs/delivery/TASKS.md \
  docs/delivery/IMPACT-REGISTER.md docs/product/DECISIONS.md \
  docs/delivery/REVIEW-APPROVAL-REGISTER.md docs/WORK-LOG.md docs/traceability.json
git commit -m "docs(dec05): close domain retention implementation"
```

### Task 8: whole-branch verification and independent review

**Files:**
- Verify only; fix findings in the owning task files.

- [ ] **Step 1: Run full backend tests with real MySQL and coverage**

```bash
DATABASE_URL=mysql+pymysql://root:root@127.0.0.1:3306/wa_dec05_full_test \
REQUIRE_MYSQL_TESTS=1 python -m pytest -q --cov-report=json:/tmp/dec05-coverage.json
python scripts/check_coverage.py /tmp/dec05-coverage.json
```

Expected: zero failures and line/branch coverage each at least 80%.

- [ ] **Step 2: Run static and migration gates**

```bash
python -m ruff check app tests scripts
python -m mypy app
python -m alembic upgrade head
python -m alembic check
```

Expected: all exit 0.

- [ ] **Step 3: Dispatch independent task reviews after every implementation task**

Each review must return both spec compliance and quality approval. Fix and re-review all Critical/Important findings.

- [ ] **Step 4: Dispatch final whole-branch review**

Review the complete `main...feat/dec05-domain-retention` diff against the design and this plan.

- [ ] **Step 5: Finish the branch using `superpowers:finishing-a-development-branch`**

