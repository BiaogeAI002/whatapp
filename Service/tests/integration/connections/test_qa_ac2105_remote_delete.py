"""AC21.05 独立验收（QA2）：F21.02-K provider 远端删除。

独立于作者用例：真实 EvolutionAdapter + httpx MockTransport 走完整 claim/finish，
断言「只有显式成功才 reclaimed」、unknown/rejected 边界、审计白名单、DTO 恒返键、
controls 409 与能力默认值。
"""

from __future__ import annotations

import json
import uuid

import httpx
import pytest
from helpers import configure, headers
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.integrations.providers.base import ProviderError
from app.integrations.providers.evolution import EvolutionAdapter
from app.modules.connections import service as connection_service
from app.modules.connections.service import (
    REMOTE_DELETE_ERROR_CODES,
    REMOTE_DELETE_KIND,
    _claim_next_connection_job,
    _finish_connection_claim,
    process_next_connection_job,
)
from app.modules.identity.models import AuditLog, JobRun

CODES = (
    "connections.read",
    "connections.create",
    "connections.update",
    "connections.revoke",
)
JOB_CONTROL_CODES = ("jobs.cancel", "jobs.retry")
STATE_VALUES = {
    "not_requested",
    "unsupported",
    "pending",
    "reclaimed",
    "unknown",
    "rejected",
}
VIEW_KEYS = {
    "state",
    "capability",
    "job_id",
    "attempted_at",
    "finished_at",
    "error_code",
}
_DELETE_PATH = "/instance/delete/"


class RecordingAdapter:
    """Revoke/delete 调用计数与可编排结果，用于守卫与并发用例。"""

    def __init__(
        self,
        *,
        delete_result: bool = True,
        delete_error: ProviderError | None = None,
        revoke_error: ProviderError | None = None,
    ) -> None:
        self.delete_result = delete_result
        self.delete_error = delete_error
        self.revoke_error = revoke_error
        self.revoked: list[str] = []
        self.deleted: list[str] = []

    def revoke_session(self, external_id: str) -> None:
        if self.revoke_error is not None:
            raise self.revoke_error
        self.revoked.append(external_id)

    def delete_instance(self, external_id: str) -> bool:
        self.deleted.append(external_id)
        if self.delete_error is not None:
            raise self.delete_error
        return self.delete_result


def _create_provider(client, csrf, db_engine, tenant, capability: str | None, label: str):
    provider = client.post(
        "/api/v1/provider-configs",
        json={"name": f"{label}-{uuid.uuid4().hex[:6]}", "provider": "evolution"},
        headers=headers(csrf, f"qa-provider-{uuid.uuid4().hex[:8]}"),
    )
    assert provider.status_code == 201, provider.text
    provider_id = provider.json()["data"]["id"]
    capabilities = {} if capability is None else {"remote_delete": capability}
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE provider_configs SET capabilities=:caps "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"caps": json.dumps(capabilities), "tenant": tenant["id"], "id": provider_id},
        )
    return provider_id


def _create_connection(client, csrf, provider_id: str, name: str) -> str:
    created = client.post(
        "/api/v1/connections",
        json={"name": name, "provider_config_id": provider_id},
        headers=headers(csrf, f"qa-connection-{uuid.uuid4().hex[:8]}"),
    )
    assert created.status_code == 201, created.text
    return created.json()["data"]["id"]


def _set_external(db_engine, tenant_id: str, connection_id: str, value: str) -> None:
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE business_connections SET external_business_id=:ext "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"ext": value, "tenant": tenant_id, "id": connection_id},
        )


def _setup(
    client,
    seed_operator,
    db_engine,
    *,
    capability: str | None = "supported",
    label: str | None = None,
):
    tenant, csrf = seed_operator(codes=CODES)
    configure(client)
    name = label or f"qa-{uuid.uuid4().hex[:8]}"
    provider_id = _create_provider(client, csrf, db_engine, tenant, capability, name)
    connection_id = _create_connection(client, csrf, provider_id, name)
    _set_external(db_engine, tenant["id"], connection_id, f"ext-{name}")
    return tenant, csrf, provider_id, connection_id


