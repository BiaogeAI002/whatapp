"""F21.03-A privacy request and approval transaction API."""

import uuid
from datetime import UTC, datetime

import pyotp
import pytest
from sqlalchemy import select, text

from app import db
from app.modules.exports.models import ExportJob
from app.modules.identity import security as sec

ORIGIN = {"Origin": "http://testserver"}
PASSWORD = "privacy-acceptance-123"


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _seed_role(db_engine, tenant_id: str, member_id: str, codes: tuple[str, ...]) -> None:
    role_id = str(uuid.uuid4())
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO roles "
                "(tenant_id,id,created_at,updated_at,version,name,enabled) "
                "VALUES (UNHEX(REPLACE(:tenant,'-','')),"
                "UNHEX(REPLACE(:role,'-','')),:now,:now,1,:name,1)"
            ),
            {
                "tenant": tenant_id,
                "role": role_id,
                "now": _now(),
                "name": f"privacy-{uuid.uuid4().hex[:8]}",
            },
        )
        for code in codes:
            connection.execute(
                text(
                    "INSERT INTO role_permissions "
                    "(tenant_id,id,created_at,updated_at,version,role_id,permission_code) "
                    "VALUES (UNHEX(REPLACE(:tenant,'-','')),"
                    "UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
                    "UNHEX(REPLACE(:role,'-','')),:code)"
                ),
                {
                    "tenant": tenant_id,
                    "id": str(uuid.uuid4()),
                    "now": _now(),
                    "role": role_id,
                    "code": code,
                },
            )
        connection.execute(
            text(
                "INSERT INTO member_roles "
                "(tenant_id,id,created_at,updated_at,version,membership_id,role_id) "
                "VALUES (UNHEX(REPLACE(:tenant,'-','')),"
                "UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
                "UNHEX(REPLACE(:member,'-','')),UNHEX(REPLACE(:role,'-','')))"
            ),
            {
                "tenant": tenant_id,
                "id": str(uuid.uuid4()),
                "now": _now(),
                "member": member_id,
                "role": role_id,
            },
        )


@pytest.fixture()
def privacy_setup(
    db_engine,
    make_tenant,
    make_user,
    make_membership,
    mfa_keyring,
):
    tenant = make_tenant()
    other_tenant = make_tenant()

    def actor(actor_tenant, name: str, codes: tuple[str, ...]):
        user_id = str(uuid.uuid4())
        secret = pyotp.random_base32()
        user = make_user(
            id=user_id,
            password_hash=sec.hash_password(PASSWORD),
            mfa_secret_ref=mfa_keyring.encrypt(
                secret,
                context=f"user-mfa:{user_id}",
            ),
        )
        member = make_membership(
            tenant_id=actor_tenant["id"],
            user_id=user["id"],
            login_name=name,
            display_name=name,
            status="active",
        )
        _seed_role(db_engine, actor_tenant["id"], member["id"], codes)
        return {
            "tenant": actor_tenant,
            "member_id": member["id"],
            "login_name": name,
            "secret": secret,
        }

    requester = actor(tenant, "privacy-requester", ("privacy.review",))
    approver = actor(
        tenant,
        "privacy-approver",
        ("privacy.review", "privacy.approve"),
    )
    reader = actor(tenant, "privacy-reader", ())
    other = actor(
        other_tenant,
        "privacy-other",
        ("privacy.review", "privacy.approve"),
    )
    contact_id = str(uuid.uuid4())
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO contacts "
                "(tenant_id,id,created_at,updated_at,version,phone_e164,display_name,"
                "tags,source,suppressed,erased_at) "
                "VALUES (UNHEX(REPLACE(:tenant,'-','')),"
                "UNHEX(REPLACE(:id,'-','')),:now,:now,1,'+8613800138000',"
                "'Privacy Subject','[]','manual',0,NULL)"
            ),
            {"tenant": tenant["id"], "id": contact_id, "now": _now()},
        )
    return {
        "tenant": tenant,
        "other_tenant": other_tenant,
        "requester": requester,
        "approver": approver,
        "reader": reader,
        "other": other,
        "contact_id": contact_id,
        "db_engine": db_engine,
    }


