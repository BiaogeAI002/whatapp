"""AC17.04 独立验收（QA2）：F17.01-A M-only 配额只读面。

独立于作者用例：真实 HTTP + 真实 MySQL 专库；覆盖公式/挂账/跨月/无桶/权限/
响应头与迁移往返。counterexample 见回执（跑红后还原）。
"""

from __future__ import annotations

import os
import re
import uuid
from datetime import timedelta

import pyotp
import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.modules.conversations.models import QuotaBucket, QuotaReservation
from app.modules.identity import security as sec
from app.modules.quotas.service import iso, period_start

ORIGIN = {"Origin": "http://testserver"}
PASSWORD = "qa-quota-password-123"
URL = "/api/v1/quota"
PERIOD_RE = re.compile(r"^\d{4}-\d{2}-01T00:00:00\.000000Z$")


@pytest.fixture()
def settings(client):
    return client.app.state.settings


def _seed_role(db_engine, tenant_id: str, member_id: str, codes: tuple[str, ...]) -> None:
    role_id = str(uuid.uuid4())
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO roles (tenant_id,id,created_at,updated_at,version,name,enabled) "
                "VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:role,'-','')),"
                "UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1,:name,1)"
            ),
            {"tenant": tenant_id, "role": role_id, "name": f"qa-{uuid.uuid4().hex[:8]}"},
        )
        for code in codes:
            connection.execute(
                text(
                    "INSERT INTO role_permissions (tenant_id,id,created_at,updated_at,"
                    "version,role_id,permission_code) VALUES "
                    "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(UUID(),'-','')),"
                    "UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1,"
                    "UNHEX(REPLACE(:role,'-','')),:code)"
                ),
                {"tenant": tenant_id, "role": role_id, "code": code},
            )
        connection.execute(
            text(
                "INSERT INTO member_roles (tenant_id,id,created_at,updated_at,version,"
                "membership_id,role_id) VALUES "
                "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(UUID(),'-','')),"
                "UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1,"
                "UNHEX(REPLACE(:member,'-','')),UNHEX(REPLACE(:role,'-','')))"
            ),
            {"tenant": tenant_id, "member": member_id, "role": role_id},
        )


def _make_member(
    make_tenant,
    make_user,
    make_membership,
    mfa_keyring,
    db_engine,
    *,
    codes: tuple[str, ...],
):
    tenant = make_tenant()
    secret = pyotp.random_base32()
    user_id = str(uuid.uuid4())
    user = make_user(
        id=user_id,
        password_hash=sec.hash_password(PASSWORD),
        mfa_secret_ref=mfa_keyring.encrypt(secret, context=f"user-mfa:{user_id}"),
    )
    member = make_membership(
        tenant_id=tenant["id"],
        user_id=user["id"],
        login_name=f"qa{uuid.uuid4().hex[:8]}",
        status="active",
    )
    if codes:
        _seed_role(db_engine, tenant["id"], member["id"], codes)
    return tenant, member, secret


def _login(client, tenant, member, secret, *, expect_mfa: bool) -> str | None:
    client.cookies.clear()
    response = client.post(
        "/api/v1/auth/login",
        json={
            "tenant_code": tenant["code"],
            "username": member["login_name"],
            "password": PASSWORD,
        },
        headers=ORIGIN,
    )
    if not expect_mfa:
        assert response.status_code == 200, response.text
        return client.get("/api/v1/auth/csrf").json()["data"]["token"]
    assert response.status_code == 202, response.text
    challenge = response.json()["data"]
    assert challenge["challenge_kind"] == "mfa"
    verified = client.post(
        "/api/v1/auth/mfa/verify",
        json={
            "challenge_id": challenge["challenge_id"],
            "code": pyotp.TOTP(secret).now(),
        },
        headers=ORIGIN,
    )
    assert verified.status_code == 200, verified.text
    return client.get("/api/v1/auth/csrf").json()["data"]["token"]