def _grant(db_engine, tenant_id: str, codes: tuple[str, ...]) -> None:
    """登录后补授权限（登录前授予会触发 MFA 强制，见 conftest._seed）。"""

    with db_engine.begin() as connection:
        role_id = connection.execute(
            text(
                "SELECT id FROM roles WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "ORDER BY created_at LIMIT 1"
            ),
            {"tenant": tenant_id},
        ).scalar_one()
        for code in codes:
            connection.execute(
                text(
                    "INSERT INTO role_permissions (tenant_id,id,created_at,updated_at,"
                    "version,role_id,permission_code) VALUES ("
                    "UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(UUID(),'-','')),"
                    "UTC_TIMESTAMP(6),UTC_TIMESTAMP(6),1,"
                    "UNHEX(REPLACE(:role,'-','')),:code)"
                ),
                {"tenant": tenant_id, "role": _format_uuid(role_id), "code": code},
            )


def _member_id(db_engine, tenant_id: str) -> str:
    with db_engine.connect() as connection:
        value = connection.execute(
            text(
                "SELECT HEX(id) FROM memberships "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) LIMIT 1"
            ),
            {"tenant": tenant_id},
        ).scalar_one()
    return _format_uuid(value)


def _format_uuid(value) -> str:
    if isinstance(value, str):
        hex_value = value.lower()
    else:
        hex_value = value.hex()
    return (
        f"{hex_value[0:8]}-{hex_value[8:12]}-{hex_value[12:16]}-"
        f"{hex_value[16:20]}-{hex_value[20:32]}"
    )


def _set_capability(db_engine, tenant_id: str, provider_id: str, value: str) -> None:
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE provider_configs SET capabilities=:caps "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {
                "caps": json.dumps({"remote_delete": value}),
                "tenant": tenant_id,
                "id": provider_id,
            },
        )


def _set_connection(db_engine, tenant_id: str, connection_id: str, **fields) -> None:
    if not fields:
        return
    assignments = ", ".join(f"{key}=:{key}" for key in fields)
    with db_engine.begin() as connection:
        connection.execute(
            text(
                f"UPDATE business_connections SET {assignments} "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"tenant": tenant_id, "id": connection_id, **fields},
        )


def _revoke(client, csrf: str, connection_id: str) -> str:
    response = client.post(
        f"/api/v1/connections/{connection_id}/revoke",
        headers=headers(csrf, f"qa-revoke-{uuid.uuid4().hex[:8]}"),
    )
    assert response.status_code == 202, response.text
    return response.json()["data"]["id"]


def _process(tenant, connection_id, client, adapter) -> bool:
    return process_next_connection_job(
        tenant["id"],
        connection_id,
        settings=client.app.state.settings,
        adapter=adapter,
    )


def _insert_job(
    db_engine,
    tenant_id: str,
    connection_id: str,
    *,
    expected_version: int,
    status: str = "pending",
    error_code: str | None = None,
    updated_offset: int = 0,
    kind: str = REMOTE_DELETE_KIND,
) -> str:
    member_id = _member_id(db_engine, tenant_id)
    job_id = str(uuid.uuid4())
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO job_runs (tenant_id,id,created_at,updated_at,version,kind,"
                "resource_type,resource_id,initiator_type,initiator_id,"
                "expected_resource_version,processed,succeeded,failed,status,attempt,"
                "lease_until,lease_generation,next_retry_at,error_code,retry_of_job_id,"
                "cancel_requested_at,cancel_requested_by,result_resource_type,"
                "result_resource_id) VALUES ("
                "UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),"
                "DATE_SUB(UTC_TIMESTAMP(6), INTERVAL :offset SECOND),"
                "DATE_SUB(UTC_TIMESTAMP(6), INTERVAL :offset SECOND),1,:kind,'connection',"
                "UNHEX(REPLACE(:connection,'-','')),'member',"
                "UNHEX(REPLACE(:member,'-','')),:expected,:processed,:succeeded,"
                ":failed,:status,0,NULL,0,NULL,:error,NULL,NULL,NULL,NULL,NULL)"
            ),
            {
                "tenant": tenant_id,
                "id": job_id,
                "offset": updated_offset,
                "kind": kind,
                "connection": connection_id,
                "member": member_id,
                "expected": expected_version,
                "processed": 1 if status in {"succeeded", "failed"} else 0,
                "succeeded": 1 if status == "succeeded" else 0,
                "failed": 1 if status == "failed" else 0,
                "status": status,
                "error": error_code,
            },
        )
    return job_id


