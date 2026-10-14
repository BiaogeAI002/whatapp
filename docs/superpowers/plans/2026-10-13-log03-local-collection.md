# LOG03 Local Log Collection Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add secure local JSON file logging, size rotation, and a read-only `wa-logs` query/check CLI without changing HTTP contracts or adding external services.

**Architecture:** Extend the existing `Settings` and `configure_logging` path with stdout/file output and two rotating JSON handlers. Keep application logs in the Agent.Space `app-logs` directory separate from `wa-env` process logs. Implement `scripts/log_query.py` as a standard-library read-only parser and install a small user-directory wrapper.

**Tech Stack:** Python 3.11 standard library logging/argparse/json/pathlib, pydantic-settings, pytest, ruff, mypy.

**Spec:** `docs/superpowers/specs/2026-10-13-log03-local-collection-design.md`

## Global Constraints

- No Loki, ELK, OTel, Sentry, Redis, database table, HTTP API, or OpenAPI change.
- JSON output must reuse the LOG01 `JsonFormatter` field whitelist.
- New directories are `0700`; new log files and rotated files are `0600`.
- Default project path is `runtime/logs`; Agent.Space development config overrides it to `/home/agent/.local/share/wa-dev/app-logs`.
- File rotation supports one process/one instance only; multi-worker deployments use stdout.
- `configure_logging` is startup-only and idempotent; tests use `reset_logging_for_tests()`.
- `wa-logs` reads only `LOG_DIR` files and never mutates, uploads, deletes, or prints raw log messages.

## Review Focus

- **Handler lifecycle:** repeated startup calls and test resets must not duplicate stdout/file/error records.
- **File security:** permission failures, existing broad-permission directories, and rotated files must be detected without silently weakening permissions.
- **Rotation ordering:** numeric backups are read from the largest suffix to the smallest, then current; this is chronological old-to-new because `.1` is the newest backup and `.10` is older under `RotatingFileHandler`.
- **Malformed input:** partial/bad JSON lines are skipped without echoing their contents; `check` returns nonzero while query commands remain usable.
- **Configuration boundary:** backend and CLI must resolve the same Agent.Space log directory regardless of current working directory.

### Task 1: Extend logging configuration and handlers

**Files:**
- Modify: `Service/app/core/config.py`.
- Modify: `Service/app/core/logging.py`.
- Modify: `Service/app/core/README.md`.
- Modify: `/home/agent/.local/share/wa-dev/development.env` and `/home/agent/.local/bin/wa-dev` only as local runtime setup, not repository source.
- Test: `Service/tests/unit/core/test_log_collection.py`.

**Interfaces:**

```python
configure_logging(settings: Settings | None = None) -> None
reset_logging_for_tests() -> None
```

- [ ] Write failing tests for `LOG_OUTPUT`, `LOG_DIR`, byte/count bounds, directory/file permissions, handler idempotence, and stdout/file/error routing.
- [ ] Run `uv run pytest tests/unit/core/test_log_collection.py -q --no-cov`; expected failure because settings and file handlers do not exist.
- [ ] Add validated Settings fields: `log_output`, `log_dir`, `log_max_bytes`, `log_backup_count`.
- [ ] Add a file-safe handler factory using `RotatingFileHandler`, `delay=True`, a 0600 creation path, and an error-level filter/handler for `error.jsonl`.
- [ ] Add startup-only handler installation, handler identity markers, and `reset_logging_for_tests()` that closes/removes only LOG03-owned handlers.
- [ ] Preserve existing Uvicorn routing and LOG01 formatter behavior.
- [ ] Run focused tests, ruff, and mypy; expected all pass.
- [ ] Commit `feat: add rotating local JSON log handlers`.

### Task 2: Add read-only log query/check tool

**Files:**
- Create: `scripts/log_query.py`.
- Create: `/home/agent/.local/bin/wa-logs` wrapper.
- Test: `Service/tests/unit/core/test_log_query.py`.
- Modify: `scripts/README.md`.

**Interfaces:**

```text
wa-logs tail [--lines N] [--log-dir DIR]
wa-logs errors [--lines N] [--log-dir DIR]
wa-logs request REQUEST_ID [--log-dir DIR]
wa-logs search [--event EVENT] [--status STATUS] [--level LEVEL] [--request-id ID] [--log-dir DIR]
wa-logs check [--log-dir DIR]
```

- [ ] Write failing tests for empty directories, numeric rotation order, filters, bad JSON, fixed-field output, and `check` exit statuses.
- [ ] Run the focused tests; expected failure because the parser/CLI is absent.
- [ ] Implement standard-library parsing of only `app.jsonl`, `error.jsonl`, and numeric rotated siblings.
- [ ] Implement numeric ordering (largest backup suffix first, then current), tail of the newest records, exact request ID filtering, event/status/level filters, and stderr bad-line counts without printing bad content.
- [ ] Implement `check`: directory existence/readability/0700-or-stricter, file 0600-or-stricter, JSON validity, and required field shape. Empty/missing logs return 0; permission or malformed lines return 1.
- [ ] Ensure output never reconstructs `msg`, exception text, URL/query, or arbitrary record fields; emit only approved fields.
- [ ] Install the user wrapper that reads `/home/agent/.local/share/wa-dev/development.env` and dispatches to the project script.
- [ ] Run focused tests and script smoke checks; expected all pass.
- [ ] Commit `feat: add read-only local log query tool`.

### Task 3: Wire Agent.Space runtime configuration and docs

**Files:**
- Modify: `.env.example`.
- Modify: `/home/agent/.local/share/wa-dev/development.env`.
- Modify: `/home/agent/.local/bin/wa-dev` if needed.
- Modify: `DEVELOPMENT.md`.
- Modify: `docs/delivery/LOGGING-GAP-REPORT.md`.

- [ ] Add `LOG_OUTPUT=stdout,file`, `LOG_DIR=/home/agent/.local/share/wa-dev/app-logs`, `LOG_MAX_BYTES=10485760`, `LOG_BACKUP_COUNT=5` to the local development env without committing secrets.
- [ ] Document separation between manager logs and application logs, single-process file logging, permissions, and `wa-logs` commands.
- [ ] Run backend startup with file logging, verify app/error JSON files and permissions, and query a known request ID.
- [ ] Run `wa-logs check` and verify a clean result.
- [ ] Commit `docs: document local log collection setup`.

### Task 4: Full verification and handoff

**Files:**
- Modify: `docs/WORK-LOG.md`.
- Modify: `docs/quality/ACCEPTANCE.md`.

- [ ] Run `uv run pytest -q --cov-report=json:coverage.json` against `wa_local_test`.
- [ ] Run `uv run python scripts/check_coverage.py coverage.json`, `ruff`, and `mypy`.
- [ ] Run frontend checks and confirm generated OpenAPI/TS files have no diff.
- [ ] Run agent-quality config/traceability checks.
- [ ] Record actual counts, coverage, permissions, rotation, CLI, and remaining scope; do not mark T14 complete.
- [ ] Commit `docs: record LOG03 local collection verification`.

## Completion Contract

The branch is ready for review only when all tests pass, logs are written to the configured app directory with permissions, `wa-logs check` passes, generated contracts are unchanged, and the working tree contains only intentional committed changes. Remote push/PR remains a separate integration choice.
