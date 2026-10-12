# LOG02 Audit Logs Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add append-only tenant and platform audit records, enforce sensitive-field and tenant boundaries, and atomically audit the P4 support approval flow without adding an HTTP query API.

**Architecture:** Add two SQLAlchemy models and one Alembic revision after `1d2c12068b6a`. Add a small audit module that owns action/resource registries, JSON validation, trace ID capture, and session-bound inserts without committing. Add the audit insert to `support_access.approve_request` before its existing single commit so grant creation, request approval, and audit insertion share one transaction.

**Tech Stack:** Python 3.11, FastAPI, SQLAlchemy 2.0, Alembic, MySQL 8.4, pytest, pytest-cov, ruff, mypy.

**Spec:** `docs/superpowers/specs/2026-10-12-log02-audit-logs-design.md`

## Global Constraints

- Successful state changes and audit inserts use the same SQLAlchemy `Session`; rollback removes both.
- Business rejections do not write audit rows in this phase; LOG01 carries runtime error diagnostics.
- Audit writes only INSERT and FLUSH; audit helpers never call `commit()`, `rollback()`, or create a Session.
- No audit query API, cleanup job, export, rotation, collector, or notification log is implemented in this phase.
- `down_revision` is `1d2c12068b6a`; the migration remains a single Alembic head.
- Test schemas must end with `_test`; all test data is synthetic.
- Sensitive keys include case-insensitive `password`, `token`, `secret`, `cookie`, `authorization`, `mfa`, `otp`, `uri`, `body`, `query`, and `sql`.
- Coverage must retain separate line and branch gates of at least 80%.

## Review Focus

- **Transaction atomicity:** a failed audit insert must leave neither grant nor approval decision; test by injecting an audit validation/database failure before the existing commit in `approve_request`.
- **Tenant/P boundary confusion:** a tenant audit helper must require tenant context and never accept a request body tenant as authority; test wrong-tenant and missing-context inputs.
- **Sensitive JSON bypass:** nested, mixed-case, and list-valued forbidden keys must be rejected before any INSERT; test representative nested values and confirm no partial row.
- **Trace context loss:** HTTP audit rows use the current request ID, while non-HTTP/system calls require explicit context; test both without creating a query API.
- **Append-only contract:** models and migration must expose no update/delete path and must preserve rows through ordinary business rollback; test row count and migration round-trip.

## File Map

- Create `Service/app/modules/identity/audit.py`: fixed action/resource registries, forbidden-key validation, JSON normalization, trace context, and `record_tenant_audit`/`record_platform_audit`.
- Modify `Service/app/modules/identity/models.py`: `AuditLog` and `PlatformAuditLog` models with composite tenant keys, checks, indexes, and no mutable service methods.
- Create `Service/migrations/versions/20261012_audit_logs.py`: migration with `down_revision = "1d2c12068b6a"`, both tables, foreign keys, checks, and indexes.
- Modify `Service/app/modules/identity/services/support_access.py`: call the tenant audit writer after grant insert and approval update, before its existing commit.
- Create `Service/tests/unit/identity/test_audit.py`: registry, sensitive-key, normalization, trace, and no-commit helper tests.
- Create `Service/tests/integration/identity/test_audit_logs.py`: real MySQL migration, atomic approval, rollback, tenant/P separation, and persisted row assertions.
- Modify `Service/app/modules/identity/README.md`: table count and audit module/migration entry.
- Modify `Service/tests/integration/README.md`: table count and audit integration test entry.
- Modify `docs/quality/ACCEPTANCE.md` and `docs/WORK-LOG.md`: only after evidence exists.

### Task 1: Add audit models and migration

**Files:**
- Modify: `Service/app/modules/identity/models.py` after existing tenant/platform event models.
- Create: `Service/migrations/versions/20261012_audit_logs.py`.
- Test: `Service/tests/integration/identity/test_audit_logs.py`.

**Interfaces:**
- Produces `AuditLog.__tablename__ == "audit_logs"` and `PlatformAuditLog.__tablename__ == "platform_audit_logs"`.
- Produces migration head with `revision = "20261012audit"` and `down_revision = "1d2c12068b6a"`.

