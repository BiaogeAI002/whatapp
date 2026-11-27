"""F20.01-B same-session export download tickets."""

import logging
import uuid

import pytest
from sqlalchemy import text

ORIGIN = {"Origin": "http://testserver"}


def _issue(client, completed_export: dict):
    return client.post(
        f"/api/v1/exports/{completed_export['id']}/download-tickets",
        headers={
            **ORIGIN,
            "X-CSRF-Token": completed_export["actor"]["csrf"],
        },
    )


def _token_url(response) -> str:
    assert response.status_code == 200, response.text
    return response.json()["data"]["ticket_url"]


def _expire(sql: str, completed_export: dict, *, identify: str) -> None:
    with completed_export["setup"]["db_engine"].begin() as connection:
        connection.execute(
            text(sql),
            {
                "tenant": completed_export["setup"]["tenant"]["id"],
                "id": identify,
            },
        )


def test_ticket_streams_ranges_and_redacts_path(
    client,
    completed_export,
    caplog,
):
    caplog.set_level(logging.INFO, logger="app.core.request_logging")
    issued = _issue(client, completed_export)
    ticket_url = _token_url(issued)
    token = ticket_url.rsplit("/", 1)[-1]
    assert set(issued.json()["data"]) == {"ticket_url", "expires_at"}
    assert issued.headers["cache-control"] == "no-store"

    full = client.get(ticket_url)
    assert full.status_code == 200
    assert full.headers["content-type"].startswith("text/csv")
    assert full.headers["accept-ranges"] == "bytes"
    assert full.headers["cache-control"] == "private, no-store"
    assert full.headers["x-content-type-options"] == "nosniff"
    assert full.content.startswith(b"\xef\xbb\xbf")
    assert "attachment" in full.headers["content-disposition"]

    ranged = client.get(ticket_url, headers={"Range": "bytes=0-9"})
    assert ranged.status_code == 206
    assert len(ranged.content) == 10
    assert ranged.headers["content-range"].startswith("bytes 0-9/")

    head = client.head(ticket_url)
    assert head.status_code == 200
    assert int(head.headers["content-length"]) == len(full.content)

    ticket_logs = [
        record for record in caplog.records
        if getattr(record, "path", "").startswith("/file-downloads/")
    ]
    assert ticket_logs
    assert all(record.path == "/file-downloads/{ticket}" for record in ticket_logs)
    app_logs = [
        record for record in caplog.records
        if record.name == "app.core.request_logging"
    ]
    assert token not in repr([record.__dict__ for record in app_logs])

    with completed_export["setup"]["db_engine"].connect() as connection:
        stored_hash = connection.execute(
            text(
                "SELECT ticket_hash FROM download_tickets "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND file_id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {
                "tenant": completed_export["setup"]["tenant"]["id"],
                "id": completed_export["file_id"],
            },
        ).scalar_one()
    assert stored_hash != token
    assert len(stored_hash) == 64

    assert client.get("/api/v1/file-downloads/not-a-ticket").status_code == 404
    invalid_range = client.get(ticket_url, headers={"Range": "bytes=999999-1000000"})
    assert invalid_range.status_code == 416


def test_ticket_denies_another_session_and_other_tenant(
    client,
    completed_export,
):
    ticket_url = _token_url(_issue(client, completed_export))
    other = completed_export["setup"]["switch"]("other")
    denied = client.get(ticket_url)
    assert denied.status_code == 404

    completed_export["setup"]["switch"]("admin")
    denied_same_member_new_session = client.get(ticket_url)
    assert denied_same_member_new_session.status_code == 403
    assert denied_same_member_new_session.json()["error"]["code"] == "DOWNLOAD_SUBJECT_MISMATCH"
    assert other["member_id"]


def test_ticket_checks_current_permission(client, completed_export):
    ticket_url = _token_url(_issue(client, completed_export))
    with completed_export["setup"]["db_engine"].begin() as connection:
        connection.execute(
            text(
                "DELETE rp FROM role_permissions rp "
                "JOIN member_roles mr ON mr.tenant_id=rp.tenant_id "
                "AND mr.role_id=rp.role_id "
                "WHERE mr.tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND mr.membership_id=UNHEX(REPLACE(:member,'-','')) "
                "AND rp.permission_code='contacts.import'"
            ),
            {
                "tenant": completed_export["setup"]["tenant"]["id"],
                "member": completed_export["actor"]["member_id"],
            },
        )
    denied = client.get(ticket_url)
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "DOWNLOAD_SUBJECT_MISMATCH"


def test_ticket_issue_requires_csrf(client, completed_export):
    response = client.post(
        f"/api/v1/exports/{completed_export['id']}/download-tickets",
        headers=ORIGIN,
    )
    assert response.status_code == 403


def test_expired_ticket_and_export_are_denied(client, completed_export):
    ticket_url = _token_url(_issue(client, completed_export))
    _expire(
        "UPDATE download_tickets "
        "SET expires_at=UTC_TIMESTAMP(6)-INTERVAL 1 SECOND "
        "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
        "AND file_id=UNHEX(REPLACE(:id,'-',''))",
        completed_export,
        identify=completed_export["file_id"],
    )
    expired = client.get(ticket_url)
    assert expired.status_code == 410
    assert expired.json()["error"]["code"] == "DOWNLOAD_TICKET_EXPIRED"


def test_revoked_ticket_is_denied(client, completed_export):
    ticket_url = _token_url(_issue(client, completed_export))
    _expire(
        "UPDATE download_tickets "
        "SET revoked_at=UTC_TIMESTAMP(6) "
        "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
        "AND file_id=UNHEX(REPLACE(:id,'-',''))",
        completed_export,
        identify=completed_export["file_id"],
    )
    revoked = client.get(ticket_url)
    assert revoked.status_code == 410
    assert revoked.json()["error"]["code"] == "DOWNLOAD_TICKET_EXPIRED"


def test_expired_export_cannot_issue_new_ticket(client, completed_export):
    _expire(
        "UPDATE export_jobs "
        "SET expires_at=UTC_TIMESTAMP(6)-INTERVAL 1 SECOND "
        "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
        "AND id=UNHEX(REPLACE(:id,'-',''))",
        completed_export,
        identify=completed_export["id"],
    )
    expired = _issue(client, completed_export)
    assert expired.status_code == 410
    assert expired.json()["error"]["code"] == "DOWNLOAD_EXPORT_EXPIRED"


def test_ticket_gateway_rejects_file_that_is_no_longer_ready(
    client,
    completed_export,
):
    ticket_url = _token_url(_issue(client, completed_export))
    _expire(
        "UPDATE files SET status='quarantined' "
        "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
        "AND id=UNHEX(REPLACE(:id,'-',''))",
        completed_export,
        identify=completed_export["file_id"],
    )

    denied = client.get(ticket_url)
    assert denied.status_code == 409
    assert denied.json()["error"]["code"] == "DOWNLOAD_FILE_NOT_READY"


def test_ticket_gateway_rejects_export_expired_after_issue(
    client,
    completed_export,
):
    ticket_url = _token_url(_issue(client, completed_export))
    _expire(
        "UPDATE export_jobs SET expires_at=UTC_TIMESTAMP(6)-INTERVAL 1 SECOND "
        "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
        "AND id=UNHEX(REPLACE(:id,'-',''))",
        completed_export,
        identify=completed_export["id"],
    )

    denied = client.get(ticket_url)
    assert denied.status_code == 410
    assert denied.json()["error"]["code"] == "DOWNLOAD_EXPORT_EXPIRED"


def test_ticket_service_rechecks_current_permission_before_creation(
    client,
    completed_export,
):
    with completed_export["setup"]["db_engine"].begin() as connection:
        connection.execute(
            text(
                "DELETE rp FROM role_permissions rp "
                "JOIN member_roles mr ON mr.tenant_id=rp.tenant_id "
                "AND mr.role_id=rp.role_id "
                "WHERE mr.tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND mr.membership_id=UNHEX(REPLACE(:member,'-','')) "
                "AND rp.permission_code='contacts.import'"
            ),
            {
                "tenant": completed_export["setup"]["tenant"]["id"],
                "member": completed_export["actor"]["member_id"],
            },
        )

    from app.modules.exports.service import issue_export_download_ticket
    from app.modules.identity.services.common import ServiceError

    with pytest.raises(ServiceError) as exc:
        issue_export_download_ticket(
            completed_export["setup"]["tenant"]["id"],
            completed_export["actor"]["member_id"],
            str(uuid.uuid4()),
            completed_export["id"],
        )

    assert exc.value.code == "DOWNLOAD_SUBJECT_MISMATCH"


def test_ticket_issue_rejects_non_succeeded_export_job(
    client,
    completed_export,
):
    _expire(
        "UPDATE job_runs SET status='failed' "
        "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
        "AND id=("
        "SELECT job_id FROM export_jobs "
        "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
        "AND id=UNHEX(REPLACE(:id,'-',''))"
        ")",
        completed_export,
        identify=completed_export["id"],
    )

    denied = _issue(client, completed_export)
    assert denied.status_code == 409
    assert denied.json()["error"]["code"] == "STATE_CONFLICT"


def test_masked_contact_export_ticket_uses_contacts_read(
    client,
    completed_masked_contact_export,
):
    issued = _issue(client, completed_masked_contact_export)
    ticket_url = _token_url(issued)

    downloaded = client.get(ticket_url, headers={"Range": "bytes=0-9"})
    assert downloaded.status_code == 206
    assert len(downloaded.content) == 10


def test_full_contact_export_ticket_rechecks_current_pii_permission(
    client,
    completed_full_contact_export,
):
    issued = _issue(client, completed_full_contact_export)
    ticket_url = _token_url(issued)
    with completed_full_contact_export["setup"]["db_engine"].begin() as connection:
        connection.execute(
            text(
                "DELETE rp FROM role_permissions rp "
                "JOIN member_roles mr ON mr.tenant_id=rp.tenant_id "
                "AND mr.role_id=rp.role_id "
                "WHERE mr.tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND mr.membership_id=UNHEX(REPLACE(:member,'-','')) "
                "AND rp.permission_code='contacts.pii.read'"
            ),
            {
                "tenant": completed_full_contact_export["setup"]["tenant"]["id"],
                "member": completed_full_contact_export["actor"]["member_id"],
            },
        )

    denied = client.get(ticket_url)
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "DOWNLOAD_SUBJECT_MISMATCH"


def test_contact_export_ticket_issue_requires_contacts_read(
    client,
    completed_masked_contact_export,
):
    denied_actor = completed_masked_contact_export["setup"]["switch"](
        completed_masked_contact_export["setup"]["actors"]["no_permission"]
    )
    denied = _issue(
        client,
        {**completed_masked_contact_export, "actor": denied_actor},
    )
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "DOWNLOAD_SUBJECT_MISMATCH"


# HEAD 响应没有 body（`json()` 会抛 JSONDecodeError），所以这里只断状态码。
# 两条 410 走的是 downloads.py 里两段不同条件：导出过期看 exports/files 行，
# 票据失效看 download_tickets 行；分支区分靠 RED 打在各自条件上（删哪段只有
# 对应那条用例变绿），不靠 HEAD 的响应体。
def test_head_download_anonymous_is_401(client, completed_export):
    """HEAD 与 GET 共用 _download_private_file：没有会话 → 401。"""

    ticket_url = _token_url(_issue(client, completed_export))
    client.cookies.clear()
    response = client.head(ticket_url)
    assert response.status_code == 401


def test_head_download_other_session_is_403(client, completed_export):
    """同一成员、换一个会话拿同一张票据 → 403 DOWNLOAD_SUBJECT_MISMATCH。"""

    ticket_url = _token_url(_issue(client, completed_export))
    completed_export["setup"]["switch"]("admin")
    response = client.head(ticket_url)
    assert response.status_code == 403


def test_head_download_unknown_ticket_is_404(client, completed_export):
    completed_export["setup"]["switch"]("admin")
    response = client.head("/api/v1/file-downloads/not-a-ticket")
    assert response.status_code == 404


def test_head_download_file_not_ready_is_409(client, completed_export):
    """先发券、再把文件状态改成非 ready：HEAD 必须在文件状态这一层挡住。"""

    ticket_url = _token_url(_issue(client, completed_export))
    _expire(
        "UPDATE files SET status='quarantined' "
        "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
        "AND id=UNHEX(REPLACE(:id,'-',''))",
        completed_export,
        identify=completed_export["file_id"],
    )
    # 字面路径：负向覆盖扫描器只认调用点的字面 URL（ticket_url 变量会整格漏记）。
    response = client.head(f"/api/v1/file-downloads/{ticket_url.rsplit('/', 1)[-1]}")
    assert response.status_code == 409


def test_head_download_expired_export_is_410(client, completed_export):
    """先发券、再让导出过期：必须命中 exports 这一条 410，而不是票据那条。"""

    ticket_url = _token_url(_issue(client, completed_export))
    _expire(
        "UPDATE export_jobs "
        "SET expires_at=UTC_TIMESTAMP(6)-INTERVAL 1 SECOND "
        "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
        "AND id=UNHEX(REPLACE(:id,'-',''))",
        completed_export,
        identify=completed_export["id"],
    )
    response = client.head(ticket_url)
    assert response.status_code == 410


def test_head_download_expired_ticket_is_410(client, completed_export):
    """先发券、再把票据行改成过期：必须命中票据这一条 410。"""

    ticket_url = _token_url(_issue(client, completed_export))
    _expire(
        "UPDATE download_tickets "
        "SET expires_at=UTC_TIMESTAMP(6)-INTERVAL 1 SECOND "
        "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
        "AND file_id=UNHEX(REPLACE(:id,'-',''))",
        completed_export,
        identify=completed_export["file_id"],
    )
    response = client.head(ticket_url)
    assert response.status_code == 410
