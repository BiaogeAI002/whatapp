# NOT-RUN-UNBLOCK Specs (13 items, read-only, no pytest/DB, detailed)

1. Full Service pytest --durations=20
   Blocker: 15G RAM + 3G swap + full MySQL OOM (user禁令)
   Unblock: Ops runner in serial gate or user explicit authorization
   Command: TMPDIR=/var/tmp DATABASE_URL=... uv run pytest --durations=20 -q
   Expected: Top 20 slowest + total time + exit 0 (or not_run note)

2. Full coverage gate (check_coverage.py)
   Blocker: Same RAM/MySQL禁令
   Unblock: Same as 1
   Command: TMPDIR=/var/tmp ... pytest --cov... ; uv run python scripts/check_coverage.py
   Expected: coverage >=80% line/branch + exit 0

3. tests/integration/contracts (78+ passed)
   Blocker: Same
   Unblock: Same
   Command: TMPDIR=/var/tmp REQUIRE_MYSQL_TESTS=1 uv run pytest tests/integration/contracts/
   Expected: 78+ passed, 0 skipped, exit 0, db_remaining=0

4. make check (full backend+frontend)
   Blocker: Full suite RAM
   Unblock: Serial gate
   Command: TMPDIR=/var/tmp make check
   Expected: All subchecks exit 0

5. CI full gate (.github/workflows/ci.yml)
   Blocker: Local RAM, no real GITHUB_TOKEN for private
   Unblock: Ops CI runner
   Command: make ci-status or gh run view
   Expected: All jobs green or not_run with blocker

6. External WAHA/Evolution provider integration
   Blocker: No real credentials, no real WA number
   Unblock: User provides secret or approves mock
   Command: pytest tests/integration/provider/ with real URL
   Expected: 5+ passed or explicit not_run with condition

7. Real SMS/OAuth/translation export (DEC07)
   Blocker: No credentials, no real provider
   Unblock: User provides
   Command: pytest tests/integration/translation/
   Expected: not_run until credentials

8. Real backup/restore to external storage (T14)
   Blocker: No S3 credentials, no real bucket
   Unblock: User provides
   Command: uv run python scripts/backup.py --real
   Expected: not_run until approved

9. Full end-to-end with real WhatsApp number
   Blocker: No real WA number linked
   Unblock: User links one
   Command: make e2e or browser test with real session
   Expected: not_run

10. Performance load test (>100 concurrent)
    Blocker: 15G RAM limit
    Unblock: Dedicated runner with more RAM
    Command: locust or pytest with 100 users
    Expected: not_run

11. Real OCR on screenshots
    Blocker: No OCR service key
    Unblock: User provides
    Command: python -m pytest tests/ocr/
    Expected: not_run

12. Real payment/fee verification (DEC06)
    Blocker: No payment provider
    Unblock: User approves mock
    Command: pytest tests/payment/
    Expected: not_run

13. Full gate with all external not_run resolved
    Blocker: All above
    Unblock: All external credentials + more RAM runner
    Command: make full-gate
    Expected: 100% passed or approved exemptions

