"""F21.02-H1A：平台 Job 的 ID 空间与租户 Job 完全隔离。"""

import uuid
from datetime import datetime

from sqlalchemy.orm import Session

from app.modules.identity.models import JobRun
from app.modules.platform_jobs.models import PlatformJobRun


def _job_fields(
    *,
    job_id: str,
    kind: str,
    resource_type: str,
    initiator_type: str,
    initiator_id: str,
    created_at: datetime,
) -> dict:
    return {
        "id": job_id,
        "kind": kind,
        "resource_type": resource_type,
        "resource_id": str(uuid.uuid4()),
        "initiator_type": initiator_type,
        "initiator_id": initiator_id,
        "expected_resource_version": 1,
        "processed": 0,
        "succeeded": 0,
        "failed": 0,
        "status": "pending",
        "attempt": 0,
        "lease_generation": 0,
        "created_at": created_at,
        "updated_at": created_at,
        "version": 1,
    }


def test_platform_job_api_never_resolves_tenant_job_ids(
    client,
    db_engine,
    platform_actor_factory,
    make_tenant,
    make_membership,
):
    platform_actor_factory(permissions=("platform.jobs.read",))
    tenant = make_tenant()
    member = make_membership(tenant_id=tenant["id"], status="active")
    created_at = datetime(2026, 11, 27, 9, 0)
    tenant_job_id = str(uuid.uuid4())
    platform_job_id = str(uuid.uuid4())
    with Session(db_engine) as session:
        session.add(
            JobRun(
                tenant_id=tenant["id"],
                **_job_fields(
                    job_id=tenant_job_id,
                    kind="file_scan",
                    resource_type="file",
                    initiator_type="member",
                    initiator_id=member["id"],
                    created_at=created_at,
                ),
            )
        )
        session.add(
            PlatformJobRun(
                **_job_fields(
                    job_id=platform_job_id,
                    kind="platform_file_scan",
                    resource_type="catalog_asset",
                    initiator_type="system",
                    initiator_id=str(uuid.uuid4()),
                    created_at=created_at,
                )
            )
        )
        session.commit()

    tenant_only = client.get(f"/api/v1/platform-jobs/{tenant_job_id}")
    missing = client.get(f"/api/v1/platform-jobs/{uuid.uuid4()}")
    assert tenant_only.status_code == 404, tenant_only.text
    assert missing.status_code == 404, missing.text
    # 不可区分：租户 job id 与随机 uuid 必须返回同一错误码。
    assert (
        tenant_only.json()["error"]["code"]
        == missing.json()["error"]["code"]
        == "RESOURCE_NOT_FOUND"
    )

    listed = client.get("/api/v1/platform-jobs", params={"limit": 50})
    assert listed.status_code == 200, listed.text
    body = listed.json()
    ids = [row["id"] for row in body["data"]]
    assert len(ids) == 1
    assert ids == [platform_job_id]
    assert body["page"]["next_cursor"] is None
    assert tenant_job_id not in ids