def _jobs(db_engine, tenant_id: str, connection_id: str) -> list[dict]:
    with Session(db_engine) as session:
        rows = (
            session.query(JobRun)
            .filter(
                JobRun.tenant_id == tenant_id,
                JobRun.resource_id == connection_id,
            )
            .order_by(JobRun.created_at, JobRun.id)
            .all()
        )
        return [
            {
                "id": str(row.id),
                "kind": row.kind,
                "status": row.status,
                "error_code": row.error_code,
                "attempt": row.attempt,
                "lease_until": row.lease_until,
                "next_retry_at": row.next_retry_at,
                "lease_generation": row.lease_generation,
                "version": row.version,
            }
            for row in rows
        ]


def _audits(db_engine, tenant_id: str) -> list[dict]:
    with Session(db_engine) as session:
        rows = (
            session.query(AuditLog)
            .filter(
                AuditLog.tenant_id == tenant_id,
                AuditLog.action == "connection.remote_delete",
            )
            .order_by(AuditLog.created_at)
            .all()
        )
        return [
            {
                "result": row.result,
                "redacted_diff": row.redacted_diff,
                "trace_id": row.trace_id,
                "resource_type": row.resource_type,
                "actor_id": str(row.actor_id),
                "actor_type": row.actor_type,
            }
            for row in rows
        ]


def _connection_row(db_engine, tenant_id: str, connection_id: str) -> dict:
    with db_engine.connect() as connection:
        return dict(
            connection.execute(
                text(
                    "SELECT status,version,last_error_code FROM business_connections "
                    "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                    "AND id=UNHEX(REPLACE(:id,'-',''))"
                ),
                {"tenant": tenant_id, "id": connection_id},
            ).mappings().one()
        )


def _view(client, connection_id: str) -> dict:
    response = client.get(f"/api/v1/connections/{connection_id}")
    assert response.status_code == 200, response.text
    return response.json()["data"]


def _remote_delete(client, connection_id: str) -> dict:
    return _view(client, connection_id)["remote_delete"]


def _adapter(handler, requests: list) -> EvolutionAdapter:
    def wrapped(request: httpx.Request) -> httpx.Response:
        requests.append((request.method, request.url.path))
        return handler(request)

    return EvolutionAdapter(
        base_url="http://evolution.test",
        api_key="provider-secret",
        transport=httpx.MockTransport(wrapped),
    )


def _case_handler(delete_response):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.startswith("/instance/logout/"):
            return httpx.Response(200, json={"status": "logout"})
        if request.url.path.startswith(_DELETE_PATH):
            if isinstance(delete_response, dict):
                return httpx.Response(200, json=delete_response)
            if isinstance(delete_response, Exception):
                raise delete_response
            if callable(delete_response):
                return delete_response()
            return delete_response
        raise AssertionError(request.url.path)

    return handler


def _delete_calls(requests: list[tuple[str, str]]) -> list[tuple[str, str]]:
    return [item for item in requests if item[1].startswith(_DELETE_PATH)]


def test_capability_gate_before_and_after_enqueue(
    client,
    seed_operator,
    db_engine,
):
    # ① 能力一开始就非 supported：revoke 成功后不入队、不调用 delete。
    tenant, csrf, _provider, connection_id = _setup(
        client, seed_operator, db_engine, capability="unsupported", label="qa-guard"
    )
    guard = RecordingAdapter()
    _revoke(client, csrf, connection_id)
    assert _process(tenant, connection_id, client, guard) is True
    assert _process(tenant, connection_id, client, guard) is False
    jobs = _jobs(db_engine, tenant["id"], connection_id)
    assert [row["kind"] for row in jobs] == ["connection_revoke"]
    assert jobs[0]["status"] == "succeeded"
    assert guard.deleted == []
    assert _audits(db_engine, tenant["id"]) == []
    view = _remote_delete(client, connection_id)
    assert view["state"] == "unsupported"
    assert view["capability"] == "unsupported"
    assert view["job_id"] is None
    assert view["attempted_at"] is None
    assert view["finished_at"] is None
    assert view["error_code"] is None
    assert _connection_row(db_engine, tenant["id"], connection_id)["status"] == "revoked"

    # ② 入队后能力降级：claim 时失败、adapter 0 调用。
    tenant2, csrf2, provider2, connection2 = _setup(
        client, seed_operator, db_engine, capability="supported", label="qa-degrade"
    )
    downgraded = RecordingAdapter()
    _revoke(client, csrf2, connection2)
    assert _process(tenant2, connection2, client, downgraded) is True
    _set_capability(db_engine, tenant2["id"], provider2, "unverified")
    assert _process(tenant2, connection2, client, downgraded) is True
    jobs = _jobs(db_engine, tenant2["id"], connection2)
    assert [row["kind"] for row in jobs] == ["connection_revoke", REMOTE_DELETE_KIND]
    assert jobs[1]["status"] == "failed"
    assert jobs[1]["error_code"] == "PROVIDER_CAPABILITY_UNSUPPORTED"
    assert jobs[1]["next_retry_at"] is None
    assert downgraded.deleted == []
    assert _audits(db_engine, tenant2["id"]) == []
    view = _remote_delete(client, connection2)
    assert view["state"] == "unsupported"
    assert view["capability"] == "unverified"
    assert view["error_code"] == "PROVIDER_CAPABILITY_UNSUPPORTED"
    assert view["finished_at"] is not None
    before_jobs = [row["kind"] for row in _jobs(db_engine, tenant["id"], connection_id)]
    print(
        "PROBE capability_gate "
        f"before_enqueue_jobs={before_jobs} "
        f"before_enqueue_delete_calls={len(guard.deleted)} "
        f"after_enqueue_error={jobs[1]['error_code']} "
        f"after_enqueue_delete_calls={len(downgraded.deleted)} "
        f"state={view['state']} capability={view['capability']}"
    )


