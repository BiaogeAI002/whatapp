"""F21.02-J: `PlatformJobView.evidence` read-only extension (P-only)."""

from __future__ import annotations

import json
import os
from pathlib import Path

from app.modules.operations import restore_job


def _evidence(job_id: str, **overrides) -> dict:
    payload = {
        "job_id": job_id,
        "verdict": "succeeded",
        "started_at": restore_job.utcnow(),
        "finished_at": restore_job.utcnow(),
        "source": {"database": "src_test", "migration_revision": "rev1"},
        "target": {"database": "tgt_test", "migration_revision": "rev1"},
        "control_database": "ctl_test",
        "archive": {"sha256": "a" * 64, "size_bytes": 100},
        "database_dump": {"sha256": "b" * 64, "size_bytes": 90},
        "files": {"count": 1, "manifest_sha256": "c" * 64},
        "table_counts": {"tenants": 1},
        "external_state_match": True,
        "worker_stop": {"confirmed": True, "confirmed_at": restore_job.utcnow()},
        "checks": {name: True for name in restore_job.RESTORE_CHECKS},
        "failure_point": None,
    }
    payload.update(overrides)
    return restore_job.build_evidence(**payload)


def _write(directory: Path, job_id: str, payload: dict | str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{job_id}.json"
    if isinstance(payload, str):
        path.write_text(payload, encoding="utf-8")
    else:
        path.write_text(
            json.dumps(payload, ensure_ascii=False, default=str),
            encoding="utf-8",
        )
    return path


def test_detail_returns_evidence_and_list_never_reads_files(
    client,
    platform_actor,
    platform_job_factory,
    monkeypatch,
    tmp_path,
):
    evidence_dir = tmp_path / "evidence"
    monkeypatch.setenv("OPS_RESTORE_EVIDENCE_DIR", str(evidence_dir))
    job_id = platform_job_factory(
        status="succeeded",
        kind=restore_job.OPS_RESTORE_KIND,
        resource_type=restore_job.OPS_RESTORE_RESOURCE_TYPE,
    )
    _write(evidence_dir, job_id, _evidence(job_id))

    detail = client.get(f"/api/v1/platform-jobs/{job_id}")
    assert detail.status_code == 200, detail.text
    data = detail.json()["data"]
    assert data["kind"] == "ops_restore"
    evidence = data["evidence"]
    assert evidence["format_version"] == 1
    assert evidence["job_id"] == job_id
    assert evidence["verdict"] == "succeeded"
    assert evidence["failure_point"] is None
    assert evidence["control_database"] == "ctl_test"
    assert evidence["source"] == {
        "database": "src_test",
        "migration_revision": "rev1",
    }
    assert evidence["target"] == {
        "database": "tgt_test",
        "migration_revision": "rev1",
    }
    assert evidence["archive"] == {"sha256": "a" * 64, "size_bytes": 100}
    assert evidence["database_dump"] == {"sha256": "b" * 64, "size_bytes": 90}
    assert evidence["files"] == {"count": 1, "manifest_sha256": "c" * 64}
    assert evidence["table_counts"] == {"tenants": 1}
    assert evidence["external_state_match"] is True
    assert evidence["worker_stop"]["confirmed"] is True
    assert [item["name"] for item in evidence["checks"]] == list(
        restore_job.RESTORE_CHECKS
    )
    assert all(item["ok"] for item in evidence["checks"])

    listing = client.get("/api/v1/platform-jobs", params={"kind": "ops_restore"})
    assert listing.status_code == 200, listing.text
    rows = listing.json()["data"]
    assert [row["id"] for row in rows] == [job_id]
    assert rows[0]["evidence"] is None

    other_id = platform_job_factory(
        status="succeeded",
        kind="template_validation",
        resource_type="template_version",
    )
    _write(evidence_dir, other_id, _evidence(other_id))
    other = client.get(f"/api/v1/platform-jobs/{other_id}")
    assert other.status_code == 200, other.text
    assert other.json()["data"]["evidence"] is None


def test_detail_evidence_is_null_not_500_for_bad_files(
    client,
    platform_actor,
    platform_job_factory,
    monkeypatch,
    tmp_path,
):
    evidence_dir = tmp_path / "evidence"
    monkeypatch.setenv("OPS_RESTORE_EVIDENCE_DIR", str(evidence_dir))
    job_id = platform_job_factory(
        status="succeeded",
        kind=restore_job.OPS_RESTORE_KIND,
        resource_type=restore_job.OPS_RESTORE_RESOURCE_TYPE,
    )

    missing = client.get(f"/api/v1/platform-jobs/{job_id}")
    assert missing.status_code == 200, missing.text
    assert missing.json()["data"]["evidence"] is None

    path = _write(evidence_dir, job_id, "not-json")
    malformed = client.get(f"/api/v1/platform-jobs/{job_id}")
    assert malformed.status_code == 200, malformed.text
    assert malformed.json()["data"]["evidence"] is None

    _write(
        evidence_dir,
        job_id,
        _evidence("00000000-0000-0000-0000-000000000000"),
    )
    mismatched = client.get(f"/api/v1/platform-jobs/{job_id}")
    assert mismatched.status_code == 200, mismatched.text
    assert mismatched.json()["data"]["evidence"] is None

    _write(evidence_dir, job_id, {"format_version": 99})
    unsupported = client.get(f"/api/v1/platform-jobs/{job_id}")
    assert unsupported.status_code == 200, unsupported.text
    assert unsupported.json()["data"]["evidence"] is None

    path.write_text("x" * (restore_job.EVIDENCE_MAX_BYTES + 1), encoding="utf-8")
    oversized = client.get(f"/api/v1/platform-jobs/{job_id}")
    assert oversized.status_code == 200, oversized.text
    assert oversized.json()["data"]["evidence"] is None

    assert not list(Path(evidence_dir).glob("*.tmp"))


def test_running_ops_restore_job_exposes_partial_evidence(
    client,
    platform_actor,
    platform_job_factory,
    monkeypatch,
    tmp_path,
):
    evidence_dir = tmp_path / "evidence"
    monkeypatch.setenv("OPS_RESTORE_EVIDENCE_DIR", str(evidence_dir))
    job_id = platform_job_factory(
        status="running",
        kind=restore_job.OPS_RESTORE_KIND,
        resource_type=restore_job.OPS_RESTORE_RESOURCE_TYPE,
    )
    partial = _evidence(
        job_id,
        verdict=None,
        finished_at=None,
        checks={name: False for name in restore_job.RESTORE_CHECKS},
        failure_point=None,
    )
    _write(evidence_dir, job_id, partial)

    detail = client.get(f"/api/v1/platform-jobs/{job_id}")
    assert detail.status_code == 200, detail.text
    evidence = detail.json()["data"]["evidence"]
    assert evidence is not None
    assert evidence["verdict"] is None
    assert evidence["finished_at"] is None
    assert all(item["ok"] is False for item in evidence["checks"])



def test_ops_restore_kind_has_no_p_cancel_or_retry(
    client,
    db_engine,
    platform_actor,
    platform_csrf,
    platform_job_factory,
):
    job_id = platform_job_factory(
        status="running",
        kind=restore_job.OPS_RESTORE_KIND,
        resource_type=restore_job.OPS_RESTORE_RESOURCE_TYPE,
        version=2,
    )
    headers = {
        "Origin": "http://testserver",
        "X-CSRF-Token": platform_csrf,
        "If-Match": '"2"',
    }
    cancel = client.post(f"/api/v1/platform-jobs/{job_id}/cancel", headers=headers)
    assert cancel.status_code == 409, cancel.text
    retry = client.post(
        f"/api/v1/platform-jobs/{job_id}/retry",
        headers={**headers, "Idempotency-Key": "f21-02j-retry-key-0009"},
    )
    assert retry.status_code == 409, retry.text

    from sqlalchemy.orm import Session

    from app.modules.platform_jobs.models import PlatformJobRun

    with Session(db_engine) as session:
        row = session.get(PlatformJobRun, job_id)
        assert row is not None
        assert row.status == "running"
        assert row.cancel_requested_at is None
        assert row.retry_of_job_id is None
