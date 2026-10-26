"""T05-B API 请求明细与观测指标。"""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from app.modules.developer.models import ApiKey, ApiRequest
from app.modules.developer.observability import purge_expired_api_requests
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


@pytest.fixture()
def observability_setup(
    db_engine,
    developer_operator,
    make_tenant,
    make_user,
    make_membership,
):
    tenant = make_tenant()
    actor = developer_operator(tenant=tenant, codes=OBSERVABILITY_PERMISSIONS)
    key = ApiKey(
        tenant_id=tenant["id"],
        name="Observability key",
        prefix=f"obs{uuid.uuid4().hex[:5]}",
        secret_hash=sec.token_hash(f"wak_{uuid.uuid4().hex}"),
        scopes=["connections.read"],
        resource_scope={"connection_ids": [str(uuid.uuid4())]},
        status="active",
        expires_at=None,
        created_by=actor["member_id"],
    )
    other_tenant = make_tenant()
    other_user = make_user()
    other_member = make_membership(
        tenant_id=other_tenant["id"],
        user_id=other_user["id"],
        login_name=f"other-{uuid.uuid4().hex[:8]}",
        display_name="Other tenant",
        status="active",
    )
    other_key = ApiKey(
        tenant_id=other_tenant["id"],
        name="Other tenant key",
        prefix=f"oth{uuid.uuid4().hex[:5]}",
        secret_hash=sec.token_hash(f"wak_{uuid.uuid4().hex}"),
        scopes=["connections.read"],
        resource_scope={"connection_ids": [str(uuid.uuid4())]},
        status="active",
        expires_at=None,
        created_by=other_member["id"],
    )
    with Session(db_engine) as session:
        session.add_all([key, other_key])
        session.flush()
        current = _now()
        rows = [
            ApiRequest(
                tenant_id=tenant["id"],
                api_key_id=key.id,
                actor_id=key.id,
                route="/api/v1/connections",
                method="GET",
                status_code=200,
                duration_ms=10,
                trace_id=str(uuid.uuid4()),
                created_at=current - timedelta(minutes=3),
                updated_at=current - timedelta(minutes=3),
                version=1,
            ),
            ApiRequest(
                tenant_id=tenant["id"],
                api_key_id=key.id,
                actor_id=key.id,
                route="/api/v1/connections",
                method="GET",
                status_code=404,
                duration_ms=20,
                trace_id=str(uuid.uuid4()),
                created_at=current - timedelta(minutes=2),
                updated_at=current - timedelta(minutes=2),
                version=1,
            ),
            ApiRequest(
                tenant_id=tenant["id"],
                api_key_id=key.id,
                actor_id=key.id,
                route="/api/v1/connections",
                method="GET",
                status_code=500,
                duration_ms=30,
                trace_id=str(uuid.uuid4()),
                created_at=current - timedelta(minutes=1),
                updated_at=current - timedelta(minutes=1),
                version=1,
            ),
            ApiRequest(
                tenant_id=tenant["id"],
                api_key_id=key.id,
                actor_id=key.id,
                route="/api/v1/connections",
                method="GET",
                status_code=302,
                duration_ms=40,
                trace_id=str(uuid.uuid4()),
                created_at=current,
                updated_at=current,
                version=1,
            ),
            ApiRequest(
                tenant_id=tenant["id"],
                api_key_id=key.id,
                actor_id=key.id,
                route="/api/v1/connections",
                method="GET",
                status_code=200,
                duration_ms=50,
                trace_id=str(uuid.uuid4()),
                created_at=current - timedelta(days=2),
                updated_at=current - timedelta(days=2),
                version=1,
            ),
            ApiRequest(
                tenant_id=other_tenant["id"],
                api_key_id=other_key.id,
                actor_id=other_key.id,
                route="/api/v1/connections",
                method="GET",
                status_code=200,
                duration_ms=999,
                trace_id=str(uuid.uuid4()),
                created_at=current,
                updated_at=current,
                version=1,
            ),
        ]
        session.add_all(rows)
        session.commit()
        key_id = key.id
        returned_rows = rows[:5]
        trace_ids = [row.trace_id for row in returned_rows]

    return {
        **actor,
        "key_id": key_id,
        "from": _iso(current - timedelta(hours=1)),
        "to": _iso(current + timedelta(seconds=1)),
        "trace_ids": trace_ids,
        "now": current,
    }