@pytest.mark.parametrize(
    ("name", "delete_response", "expected_state", "expected_error"),
    [
        ("explicit-status", {"status": "success"}, "reclaimed", None),
        ("explicit-deleted", {"deleted": True}, "reclaimed", None),
        ("empty-body", {}, "unknown", "EXTERNAL_RESULT_UNKNOWN"),
        (
            "server-error",
            httpx.Response(500, json={"error": "boom"}),
            "unknown",
            "EXTERNAL_RESULT_UNKNOWN",
        ),
    ],
)
def test_reclaimed_requires_explicit_success(
    client,
    seed_operator,
    db_engine,
    name,
    delete_response,
    expected_state,
    expected_error,
):
    tenant, csrf, _provider, connection_id = _setup(
        client, seed_operator, db_engine, capability="supported", label=f"qa-{name}"
    )
    requests: list[tuple[str, str]] = []
    adapter = _adapter(_case_handler(delete_response), requests)
    _revoke(client, csrf, connection_id)
    try:
        assert _process(tenant, connection_id, client, adapter) is True
        assert _process(tenant, connection_id, client, adapter) is True
        assert _process(tenant, connection_id, client, adapter) is False
    finally:
        adapter.close()

    jobs = _jobs(db_engine, tenant["id"], connection_id)
    delete_job = jobs[-1]
    assert delete_job["kind"] == REMOTE_DELETE_KIND
    audits = _audits(db_engine, tenant["id"])
    assert len(audits) == 1
    if expected_state == "reclaimed":
        assert delete_job["status"] == "succeeded"
        assert delete_job["error_code"] is None
        assert audits[0]["result"] == "success"
        assert audits[0]["redacted_diff"] == {
            "outcome": "reclaimed",
            "capability": "supported",
        }
    else:
        assert delete_job["status"] == "failed"
        assert delete_job["error_code"] == expected_error
        assert delete_job["next_retry_at"] is None
        assert audits[0]["result"] == "failure"
        assert audits[0]["redacted_diff"] == {
            "outcome": "unknown",
            "capability": "supported",
        }
    view = _remote_delete(client, connection_id)
    assert view["state"] == expected_state
    assert view["state"] != "reclaimed" or expected_state == "reclaimed"
    assert view["error_code"] == expected_error
    assert _connection_row(db_engine, tenant["id"], connection_id)["status"] == "revoked"
    calls = _delete_calls(requests)
    assert calls == [("DELETE", f"{_DELETE_PATH}ext-qa-{name}")]
    print(
        f"PROBE reclaimed_case name={name} state={view['state']} "
        f"error={view['error_code']} job_status={delete_job['status']} "
        f"delete_calls={len(calls)} connection_status=revoked"
    )


