"""DEC16 same-session tickets for tenant-private Files."""

import uuid

from sqlalchemy import text

from app import db
from app.modules.identity.models import JobRun
from app.modules.identity.services.common import now
from tests.integration.files.conftest import ORIGIN

CSV = b"Phone,Name\n13800138000,Private Alice\n"


def _issue(client, actor: dict, file_id: str, *, csrf: bool = True):
    headers = dict(ORIGIN)
    if csrf:
        headers["X-CSRF-Token"] = actor["csrf"]
    return client.post(
        f"/api/v1/files/{file_id}/download-tickets",
        headers=headers,
    )


def _ticket_url(response) -> str:
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert set(data) == {"ticket_url", "expires_at"}
    return data["ticket_url"]


def _grant_actor_permissions(file_setup, actor: dict) -> None:
    with file_setup["db_engine"].connect() as connection:
        role_ids = connection.execute(
            text(
                "SELECT role_id FROM member_roles "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND membership_id=UNHEX(REPLACE(:member,'-',''))"
            ),
            {
                "tenant": file_setup["tenant"]["id"],
                "member": actor["member_id"],
            },
        ).scalars().all()
    for role_id in role_ids:
        for permission in ("contacts.import", "contacts.pii.read"):
            with file_setup["db_engine"].begin() as connection:
                existing = connection.execute(
                    text(
                        "SELECT 1 FROM role_permissions "
                        "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                        "AND role_id=:role AND permission_code=:permission"
                    ),
                    {
                        "tenant": file_setup["tenant"]["id"],
                        "role": role_id,
                        "permission": permission,
                    },
                ).first()
                if existing is None:
                    connection.execute(
                        text(
                            "INSERT INTO role_permissions "
                            "(tenant_id,id,created_at,updated_at,version,"
                            "role_id,permission_code) VALUES "
                            "(UNHEX(REPLACE(:tenant,'-','')),"
                            "UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
                            ":role,:permission)"
                        ),
                        {
                            "tenant": file_setup["tenant"]["id"],
                            "id": str(uuid.uuid4()),
                            "role": role_id,
                            "permission": permission,
                            "now": now(),
                        },
                    )


def _remove_permission(file_setup, member_id: str, permission: str) -> None:
    with file_setup["db_engine"].begin() as connection:
        connection.execute(
            text(
                "DELETE rp FROM role_permissions rp "
                "JOIN member_roles mr ON mr.tenant_id=rp.tenant_id "
                "AND mr.role_id=rp.role_id "
                "WHERE mr.tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND mr.membership_id=UNHEX(REPLACE(:member,'-','')) "
                "AND rp.permission_code=:permission"
            ),
            {
                "tenant": file_setup["tenant"]["id"],
                "member": member_id,
                "permission": permission,
            },
        )