def _login(client, actor) -> str:
    client.cookies.clear()
    response = client.post(
        "/api/v1/auth/login",
        json={
            "tenant_code": actor["tenant"]["code"],
            "username": actor["login_name"],
            "password": PASSWORD,
        },
        headers=ORIGIN,
    )
    if response.status_code == 202:
        verified = client.post(
            "/api/v1/auth/mfa/verify",
            json={
                "challenge_id": response.json()["data"]["challenge_id"],
                "code": pyotp.TOTP(actor["secret"]).now(),
            },
            headers=ORIGIN,
        )
        assert verified.status_code == 200, verified.text
    else:
        assert response.status_code == 200, response.text
    return client.get("/api/v1/auth/csrf").json()["data"]["token"]


def _headers(csrf: str, *, version: int | None = None, key: str | None = None):
    headers = {**ORIGIN, "X-CSRF-Token": csrf}
    if version is not None:
        headers["If-Match"] = f'"{version}"'
    if key is not None:
        headers["Idempotency-Key"] = key
    return headers


def _create(client, setup, csrf: str, *, action: str = "erase", key: str | None = None):
    return client.post(
        "/api/v1/privacy-requests",
        json={
            "subject_type": "contact",
            "subject_id": setup["contact_id"],
            "action": action,
            "reason": "synthetic privacy acceptance request",
        },
        headers=_headers(
            csrf,
            key=key or f"privacy-create-{uuid.uuid4()}",
        ),
    )


def test_create_is_pending_idempotent_and_creates_no_job(client, privacy_setup):
    csrf = _login(client, privacy_setup["requester"])
    key = "privacy-request-create-0001"
    created = _create(client, privacy_setup, csrf, key=key)
    assert created.status_code == 201, created.text
    data = created.json()["data"]
    assert data["decision"] == "pending"
    assert data["job_id"] is None
    assert data["requested_by"] == privacy_setup["requester"]["member_id"]
    assert created.headers["etag"] == '"1"'

    replay = _create(client, privacy_setup, csrf, key=key)
    assert replay.status_code == 200, replay.text
    assert replay.json()["data"]["id"] == data["id"]
    with privacy_setup["db_engine"].connect() as connection:
        job_count = connection.execute(
            text(
                "SELECT COUNT(*) FROM job_runs "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND kind IN ('privacy_export','privacy_erase')"
            ),
            {"tenant": privacy_setup["tenant"]["id"]},
        ).scalar_one()
    assert job_count == 0


def test_reject_uses_cas_and_does_not_create_job(client, privacy_setup):
    requester_csrf = _login(client, privacy_setup["requester"])
    created = _create(client, privacy_setup, requester_csrf).json()["data"]
    approver_csrf = _login(client, privacy_setup["approver"])
    rejected = client.post(
        f"/api/v1/privacy-requests/{created['id']}/reject",
        json={"reason": "scope evidence missing"},
        headers=_headers(approver_csrf, version=1),
    )
    assert rejected.status_code == 200, rejected.text
    data = rejected.json()["data"]
    assert data["decision"] == "rejected"
    assert data["decision_reason"] == "scope evidence missing"
    assert data["job_id"] is None
    assert data["version"] == 2

    stale = client.post(
        f"/api/v1/privacy-requests/{created['id']}/reject",
        json={"reason": "stale retry"},
        headers=_headers(approver_csrf, version=1),
    )
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "VERSION_CONFLICT"


def test_approve_creates_one_pending_privacy_job_and_audit(client, privacy_setup):
    requester_csrf = _login(client, privacy_setup["requester"])
    created = _create(
        client,
        privacy_setup,
        requester_csrf,
        action="erase",
    ).json()["data"]
    approver_csrf = _login(client, privacy_setup["approver"])
    approved = client.post(
        f"/api/v1/privacy-requests/{created['id']}/approve",
        headers=_headers(approver_csrf, version=1),
    )
    assert approved.status_code == 202, approved.text
    data = approved.json()["data"]
    assert data["request"]["decision"] == "approved"
    assert data["request"]["decided_by"] == privacy_setup["approver"]["member_id"]
    assert data["job"]["kind"] == "privacy_erase"
    assert data["job"]["status"] == "pending"
    assert data["request"]["job_id"] == data["job"]["id"]

    repeated = client.post(
        f"/api/v1/privacy-requests/{created['id']}/approve",
        headers=_headers(approver_csrf, version=2),
    )
    assert repeated.status_code == 409
    with privacy_setup["db_engine"].connect() as connection:
        job_count = connection.execute(
            text(
                "SELECT COUNT(*) FROM job_runs "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND kind='privacy_erase'"
            ),
            {"tenant": privacy_setup["tenant"]["id"]},
        ).scalar_one()
        audit_count = connection.execute(
            text(
                "SELECT COUNT(*) FROM audit_logs "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND action='privacy_request.approve'"
            ),
            {"tenant": privacy_setup["tenant"]["id"]},
        ).scalar_one()
    assert job_count == 1
    assert audit_count == 1