@pytest.mark.parametrize(
    ("status_code", "expected_state", "expected_error"),
    [
        (400, "rejected", "PROVIDER_REJECTED"),
        (404, "rejected", "PROVIDER_REJECTED"),
    ],
)
def test_4xx_is_rejected_never_reclaimed(
    client,
    seed_operator,
    db_engine,
    status_code,
    expected_state,
    expected_error,
):
    tenant, csrf, _provider, connection_id = _setup(
        client, seed_operator, db_engine, capability="supported", label=f"qa-http{status_code}"
    )
    requests: list[tuple[str, str]] = []
    adapter = _adapter(
        _case_handler(httpx.Response(status_code, json={"error": "rejected"})),
        requests,
    )
    _revoke(client, csrf, connection_id)
    try:
        assert _process(tenant, connection_id, client, adapter) is True
        assert _process(tenant, connection_id, client, adapter) is True
    finally:
        adapter.close()
    view = _remote_delete(client, connection_id)
    assert view["state"] == expected_state
    assert view["error_code"] == expected_error
    assert view["state"] != "reclaimed"
    audits = _audits(db_engine, tenant["id"])
    assert len(audits) == 1
    assert audits[0]["result"] == "failure"
    assert audits[0]["redacted_diff"] == {"outcome": "rejected", "capability": "supported"}
    assert _connection_row(db_engine, tenant["id"], connection_id)["status"] == "revoked"
    print(
        f"PROBE 4xx_case status={status_code} state={view['state']} "
        f"error={view['error_code']} connection_status=revoked audit_result=failure"
    )


def test_timeout_is_unknown_and_no_retry(
    client,
    seed_operator,
    db_engine,
):
    tenant, csrf, _provider, connection_id = _setup(
        client, seed_operator, db_engine, capability="supported", label="qa-timeout"
    )
    requests: list[tuple[str, str]] = []
    adapter = _adapter(_case_handler(httpx.ReadTimeout("timeout")), requests)
    _revoke(client, csrf, connection_id)
    try:
        assert _process(tenant, connection_id, client, adapter) is True
        assert _process(tenant, connection_id, client, adapter) is True
        assert _process(tenant, connection_id, client, adapter) is False
    finally:
        adapter.close()
    view = _remote_delete(client, connection_id)
    assert view["state"] == "unknown"
    assert view["error_code"] == "EXTERNAL_RESULT_UNKNOWN"
    job = _jobs(db_engine, tenant["id"], connection_id)[-1]
    assert job["next_retry_at"] is None
    assert job["status"] == "failed"
    assert len(_delete_calls(requests)) == 1
    print(
        "PROBE timeout state=unknown error=EXTERNAL_RESULT_UNKNOWN "
        f"retries=0 delete_calls={len(_delete_calls(requests))} status={view['state']}"
    )


def test_revoke_failure_enqueues_nothing_and_claim_guards(
    client,
    seed_operator,
    db_engine,
):
    # ① revoke 自身失败（unknown / rejected）→ 无 delete Job、0 调用。
    for revoke_error, expected_code in (
        (ProviderError("provider_unavailable"), "EXTERNAL_RESULT_UNKNOWN"),
        (
            ProviderError("provider_request_failed_400", http_status=400),
            "PROVIDER_REJECTED",
        ),
    ):
        label = f"qa-rev-{expected_code.lower().replace('_', '-')}"
        tenant, csrf, _provider, connection_id = _setup(
            client, seed_operator, db_engine, label=label
        )
        adapter = RecordingAdapter(revoke_error=revoke_error)
        _revoke(client, csrf, connection_id)
        assert _process(tenant, connection_id, client, adapter) is True
        assert _process(tenant, connection_id, client, adapter) is False
        jobs = _jobs(db_engine, tenant["id"], connection_id)
        assert [row["kind"] for row in jobs] == ["connection_revoke"]
        assert jobs[0]["status"] == "failed"
        assert jobs[0]["error_code"] == expected_code
        assert adapter.deleted == []
        assert _audits(db_engine, tenant["id"]) == []
        assert _connection_row(db_engine, tenant["id"], connection_id)["status"] != "revoked"

    # ② 领取时连接不是 revoked → CONNECTION_NOT_REVOKED，零调用。
    tenant, csrf, _provider, connection_id = _setup(
        client, seed_operator, db_engine, label="qa-not-revoked"
    )
    version = _connection_row(db_engine, tenant["id"], connection_id)["version"]
    job_id = _insert_job(db_engine, tenant["id"], connection_id, expected_version=version)
    guard = RecordingAdapter()
    assert _process(tenant, connection_id, client, guard) is True
    job = _jobs(db_engine, tenant["id"], connection_id)[-1]
    assert job["id"] == job_id
    assert job["status"] == "failed"
    assert job["error_code"] == "CONNECTION_NOT_REVOKED"
    assert guard.deleted == []
    assert _audits(db_engine, tenant["id"]) == []

    # ③ 版本已变化 → CONNECTION_VERSION_CHANGED，零调用。
    _set_connection(db_engine, tenant["id"], connection_id, status="revoked")
    version = _connection_row(db_engine, tenant["id"], connection_id)["version"]
    _insert_job(db_engine, tenant["id"], connection_id, expected_version=version + 1)
    assert _process(tenant, connection_id, client, guard) is True
    jobs = _jobs(db_engine, tenant["id"], connection_id)
    assert jobs[-1]["error_code"] == "CONNECTION_VERSION_CHANGED"
    assert len(guard.deleted) == 0
    assert _audits(db_engine, tenant["id"]) == []
    print(
        "PROBE guards revoke_failure_no_delete_job=True "
        "not_revoked_zero_calls=True version_changed_zero_calls=True audit_rows=0"
    )


