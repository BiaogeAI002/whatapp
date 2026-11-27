"""F08.03A：观测接口的未登录拒绝与跨租户隐藏。"""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.modules.developer.models import ApiKey, ApiRequest
from app.modules.identity import security as sec

OBSERVABILITY_PERMISSIONS = (
    "api_keys.read",
    "api_requests.read",
    "api_usage.read",
    "connections.read",
)


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _iso(value: datetime) -> str:
    return value.replace(tzinfo=UTC).isoformat().replace("+00:00", "Z")


def test_observability_routes_reject_anonymous_requests(client):
    for path, params in (
        ("/api/v1/api-requests", None),
        ("/api/v1/api-usage", {"group_by": "route"}),
    ):
        response = client.get(path, params=params)
        assert response.status_code == 401, (path, response.text)
        assert response.json()["error"]["code"] == "AUTH_REQUIRED"


def test_observability_list_hides_other_tenant_rows_and_secrets(
    client,
    db_engine,
    developer_operator,
    make_tenant,
    make_user,
    make_membership,
):
    tenant = make_tenant()
    actor = developer_operator(tenant=tenant, codes=OBSERVABILITY_PERMISSIONS)
    other_tenant = make_tenant()
    other_user = make_user()
    other_member = make_membership(
        tenant_id=other_tenant["id"],
        user_id=other_user["id"],
        login_name=f"obs-other-{uuid.uuid4().hex[:8]}",
        display_name="Other Tenant",
        status="active",
    )
    now = _now()
    own_trace = str(uuid.uuid4())
    foreign_trace = str(uuid.uuid4())
    with Session(db_engine) as session:
        own_key = ApiKey(
            tenant_id=tenant["id"],
            name="Own key",
            prefix=f"own{uuid.uuid4().hex[:5]}",
            secret_hash=sec.token_hash(f"wak_{uuid.uuid4().hex}"),
            scopes=["connections.read"],
            resource_scope={"connection_ids": [str(uuid.uuid4())]},
            status="active",
            expires_at=None,
            created_by=actor["member_id"],
        )
        foreign_key = ApiKey(
            tenant_id=other_tenant["id"],
            name="Foreign key",
            prefix=f"for{uuid.uuid4().hex[:5]}",
            secret_hash=sec.token_hash(f"wak_{uuid.uuid4().hex}"),
            scopes=["connections.read"],
            resource_scope={"connection_ids": [str(uuid.uuid4())]},
            status="active",
            expires_at=None,
            created_by=other_member["id"],
        )
        session.add_all([own_key, foreign_key])
        session.flush()
        session.add_all(
            [
                ApiRequest(
                    tenant_id=tenant["id"],
                    api_key_id=own_key.id,
                    actor_id=own_key.id,
                    route="/api/v1/connections",
                    method="GET",
                    status_code=200,
                    duration_ms=10,
                    trace_id=own_trace,
                    created_at=now - timedelta(minutes=2),
                    updated_at=now - timedelta(minutes=2),
                    version=1,
                ),
                ApiRequest(
                    tenant_id=other_tenant["id"],
                    api_key_id=foreign_key.id,
                    actor_id=foreign_key.id,
                    route="/api/v1/connections",
                    method="GET",
                    status_code=200,
                    duration_ms=999,
                    trace_id=foreign_trace,
                    created_at=now - timedelta(minutes=1),
                    updated_at=now - timedelta(minutes=1),
                    version=1,
                ),
            ]
        )
        session.commit()

    response = client.get(
        "/api/v1/api-requests",
        params={
            "from": _iso(now - timedelta(hours=1)),
            "to": _iso(now + timedelta(seconds=1)),
            "limit": 10,
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    trace_ids = {row["trace_id"] for row in body["data"]}
    assert own_trace in trace_ids
    assert foreign_trace not in trace_ids
    assert all(row["duration_ms"] != 999 for row in body["data"])
    text = response.text
    assert "secret_hash" not in text
    assert "wak_" not in text
    assert "Foreign key" not in text
