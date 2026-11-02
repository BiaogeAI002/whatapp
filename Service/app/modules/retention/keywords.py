"""DEC05 cleanup for keyword hits, versions, and terminal scan history."""

from datetime import datetime, timedelta

from sqlalchemy import delete, exists, select, tuple_

from app import db
from app.modules.identity.models import JobRun
from app.modules.keywords.models import (
    KeywordHit,
    KeywordRule,
    KeywordRuleVersion,
    KeywordScanRun,
)
from app.modules.retention.core import (
    utc_naive,
    utc_now_naive,
    validate_cleanup_args,
)


def purge_keyword_retention(
    *,
    hit_retain_days: int = 90,
    version_retain_days: int = 365,
    batch_size: int = 1000,
    now: datetime | None = None,
    dry_run: bool = False,
) -> dict[str, int]:
    """Delete keyword data in hit → version → scan order.

    Version cleanup protects the current rule version and any version still
    referenced by a surviving hit. A dry run treats hits selected in the same
    batch as removed when evaluating that reference.
    """
    validate_cleanup_args(retain_days=hit_retain_days, batch_size=batch_size)
    validate_cleanup_args(retain_days=version_retain_days, batch_size=batch_size)
    current = utc_naive(now) if now is not None else utc_now_naive()
    hit_cutoff = current - timedelta(days=hit_retain_days)
    version_cutoff = current - timedelta(days=version_retain_days)

    with db.session() as session:
        hit_keys = [
            (row.tenant_id, row.id)
            for row in session.execute(
                select(KeywordHit.tenant_id, KeywordHit.id)
                .where(KeywordHit.matched_at < hit_cutoff)
                .order_by(KeywordHit.matched_at, KeywordHit.id)
                .limit(batch_size)
            ).all()
        ]
        version_keys = _version_candidates(
            session,
            cutoff=version_cutoff,
            batch_size=batch_size,
            ignored_hit_keys=hit_keys if dry_run else None,
        )
        job_reference = exists().where(
            JobRun.tenant_id == KeywordScanRun.tenant_id,
            JobRun.id == KeywordScanRun.job_id,
            JobRun.status.in_(("succeeded", "failed", "cancelled")),
            JobRun.updated_at < hit_cutoff,
        )
        scan_keys = [
            (row.tenant_id, row.id)
            for row in session.execute(
                select(KeywordScanRun.tenant_id, KeywordScanRun.id)
                .where(job_reference)
                .order_by(KeywordScanRun.updated_at, KeywordScanRun.id)
                .limit(batch_size)
            ).all()
        ]
        counts = {
            "keyword_hits": len(hit_keys),
            "keyword_rule_versions": len(version_keys),
            "keyword_scan_runs": len(scan_keys),
        }
        if dry_run:
            return counts

        if hit_keys:
            session.execute(
                delete(KeywordHit).where(
                    tuple_(KeywordHit.tenant_id, KeywordHit.id).in_(hit_keys)
                )
            )
            session.flush()

        version_keys = _version_candidates(
            session,
            cutoff=version_cutoff,
            batch_size=batch_size,
        )
        if version_keys:
            session.execute(
                delete(KeywordRuleVersion).where(
                    tuple_(
                        KeywordRuleVersion.tenant_id,
                        KeywordRuleVersion.id,
                    ).in_(version_keys)
                )
            )
            session.flush()

        if scan_keys:
            session.execute(
                delete(KeywordScanRun).where(
                    tuple_(KeywordScanRun.tenant_id, KeywordScanRun.id).in_(
                        scan_keys
                    )
                )
            )
        session.commit()
        return {
            "keyword_hits": len(hit_keys),
            "keyword_rule_versions": len(version_keys),
            "keyword_scan_runs": len(scan_keys),
        }


def _version_candidates(
    session,
    *,
    cutoff: datetime,
    batch_size: int,
    ignored_hit_keys: list[tuple[str, str]] | None = None,
) -> list[tuple[str, str]]:
    current_reference = exists().where(
        KeywordRule.tenant_id == KeywordRuleVersion.tenant_id,
        KeywordRule.id == KeywordRuleVersion.rule_id,
        KeywordRule.rule_version == KeywordRuleVersion.rule_version,
    )
    hit_reference = exists().where(
        KeywordHit.tenant_id == KeywordRuleVersion.tenant_id,
        KeywordHit.rule_id == KeywordRuleVersion.rule_id,
        KeywordHit.rule_version == KeywordRuleVersion.rule_version,
    )
    if ignored_hit_keys:
        hit_reference = exists().where(
            KeywordHit.tenant_id == KeywordRuleVersion.tenant_id,
            KeywordHit.rule_id == KeywordRuleVersion.rule_id,
            KeywordHit.rule_version == KeywordRuleVersion.rule_version,
            tuple_(KeywordHit.tenant_id, KeywordHit.id).not_in(
                ignored_hit_keys
            ),
        )
    rows = session.execute(
        select(KeywordRuleVersion.tenant_id, KeywordRuleVersion.id)
        .where(
            KeywordRuleVersion.created_at < cutoff,
            ~current_reference,
            ~hit_reference,
        )
        .order_by(
            KeywordRuleVersion.created_at,
            KeywordRuleVersion.tenant_id,
            KeywordRuleVersion.id,
        )
        .limit(batch_size)
    ).all()
    return [(row.tenant_id, row.id) for row in rows]