def test_double_claim_single_delete_and_expired_lease(
    client,
    seed_operator,
    db_engine,
):
    tenant, csrf, _provider, connection_id = _setup(
        client, seed_operator, db_engine, capability="supported", label="qa-lease"
    )
    adapter = RecordingAdapter()
    _revoke(client, csrf, connection_id)
    assert _process(tenant, connection_id, client, adapter) is True

    # 双 claim：第一个拿到 token，第二个不重复领取。
    first = _claim_next_connection_job(tenant["id"], connection_id)
    second = _claim_next_connection_job(tenant["id"], connection_id)
    assert isinstance(first, connection_service.ConnectionJobClaim)
    assert second is False
    assert adapter.deleted == []

    # worker 在调用 provider 后死亡：租约过期只收敛为 unknown，不再调用 provider。
    adapter.deleted.append(first.instance)
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE job_runs SET lease_until=DATE_SUB(UTC_TIMESTAMP(6), INTERVAL 5 MINUTE) "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"tenant": tenant["id"], "id": first.job_id},
        )
    assert _process(tenant, connection_id, client, adapter) is True
    job = _jobs(db_engine, tenant["id"], connection_id)[-1]
    assert job["status"] == "failed"
    assert job["error_code"] == "EXTERNAL_RESULT_UNKNOWN"
    assert job["next_retry_at"] is None
    assert adapter.deleted == [first.instance]
    assert _process(tenant, connection_id, client, adapter) is False
    assert adapter.deleted == [first.instance]
    assert _connection_row(db_engine, tenant["id"], connection_id)["status"] == "revoked"

    # 已领取且必然调用过 provider：收束为 unknown 时必须恰有 1 条审计，
    # actor 是原发起成员（不得伪造 system）。
    member_id = _member_id(db_engine, tenant["id"])
    audits = _audits(db_engine, tenant["id"])
    assert len(audits) == 1, audits
    assert audits[0]["result"] == "failure"
    assert audits[0]["redacted_diff"] == {
        "outcome": "unknown",
        "capability": "supported",
    }
    assert audits[0]["actor_id"] == member_id
    assert audits[0]["actor_type"] == "member"
    assert audits[0]["trace_id"] == f"connection-remote-delete:{first.job_id}"

    # 旧 lease_generation 的终态写回被拒，且不补写第二条审计。
    assert _finish_connection_claim(first, outcome="succeeded") is False
    job = _jobs(db_engine, tenant["id"], connection_id)[-1]
    assert job["status"] == "failed"
    assert len(_audits(db_engine, tenant["id"])) == 1
    assert _remote_delete(client, connection_id)["state"] == "unknown"

    # 另一条连接：同一 Job 只被处理一次，provider delete 恰好 1 次。
    tenant2, csrf2, _provider2, connection2 = _setup(
        client, seed_operator, db_engine, capability="supported", label="qa-once"
    )
    once = RecordingAdapter()
    _revoke(client, csrf2, connection2)
    assert _process(tenant2, connection2, client, once) is True
    assert _process(tenant2, connection2, client, once) is True
    assert _process(tenant2, connection2, client, once) is False
    assert len(once.deleted) == 1
    assert _jobs(db_engine, tenant2["id"], connection2)[-1]["status"] == "succeeded"
    print(
        "PROBE concurrency double_claim_second=False "
        f"expired_lease_error={job['error_code']} adapter_calls={len(adapter.deleted)} "
        "expired_lease_audit_rows=1 expired_lease_audit_actor=initiator "
        "expired_lease_audit_diff_keys=['capability','outcome'] "
        f"stale_generation_rejected=True next_retry_at=None single_job_delete_once="
        f"{len(once.deleted) == 1}"
    )