def _window(params: dict, *, days: int = 1) -> dict:
    current = _now()
    return {
        "from": _iso(current - timedelta(days=days)),
        "to": _iso(current + timedelta(seconds=1)),
        **params,
    }


def test_api_request_routes_require_read_permission(
    client,
    developer_operator,
):
    developer_operator(codes=("members.update",))

    listed = client.get("/api/v1/api-requests")
    usage = client.get("/api/v1/api-usage", params={"group_by": "actor"})
    assert listed.status_code == 403
    assert usage.status_code == 403


def test_usage_only_permission_allows_route_metrics_but_rejects_identity_dimensions(
    client, developer_operator
):
    developer_operator(codes=("api_usage.read",))

    route = client.get("/api/v1/api-usage", params={"group_by": "route"})
    actor = client.get("/api/v1/api-usage", params={"group_by": "actor"})
    filtered = client.get(
        "/api/v1/api-usage",
        params={"group_by": "route", "actor_id": str(uuid.uuid4())},
    )

    assert route.status_code == 200, route.text
    assert actor.status_code == 403
    assert filtered.status_code == 403


def test_api_requests_are_tenant_scoped_and_descending(
    client,
    observability_setup,
):
    response = client.get(
        "/api/v1/api-requests",
        params={
            "from": observability_setup["from"],
            "to": observability_setup["to"],
            "limit": 10,
        },
    )
    assert response.status_code == 200, response.text
    rows = response.json()["data"]
    assert [row["status_code"] for row in rows] == [302, 500, 404, 200]
    assert {row["trace_id"] for row in rows} == set(
        observability_setup["trace_ids"][:4]
    )
    assert all(row["route"] == "/api/v1/connections" for row in rows)
    assert all(row["duration_ms"] != 999 for row in rows)
    assert "secret" not in response.text


def test_api_request_filters_and_time_validation(
    client,
    observability_setup,
):
    filtered = client.get(
        "/api/v1/api-requests",
        params={
            "from": observability_setup["from"],
            "to": observability_setup["to"],
            "key_id": observability_setup["key_id"],
            "actor_id": observability_setup["key_id"],
            "route": "/api/v1/connections",
            "method": "get",
            "status_code": 500,
        },
    )
    assert filtered.status_code == 200
    assert [row["status_code"] for row in filtered.json()["data"]] == [500]

    reversed_window = client.get(
        "/api/v1/api-requests",
        params={
            "from": observability_setup["to"],
            "to": observability_setup["from"],
        },
    )
    too_wide = client.get(
        "/api/v1/api-requests",
        params=_window({}, days=91),
    )
    assert reversed_window.status_code == 400
    assert too_wide.status_code == 400


def test_api_request_cursor_is_filter_bound(
    client,
    observability_setup,
):
    base_params = {
        "from": observability_setup["from"],
        "to": observability_setup["to"],
        "limit": 2,
    }
    first = client.get("/api/v1/api-requests", params=base_params)
    cursor = first.json()["page"]["next_cursor"]
    assert cursor

    second = client.get(
        "/api/v1/api-requests",
        params={**base_params, "cursor": cursor},
    )
    assert second.status_code == 200
    assert [row["status_code"] for row in second.json()["data"]] == [404, 200]

    changed = client.get(
        "/api/v1/api-requests",
        params={**base_params, "status_code": 200, "cursor": cursor},
    )
    assert changed.status_code == 400
    assert changed.json()["error"]["code"] == "INVALID_REQUEST"

    malformed = client.get(
        "/api/v1/api-requests",
        params={**base_params, "cursor": "a"},
    )
    assert malformed.status_code == 400
    assert malformed.json()["error"]["code"] == "INVALID_REQUEST"


