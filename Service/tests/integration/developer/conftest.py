"""T05-A developer-domain integration fixtures."""

import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path

import pyotp
import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.connections.models import BusinessConnection, ProviderConfig
from app.modules.identity import security as sec

_IDENTITY_DIR = Path(__file__).resolve().parents[1] / "identity"
if str(_IDENTITY_DIR) not in sys.path:
    sys.path.insert(0, str(_IDENTITY_DIR))

from totp_helpers import _totp_now  # noqa: E402

ORIGIN = {"Origin": "http://testserver"}
API_KEY_PERMISSIONS = (
    "api_keys.read",
    "api_keys.create",
    "api_keys.rotate",
    "api_keys.revoke",
    "connections.read",
    "messages.read",
)


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def headers(csrf: str, idempotency_key: str | None = None, **extra: str) -> dict[str, str]:
    value = {**ORIGIN, "X-CSRF-Token": csrf, **extra}
    if idempotency_key is not None:
        value["Idempotency-Key"] = idempotency_key
    return value


@pytest.fixture()
def login_mfa_member(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_membership,
    mfa_keyring,
):
    def _login(
        tenant: dict,
        *,
        codes: tuple[str, ...] = API_KEY_PERMISSIONS,
        login_name: str | None = None,
    ) -> dict:
        username = login_name or f"dev-{uuid.uuid4().hex[:8]}"
        user_id = str(uuid.uuid4())
        secret = pyotp.random_base32()
        make_user(
            id=user_id,
            password_hash=sec.hash_password("developer-password-123"),
            mfa_secret_ref=mfa_keyring.encrypt(
                secret,
                context=f"user-mfa:{user_id}",
            ),
        )
        member = make_membership(
            tenant_id=tenant["id"],
            user_id=user_id,
            login_name=username,
            display_name=username,
            status="active",
        )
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
                    "tenant": tenant["id"],
                    "role": role_id,
                    "now": now,
                    "name": f"developer-{uuid.uuid4().hex[:8]}",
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
                        "tenant": tenant["id"],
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
                    "tenant": tenant["id"],
                    "id": str(uuid.uuid4()),
                    "now": now,
                    "member": member["id"],
                    "role": role_id,
                },
            )

        login = client.post(
            "/api/v1/auth/login",
            json={
                "tenant_code": tenant["code"],
                "username": username,
                "password": "developer-password-123",
            },
            headers=ORIGIN,
        )
        assert login.status_code == 202, login.text
        challenge = login.json()["data"]
        assert challenge["challenge_kind"] == "mfa"
        verify = client.post(
            "/api/v1/auth/mfa/verify",
            json={
                "challenge_id": challenge["challenge_id"],
                "code": _totp_now(secret),
            },
            headers=ORIGIN,
        )
        assert verify.status_code == 200, verify.text
        csrf = client.get("/api/v1/auth/csrf").json()["data"]["token"]
        return {
            "tenant": tenant,
            "member_id": member["id"],
            "csrf": csrf,
        }

    return _login


@pytest.fixture()
def developer_operator(login_mfa_member, make_tenant):
    def _make(
        *,
        tenant: dict | None = None,
        codes: tuple[str, ...] = API_KEY_PERMISSIONS,
    ) -> dict:
        active_tenant = tenant or make_tenant()
        return login_mfa_member(active_tenant, codes=codes)

    return _make


@pytest.fixture()
def make_developer_connections(db_engine):
    def _make(
        tenant_id: str,
        *,
        count: int = 2,
    ) -> list[dict]:
        rows: list[dict] = []
        with Session(db_engine) as session:
            provider = ProviderConfig(
                tenant_id=tenant_id,
                provider="evolution",
                name=f"Developer provider {uuid.uuid4().hex[:8]}",
                secret_ref=None,
                capabilities={"messaging": "unverified"},
                enabled=True,
            )
            session.add(provider)
            session.flush()
            for index in range(count):
                connection = BusinessConnection(
                    tenant_id=tenant_id,
                    provider_config_id=provider.id,
                    provider="evolution",
                    external_business_id=f"developer-{uuid.uuid4().hex[:12]}",
                    name=f"Developer connection {index + 1}",
                    status="active",
                    authorized_at=_now(),
                    last_checked_at=_now(),
                )
                session.add(connection)
                session.flush()
                rows.append(
                    {
                        "id": connection.id,
                        "name": connection.name,
                    }
                )
            session.commit()
        return rows

    return _make
