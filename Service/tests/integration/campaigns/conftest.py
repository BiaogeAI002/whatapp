"""F11.01-A template and campaign API fixtures."""

import json
import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import text

from app.modules.identity import security as sec

ORIGIN = {"Origin": "http://testserver"}
PERMISSIONS = (
    "message_templates.read",
    "message_templates.sync",
    "campaigns.read",
    "campaigns.edit",
    # F11.01-B 冻结：resume 需要 campaigns.edit + messages.send（其余命令只需 edit）。
    "messages.send",
    "contacts.read",
    "messages.read",
)


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _seed_role(
    db_engine,
    tenant_id: str,
    *,
    member_id: str,
    codes: tuple[str, ...],
) -> str:
    now = _now()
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
                "now": now,
                "name": f"campaign-{uuid.uuid4().hex[:8]}",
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
                    "now": now,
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
                "now": now,
                "member": member_id,
                "role": role_id,
            },
        )
    return role_id


@pytest.fixture()
def make_campaign_setup(client, db_engine, make_tenant, make_user, make_membership):
    def build():
        return _build_campaign_setup(client, db_engine, make_tenant, make_user, make_membership)

    return build


@pytest.fixture()
def campaign_setup(make_campaign_setup):
    return make_campaign_setup()


def _build_campaign_setup(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_membership,
):
    tenant = make_tenant()
    other_tenant = make_tenant()
    now = _now()

    def actor(*, selected_tenant: dict, login_name: str, codes: tuple[str, ...]):
        user = make_user(password_hash=sec.hash_password("campaign-password-123"))
        member = make_membership(
            tenant_id=selected_tenant["id"],
            user_id=user["id"],
            login_name=login_name,
            display_name=login_name,
            status="active",
        )
        role_id = _seed_role(
            db_engine,
            selected_tenant["id"],
            member_id=member["id"],
            codes=codes,
        )
        return {**member, "user_id": user["id"], "role_id": role_id, "codes": codes}

    editor = actor(selected_tenant=tenant, login_name="campaign-editor", codes=PERMISSIONS)
    reader = actor(
        selected_tenant=tenant,
        login_name="campaign-reader",
        codes=(
            "message_templates.read",
            "campaigns.read",
            "contacts.read",
        ),
    )
    other_editor = actor(
        selected_tenant=other_tenant,
        login_name="campaign-other-editor",
        codes=PERMISSIONS,
    )

    provider_id = str(uuid.uuid4())
    connection_id = str(uuid.uuid4())
    second_connection_id = str(uuid.uuid4())
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO provider_configs "
                "(tenant_id,id,created_at,updated_at,version,provider,name,"
                "secret_ref,capabilities,enabled) "
                "VALUES (UNHEX(REPLACE(:tenant,'-','')),"
                "UNHEX(REPLACE(:id,'-','')),:now,:now,1,'evolution','synthetic',"
                "NULL,:capabilities,1)"
            ),
            {
                "tenant": tenant["id"],
                "id": provider_id,
                "now": now,
                "capabilities": json.dumps(
                    {"templates": "unsupported", "whatsapp_business_messaging": "supported"}
                ),
            },
        )
        connection.execute(
            text(
                "INSERT INTO business_connections "
                "(tenant_id,id,created_at,updated_at,version,provider_config_id,provider,"
                "external_business_id,external_number_id,name,note,phone_e164,status,"
                "authorized_at,last_checked_at,last_error_code) "
                "VALUES (UNHEX(REPLACE(:tenant,'-','')),"
                "UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
                "UNHEX(REPLACE(:provider,'-','')),'evolution',:external_business,"
                ":external_number,'Synthetic connection',NULL,'+15550000001','active',"
                ":now,:now,NULL)"
            ),
            {
                "tenant": tenant["id"],
                "id": connection_id,
                "provider": provider_id,
                "now": now,
                "external_business": f"external-business-{uuid.uuid4()}",
                "external_number": f"external-number-{uuid.uuid4()}",
            },
        )
        connection.execute(
            text(
                "INSERT INTO business_connections "
                "(tenant_id,id,created_at,updated_at,version,provider_config_id,provider,"
                "external_business_id,external_number_id,name,note,phone_e164,status,"
                "authorized_at,last_checked_at,last_error_code) "
                "VALUES (UNHEX(REPLACE(:tenant,'-','')),"
                "UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
                "UNHEX(REPLACE(:provider,'-','')),'evolution',:external_business,"
                ":external_number,'Synthetic connection 2',NULL,'+15550000002','active',"
                ":now,:now,NULL)"
            ),
            {
                "tenant": tenant["id"],
                "id": second_connection_id,
                "provider": provider_id,
                "now": now,
                "external_business": f"external-business-{uuid.uuid4()}",
                "external_number": f"external-number-{uuid.uuid4()}",
            },
        )

    approved_template = str(uuid.uuid4())
    rejected_template = str(uuid.uuid4())
    with db_engine.begin() as connection:
        for template_id, approval in (
            (approved_template, "approved"),
            (rejected_template, "rejected"),
        ):
            connection.execute(
                text(
                    "INSERT INTO message_templates "
                    "(tenant_id,id,created_at,updated_at,version,connection_id,"
                    "external_id,name,locale,template_version,approval,body_schema) "
                    "VALUES (UNHEX(REPLACE(:tenant,'-','')),"
                    "UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
                    "UNHEX(REPLACE(:connection,'-','')),:external,'Approved hello',"
                    "'zh-CN',1,:approval,:body)"
                ),
                {
                    "tenant": tenant["id"],
                    "id": template_id,
                    "now": now,
                    "connection": connection_id,
                    "external": f"external-{approval}",
                    "approval": approval,
                    "body": json.dumps(
                        {"variables": {"first_name": {"required": True}}}
                    ),
                },
            )

    contacts: dict[str, dict] = {}
    for key, display_name, tags, suppressed in (
        ("alice", "Alice", ["vip"], False),
        ("bob", "Bob", ["lead"], False),
        ("blocked", "Blocked", ["vip"], True),
        ("missing", None, ["vip"], False),
        ("no_consent", "No consent", ["vip"], False),
        ("regranted", "Regranted", ["regranted"], False),
    ):
        contact_id = str(uuid.uuid4())
        contacts[key] = {
            "id": contact_id,
            "display_name": display_name,
            "tags": tags,
            "suppressed": suppressed,
        }
        with db_engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO contacts "
                    "(tenant_id,id,created_at,updated_at,version,phone_e164,"
                    "display_name,tags,source,suppressed,erased_at) "
                    "VALUES (UNHEX(REPLACE(:tenant,'-','')),"
                    "UNHEX(REPLACE(:id,'-','')),:now,:now,1,:phone,:name,:tags,"
                    "'synthetic',:suppressed,NULL)"
                ),
                {
                    "tenant": tenant["id"],
                    "id": contact_id,
                    "now": now,
                    "phone": f"+1555000{len(contacts):04d}",
                    "name": display_name,
                    "tags": json.dumps(tags),
                    "suppressed": suppressed,
                },
            )

    consent_channel = "whatsapp"
    consent_rows = (
        ("alice", "grant", now.replace(microsecond=1)),
        ("bob", "grant", now.replace(microsecond=2)),
        ("blocked", "grant", now.replace(microsecond=3)),
        ("blocked", "withdraw", now.replace(microsecond=4)),
        ("missing", "grant", now.replace(microsecond=5)),
        ("regranted", "withdraw", now.replace(microsecond=6)),
        ("regranted", "grant", now.replace(microsecond=7)),
    )
    with db_engine.begin() as connection:
        for key, action, occurred_at in consent_rows:
            connection.execute(
                text(
                    "INSERT INTO consent_events "
                    "(tenant_id,id,created_at,updated_at,version,contact_id,channel,"
                    "purpose,action,source,evidence_ref,policy_version,occurred_at) "
                    "VALUES (UNHEX(REPLACE(:tenant,'-','')),"
                    "UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
                    "UNHEX(REPLACE(:contact,'-','')),:channel,'marketing',:action,"
                    "'synthetic','fixture-evidence','campaign-fixture-v1',:occurred_at)"
                ),
                {
                    "tenant": tenant["id"],
                    "id": str(uuid.uuid4()),
                    "now": now,
                    "contact": contacts[key]["id"],
                    "channel": consent_channel,
                    "action": action,
                    "occurred_at": occurred_at,
                },
            )

    import_id = str(uuid.uuid4())
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO contact_imports "
                "(tenant_id,id,created_at,updated_at,version,source_kind,file_id,mapping,"
                "source_hash,config_hash,default_region,status,counts,validation_job_id,"
                "processing_job_id,initiator_member_id,confirmed_by) "
                "VALUES (UNHEX(REPLACE(:tenant,'-','')),"
                "UNHEX(REPLACE(:id,'-','')),:now,:now,1,'manual',NULL,NULL,"
                ":source_hash,:config_hash,NULL,'completed',:counts,NULL,NULL,"
                "UNHEX(REPLACE(:member,'-','')),NULL)"
            ),
            {
                "tenant": tenant["id"],
                "id": import_id,
                "now": now,
                "source_hash": "1" * 64,
                "config_hash": "2" * 64,
                "counts": json.dumps({"valid": 2}),
                "member": editor["id"],
            },
        )
        for row_number, (key, selected, variables) in enumerate(
            (
                ("alice", True, {"first_name": "Alice"}),
                ("bob", False, {"first_name": "Bob"}),
                ("missing", True, {}),
            ),
            start=1,
        ):
            connection.execute(
                text(
                    "INSERT INTO contact_import_rows "
                    "(tenant_id,id,created_at,updated_at,version,import_id,`row_number`,"
                    "normalized_contact_ref,phone_ciphertext,display_name,variables,"
                    "disposition,selected,error_codes,contact_id) "
                    "VALUES (UNHEX(REPLACE(:tenant,'-','')),"
                    "UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
                    "UNHEX(REPLACE(:import_id,'-','')),:row_number,NULL,NULL,"
                    ":display_name,:variables,'valid',:selected,:errors,"
                    "UNHEX(REPLACE(:contact_id,'-','')))"
                ),
                {
                    "tenant": tenant["id"],
                    "id": str(uuid.uuid4()),
                    "now": now,
                    "import_id": import_id,
                    "row_number": row_number,
                    "display_name": contacts[key]["display_name"],
                    "variables": json.dumps(variables),
                    "selected": selected,
                    "errors": json.dumps([]),
                    "contact_id": contacts[key]["id"],
                },
            )

    def switch(member: dict) -> dict:
        selected_tenant = other_tenant if member["tenant_id"] == other_tenant["id"] else tenant
        client.cookies.clear()
        response = client.post(
            "/api/v1/auth/login",
            json={
                "tenant_code": selected_tenant["code"],
                "username": member["login_name"],
                "password": "campaign-password-123",
            },
            headers=ORIGIN,
        )
        assert response.status_code == 200, response.text
        csrf = client.get("/api/v1/auth/csrf").json()["data"]["token"]
        return {**member, "csrf": csrf}

    return {
        "tenant": tenant,
        "other_tenant": other_tenant,
        "editor": editor,
        "reader": reader,
        "other_editor": other_editor,
        "connection_id": connection_id,
        "second_connection_id": second_connection_id,
        "approved_template": approved_template,
        "rejected_template": rejected_template,
        "contacts": contacts,
        "import_id": import_id,
        "switch": switch,
    }
