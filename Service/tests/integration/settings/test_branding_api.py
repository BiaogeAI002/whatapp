"""F19.01-A branding settings API behavior."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from sqlalchemy import false, func, select, text

from app import db
from app.core.request_id import set_request_id
from app.modules.settings import service
from app.modules.settings.models import ConfigurationHead, ConfigurationRevision
from tests.integration.settings.conftest import ORIGIN


def _headers(actor: dict, **extra: str) -> dict[str, str]:
    return {
        **ORIGIN,
        "X-CSRF-Token": actor["csrf"],
        **extra,
    }


def _create(actor, client, key: str, value: str, version: int, key_id: str):
    return client.put(
        f"/api/v1/settings/branding/{key}",
        json={"value": value},
        headers=_headers(
            actor,
            **{
                "If-Match": f'"{version}"',
                "Idempotency-Key": key_id,
            },
        ),
    )


def _validate(actor, client, candidate: int, key_id: str):
    return client.post(
        "/api/v1/settings/branding/validate",
        json={"candidate_version": candidate},
        headers=_headers(actor, **{"Idempotency-Key": key_id}),
    )


def _activate(actor, client, candidate: int, version: int):
    return client.post(
        "/api/v1/settings/branding/activate",
        json={"candidate_version": candidate},
        headers=_headers(actor, **{"If-Match": f'"{version}"'}),
    )


def _parallel_sessions(monkeypatch):
    original_session = db.session
    barrier = Barrier(2)

    def concurrent_session():
        session = original_session()
        # Establish the REPEATABLE READ snapshot before either request touches the
        # head. The service must use current reads for revision allocation and a
        # post-lock idempotency lookup instead of trusting this older snapshot.
        session.execute(
            select(ConfigurationRevision.id).where(false())
        ).all()
        barrier.wait(timeout=10)
        return session

    monkeypatch.setattr(db, "session", concurrent_session)
    return original_session


def test_default_branding_and_permissions(
    client,
    db_engine,
    settings_setup,
    switch_settings_actor,
):
    writer = switch_settings_actor(settings_setup["writer"])
    response = client.get("/api/v1/settings/branding")
    assert response.status_code == 200
    assert response.headers["etag"] == '"1"'
    assert response.json()["data"] == {
        "namespace": "branding",
        "active_revision": 1,
        "version": 1,
        "entries": [
            {"key": "system_name", "value": "品牌租户"},
            {"key": "description", "value": "品牌描述"},
            {"key": "footer_text", "value": ""},
            {"key": "footer_link", "value": ""},
            {"key": "copyright", "value": ""},
            {"key": "filing_number", "value": ""},
        ],
    }

    reader = switch_settings_actor(settings_setup["reader"])
    assert client.get("/api/v1/settings/branding").status_code == 200
    assert (
        _create(reader, client, "footer_text", "只读", 1, "reader-key-000001")
        .status_code
        == 403
    )

    switch_settings_actor(settings_setup["denied"])
    assert client.get("/api/v1/settings/branding").status_code == 403

    switch_settings_actor(writer)
    missing = client.put(
        "/api/v1/settings/branding/footer_text",
        json={"value": "x"},
        headers=_headers(
            writer,
            **{"If-Match": '"1"', "Idempotency-Key": "missing-csrf-0001"},
        ),
    )
    assert missing.status_code == 403


def test_concurrent_candidates_from_same_base_are_both_created(
    settings_setup,
    monkeypatch,
):
    tenant_id = settings_setup["tenant"]["id"]
    writer = settings_setup["writer"]
    original_session = _parallel_sessions(monkeypatch)

    def create(args):
        key, value, request_id = args
        set_request_id(request_id)
        return service.create_candidate(
            tenant_id,
            writer["member_id"],
            "branding",
            key,
            value,
            expected_version=1,
            idempotency_key=f"concurrent-candidate-{key[:12]}",
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(
            executor.map(
                create,
                (
                    ("footer_text", "第一候选", "concurrent-candidate-first"),
                    ("copyright", "第二候选", "concurrent-candidate-second"),
                ),
            )
        )

    assert all(created for _, created in results)
    assert {data["candidate_version"] for data, _ in results} == {2, 3}
    with original_session() as session:
        assert session.scalar(
            select(func.count())
            .select_from(ConfigurationRevision)
            .where(
                ConfigurationRevision.tenant_id == tenant_id,
                ConfigurationRevision.namespace == "branding",
            )
        ) == 3


def test_concurrent_same_key_candidate_replay_returns_original(
    settings_setup,
    monkeypatch,
):
    tenant_id = settings_setup["tenant"]["id"]
    writer = settings_setup["writer"]
    original_session = _parallel_sessions(monkeypatch)

    def create(request_id):
        set_request_id(request_id)
        return service.create_candidate(
            tenant_id,
            writer["member_id"],
            "branding",
            "footer_text",
            "并发重放",
            expected_version=1,
            idempotency_key="concurrent-replay-0001",
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(
            executor.map(create, ("concurrent-replay-first", "concurrent-replay-second"))
        )

    assert sorted(created for _, created in results) == [False, True]
    assert len({data["candidate_version"] for data, _ in results}) == 1
    with original_session() as session:
        assert session.scalar(
            select(func.count())
            .select_from(ConfigurationRevision)
            .where(
                ConfigurationRevision.tenant_id == tenant_id,
                ConfigurationRevision.namespace == "branding",
            )
        ) == 2


def test_candidate_create_is_idempotent_and_does_not_change_active(
    client,
    settings_setup,
    switch_settings_actor,
):
    writer = switch_settings_actor(settings_setup["writer"])
    first = _create(
        writer,
        client,
        "footer_text",
        "  页脚  ",
        1,
        "candidate-key-00001",
    )
    assert first.status_code == 201, first.text
    assert first.json()["data"] == {
        "candidate_version": 2,
        "base_version": 1,
        "validation": "pending",
    }
    replay = _create(
        writer,
        client,
        "footer_text",
        "页脚",
        1,
        "candidate-key-00001",
    )
    assert replay.status_code == 200
    assert replay.json()["data"] == first.json()["data"]
    conflict = _create(
        writer,
        client,
        "footer_text",
        "不同候选",
        1,
        "candidate-key-00001",
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"
    active = client.get("/api/v1/settings/branding").json()["data"]
    assert active["version"] == 1
    assert next(
        item["value"] for item in active["entries"] if item["key"] == "footer_text"
    ) == ""
    revision = client.get("/api/v1/settings/branding/revisions/2").json()["data"]
    assert revision["values"]["footer_text"] == "页脚"
    assert revision["values"]["system_name"] == "品牌租户"
    assert revision["validation"] == "pending"


def test_settings_write_requires_the_current_session_mfa_flag(
    client,
    db_engine,
    settings_setup,
    switch_settings_actor,
):
    writer = switch_settings_actor(settings_setup["writer"])
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE auth_sessions SET mfa_verified=0 "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND membership_id=UNHEX(REPLACE(:member,'-',''))"
            ),
            {
                "tenant": settings_setup["tenant"]["id"],
                "member": writer["member_id"],
            },
        )

    assert client.get("/api/v1/settings/branding").status_code == 200
    rejected = _create(
        writer,
        client,
        "footer_text",
        "未二次验证",
        1,
        "mfa-settings-key-0001",
    )
    assert rejected.status_code == 403
    assert "step-up" in rejected.json()["error"]["message"]
    with db.session() as session:
        assert session.scalar(
            select(func.count())
            .select_from(ConfigurationRevision)
            .where(ConfigurationRevision.tenant_id == settings_setup["tenant"]["id"])
        ) == 1


def test_permission_revocation_rejects_candidate_replay(
    client,
    db_engine,
    settings_setup,
    switch_settings_actor,
):
    writer = switch_settings_actor(settings_setup["writer"])
    first = _create(
        writer,
        client,
        "footer_text",
        "撤权前",
        1,
        "revoked-replay-key-0001",
    )
    assert first.status_code == 201
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "DELETE FROM role_permissions "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND permission_code='settings.write' "
                "AND role_id IN ("
                " SELECT role_id FROM member_roles "
                " WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                " AND membership_id=UNHEX(REPLACE(:member,'-',''))"
                ")"
            ),
            {
                "tenant": settings_setup["tenant"]["id"],
                "member": writer["member_id"],
            },
        )

    replay = _create(
        writer,
        client,
        "footer_text",
        "撤权前",
        1,
        "revoked-replay-key-0001",
    )
    assert replay.status_code == 403
    with db.session() as session:
        assert session.scalar(
            select(func.count())
            .select_from(ConfigurationRevision)
            .where(ConfigurationRevision.tenant_id == settings_setup["tenant"]["id"])
        ) == 2


def test_defaults_replay_is_not_changed_by_tenant_metadata(
    client,
    db_engine,
    settings_setup,
    switch_settings_actor,
):
    writer = switch_settings_actor(settings_setup["writer"])
    first = client.post(
        "/api/v1/settings/branding/defaults",
        headers=_headers(
            writer,
            **{
                "If-Match": '"1"',
                "Idempotency-Key": "defaults-metadata-replay-01",
            },
        ),
    )
    assert first.status_code == 201, first.text
    first_candidate = first.json()["data"]["candidate_version"]
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE tenants SET name='品牌租户改名',description='品牌描述改名' "
                "WHERE id=UNHEX(REPLACE(:tenant,'-',''))"
            ),
            {"tenant": settings_setup["tenant"]["id"]},
        )

    replay = client.post(
        "/api/v1/settings/branding/defaults",
        headers=_headers(
            writer,
            **{
                "If-Match": '"1"',
                "Idempotency-Key": "defaults-metadata-replay-01",
            },
        ),
    )
    assert replay.status_code == 200
    assert replay.json()["data"]["candidate_version"] == first_candidate

    fresh = client.post(
        "/api/v1/settings/branding/defaults",
        headers=_headers(
            writer,
            **{
                "If-Match": '"1"',
                "Idempotency-Key": "defaults-metadata-replay-02",
            },
        ),
    )
    assert fresh.status_code == 201, fresh.text
    fresh_revision = client.get(
        f"/api/v1/settings/branding/revisions/"
        f"{fresh.json()['data']['candidate_version']}"
    ).json()["data"]
    assert fresh_revision["values"]["system_name"] == "品牌租户改名"
    assert fresh_revision["values"]["description"] == "品牌描述改名"


def test_audit_failure_rolls_back_candidate_creation(
    client,
    monkeypatch,
    settings_setup,
    switch_settings_actor,
):
    writer = switch_settings_actor(settings_setup["writer"])

    def fail_audit(*args, **kwargs):
        raise RuntimeError("audit unavailable")

    monkeypatch.setattr(service.audit, "record_tenant_audit", fail_audit)
    with pytest.raises(RuntimeError, match="audit unavailable"):
        _create(
            writer,
            client,
            "footer_text",
            "审计失败候选",
            1,
            "audit-failure-key-0001",
        )
    with db.session() as session:
        assert session.scalar(
            select(func.count())
            .select_from(ConfigurationRevision)
            .where(ConfigurationRevision.tenant_id == settings_setup["tenant"]["id"])
        ) == 1


def test_audit_failure_rolls_back_activation(
    client,
    monkeypatch,
    settings_setup,
    switch_settings_actor,
):
    writer = switch_settings_actor(settings_setup["writer"])
    candidate = _create(
        writer,
        client,
        "footer_text",
        "待激活",
        1,
        "audit-activation-candidate-01",
    ).json()["data"]["candidate_version"]
    _validate(writer, client, candidate, "audit-activation-validate-01")

    def fail_audit(*args, **kwargs):
        raise RuntimeError("audit unavailable")

    monkeypatch.setattr(service.audit, "record_tenant_audit", fail_audit)
    with pytest.raises(RuntimeError, match="audit unavailable"):
        _activate(writer, client, candidate, 1)
    with db.session() as session:
        head = session.execute(
            select(ConfigurationHead).where(
                ConfigurationHead.tenant_id == settings_setup["tenant"]["id"],
                ConfigurationHead.namespace == "branding",
            )
        ).scalar_one()
        revision = session.execute(
            select(ConfigurationRevision).where(
                ConfigurationRevision.tenant_id == settings_setup["tenant"]["id"],
                ConfigurationRevision.namespace == "branding",
                ConfigurationRevision.revision == candidate,
            )
        ).scalar_one()
    assert head.active_revision == 1
    assert head.version == 1
    assert revision.active is False


def test_validation_job_replay_and_failed_candidate_cannot_activate(
    client,
    settings_setup,
    switch_settings_actor,
):
    writer = switch_settings_actor(settings_setup["writer"])
    failed_candidate = _create(
        writer,
        client,
        "system_name",
        " ",
        1,
        "invalid-candidate-01",
    ).json()["data"]["candidate_version"]
    validated = _validate(writer, client, failed_candidate, "validate-key-00001")
    assert validated.status_code == 202, validated.text
    job = validated.json()["data"]
    assert job["kind"] == "settings_validate"
    assert job["status"] == "succeeded"
    assert job["resource"]["type"] == "setting_revision"
    assert job["resource"]["url"] is None
    replay = _validate(writer, client, failed_candidate, "validate-key-00002")
    assert replay.status_code == 202
    assert replay.json()["data"]["id"] == job["id"]
    revision = client.get(
        f"/api/v1/settings/branding/revisions/{failed_candidate}"
    ).json()["data"]
    assert revision["validation"] == "failed"
    assert revision["validation_errors"] == [
        {"field": "system_name", "reason": "系统名称不能为空"}
    ]
    denied = _activate(writer, client, failed_candidate, 1)
    assert denied.status_code == 409


def test_validation_idempotency_key_is_bound_to_candidate(
    client,
    settings_setup,
    switch_settings_actor,
):
    writer = switch_settings_actor(settings_setup["writer"])
    first = _create(
        writer,
        client,
        "footer_text",
        "第一条验证",
        1,
        "validation-bound-candidate-01",
    ).json()["data"]["candidate_version"]
    second = _create(
        writer,
        client,
        "copyright",
        "第二条验证",
        1,
        "validation-bound-candidate-02",
    ).json()["data"]["candidate_version"]

    validated = _validate(writer, client, first, "validation-bound-key-0001")
    assert validated.status_code == 202, validated.text
    replay = _validate(writer, client, first, "validation-bound-key-0001")
    assert replay.status_code == 202
    assert replay.json()["data"]["id"] == validated.json()["data"]["id"]

    conflict = _validate(writer, client, second, "validation-bound-key-0001")
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"
    untouched = client.get(
        f"/api/v1/settings/branding/revisions/{second}"
    ).json()["data"]
    assert untouched["validation"] == "pending"
    assert untouched["validation_job_id"] is None


def test_write_preconditions_and_unsafe_footer_link(
    client,
    settings_setup,
    switch_settings_actor,
):
    writer = switch_settings_actor(settings_setup["writer"])
    missing_match = client.put(
        "/api/v1/settings/branding/footer_link",
        json={"value": "https://example.test"},
        headers=_headers(
            writer,
            **{"Idempotency-Key": "precondition-key-01"},
        ),
    )
    assert missing_match.status_code == 428
    missing_idempotency = client.put(
        "/api/v1/settings/branding/footer_link",
        json={"value": "https://example.test"},
        headers=_headers(writer, **{"If-Match": '"1"'}),
    )
    assert missing_idempotency.status_code == 400

    candidate = _create(
        writer,
        client,
        "footer_link",
        "javascript:alert(1)",
        1,
        "unsafe-footer-key-01",
    ).json()["data"]["candidate_version"]
    _validate(writer, client, candidate, "unsafe-footer-val-01")
    revision = client.get(
        f"/api/v1/settings/branding/revisions/{candidate}"
    ).json()["data"]
    assert revision["validation"] == "failed"
    assert revision["validation_errors"] == [
        {
            "field": "footer_link",
            "reason": "必须是安全的 http 或 https URL",
        }
    ]


@pytest.mark.parametrize(
    "unsafe_link",
    [
        "https://example.test/path\tchild",
        "https://example.test/path\rchild",
        "https://example.test/path\nchild",
        "https://example.test/path\x7fchild",
    ],
)
def test_footer_link_rejects_every_control_character(
    client,
    settings_setup,
    switch_settings_actor,
    unsafe_link,
):
    writer = switch_settings_actor(settings_setup["writer"])
    candidate = _create(
        writer,
        client,
        "footer_link",
        unsafe_link,
        1,
        "footer-control-key-0001",
    ).json()["data"]["candidate_version"]
    _validate(writer, client, candidate, "footer-control-val-0001")
    revision = client.get(
        f"/api/v1/settings/branding/revisions/{candidate}"
    ).json()["data"]
    assert revision["validation"] == "failed"
    assert revision["validation_errors"] == [
        {
            "field": "footer_link",
            "reason": "必须是安全的 http 或 https URL",
        }
    ]


def test_activation_cas_and_stale_candidate(
    client,
    settings_setup,
    switch_settings_actor,
):
    writer = switch_settings_actor(settings_setup["writer"])
    first = _create(
        writer,
        client,
        "footer_text",
        "第一",
        1,
        "activation-key-0001",
    ).json()["data"]["candidate_version"]
    _validate(writer, client, first, "activation-val-0001")
    activated = _activate(writer, client, first, 1)
    assert activated.status_code == 200, activated.text
    assert activated.headers["etag"] == '"2"'
    assert activated.json()["data"]["active_revision"] == first

    second = _create(
        writer,
        client,
        "footer_text",
        "第二",
        2,
        "activation-key-0002",
    ).json()["data"]["candidate_version"]
    _validate(writer, client, second, "activation-val-0002")
    stale = _activate(writer, client, second, 1)
    assert stale.status_code == 409
    current = _activate(writer, client, second, 2)
    assert current.status_code == 200
    stale_again = _activate(writer, client, first, 2)
    assert stale_again.status_code == 409


def test_defaults_rollback_revision_list_and_tenant_isolation(
    client,
    settings_setup,
    switch_settings_actor,
):
    writer = switch_settings_actor(settings_setup["writer"])
    revision = _create(
        writer,
        client,
        "copyright",
        "ACME",
        1,
        "rollback-key-000001",
    ).json()["data"]["candidate_version"]
    _validate(writer, client, revision, "rollback-val-000001")
    _activate(writer, client, revision, 1)
    latest = _create(
        writer,
        client,
        "copyright",
        "ACME 2026",
        2,
        "rollback-key-000001b",
    ).json()["data"]["candidate_version"]
    _validate(writer, client, latest, "rollback-val-000002")
    _activate(writer, client, latest, 2)

    defaults = client.post(
        "/api/v1/settings/branding/defaults",
        headers=_headers(
            writer,
            **{
                "If-Match": '"3"',
                "Idempotency-Key": "defaults-key-00001",
            },
        ),
    )
    assert defaults.status_code == 201, defaults.text
    defaults_version = defaults.json()["data"]["candidate_version"]
    _validate(writer, client, defaults_version, "defaults-val-00001")

    rollback = client.post(
        "/api/v1/settings/branding/rollback",
        json={"target_version": revision},
        headers=_headers(
            writer,
            **{
                "If-Match": '"3"',
                "Idempotency-Key": "rollback-key-000002",
            },
        ),
    )
    assert rollback.status_code == 201, rollback.text
    assert rollback.json()["data"]["validation"] == "pending"

    listed = client.get("/api/v1/settings/branding/revisions?limit=3")
    assert listed.status_code == 200
    rows = listed.json()["data"]
    assert len(rows) == 3
    assert "values" not in rows[0]
    assert listed.json()["page"]["next_cursor"] is not None
    tail = client.get(
        "/api/v1/settings/branding/revisions",
        params={
            "limit": 3,
            "cursor": listed.json()["page"]["next_cursor"],
        },
    )
    assert tail.status_code == 200
    assert len(tail.json()["data"]) == 2

    switch_settings_actor(settings_setup["other_writer"])
    other_active = client.get("/api/v1/settings/branding").json()["data"]
    assert other_active["entries"][0]["value"] == "其他租户"
    assert other_active["active_revision"] == 1


def test_setting_write_without_if_match_is_428(
    client,
    settings_setup,
    switch_settings_actor,
):
    """PUT /settings/{namespace}/{key} 缺 If-Match → 428；带正确版本则 200/201。"""

    writer = switch_settings_actor(settings_setup["writer"])
    url = "/api/v1/settings/branding/footer_text"

    missing = client.put(
        url,
        json={"value": "缺头写入"},
        headers=_headers(writer, **{"Idempotency-Key": "if-match-missing-0001"}),
    )
    assert missing.status_code == 428, missing.text
    assert missing.json()["error"]["code"] == "PRECONDITION_REQUIRED"

    with_version = client.put(
        url,
        json={"value": "带头写入"},
        headers=_headers(
            writer,
            **{"If-Match": '"1"', "Idempotency-Key": "if-match-present-0001"},
        ),
    )
    assert with_version.status_code in (200, 201), with_version.text


def test_activate_without_if_match_is_428_not_a_success(
    client,
    settings_setup,
    switch_settings_actor,
):
    """activate 缺 If-Match 必须是 428；不能让请求进到 service 里去变成 200。"""

    writer = switch_settings_actor(settings_setup["writer"])
    candidate = _create(
        writer,
        client,
        "copyright",
        "ACME 428 activate",
        1,
        "ifmatch-act-000001",
    ).json()["data"]["candidate_version"]
    _validate(writer, client, candidate, "ifmatch-act-val-01")

    missing = client.post(
        "/api/v1/settings/branding/activate",
        json={"candidate_version": candidate},
        headers=_headers(writer),
    )
    assert missing.status_code == 428, missing.text
    assert missing.json()["error"]["code"] == "PRECONDITION_REQUIRED"

    activated = _activate(writer, client, candidate, 1)
    assert activated.status_code == 200, activated.text
    assert activated.json()["data"]["active_revision"] == candidate


def test_rollback_without_if_match_is_428_not_version_conflict(
    client,
    settings_setup,
    switch_settings_actor,
):
    """rollback 缺 If-Match 必须是 428；对照用例带正确版本才走到 201。"""

    writer = switch_settings_actor(settings_setup["writer"])
    first = _create(
        writer,
        client,
        "copyright",
        "ACME 428 rollback v1",
        1,
        "ifmatch-rb-0000001",
    ).json()["data"]["candidate_version"]
    _validate(writer, client, first, "ifmatch-rb-val-0001")
    assert _activate(writer, client, first, 1).status_code == 200
    second = _create(
        writer,
        client,
        "copyright",
        "ACME 428 rollback v2",
        2,
        "ifmatch-rb-0000002",
    ).json()["data"]["candidate_version"]
    _validate(writer, client, second, "ifmatch-rb-val-0002")
    assert _activate(writer, client, second, 2).status_code == 200

    missing = client.post(
        "/api/v1/settings/branding/rollback",
        json={"target_version": first},
        headers=_headers(writer, **{"Idempotency-Key": "ifmatch-rb-key-00001"}),
    )
    assert missing.status_code == 428, missing.text
    assert missing.json()["error"]["code"] == "PRECONDITION_REQUIRED"

    rolled = client.post(
        "/api/v1/settings/branding/rollback",
        json={"target_version": first},
        headers=_headers(
            writer,
            **{"If-Match": '"3"', "Idempotency-Key": "ifmatch-rb-key-00002"},
        ),
    )
    assert rolled.status_code == 201, rolled.text


def test_restore_branding_defaults_without_if_match_is_428(
    client,
    settings_setup,
    switch_settings_actor,
):
    """POST /settings/branding/defaults 缺 If-Match → 428；带正确版本 → 201。

    该端点同时要求 Idempotency-Key；缺头时 428 必须先于任何写入，
    对照用例带正确版本（head=1）才创建候选。
    """

    writer = switch_settings_actor(settings_setup["writer"])

    missing = client.post(
        "/api/v1/settings/branding/defaults",
        headers=_headers(writer, **{"Idempotency-Key": "defaults-428-key-0001"}),
    )
    assert missing.status_code == 428, missing.text
    assert missing.json()["error"]["code"] == "PRECONDITION_REQUIRED"

    created = client.post(
        "/api/v1/settings/branding/defaults",
        headers=_headers(
            writer,
            **{"If-Match": '"1"', "Idempotency-Key": "defaults-428-key-0002"},
        ),
    )
    assert created.status_code != 428, created.text
    assert created.status_code in {200, 201}, created.text


def test_rollback_with_stale_if_match_is_409(
    client,
    settings_setup,
    switch_settings_actor,
):
    """rollback 带过期 If-Match → 409 VERSION_CONFLICT（settings/service.py:710）。

    head 在两次 activate 后是 3；'"2"' 是过期版本。同一个 payload 换成 '"3"'
    必须 201，用来证明 409 来自版本检查而不是幂等或目标修订的冲突。
    """

    writer = switch_settings_actor(settings_setup["writer"])
    first = _create(
        writer,
        client,
        "copyright",
        "ACME stale rollback v1",
        1,
        "stale-rb-create-0001",
    ).json()["data"]["candidate_version"]
    _validate(writer, client, first, "stale-rb-val-0001")
    assert _activate(writer, client, first, 1).status_code == 200
    second = _create(
        writer,
        client,
        "copyright",
        "ACME stale rollback v2",
        2,
        "stale-rb-create-0002",
    ).json()["data"]["candidate_version"]
    _validate(writer, client, second, "stale-rb-val-0002")
    assert _activate(writer, client, second, 2).status_code == 200

    stale = client.post(
        "/api/v1/settings/branding/rollback",
        json={"target_version": first},
        headers=_headers(
            writer,
            **{"If-Match": '"2"', "Idempotency-Key": "stale-rb-key-00001"},
        ),
    )
    assert stale.status_code == 409, stale.text
    assert stale.json()["error"]["code"] == "VERSION_CONFLICT"

    current = client.post(
        "/api/v1/settings/branding/rollback",
        json={"target_version": first},
        headers=_headers(
            writer,
            **{"If-Match": '"3"', "Idempotency-Key": "stale-rb-key-00002"},
        ),
    )
    assert current.status_code == 201, current.text


def test_restore_defaults_with_stale_if_match_is_409(
    client,
    settings_setup,
    switch_settings_actor,
):
    """defaults 带过期 If-Match → 409 VERSION_CONFLICT（settings/service.py:639）。

    新租户 branding head 是 1；'"99"' 过期，'"1"' 才创建候选。
    """

    writer = switch_settings_actor(settings_setup["writer"])
    stale = client.post(
        "/api/v1/settings/branding/defaults",
        headers=_headers(
            writer,
            **{"If-Match": '"99"', "Idempotency-Key": "defaults-stale-key-01"},
        ),
    )
    assert stale.status_code == 409, stale.text
    assert stale.json()["error"]["code"] == "VERSION_CONFLICT"

    created = client.post(
        "/api/v1/settings/branding/defaults",
        headers=_headers(
            writer,
            **{"If-Match": '"1"', "Idempotency-Key": "defaults-stale-key-02"},
        ),
    )
    assert created.status_code in {200, 201}, created.text
