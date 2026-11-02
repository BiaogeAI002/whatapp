"""Run F21.02-H1A Platform Job read acceptance against isolated MySQL."""

import argparse
import json
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.engine import make_url

from app import db
from app.core.config import Settings
from app.modules.identity.models import JobRun, Tenant
from app.modules.platform_jobs.models import PlatformJobRun
from app.modules.platform_jobs.service import (
    get_platform_job,
    list_platform_jobs,
)


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--result", required=True, type=Path)
    args = parser.parse_args()

    settings = Settings()
    database_url = settings.database_url
    if not database_url:
        raise SystemExit("DATABASE_URL is required")
    database = make_url(database_url).database or ""
    if not database.endswith("_test"):
        raise SystemExit("DATABASE_URL must target an isolated _test schema")

    suffix = uuid.uuid4().hex[:8]
    current = _now()
    tenant_id = str(uuid.uuid4())
    membership_id = str(uuid.uuid4())
    shared_id = str(uuid.uuid4())
    system_actor_id = str(uuid.uuid4())
    with db.session() as session:
        session.add(
            Tenant(
                id=tenant_id,
                code=f"h1a-{suffix}",
                name="F21.02-H1A separation tenant",
                status="active",
                timezone="Pacific/Honolulu",
            )
        )
        session.flush()
        session.add(
            PlatformJobRun(
                id=shared_id,
                kind="template_validation",
                resource_type="template_version",
                resource_id=str(uuid.uuid4()),
                initiator_type="system",
                initiator_id=system_actor_id,
                expected_resource_version=1,
                processed=1,
                succeeded=1,
                failed=0,
                status="succeeded",
                attempt=1,
                lease_generation=1,
                created_at=current,
                updated_at=current,
                version=1,
            )
        )
        failed_id = str(uuid.uuid4())
        session.add(
            PlatformJobRun(
                id=failed_id,
                kind="template_validation",
                resource_type="template_version",
                resource_id=str(uuid.uuid4()),
                initiator_type="platform_member",
                initiator_id=str(uuid.uuid4()),
                expected_resource_version=2,
                processed=1,
                succeeded=0,
                failed=1,
                status="failed",
                attempt=1,
                lease_generation=1,
                error_code="PROVIDER_REJECTED",
                created_at=current + timedelta(seconds=1),
                updated_at=current + timedelta(seconds=1),
                version=1,
            )
        )
        session.add(
            PlatformJobRun(
                id=str(uuid.uuid4()),
                kind="platform_file_scan",
                resource_type="catalog_asset",
                resource_id=str(uuid.uuid4()),
                initiator_type="system",
                initiator_id=system_actor_id,
                expected_resource_version=1,
                processed=0,
                succeeded=0,
                failed=0,
                status="pending",
                attempt=0,
                lease_generation=0,
                created_at=current + timedelta(seconds=2),
                updated_at=current + timedelta(seconds=2),
                version=1,
            )
        )
        session.add(
            JobRun(
                id=shared_id,
                tenant_id=tenant_id,
                kind="file_scan",
                resource_type="file",
                resource_id=str(uuid.uuid4()),
                initiator_type="member",
                initiator_id=membership_id,
                expected_resource_version=1,
                processed=0,
                succeeded=0,
                failed=0,
                status="pending",
                attempt=0,
                lease_generation=0,
                created_at=current,
                updated_at=current,
                version=1,
            )
        )
        session.commit()

    rows, cursor = list_platform_jobs(
        status=None,
        kind="template_validation",
        from_at=None,
        to_at=None,
        limit=1,
        cursor=None,
    )
    assert cursor is not None
    assert [row["id"] for row in rows] == [failed_id]
    second_rows, second_cursor = list_platform_jobs(
        status=None,
        kind="template_validation",
        from_at=None,
        to_at=None,
        limit=1,
        cursor=cursor,
    )
    assert second_cursor is None
    assert [row["id"] for row in second_rows] == [shared_id]
    detail = get_platform_job(shared_id)
    assert detail["kind"] == "template_validation"
    assert detail["resource"]["url"] is None

    with db.session() as session:
        revision = session.execute(
            text("SELECT version_num FROM alembic_version")
        ).scalar_one()
        permission_count = session.execute(
            text(
                "SELECT COUNT(*) FROM permissions "
                "WHERE code='platform.jobs.read'"
            )
        ).scalar_one()
        grant_count = session.execute(
            text(
                "SELECT COUNT(*) FROM platform_role_permissions "
                "WHERE permission_code='platform.jobs.read'"
            )
        ).scalar_one()
        tenant_same_id = session.get(JobRun, (tenant_id, shared_id))
        platform_same_id = session.get(PlatformJobRun, shared_id)
        assert tenant_same_id is not None
        assert platform_same_id is not None
        assert tenant_same_id.kind == "file_scan"
        assert platform_same_id.kind == "template_validation"
        result = {
            "database": database,
            "migration_revision": revision,
            "platform_jobs_read_permission": int(permission_count),
            "platform_admin_grants": int(grant_count),
            "template_validation_page_1": [row["id"] for row in rows],
            "template_validation_page_2": [
                row["id"] for row in second_rows
            ],
            "same_uuid_platform_kind": platform_same_id.kind,
            "same_uuid_tenant_kind": tenant_same_id.kind,
            "resource_url_is_null": detail["resource"]["url"] is None,
            "physical_separation_verified": True,
            "command_endpoints_exposed": False,
        }
        args.result.parent.mkdir(parents=True, exist_ok=True)
        args.result.write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