- [ ] **Step 1: Write failing migration/model tests**

```python
def test_audit_tables_are_created_by_migration(db_engine, migrated):
    names = set(inspect(db_engine).get_table_names())
    assert {"audit_logs", "platform_audit_logs"} <= names


def test_audit_columns_and_indexes_are_present(db_engine, migrated):
    audit = inspect(db_engine).get_columns("audit_logs")
    assert {"tenant_id", "actor_id", "actor_type", "action", "resource_type",
            "resource_id", "result", "trace_id", "redacted_diff", "created_at"} \
        <= {column["name"] for column in audit}
    indexes = {index["name"] for index in inspect(db_engine).get_indexes("audit_logs")}
    assert "ix_audit_logs_tenant_created" in indexes
```

- [ ] **Step 2: Run the tests and confirm the expected failure**

Run from `Service`:

```bash
DATABASE_URL=mysql+pymysql://root:root@127.0.0.1:3306/wa_local_test REQUIRE_MYSQL_TESTS=1 \
  uv run pytest -q tests/integration/identity/test_audit_logs.py::test_audit_tables_are_created_by_migration \
  tests/integration/identity/test_audit_logs.py::test_audit_columns_and_indexes_are_present --no-cov
```

Expected: FAIL because the two tables and indexes do not exist at the current migration head.

- [ ] **Step 3: Add the models**

Use `TenantIDMixin` for `AuditLog` so the primary key is `(tenant_id, id)`. Use `IDMixin` for `PlatformAuditLog`. Add the exact checks `result in ('success','failure')` and actor type checks from the spec. Add the composite foreign keys needed for tenant-safe actor/resource references, following the existing `SupportAccessGrant` pattern. Do not add relationships, update methods, delete methods, or DTOs.

- [ ] **Step 4: Add the migration**

Create the single-head revision with `down_revision = "1d2c12068b6a"`. Create both tables with `DATETIME(6)`, MySQL JSON, BINARY UUID columns, primary keys, foreign keys, checks, and indexes from the spec. `downgrade()` drops indexes and tables in reverse dependency order.

- [ ] **Step 5: Run migration tests and static checks**

```bash
DATABASE_URL=mysql+pymysql://root:root@127.0.0.1:3306/wa_local_test REQUIRE_MYSQL_TESTS=1 \
  uv run pytest -q tests/integration/identity/test_audit_logs.py::test_audit_tables_are_created_by_migration \
  tests/integration/identity/test_audit_logs.py::test_audit_columns_and_indexes_are_present --no-cov
uv run alembic check
uv run ruff check app migrations tests
uv run mypy app
```

Expected: table/index tests pass; Alembic reports no drift; ruff and mypy pass.

- [ ] **Step 6: Commit**

```bash
git add Service/app/modules/identity/models.py Service/migrations/versions/20261012_audit_logs.py \
  Service/tests/integration/identity/test_audit_logs.py
git commit -m "feat: add append-only audit log tables"
```

### Task 2: Add the audit writer and validation boundary

**Files:**
- Create: `Service/app/modules/identity/audit.py`.
- Create: `Service/tests/unit/identity/test_audit.py`.

**Interfaces:**

```python
record_tenant_audit(
    session: Session, *, tenant_id: str, actor_id: str, action: str,
    resource_type: str, resource_id: str | None, result: Literal["success", "failure"] = "success",
    redacted_diff: Mapping[str, object] | None = None, trace_id: str | None = None,
) -> AuditLog

record_platform_audit(
    session: Session, *, actor_id: str | None, actor_type: Literal["platform_member", "system"],
    action: str, target_tenant_id: str | None, resource_type: str,
    resource_id: str | None, result: Literal["success", "failure"] = "success",
    redacted_metadata: Mapping[str, object] | None = None, trace_id: str | None = None,
) -> PlatformAuditLog
```

Both functions validate the fixed action/resource registries, recursively validate forbidden keys and bounded JSON values, derive `trace_id` from `request_id.get_request_id()` when present, add the model to the supplied session, call `session.flush()`, and never commit or rollback.

