# T14-A Local Backup and Restore Acceptance

> 当前状态（2026-11-01）：REV-040 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md)。
> 下文环境、步骤、测试数量和截图保留原验收时点；本次仅同步审核/合并状态，未重新运行浏览器或外部服务。未覆盖项指原切片边界，后续进展见[任务清单](TASKS.md)。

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

REV-040 当前 GPT 技术补审 passed（2026-11-01）；修复已合并并推送 `main`（`c6389ac`）；见[补审报告](REV-025-042-TECHNICAL-REVIEW.md)。

## Gate Note

The final Service suite passed **1142 tests**. The review/backup targeted set
passed **38 tests**. Coverage passed at **line 92.70% / branch 80.11%**; Ruff,
mypy 186 source files, Alembic, `pnpm check`, Compose, JSON and diff checks
passed.

## Technical review rerun (2026-11-01)

The 2026-10-29 results above remain historical evidence. The current WABK2 stream requires an authenticated end marker; whole-block truncation and header-only input are rejected. Legacy WABK1 packages must be regenerated from an available source.

A fresh real MySQL drill restored `wa_rev040_wabk2_20261101_test` into `wa_rev040_restore_20261101_test`, revision `b8f3d1a6c942`. Two tenants, two conversations/messages, one private file, one pending Job and accepted/pending/unknown notification states matched. Unknown had no next attempt; corruption and existing targets were rejected. Restore took 2.893 seconds. No worker/provider was started; production RPO/RTO is not claimed. See [result](artifacts/rev025-042/backup-restore-result.json) and [review](REV-025-042-TECHNICAL-REVIEW.md).