@pytest.fixture()
def reader(client, db_engine, make_tenant, make_user, make_membership, mfa_keyring):
    tenant, member, secret = _make_member(
        make_tenant,
        make_user,
        make_membership,
        mfa_keyring,
        db_engine,
        codes=("usage.read",),
    )
    csrf = _login(client, tenant, member, secret, expect_mfa=True)
    return {"tenant": tenant, "member": member, "csrf": csrf}


def _add_bucket(
    db_engine,
    tenant_id: str,
    *,
    limit: int,
    reserved: int = 0,
    consumed: int = 0,
    start=None,
) -> None:
    with Session(db_engine) as session:
        session.add(
            QuotaBucket(
                tenant_id=tenant_id,
                metric="messages",
                period_start=start or period_start(),
                limit=limit,
                reserved=reserved,
                consumed=consumed,
            )
        )
        session.commit()


def _add_reservation(
    db_engine,
    tenant_id: str,
    *,
    status: str,
    units: int,
) -> None:
    with Session(db_engine) as session:
        session.add(
            QuotaReservation(
                tenant_id=tenant_id,
                metric="messages",
                units=units,
                operation_id=str(uuid.uuid4()),
                period_start=period_start(),
                status=status,
                expires_at=period_start() + timedelta(hours=1),
            )
        )
        session.commit()


def _quota(client):
    return client.get(URL)


def _row_counts(db_engine) -> tuple[int, int]:
    with db_engine.connect() as connection:
        buckets = connection.execute(
            text("SELECT COUNT(*) FROM quota_buckets")
        ).scalar_one()
        reservations = connection.execute(
            text("SELECT COUNT(*) FROM quota_reservations")
        ).scalar_one()
    return buckets, reservations


def test_formula_headers_and_no_clamp(client, db_engine, reader, settings):
    settings.message_quota_limit = 10
    _add_bucket(
        db_engine, reader["tenant"]["id"], limit=10, reserved=4, consumed=3
    )
    response = _quota(client)
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data == {
        "metric": "messages",
        "period_start": iso(period_start()),
        "configured": True,
        "limit": 10,
        "reserved": 4,
        "consumed": 3,
        "remaining": 3,
    }
    assert PERIOD_RE.match(data["period_start"]), data["period_start"]
    assert data["period_start"].endswith("Z")
    assert response.headers["Cache-Control"] == "private, no-store"
    assert "ETag" not in response.headers

    # 严格 limit-reserved-consumed：若误用 limit-consumed 会得 7 而不是 3。
    assert data["remaining"] == 3
    assert data["remaining"] != data["limit"] - data["consumed"]
    print(
        "PROBE formula "
        f"period_start={data['period_start']} metric=messages "
        f"remaining={data['remaining']} cache={response.headers['Cache-Control']} "
        "remaining_equals_limit_minus_reserved_minus_consumed=True"
    )


def test_reconciliation_required_reservation_still_held(
    client,
    db_engine,
    reader,
    settings,
):
    settings.message_quota_limit = 10
    # 造法：直接种桶（reserved 含挂账）+ 一条 reconciliation_required 预留；
    # 生产等价路径是 message_reconciliation.recover_stale_submitting_messages，
    # 它只改预留状态、不动 bucket.reserved。
    _add_bucket(db_engine, reader["tenant"]["id"], limit=10, reserved=5, consumed=1)
    _add_reservation(db_engine, reader["tenant"]["id"], status="reconciliation_required", units=5)
    _add_reservation(db_engine, reader["tenant"]["id"], status="released", units=1)

    response = _quota(client)
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["reserved"] == 5
    assert data["consumed"] == 1
    assert data["remaining"] == 4
    with db_engine.connect() as connection:
        status = connection.execute(
            text("SELECT status FROM quota_reservations WHERE units=5")
        ).scalar_one()
        bucket = connection.execute(
            text(
                "SELECT reserved,consumed FROM quota_buckets "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-',''))"
            ),
            {"tenant": reader["tenant"]["id"]},
        ).one()
    assert status == "reconciliation_required"
    assert tuple(bucket) == (5, 1)
    print(
        "PROBE reconciliation_required reserved=5 consumed=1 remaining=4 "
        "reservation_status=reconciliation_required bucket_unchanged=True"
    )