- [ ] **Step 1: Write failing unit tests**

```python
def test_tenant_audit_requires_registered_action_and_safe_diff(session):
    with pytest.raises(ServiceError, match="unsupported audit action"):
        record_tenant_audit(session, tenant_id=T, actor_id=A, action="arbitrary", ...)


def test_nested_secret_key_is_rejected_before_flush(session):
    with pytest.raises(ServiceError, match="forbidden audit field"):
        record_tenant_audit(session, ..., redacted_diff={"profile": {"password": "x"}})


def test_writer_flushes_but_does_not_commit(monkeypatch, session):
    commits = []
    monkeypatch.setattr(session, "commit", lambda: commits.append(True))
    row = record_tenant_audit(session, ..., trace_id="trace-fixed")
    assert row.trace_id == "trace-fixed"
    assert commits == []
```

- [ ] **Step 2: Run tests and verify they fail for the missing module/behavior**

```bash
uv run pytest -q tests/unit/identity/test_audit.py --no-cov
```

Expected: FAIL because `app.modules.identity.audit` and the writer functions do not exist.

- [ ] **Step 3: Implement the registries and validators**

Register only `support_access.approve` and resource type `support_access_request` for this phase. Recursively walk mappings and lists; reject forbidden keys case-insensitively; allow `None`, bool, int, finite float, short strings, UUID strings, and recursively bounded lists/maps; reject bytes, objects, NaN/Infinity, oversized strings, and more than 20 nested levels. Raise a fixed `ServiceError` without echoing values.

- [ ] **Step 4: Implement session-bound recorders**

Construct the model, `session.add(row)`, `session.flush()`, return the row. Use the supplied actor/tenant context and only use request context for the trace ID. If no request ID exists, require an explicit `trace_id`; do not silently use `"-"` for an audit record.

- [ ] **Step 5: Run unit tests and static checks**

```bash
uv run pytest -q tests/unit/identity/test_audit.py --no-cov
uv run ruff check app tests scripts
uv run mypy app
```

Expected: all audit unit tests pass; static checks pass.

- [ ] **Step 6: Commit**

```bash
git add Service/app/modules/identity/audit.py Service/tests/unit/identity/test_audit.py
git commit -m "feat: add session-bound audit writer"
```

### Task 3: Audit the P4 support approval transaction

**Files:**
- Modify: `Service/app/modules/identity/services/support_access.py:283-390`.
- Modify: `Service/tests/integration/identity/test_audit_logs.py`.

**Interfaces:**
- Consumes `record_tenant_audit(session, ...)` from Task 2.
- Produces one successful tenant audit row with action `support_access.approve`, resource type `support_access_request`, resource ID `request_id`, actor `actor_id`, and the current request trace ID.

- [ ] **Step 1: Write failing integration tests**

```python
def test_approve_request_commits_grant_decision_and_audit(db_engine, ...):
    result = approve_request(...)
    with db_engine.connect() as conn:
        assert conn.execute(text("SELECT decision FROM support_access_requests ...")).scalar() == "approved"
        assert conn.execute(text("SELECT COUNT(*) FROM support_access_grants ...")).scalar() == 1
        assert conn.execute(text("SELECT action, resource_id, actor_id FROM audit_logs ...")).one()


def test_audit_failure_rolls_back_grant_and_decision(monkeypatch, db_engine, ...):
    monkeypatch.setattr(audit, "record_tenant_audit", lambda *args, **kwargs: (_ for _ in ()).throw(ValueError("audit failure")))
    with pytest.raises(ServiceError, match="内部错误"):
        approve_request(...)
    assert decision == "pending"
    assert grant_count == 0
```

- [ ] **Step 2: Run the tests and verify the expected failure**

```bash
DATABASE_URL=mysql+pymysql://root:root@127.0.0.1:3306/wa_local_test REQUIRE_MYSQL_TESTS=1 \
  uv run pytest -q tests/integration/identity/test_audit_logs.py::test_approve_request_commits_grant_decision_and_audit \
  tests/integration/identity/test_audit_logs.py::test_audit_failure_rolls_back_grant_and_decision --no-cov
```

