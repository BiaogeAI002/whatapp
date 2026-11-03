"""Platform Job retry visibility survives filtered list reloads."""

from app.modules.platform_jobs.schemas import PlatformJobView


def test_filtered_source_exposes_existing_retry_child(
    client,
    platform_csrf,
    platform_job_factory,
    domain_factory,
):
    domain = domain_factory()
    source_id = platform_job_factory(
        status="failed",
        resource_id=domain["id"],
        expected_resource_version=domain["version"],
        error_code="DNS_RETRY_EXHAUSTED",
    )
    created = client.post(
        f"/api/v1/platform-jobs/{source_id}/retry",
        headers={
            "Origin": "http://testserver",
            "X-CSRF-Token": platform_csrf,
            "If-Match": '"1"',
            "Idempotency-Key": "h1c-retry-visibility-0001",
        },
    )
    assert created.status_code == 202, created.text

    filtered = client.get(
        "/api/v1/platform-jobs",
        params={"status": "failed", "kind": "domain_verification"},
    )
    assert filtered.status_code == 200, filtered.text
    source = next(
        row for row in filtered.json()["data"] if row["id"] == source_id
    )
    assert source["has_retry_child"] is True

    detail = client.get(f"/api/v1/platform-jobs/{source_id}")
    assert detail.status_code == 200, detail.text
    assert detail.json()["data"]["has_retry_child"] is True
    assert "has_retry_child" in PlatformJobView.model_fields