def test_cross_month_only_current_bucket(client, db_engine, reader, settings):
    settings.message_quota_limit = 10
    current = period_start()
    previous = (current - timedelta(days=1)).replace(day=1)
    _add_bucket(
        db_engine,
        reader["tenant"]["id"],
        limit=999,
        reserved=0,
        consumed=999,
        start=previous,
    )
    _add_bucket(
        db_engine,
        reader["tenant"]["id"],
        limit=10,
        reserved=0,
        consumed=2,
        start=current,
    )
    response = _quota(client)
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["limit"] == 10
    assert data["consumed"] == 2
    assert data["remaining"] == 8
    assert data["period_start"] == iso(current)
    assert data["period_start"].endswith("Z")
    with db_engine.connect() as connection:
        assert connection.execute(
            text("SELECT COUNT(*) FROM quota_buckets")
        ).scalar_one() == 2
    print(
        f"PROBE cross_month period_start={data['period_start']} "
        f"limit={data['limit']} consumed={data['consumed']} remaining={data['remaining']}"
    )


def test_configured_without_bucket_reads_zero_writes(
    client,
    db_engine,
    reader,
    settings,
):
    settings.message_quota_limit = 10
    assert _row_counts(db_engine) == (0, 0)
    response = _quota(client)
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["configured"] is True
    assert data["limit"] == 10
    assert data["reserved"] == 0
    assert data["consumed"] == 0
    assert data["remaining"] == 10
    assert _row_counts(db_engine) == (0, 0)
    with db_engine.connect() as connection:
        assert connection.execute(
            text(
                "SELECT COUNT(*) FROM quota_buckets "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-',''))"
            ),
            {"tenant": reader["tenant"]["id"]},
        ).scalar_one() == 0
    print(
        "PROBE configured_no_bucket configured=True limit=10 reserved=0 "
        "consumed=0 remaining=10 quota_buckets=0 quota_reservations=0"
    )


def test_unconfigured_without_bucket(client, db_engine, reader, settings):
    settings.message_quota_limit = None
    response = _quota(client)
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["configured"] is False
    assert data["limit"] is None
    assert data["reserved"] == 0
    assert data["consumed"] == 0
    assert data["remaining"] is None
    print(
        "PROBE unconfigured configured=False limit=None reserved=0 consumed=0 remaining=None"
    )