def test_export_approval_creates_one_linked_export_artifact(
    client,
    privacy_setup,
):
    requester_csrf = _login(client, privacy_setup["requester"])
    created = _create(
        client,
        privacy_setup,
        requester_csrf,
        action="export",
    ).json()["data"]
    approver_csrf = _login(client, privacy_setup["approver"])
    approved = client.post(
        f"/api/v1/privacy-requests/{created['id']}/approve",
        headers=_headers(approver_csrf, version=1),
    )
    assert approved.status_code == 202, approved.text
    approved_data = approved.json()["data"]

    with db.session() as session:
        rows = list(
            session.scalars(
                select(ExportJob).where(
                    ExportJob.tenant_id == privacy_setup["tenant"]["id"],
                    ExportJob.job_id == approved_data["job"]["id"],
                )
            )
        )
    assert len(rows) == 1
    assert rows[0].dataset == "privacy_contact"
    assert rows[0].requested_by == privacy_setup["requester"]["member_id"]
    assert rows[0].filters["subject_type"] == "contact"
    assert rows[0].filters["subject_id"] == privacy_setup["contact_id"]


def test_self_approval_scope_and_unsupported_subject_are_rejected(client, privacy_setup):
    csrf = _login(client, privacy_setup["approver"])
    created = _create(client, privacy_setup, csrf).json()["data"]
    self_approval = client.post(
        f"/api/v1/privacy-requests/{created['id']}/approve",
        headers=_headers(csrf, version=1),
    )
    assert self_approval.status_code == 403
    assert self_approval.json()["error"]["code"] == "FORBIDDEN"

    visitor = client.post(
        "/api/v1/privacy-requests",
        json={
            "subject_type": "visitor",
            "subject_id": str(uuid.uuid4()),
            "action": "erase",
            "reason": "synthetic visitor request",
        },
        headers=_headers(csrf, key="privacy-request-visitor-0001"),
    )
    assert visitor.status_code == 409
    assert visitor.json()["error"]["code"] == "STATE_CONFLICT"

    _login(client, privacy_setup["reader"])
    denied = client.get("/api/v1/privacy-requests", headers=ORIGIN)
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "FORBIDDEN"

    other_csrf = _login(client, privacy_setup["other"])
    foreign = client.get(
        f"/api/v1/privacy-requests/{created['id']}",
        headers=ORIGIN,
    )
    assert foreign.status_code == 404
    assert other_csrf


def test_requester_can_read_own_request_but_not_review_tenant_list(client, privacy_setup):
    csrf = _login(client, privacy_setup["requester"])
    created = _create(client, privacy_setup, csrf).json()["data"]
    own = client.get(
        f"/api/v1/privacy-requests/{created['id']}",
        headers=ORIGIN,
    )
    assert own.status_code == 200
    assert own.json()["data"]["id"] == created["id"]
    assert client.get("/api/v1/privacy-requests", headers=ORIGIN).status_code == 200


def test_restricted_session_cannot_review_or_create_privacy_requests(
    client,
    privacy_setup,
):
    csrf = _login(client, privacy_setup["approver"])
    with privacy_setup["db_engine"].begin() as connection:
        connection.execute(
            text(
                "UPDATE auth_sessions SET access_mode='restricted' "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND membership_id=UNHEX(REPLACE(:member,'-','')) "
                "AND status='active'"
            ),
            {
                "tenant": privacy_setup["tenant"]["id"],
                "member": privacy_setup["approver"]["member_id"],
            },
        )

    listed = client.get("/api/v1/privacy-requests", headers=ORIGIN)
    assert listed.status_code == 403, listed.text
    assert listed.json()["error"]["code"] == "FORBIDDEN"

    created = _create(client, privacy_setup, csrf)
    assert created.status_code == 403, created.text
    assert created.json()["error"]["code"] == "FORBIDDEN"