def test_expired_lease_skips_audit_when_initiator_membership_gone(
    client,
    seed_operator,
    db_engine,
):
    tenant, csrf, _provider, connection_id = _setup(
        client, seed_operator, db_engine, capability="supported", label="qa-lease-gone"
    )
    adapter = RecordingAdapter()
    _revoke(client, csrf, connection_id)
    assert _process(tenant, connection_id, client, adapter) is True
    claim = _claim_next_connection_job(tenant["id"], connection_id)
    assert isinstance(claim, connection_service.ConnectionJobClaim)
    adapter.deleted.append(claim.instance)

    # 模拟发起成员已删除（job_runs.initiator_id 无外键，成员行消失即此前置）。
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE job_runs SET initiator_id=UNHEX(REPLACE(:gone,'-','')) "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {
                "gone": str(uuid.uuid4()),
                "tenant": tenant["id"],
                "id": claim.job_id,
            },
        )
        connection.execute(
            text(
                "UPDATE job_runs SET lease_until=DATE_SUB(UTC_TIMESTAMP(6), INTERVAL 5 MINUTE) "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"tenant": tenant["id"], "id": claim.job_id},
        )
    assert _process(tenant, connection_id, client, adapter) is True
    job = _jobs(db_engine, tenant["id"], connection_id)[-1]
    assert job["status"] == "failed"
    assert job["error_code"] == "EXTERNAL_RESULT_UNKNOWN"
    assert adapter.deleted == [claim.instance]
    assert _audits(db_engine, tenant["id"]) == []
    assert _process(tenant, connection_id, client, adapter) is False
    print(
        "PROBE lease_initiator_gone expired_lease_error=EXTERNAL_RESULT_UNKNOWN "
        "audit_rows=0 forged_system_actor=False delete_calls=1"
    )


def test_audit_only_after_actual_call_and_whitelisted(
    client,
    seed_operator,
    db_engine,
):
    tenant, csrf, _provider, connection_id = _setup(
        client, seed_operator, db_engine, capability="supported", label="qa-audit"
    )
    adapter = RecordingAdapter(delete_result=True)
    _revoke(client, csrf, connection_id)
    assert _process(tenant, connection_id, client, adapter) is True
    assert _process(tenant, connection_id, client, adapter) is True
    audits = _audits(db_engine, tenant["id"])
    assert len(audits) == 1
    assert audits[0]["redacted_diff"] == {"outcome": "reclaimed", "capability": "supported"}
    assert audits[0]["trace_id"].startswith("connection-remote-delete:")
    assert audits[0]["resource_type"] == "connection"
    serialized = json.dumps(audits, ensure_ascii=False)
    for forbidden in ("ext-qa-audit", "provider-secret", "apikey", "response"):
        assert forbidden not in serialized

    # 守卫失败（未发生 provider 调用）不写审计。
    tenant2, csrf2, _provider2, connection2 = _setup(
        client, seed_operator, db_engine, capability="unsupported", label="qa-audit2"
    )
    silent = RecordingAdapter()
    _revoke(client, csrf2, connection2)
    assert _process(tenant2, connection2, client, silent) is True
    assert _process(tenant2, connection2, client, silent) is False
    assert _audits(db_engine, tenant2["id"]) == []
    print(
        "PROBE audit rows=1 diff_keys=['capability','outcome'] result=success "
        "guard_rows=0 provider_ids_absent=True"
    )