def test_api_request_cursor_preserves_default_time_window(
    client,
    observability_setup,
):
    first = client.get("/api/v1/api-requests", params={"limit": 2})
    assert first.status_code == 200, first.text
    cursor = first.json()["page"]["next_cursor"]
    assert cursor

    second = client.get(
        "/api/v1/api-requests",
        params={"limit": 2, "cursor": cursor},
    )
    assert second.status_code == 200, second.text
    assert second.json()["data"]


def test_api_usage_classifies_statuses_and_groups_by_route(
    client,
    observability_setup,
):
    response = client.get(
        "/api/v1/api-usage",
        params={
            "from": observability_setup["from"],
            "to": observability_setup["to"],
            "group_by": "route",
        },
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["group_by"] == "route"
    assert data["totals"] == {
        "request_count": 4,
        "success_count": 1,
        "client_error_count": 1,
        "server_error_count": 1,
        "other_count": 1,
        "success_rate": 0.25,
        "average_duration_ms": 25,
        "max_duration_ms": 40,
    }
    assert data["groups"] == [
        {
            "group_key": "/api/v1/connections",
            **data["totals"],
        }
    ]

    actors = client.get(
        "/api/v1/api-usage",
        params={
            "from": observability_setup["from"],
            "to": observability_setup["to"],
            "group_by": "actor",
        },
    )
    assert actors.status_code == 200
    assert actors.json()["data"]["groups"] == [
        {
            "group_key": observability_setup["key_id"],
            **data["totals"],
        }
    ]


def test_api_usage_empty_window_and_invalid_group(
    client,
    observability_setup,
):
    empty = client.get(
        "/api/v1/api-usage",
        params={
            "from": _iso(observability_setup["now"] + timedelta(days=1)),
            "to": _iso(observability_setup["now"] + timedelta(days=2)),
            "group_by": "actor",
        },
    )
    assert empty.status_code == 200, empty.text
    data = empty.json()["data"]
    assert data["totals"] == {
        "request_count": 0,
        "success_count": 0,
        "client_error_count": 0,
        "server_error_count": 0,
        "other_count": 0,
        "success_rate": None,
        "average_duration_ms": None,
        "max_duration_ms": None,
    }
    assert data["groups"] == []

    invalid = client.get(
        "/api/v1/api-usage",
        params={"group_by": "status"},
    )
    assert invalid.status_code == 422


def test_api_request_retention_cleanup_is_bounded_and_keeps_cutoff(
    db_engine, observability_setup
):
    now = observability_setup["now"]
    cutoff = now - timedelta(days=90)
    key_id = observability_setup["key_id"]
    tenant_id = observability_setup["tenant"]["id"]
    with Session(db_engine) as session:
        for index, created_at in enumerate(
            [
                cutoff - timedelta(seconds=3),
                cutoff - timedelta(seconds=2),
                cutoff - timedelta(seconds=1),
                cutoff,
            ]
        ):
            session.add(
                ApiRequest(
                    tenant_id=tenant_id,
                    api_key_id=key_id,
                    actor_id=key_id,
                    route=f"/retention/{index}",
                    method="GET",
                    status_code=200,
                    duration_ms=1,
                    trace_id=str(uuid.uuid4()),
                    created_at=created_at,
                    updated_at=created_at,
                    version=1,
                )
            )
        session.commit()

    assert purge_expired_api_requests(retain_days=90, batch_size=2, now=now) == 2
    assert purge_expired_api_requests(retain_days=90, batch_size=2, now=now) == 1
    assert purge_expired_api_requests(retain_days=90, batch_size=2, now=now) == 0
    with Session(db_engine) as session:
        remaining = session.query(ApiRequest).filter(
            ApiRequest.tenant_id == tenant_id,
            ApiRequest.route.like("/retention/%"),
        ).all()
    assert [(row.route, row.created_at) for row in remaining] == [("/retention/3", cutoff)]
