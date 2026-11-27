"""T05-A 鉴权盲区：租户停用、损坏资源范围、过期物化后的 CAS 影响。

这三条都落在 `authenticate_api_key` 的防御分支上（service.py:376-390），
此前只有「状态/权限/正常读取」被覆盖，防御分支本身没有被真实数据链路打到。
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.modules.developer.models import ApiKey
from app.modules.identity.models import Tenant

ORIGIN = {"Origin": "http://testserver"}


def headers(csrf: str, idempotency_key: str | None = None, **extra: str) -> dict[str, str]:
    value = {**ORIGIN, "X-CSRF-Token": csrf, **extra}
    if idempotency_key is not None:
        value["Idempotency-Key"] = idempotency_key
    return value


def _create_body(connections: list[dict]) -> dict:
    return {
        "name": "Gap key",
        "scopes": ["connections.read"],
        "resource_scope": {"connection_ids": [row["id"] for row in connections]},
        "expires_at": (
            datetime.now(UTC) + timedelta(days=30)
        ).isoformat().replace("+00:00", "Z"),
    }


def _issue(client, actor: dict, connections: list[dict], key: str) -> dict:
    created = client.post(
        "/api/v1/api-keys",
        json=_create_body(connections),
        headers=headers(actor["csrf"], key),
    )
    assert created.status_code == 201, created.text
    return created.json()["data"]


def test_suspended_tenant_key_is_rejected_and_status_stays_active(
    client,
    developer_operator,
    make_tenant,
    make_developer_connections,
    db_engine,
):
    """租户停用后，仍为 active 的 API key 必须立刻失效（401），且不被误改状态。"""
    tenant = make_tenant()
    actor = developer_operator(tenant=tenant)
    connections = make_developer_connections(tenant["id"], count=1)
    issued = _issue(client, actor, connections, "gap-suspended-create")

    client.cookies.clear()
    healthy = client.get(
        "/api/v1/connections",
        headers={"X-API-Key": issued["secret"]},
    )
    assert healthy.status_code == 200, healthy.text

    with Session(db_engine) as session:
        tenant_row = session.get(Tenant, tenant["id"])
        assert tenant_row is not None
        tenant_row.status = "suspended"
        session.commit()

    rejected = client.get(
        "/api/v1/connections",
        headers={"X-API-Key": issued["secret"]},
    )
    assert rejected.status_code == 401
    assert rejected.json()["error"]["code"] == "AUTH_REQUIRED"

    with Session(db_engine) as session:
        row = session.get(ApiKey, (tenant["id"], issued["key"]["id"]))
    assert row is not None
    # 鉴权失败不得把停用当成 key 自身状态变化，否则恢复租户后 key 无法恢复。
    assert row.status == "active"
    assert row.version == 1


def test_corrupted_resource_scope_is_forbidden_not_server_error(
    client,
    developer_operator,
    make_tenant,
    make_developer_connections,
    db_engine,
):
    """持久化里 resource_scope 损坏时，鉴权必须 403 收口，不能 500 或放行。"""
    tenant = make_tenant()
    actor = developer_operator(tenant=tenant)
    connections = make_developer_connections(tenant["id"], count=1)
    issued = _issue(client, actor, connections, "gap-scope-create")

    with Session(db_engine) as session:
        row = session.get(ApiKey, (tenant["id"], issued["key"]["id"]))
        assert row is not None
        row.resource_scope = {"connection_ids": "not-a-list"}
        session.commit()

    client.cookies.clear()
    rejected = client.get(
        "/api/v1/connections",
        headers={"X-API-Key": issued["secret"]},
    )
    assert rejected.status_code == 403
    assert rejected.json()["error"]["code"] == "FORBIDDEN"

    with Session(db_engine) as session:
        row = session.get(ApiKey, (tenant["id"], issued["key"]["id"]))
    assert row is not None
    assert row.status == "active"


def test_expired_key_auth_materialization_conflicts_stale_if_match(
    client,
    developer_operator,
    make_tenant,
    make_developer_connections,
    db_engine,
):
    """过期 key 在鉴权时物化为 expired 并抬 version，旧的 If-Match 必须 409。"""
    tenant = make_tenant()
    actor = developer_operator(tenant=tenant)
    connections = make_developer_connections(tenant["id"], count=1)
    issued = _issue(client, actor, connections, "gap-expired-create")
    key_id = issued["key"]["id"]

    with Session(db_engine) as session:
        row = session.get(ApiKey, (tenant["id"], key_id))
        assert row is not None
        row.expires_at = datetime.now(UTC).replace(tzinfo=None) - timedelta(seconds=1)
        session.commit()

    client.cookies.clear()
    rejected = client.get(
        "/api/v1/connections",
        headers={"X-API-Key": issued["secret"]},
    )
    assert rejected.status_code == 401
    assert rejected.json()["error"]["code"] == "AUTH_REQUIRED"

    with Session(db_engine) as session:
        row = session.get(ApiKey, (tenant["id"], key_id))
    assert row is not None
    assert row.status == "expired"
    assert row.version == 2, "过期物化必须抬 version，否则并发 CAS 会读到过期快照"

    # 前面清掉 cookie 才能走 K 鉴权；这里重新登录 M 会话来验证 CAS。
    actor = developer_operator(tenant=tenant)
    stale = client.post(
        f"/api/v1/api-keys/{key_id}/rotate",
        headers=headers(actor["csrf"], "gap-expired-rotate", **{"If-Match": '"1"'}),
    )
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "VERSION_CONFLICT"
