"""F10.01A manual contact import API fixtures."""

import hashlib
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text

from app.modules.identity import security as sec

ORIGIN = {"Origin": "http://testserver"}
ADMIN_PERMISSIONS = (
    "contacts.read",
    "contacts.write",
    "contacts.pii.read",
    "contacts.consent",
    "contacts.import",
    "files.read",
    "files.write",
)


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _seed_role(
    db_engine,
    tenant_id: str,
    *,
    member_id: str,
    codes: tuple[str, ...],
) -> None:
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
                "name": f"import-{uuid.uuid4().hex[:8]}",
            },
        )
        for code in codes:
            connection.execute(
                text(
                    "INSERT INTO role_permissions "
                    "(tenant_id,id,created_at,updated_at,version,role_id,"
                    "permission_code) VALUES "
                    "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),"
                    ":now,:now,1,UNHEX(REPLACE(:role,'-','')),:code)"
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
                "VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),"
                ":now,:now,1,UNHEX(REPLACE(:member,'-','')),"
                "UNHEX(REPLACE(:role,'-','')))"
            ),
            {
                "tenant": tenant_id,
                "id": str(uuid.uuid4()),
                "now": now,
                "member": member_id,
                "role": role_id,
            },
        )


@pytest.fixture()
def import_setup(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_membership,
):
    tenant = make_tenant()
    other_tenant = make_tenant()

    def make_actor(
        actor_tenant: dict,
        login_name: str,
        codes: tuple[str, ...],
    ) -> dict:
        user = make_user(password_hash=sec.hash_password("import-password-123"))
        member = make_membership(
            tenant_id=actor_tenant["id"],
            user_id=user["id"],
            login_name=login_name,
            display_name=login_name,
            status="active",
        )
        if codes:
            _seed_role(
                db_engine,
                actor_tenant["id"],
                member_id=member["id"],
                codes=codes,
            )
        return {
            "tenant": actor_tenant,
            "member_id": member["id"],
            "login_name": login_name,
        }

    actors = {
        "admin": make_actor(tenant, "import-admin", ADMIN_PERMISSIONS),
        "reader": make_actor(tenant, "import-reader", ("contacts.import",)),
        "no_permission": make_actor(tenant, "import-denied", ()),
        "other": make_actor(other_tenant, "import-other", ADMIN_PERMISSIONS),
    }

    def switch(actor_name: str) -> dict:
        actor = actors[actor_name]
        client.cookies.clear()
        response = client.post(
            "/api/v1/auth/login",
            json={
                "tenant_code": actor["tenant"]["code"],
                "username": actor["login_name"],
                "password": "import-password-123",
            },
            headers=ORIGIN,
        )
        assert response.status_code == 200, response.text
        csrf = client.get("/api/v1/auth/csrf").json()["data"]["token"]
        return {**actor, "csrf": csrf}

    return {
        "tenant": tenant,
        "other_tenant": other_tenant,
        "actors": actors,
        "switch": switch,
        "db_engine": db_engine,
    }


@pytest.fixture()
def make_ready_contact_file(client, import_setup, tmp_path):
    root = tmp_path / "private-files"
    client.app.state.settings.files_private_dir = str(root)
    timestamp = _now()

    def _make(
        *,
        actor: dict,
        content: bytes,
        filename: str = "contacts.csv",
        detected_mime: str = "text/csv",
        status: str = "ready",
    ) -> str:
        file_id = str(uuid.uuid4())
        storage_key = f"tests/{actor['tenant']['id']}/{file_id}"
        path = root / storage_key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        with import_setup["db_engine"].begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO files "
                    "(tenant_id,id,created_at,updated_at,version,purpose,storage_key,"
                    "filename,declared_mime,detected_mime,size_bytes,sha256,status,"
                    "upload_token_hash,upload_expires_at,uploaded_at,created_by) "
                    "VALUES "
                    "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),"
                    ":now,:now,1,'contact_import',:storage_key,:filename,:mime,:mime,"
                    ":size,:sha256,:status,NULL,:expires,:now,"
                    "UNHEX(REPLACE(:member,'-','')))"
                ),
                {
                    "tenant": actor["tenant"]["id"],
                    "id": file_id,
                    "now": timestamp,
                    "storage_key": storage_key,
                    "filename": filename,
                    "mime": detected_mime,
                    "size": len(content),
                    "sha256": hashlib.sha256(content).hexdigest(),
                    "status": status,
                    "expires": timestamp + timedelta(minutes=15),
                    "member": actor["member_id"],
                },
            )
        return file_id

    return _make