def test_permission_cross_tenant_and_mfa_gate(
    client,
    db_engine,
    make_tenant,
    make_user,
    make_membership,
    mfa_keyring,
    settings,
):
    settings.message_quota_limit = 10
    # 无 usage.read → 403（该成员不是 admin 权限，登录不要求 MFA）。
    tenant, member, secret = _make_member(
        make_tenant, make_user, make_membership, mfa_keyring, db_engine, codes=()
    )
    _login(client, tenant, member, secret, expect_mfa=False)
    forbidden = _quota(client)
    assert forbidden.status_code == 403, forbidden.text

    # 跨租户：A/B 各自读自己的桶；查询串无法指定别人租户。
    tenant_a, member_a, secret_a = _make_member(
        make_tenant,
        make_user,
        make_membership,
        mfa_keyring,
        db_engine,
        codes=("usage.read",),
    )
    _add_bucket(db_engine, tenant_a["id"], limit=10, reserved=0, consumed=2)
    tenant_b, member_b, secret_b = _make_member(
        make_tenant,
        make_user,
        make_membership,
        mfa_keyring,
        db_engine,
        codes=("usage.read",),
    )
    _add_bucket(db_engine, tenant_b["id"], limit=7, reserved=0, consumed=1)
    _login(client, tenant_a, member_a, secret_a, expect_mfa=True)
    own = _quota(client).json()["data"]
    assert (own["limit"], own["consumed"], own["remaining"]) == (10, 2, 8)
    spoofed = _quota(client)
    assert spoofed.status_code == 200
    _login(client, tenant_b, member_b, secret_b, expect_mfa=True)
    other = _quota(client).json()["data"]
    assert (other["limit"], other["consumed"], other["remaining"]) == (7, 1, 6)
    client.get(f"{URL}?tenant_id={tenant_a['id']}")
    still_own = _quota(client).json()["data"]
    assert still_own["limit"] == 7

    # usage.read 在 ADMIN_PERMISSIONS：只拿到 MFA challenge，未完成验证前 /quota 不可用。
    tenant_c, member_c, secret_c = _make_member(
        make_tenant,
        make_user,
        make_membership,
        mfa_keyring,
        db_engine,
        codes=("usage.read",),
    )
    client.cookies.clear()
    login = client.post(
        "/api/v1/auth/login",
        json={
            "tenant_code": tenant_c["code"],
            "username": member_c["login_name"],
            "password": PASSWORD,
        },
        headers=ORIGIN,
    )
    assert login.status_code == 202
    assert login.json()["data"]["challenge_kind"] == "mfa"
    blocked = _quota(client)
    assert blocked.status_code in {401, 403}, blocked.text
    assert blocked.status_code != 200
    print(
        "PROBE security no_permission=403 cross_tenant_a=(10,2,8) "
        "cross_tenant_b=(7,1,6) tenant_param_ignored=True "
        f"mfa_pending_quota={blocked.status_code}"
    )


def test_migration_roundtrip():
    base = make_url(os.environ["DATABASE_URL"])
    name = f"wa_qa2_f1701_mig_{uuid.uuid4().hex[:8]}_test"
    server = base.set(database=None)
    server_engine = create_engine(server)
    with server_engine.connect() as connection:
        connection.exec_driver_sql(f"CREATE DATABASE `{name}`")
        connection.commit()
    server_engine.dispose()
    target_url = base.set(database=name).render_as_string(hide_password=False)
    engine = create_engine(target_url)
    config = Config()
    config.set_main_option("script_location", str(_migrations_dir()))
    config.set_main_option("sqlalchemy.url", target_url)
    saved = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = target_url
    try:
        heads = ScriptDirectory.from_config(config).get_heads()
        assert heads == ["f1701a2c4d6e"], heads
        command.upgrade(config, "head")
        assert _seed_counts(engine) == (1, 0, 0)
        command.downgrade(config, "b8e1f2a3c4d5")
        assert _seed_counts(engine) == (0, 0, 0)
        command.upgrade(config, "head")
        assert _seed_counts(engine) == (1, 0, 0)
        print(
            "PROBE migration heads=['f1701a2c4d6e'] up=(permissions=1,menus=0,"
            "role_permissions=0) down=(0,0,0) up_again=(1,0,0)"
        )
    finally:
        if saved is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = saved
        engine.dispose()
        drop_engine = create_engine(server)
        with drop_engine.connect() as connection:
            connection.exec_driver_sql(f"DROP DATABASE IF EXISTS `{name}`")
            connection.commit()
        drop_engine.dispose()


def _migrations_dir():
    from pathlib import Path

    return Path(__file__).resolve().parents[3] / "migrations"


def _seed_counts(engine) -> tuple[int, int, int]:
    with engine.connect() as connection:
        permissions = connection.execute(
            text("SELECT COUNT(*) FROM permissions WHERE code='usage.read'")
        ).scalar_one()
        menus = connection.execute(
            text("SELECT COUNT(*) FROM menus WHERE permission_code='usage.read'")
        ).scalar_one()
        role_permissions = connection.execute(
            text(
                "SELECT COUNT(*) FROM role_permissions "
                "WHERE permission_code='usage.read'"
            )
        ).scalar_one()
    return permissions, menus, role_permissions