def _active_delete_job(file_setup, file_id: str) -> str:
    with db.session() as session:
        row = session.execute(
            text(
                "SELECT version FROM files "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {
                "tenant": file_setup["tenant"]["id"],
                "id": file_id,
            },
        ).scalar_one()
        job = JobRun(
            tenant_id=file_setup["tenant"]["id"],
            kind="file_delete",
            resource_type="file",
            resource_id=file_id,
            initiator_type="member",
            initiator_id=file_setup["actors"]["admin"]["member_id"],
            expected_resource_version=row,
            status="running",
            processed=0,
            succeeded=0,
            failed=0,
            attempt=1,
            lease_generation=1,
            lease_until=now().replace(year=now().year + 1),
            created_at=now(),
            updated_at=now(),
            version=2,
        )
        session.add(job)
        session.commit()
        job_id = job.id
    return job_id


def test_contact_import_ticket_streams_private_bytes(
    client,
    file_setup,
    ready_file_factory,
):
    admin = file_setup["switch"]("admin")
    file_id = ready_file_factory(
        filename="private-contact-source.csv",
        content=CSV,
    )

    issued = _issue(client, admin, file_id)
    ticket_url = _ticket_url(issued)
    assert issued.headers["cache-control"] == "no-store"

    full = client.get(ticket_url)
    assert full.status_code == 200, full.text
    assert full.content == CSV
    assert full.headers["accept-ranges"] == "bytes"
    assert full.headers["x-content-type-options"] == "nosniff"
    assert "private-contact-source.csv" in full.headers["content-disposition"]

    ranged = client.get(ticket_url, headers={"Range": "bytes=0-9"})
    assert ranged.status_code == 206
    assert len(ranged.content) == 10
    assert client.head(ticket_url).status_code == 200

    token = ticket_url.rsplit("/", 1)[-1]
    with file_setup["db_engine"].connect() as connection:
        stored = connection.execute(
            text(
                "SELECT ticket_hash FROM download_tickets "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND file_id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {
                "tenant": file_setup["tenant"]["id"],
                "id": file_id,
            },
        ).scalar_one()
    assert stored != token
    assert len(stored) == 64


def test_contact_import_ticket_requires_csrf_and_pii_permissions(
    client,
    file_setup,
    ready_file_factory,
):
    admin = file_setup["switch"]("admin")
    file_id = ready_file_factory(content=CSV)
    assert _issue(client, admin, file_id, csrf=False).status_code == 403

    reader = file_setup["switch"]("reader")
    denied = _issue(client, reader, file_id)
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "DOWNLOAD_SUBJECT_MISMATCH"


def test_ticket_rechecks_current_pii_permission(
    client,
    file_setup,
    ready_file_factory,
):
    admin = file_setup["switch"]("admin")
    file_id = ready_file_factory(content=CSV)
    ticket_url = _ticket_url(_issue(client, admin, file_id))
    _remove_permission(file_setup, admin["member_id"], "contacts.pii.read")

    denied = client.get(ticket_url)
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "DOWNLOAD_SUBJECT_MISMATCH"


def test_ticket_is_bound_to_member_session_and_tenant(
    client,
    file_setup,
    ready_file_factory,
):
    admin = file_setup["switch"]("admin")
    file_id = ready_file_factory(content=CSV)
    ticket_url = _ticket_url(_issue(client, admin, file_id))

    same_member = file_setup["switch"]("admin")
    mismatch = client.get(ticket_url)
    assert mismatch.status_code == 403
    assert mismatch.json()["error"]["code"] == "DOWNLOAD_SUBJECT_MISMATCH"
    assert same_member["member_id"] == admin["member_id"]

    other = file_setup["switch"]("other")
    hidden = client.get(ticket_url)
    assert hidden.status_code == 404
    assert other["member_id"]


def test_active_delete_and_non_ready_file_block_tickets(
    client,
    file_setup,
    ready_file_factory,
):
    admin = file_setup["switch"]("admin")
    active_file_id = ready_file_factory(content=CSV)
    _active_delete_job(file_setup, active_file_id)
    blocked = _issue(client, admin, active_file_id)
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "FILE_DELETE_IN_PROGRESS"

    deleted_file_id = ready_file_factory(status="rejected")
    unavailable = _issue(client, admin, deleted_file_id)
    assert unavailable.status_code == 409
    assert unavailable.json()["error"]["code"] == "DOWNLOAD_FILE_NOT_READY"


def test_gateway_rechecks_file_state_and_active_delete(
    client,
    file_setup,
    ready_file_factory,
):
    admin = file_setup["switch"]("admin")
    file_id = ready_file_factory(content=CSV)
    ticket_url = _ticket_url(_issue(client, admin, file_id))
    _active_delete_job(file_setup, file_id)

    # 字面路径：负向覆盖扫描器只认调用点的字面 URL（ticket_url 变量会整格漏记）。
    blocked = client.get(f"/api/v1/file-downloads/{ticket_url.rsplit('/', 1)[-1]}")
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "FILE_DELETE_IN_PROGRESS"


def test_unknown_file_and_orphan_export_are_not_downloadable(
    client,
    file_setup,
    ready_file_factory,
):
    admin = file_setup["switch"]("admin")

    missing = _issue(client, admin, str(uuid.uuid4()))
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "RESOURCE_NOT_FOUND"

    orphan_export_id = ready_file_factory(purpose="export")
    orphan = _issue(client, admin, orphan_export_id)
    assert orphan.status_code == 409
    assert orphan.json()["error"]["code"] == "DOWNLOAD_FILE_NOT_READY"