def test_dto_six_states_and_no_provider_identifiers(
    client,
    seed_operator,
    db_engine,
):
    tenant, csrf = seed_operator(codes=CODES)
    configure(client)
    provider_id = _create_provider(
        client, csrf, db_engine, tenant, "supported", "qa-dto"
    )
    names = {
        "not_requested": "qa-dto-not-requested",
        "pending": "qa-dto-pending",
        "reclaimed": "qa-dto-reclaimed",
        "unknown": "qa-dto-unknown",
        "rejected": "qa-dto-rejected",
    }
    connections = {
        state: _create_connection(client, csrf, provider_id, label)
        for state, label in names.items()
    }
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE business_connections SET status='revoked', "
                "external_business_id='ext-SECRET-002', "
                "external_number_id='5511999900002' "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-',''))"
            ),
            {"tenant": tenant["id"]},
        )
    versions = {
        state: _connection_row(db_engine, tenant["id"], connection_id)["version"]
        for state, connection_id in connections.items()
    }
    _insert_job(db_engine, tenant["id"], connections["pending"],
                expected_version=versions["pending"], status="pending")
    _insert_job(db_engine, tenant["id"], connections["reclaimed"],
                expected_version=versions["reclaimed"], status="succeeded")
    _insert_job(db_engine, tenant["id"], connections["unknown"],
                expected_version=versions["unknown"], status="failed",
                error_code="EXTERNAL_RESULT_UNKNOWN")
    _insert_job(db_engine, tenant["id"], connections["rejected"],
                expected_version=versions["rejected"], status="failed",
                error_code="PROVIDER_REJECTED")
    provider_unsupported = _create_provider(
        client, csrf, db_engine, tenant, "unverified", "qa-dto-unsup"
    )
    connections["unsupported"] = _create_connection(
        client, csrf, provider_unsupported, "qa-dto-unsupported"
    )

    expected_states = {
        "not_requested": "not_requested",
        "unsupported": "unsupported",
        "pending": "pending",
        "reclaimed": "reclaimed",
        "unknown": "unknown",
        "rejected": "rejected",
    }
    seen: dict[str, dict] = {}
    for state, expected in expected_states.items():
        remote = _remote_delete(client, connections[state])
        assert set(remote) == VIEW_KEYS
        assert remote["state"] == expected, (state, remote)
        assert remote["state"] in STATE_VALUES
        assert remote["capability"] in {"supported", "unsupported", "unverified"}
        if remote["error_code"] is not None:
            assert remote["error_code"] in REMOTE_DELETE_ERROR_CODES
        if remote["state"] in {"pending", "not_requested"}:
            assert remote["finished_at"] is None
        if remote["state"] in {"reclaimed", "unknown", "rejected"}:
            assert remote["finished_at"] is not None
        seen[state] = remote

    listing = client.get("/api/v1/connections")
    assert listing.status_code == 200, listing.text
    rows = listing.json()["data"]
    assert all("remote_delete" in row for row in rows)

    body = json.dumps(listing.json(), ensure_ascii=False) + json.dumps(
        list(seen.values()), ensure_ascii=False
    )
    for forbidden in (
        "external_business_id",
        "external_number_id",
        "ext-SECRET-002",
        "5511999900002",
        "jid",
        "mediaKey",
        "apikey",
    ):
        assert forbidden not in body, forbidden
    print(
        "PROBE dto states="
        f"{ {state: remote['state'] for state, remote in seen.items()} } "
        "keys=['attempted_at','capability','error_code','finished_at','job_id','state'] "
        "closed_error_set=True provider_ids_absent=True"
    )


def test_default_capability_is_unverified_and_controls_409(
    client,
    seed_operator,
    db_engine,
):
    # 缺 remote_delete 键 → 默认 unverified，生产路径不发起。
    tenant, csrf, _provider, connection_id = _setup(
        client, seed_operator, db_engine, capability=None, label="qa-default"
    )
    adapter = RecordingAdapter()
    _revoke(client, csrf, connection_id)
    assert _process(tenant, connection_id, client, adapter) is True
    assert _process(tenant, connection_id, client, adapter) is False
    assert adapter.deleted == []
    jobs = _jobs(db_engine, tenant["id"], connection_id)
    assert [row["kind"] for row in jobs] == ["connection_revoke"]
    remote = _remote_delete(client, connection_id)
    assert remote["capability"] == "unverified"
    assert remote["state"] == "unsupported"

    # controls：pending 的 connection_remote_delete 不能 cancel / retry。
    _grant(db_engine, tenant["id"], JOB_CONTROL_CODES)
    version = _connection_row(db_engine, tenant["id"], connection_id)["version"]
    job_id = _insert_job(db_engine, tenant["id"], connection_id, expected_version=version)
    cancel = client.post(
        f"/api/v1/jobs/{job_id}/cancel",
        headers={**headers(csrf, "qa-cancel-not-needed"), "If-Match": '"1"'},
    )
    assert cancel.status_code == 409, cancel.text
    retry = client.post(
        f"/api/v1/jobs/{job_id}/retry",
        headers={**headers(csrf, "qa-retry-not-needed"), "If-Match": '"1"'},
    )
    assert retry.status_code == 409, retry.text
    job = [row for row in _jobs(db_engine, tenant["id"], connection_id) if row["id"] == job_id][0]
    assert job["status"] == "pending"
    assert job["version"] == 1
    print(
        "PROBE controls cancel=409 retry=409 "
        f"default_capability={remote['capability']} delete_calls=0 job_status=pending"
    )