Expected: the audit row is absent because approval does not yet call the writer; the rollback test fails because the injected writer is unused.

- [ ] **Step 3: Add the audit call before the existing commit**

After `_apply_approval(...)` and before `session.commit()`, call `record_tenant_audit(session, tenant_id=tenant_id, actor_id=actor_id, action="support_access.approve", resource_type="support_access_request", resource_id=request_id, redacted_diff={"decision": {"from": "pending", "to": "approved"}, "grant_id": grant_id, "allowed_actions": list(allowed_actions), "expires_at": iso(expires_at)})`. Do not add a second Session or commit inside the service. Convert `ValueError`/audit validation failures to the existing fixed `STATE_CONFLICT` or `INTERNAL` path without exposing exception text; ensure the outer transaction rolls back.

- [ ] **Step 4: Run the focused integration tests**

```bash
DATABASE_URL=mysql+pymysql://root:root@127.0.0.1:3306/wa_local_test REQUIRE_MYSQL_TESTS=1 \
  uv run pytest -q tests/integration/identity/test_audit_logs.py::test_approve_request_commits_grant_decision_and_audit \
  tests/integration/identity/test_audit_logs.py::test_audit_failure_rolls_back_grant_and_decision --no-cov
```

Expected: both pass; exactly one audit row exists on success and no grant/decision/audit rows persist on failure.

- [ ] **Step 5: Commit**

```bash
git add Service/app/modules/identity/services/support_access.py Service/tests/integration/identity/test_audit_logs.py
git commit -m "feat: audit support access approvals atomically"
```

### Task 4: Complete isolation, migration, documentation, and gates

**Files:**
- Modify: `Service/tests/integration/identity/test_audit_logs.py`.
- Modify: `Service/app/modules/identity/README.md`.
- Modify: `Service/tests/integration/README.md`.
- Modify: `docs/quality/ACCEPTANCE.md`.
- Modify: `docs/WORK-LOG.md`.

- [ ] **Step 1: Add isolation and rollback tests**

Add tests for wrong tenant, missing explicit system trace, P/M audit table separation, forbidden nested keys, max depth, exact fixed action/resource registration, and migration downgrade/re-upgrade. Each test uses synthetic IDs and a `_test` schema.

- [ ] **Step 2: Run complete backend gates**

```bash
cd Service
DATABASE_URL=mysql+pymysql://root:root@127.0.0.1:3306/wa_local_test REQUIRE_MYSQL_TESTS=1 APP_ENV=test make check-db
uv run alembic check
```

Expected: migration roundtrip, all tests pass, line/branch coverage each >=80%, ruff and mypy pass, no new Alembic operations.

- [ ] **Step 3: Verify no HTTP contract drift**

```bash
uv run python scripts/export_openapi.py
cd ..
pnpm --filter @wa/api-client run generate
git diff --exit-code -- Service/contracts/openapi.lock.json packages/api-client/src/generated
```

Expected: generated files unchanged because LOG02 adds no HTTP API.

- [ ] **Step 4: Update documentation only from evidence**

Record the migration revision, audit row counts, focused approval tests, complete gate output, and the exact remaining limits: no query API, no cleanup, no collector, no notification logs. Do not mark T14 done and do not change DEC05 to approved.

- [ ] **Step 5: Run final review checks**

```bash
git diff --check
node tooling/agent-quality/src/cli.mjs check --registry /home/agent/project/whatsapp/reviews/local-check-registry.json --cwd .
git status --short --branch
```

- [ ] **Step 6: Commit**

```bash
git add Service/app/modules/identity/README.md Service/tests/integration/README.md \
  docs/quality/ACCEPTANCE.md docs/WORK-LOG.md Service/tests/integration/identity/test_audit_logs.py
git commit -m "test: close LOG02 audit isolation gates"
```

## Final Handoff

After Task 4, request a whole-branch review before merging or pushing. The branch remains local until the user separately authorizes remote publication. The final report must state the migration head, test count, coverage line/branch values, static checks, generated-contract result, and that query/cleanup/collector functionality remains out of scope.
