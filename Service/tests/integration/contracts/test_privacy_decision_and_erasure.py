"""Synthetic tenant-only privacy workflows: decision finality, erasure receipt, cross-tenant 404."""

import uuid
from pathlib import Path

from sqlalchemy import select

from app import db
from app.modules.exports.models import DownloadTicket
from app.modules.privacy.models import PrivacyEraseFile, PrivacyEraseReceipt
from app.workers.privacy_erase_worker import run_once
from tests.integration.privacy import conftest as privacy_fixtures
from tests.integration.privacy.test_privacy_erase_files import _file_and_ticket, _media_erase_rows
from tests.integration.privacy.test_privacy_export_api import _completed_export, _create_and_approve
from tests.integration.privacy.test_privacy_request_api import _create, _headers, _login

first_tenant = second_tenant = privacy_fixtures.privacy_setup
ROOT = "/api/v1/privacy-requests"


def test_terminal_decisions_cannot_be_reversed(client, first_tenant):
    csrf = _login(client, first_tenant["requester"])
    created = [_create(client, first_tenant, csrf) for _ in range(2)]
    assert all(r.status_code == 201 and r.json()["data"]["decision"] == "pending" for r in created)
    csrf = _login(client, first_tenant["approver"])
    for creation, action, opposite in zip(
        created, ("approve", "reject"), ("reject", "approve"), strict=True
    ):
        rid = creation.json()["data"]["id"]

        def decide(which, version, rid=rid):
            return client.post(
                f"{ROOT}/{rid}/{which}",
                headers=_headers(csrf, version=version),
                **({"json": {"reason": "synthetic rejection"}} if which == "reject" else {}),
            )

        accepted = decide(action, creation.json()["data"]["version"])
        assert accepted.status_code == (202 if action == "approve" else 200), accepted.text
        data = accepted.json()["data"]
        row = data["request"] if action == "approve" else data
        assert row["id"] == rid and row["decided_by"] == first_tenant["approver"]["member_id"]
        assert row["decision"] == ("approved" if action == "approve" else "rejected")
        assert row["job_id"] == (data["job"]["id"] if action == "approve" else None)
        assert decide(opposite, row["version"]).status_code == 409
        fetched = client.get(f"{ROOT}/{rid}")
        assert fetched.status_code == 200 and fetched.json()["data"] == row


def test_erase_status_binds_receipt_to_deleted_bytes(client, first_tenant, tmp_path):
    _, root, target, path, ticket = _media_erase_rows(first_tenant, tmp_path)
    _, control, control_ticket = _file_and_ticket(first_tenant, root)
    assert Path(path).read_bytes() == Path(control).read_bytes() == b'{"subject":"synthetic"}'
    approved = _create_and_approve(client, first_tenant, action="erase")
    rid = approved["request"]["id"]
    settings = client.app.state.settings
    settings.files_private_dir = str(root)
    assert run_once(settings=settings) is True
    assert run_once(settings=settings) is False
    result = client.get(f"{ROOT}/{rid}/erase")
    assert result.status_code == 200, result.text
    view = result.json()["data"]
    assert (
        view["request_id"] == rid and view["status"] == "succeeded" and view["files_deleted"] == 1
    )
    with db.session() as session:
        receipt = session.scalars(
            select(PrivacyEraseReceipt).where(
                PrivacyEraseReceipt.tenant_id == target.tenant_id,
                PrivacyEraseReceipt.request_id == rid,
                PrivacyEraseReceipt.job_id == approved["job"]["id"],
            )
        ).one()
        task = session.scalars(
            select(PrivacyEraseFile).where(
                PrivacyEraseFile.tenant_id == target.tenant_id,
                PrivacyEraseFile.receipt_id == receipt.id,
            )
        ).one()
        assert task.file_id == target.id and task.status == "deleted"
        assert session.get(DownloadTicket, (ticket.tenant_id, ticket.id)).revoked_at is not None
        assert (
            session.get(DownloadTicket, (control_ticket.tenant_id, control_ticket.id)).revoked_at
            is None
        )
    assert not Path(path).exists()
    assert Path(control).read_bytes() == b'{"subject":"synthetic"}'


def test_requested_cross_tenant_export_is_concealed_as_404(
    client, first_tenant, second_tenant, tmp_path
):
    # 契约 API-CONTRACT.md:585 明写「跨租户 404」：用 404 隐藏资源存在性，
    # 403 会告诉攻击者「这个 id 存在但不是你的」。所以这里断言 404，并验证
    # 「别人的 id」和「根本不存在的 id」返回完全一样的错误码，不可区分。
    a = _completed_export(client, first_tenant, tmp_path)
    b = _completed_export(client, second_tenant, tmp_path)
    assert first_tenant["tenant"]["id"] != second_tenant["tenant"]["id"]
    for completed in (a, b):
        assert completed["export"]["request_id"] == completed["request"]["id"]
        assert (
            completed["export"]["status"] == "succeeded"
            and completed["export"]["download_available"]
        )
    denied = client.get(f"{ROOT}/{a['request']['id']}/export")
    assert denied.status_code == 404, (denied.status_code, denied.json()["error"]["code"])

    missing = client.get(f"{ROOT}/{uuid.uuid4()}/export")
    assert missing.status_code == 404
    assert denied.json()["error"]["code"] == missing.json()["error"]["code"], (
        "跨租户与不存在必须不可区分，否则等于泄露资源存在性"
    )
