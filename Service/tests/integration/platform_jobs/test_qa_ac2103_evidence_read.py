"""AC21.03 独立验收（QA2）：`PlatformJobView.evidence` 只读扩展。

独立于作者用例：证据载荷由本文件自行构造，覆盖 detail/list/其它 kind 与
缺失/超限/job_id 不符/非法 JSON/未知版本，并验证 ops_restore 无 P cancel/retry。
"""

from __future__ import annotations

import json
from pathlib import Path

from app.modules.operations import restore_job


def _evidence(job_id: str, **overrides) -> dict:
    checks = {name: True for name in restore_job.RESTORE_CHECKS}
    values = {
        "job_id": job_id,
        "verdict": "succeeded",
        "started_at": restore_job.utcnow(),
        "finished_at": restore_job.utcnow(),
        "source": {"database": "qa_src_test", "migration_revision": "rev-a"},
        "target": {"database": "qa_tgt_test", "migration_revision": "rev-a"},
        "control_database": "qa_ctl_test",
        "archive": {"sha256": "a" * 64, "size_bytes": 128},
        "database_dump": {"sha256": "b" * 64, "size_bytes": 96},
        "files": {"count": 1, "manifest_sha256": "c" * 64},
        "table_counts": {"tenants": 1},
        "external_state_match": True,
        "worker_stop": {"confirmed": True, "confirmed_at": restore_job.utcnow()},
        "checks": checks,
        "failure_point": None,
    }
    values.update(overrides)
    return restore_job.build_evidence(**values)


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


def test_detail_only_for_ops_restore_and_never_in_list(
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
    assert data["evidence"] is not None
    assert data["evidence"]["job_id"] == job_id
    assert data["evidence"]["verdict"] == "succeeded"
    assert data["evidence"]["target"]["database"] == "qa_tgt_test"
    assert [item["name"] for item in data["evidence"]["checks"]] == list(
        restore_job.RESTORE_CHECKS
    )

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
    print(
        "PROBE evidence_read detail_ops_restore=present "
        f"checks={len(data['evidence']['checks'])} "
        "list_evidence=null other_kind_evidence=null"
    )


def test_bad_evidence_files_degrade_to_null_without_500(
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
    url = f"/api/v1/platform-jobs/{job_id}"

    missing = client.get(url)
    assert missing.status_code == 200, missing.text
    assert missing.json()["data"]["evidence"] is None

    _write(evidence_dir, job_id, "not-json-at-all")
    malformed = client.get(url)
    assert malformed.status_code == 200, malformed.text
    assert malformed.json()["data"]["evidence"] is None

    _write(evidence_dir, job_id, _evidence("00000000-0000-0000-0000-000000000000"))
    mismatched = client.get(url)
    assert mismatched.status_code == 200, mismatched.text
    assert mismatched.json()["data"]["evidence"] is None

    _write(evidence_dir, job_id, {"format_version": 2, "job_id": job_id})
    future = client.get(url)
    assert future.status_code == 200, future.text
    assert future.json()["data"]["evidence"] is None

    _write(evidence_dir, job_id, _evidence(job_id, verdict="cancelled"))
    bad_verdict = client.get(url)
    assert bad_verdict.status_code == 200, bad_verdict.text
    assert bad_verdict.json()["data"]["evidence"] is None

    path = _write(evidence_dir, job_id, _evidence(job_id))
    path.write_text("x" * (restore_job.EVIDENCE_MAX_BYTES + 1), encoding="utf-8")
    oversized = client.get(url)
    assert oversized.status_code == 200, oversized.text
    assert oversized.json()["data"]["evidence"] is None

    # 临时文件不残留（原子写）。
    assert not list(Path(evidence_dir).glob("*.tmp"))
    print(
        "PROBE evidence_bad_files missing=null invalid_json=null "
        "job_id_mismatch=null future_version=null bad_verdict=null "
        "oversized=null http_status=200 no_500=True tmp_files=0"
    )


def test_ops_restore_has_no_cancel_or_retry(
    client,
    db_engine,
    platform_actor,
    platform_csrf,
    platform_job_factory,
):
    from sqlalchemy.orm import Session

    from app.modules.platform_jobs.models import PlatformJobRun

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
        headers={**headers, "Idempotency-Key": "qa2-ac2103-retry-0001"},
    )
    assert retry.status_code == 409, retry.text

    with Session(db_engine) as session:
        row = session.get(PlatformJobRun, job_id)
        assert row is not None
        assert row.status == "running"
        assert row.cancel_requested_at is None
        assert row.retry_of_job_id is None
        assert row.version == 2
    print(
        f"PROBE ops_restore_control cancel={cancel.status_code} "
        f"retry={retry.status_code} cancel_requested_at=null retry_of_job_id=null"
    )
