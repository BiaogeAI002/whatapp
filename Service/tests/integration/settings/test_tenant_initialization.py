"""New tenants receive branding defaults in the tenant creation transaction."""

import uuid

from sqlalchemy import text

from app.modules.identity.services import tenant_admin


def test_create_tenant_initializes_branding(db_engine, clean_tables):
    tenant = tenant_admin.create_tenant(
        code=f"brand-{uuid.uuid4().hex[:8]}",
        name="新租户品牌",
        timezone="Asia/Shanghai",
        plan_id=str(uuid.uuid4()),
        admin_email="admin@example.test",
        expires_at=None,
    )
    with db_engine.connect() as connection:
        head = connection.execute(
            text(
                "SELECT namespace,active_revision,version "
                "FROM configuration_heads "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-',''))"
            ),
            {"tenant": tenant["id"]},
        ).one()
        entries = dict(
            connection.execute(
                text(
                    "SELECT `key`,JSON_UNQUOTE(value) FROM settings "
                    "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-',''))"
                ),
                {"tenant": tenant["id"]},
            ).all()
        )
    assert tuple(head) == ("branding", 1, 1)
    assert entries == {
        "system_name": "新租户品牌",
        "description": "",
        "footer_text": "",
        "footer_link": "",
        "copyright": "",
        "filing_number": "",
    }
