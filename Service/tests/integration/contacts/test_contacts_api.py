"""F10-A contact and consent API acceptance."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier, local

import pytest
from sqlalchemy import event, func, select

from app import db
from app.modules.contacts import service
from app.modules.contacts.models import ConsentEvent
from app.modules.conversations.models import Contact

ORIGIN = {"Origin": "http://testserver"}


@pytest.mark.parametrize("cursor", [
    "W10", "bnVsbA", "MQ",
    "eyJ2IjogMSwgImFuY2hvciI6IDEyMywgInJvd19pZCI6IDEyMywgInJvd19u"
    "dW1iZXIiOiAxLCAiZmlsdGVycyI6ICJ4In0",
])
def test_contact_cursor_requires_an_object(client, contact_setup, cursor):
    contact_setup["switch"](contact_setup["actors"]["admin"])
    response = client.get(
        "/api/v1/contacts", params={"cursor": cursor}, headers=ORIGIN,
    )
    assert response.status_code == 400, response.text
    assert response.json()["error"]["code"] == "INVALID_REQUEST"


def test_consent_history_is_bounded_and_cursor_stays_with_contact(client, contact_setup):
    actor = contact_setup["switch"](contact_setup["actors"]["admin"])
    contact_id = _create(client, actor).json()["data"]["id"]
    other_id = _create(client, actor, phone="13800138001").json()["data"]["id"]
    current = datetime.now(UTC).replace(tzinfo=None)
    with db.session() as session:
        session.add_all([
            ConsentEvent(
                tenant_id=contact_setup["tenant"]["id"], contact_id=contact_id,
                channel="whatsapp", purpose="marketing", action="grant",
                source="signed_form", evidence_ref=f"evidence-{index}",
                policy_version="v1", occurred_at=current - timedelta(seconds=index),
            )
            for index in range(101)
        ])
        session.commit()
    response = client.get(f"/api/v1/contacts/{contact_id}/consents")
    assert response.status_code == 200, response.text
    first = response.json()
    assert len(first["data"]) <= first["page"]["limit"]
    cursor = first["page"]["next_cursor"]
    assert cursor
    second = client.get(
        f"/api/v1/contacts/{contact_id}/consents", params={"cursor": cursor},
    )
    assert second.status_code == 200, second.text
    assert not ({item["id"] for item in first["data"]} & {
        item["id"] for item in second.json()["data"]
    })
    assert client.get(
        f"/api/v1/contacts/{other_id}/consents", params={"cursor": cursor},
    ).status_code == 400
    contact_setup["switch"](contact_setup["actors"]["other"])
    assert client.get(
        f"/api/v1/contacts/{contact_id}/consents", params={"cursor": cursor},
    ).status_code == 404


def _headers(csrf: str, *, version: int | None = None) -> dict:
    headers = {**ORIGIN, "X-CSRF-Token": csrf}
    if version is not None:
        headers["If-Match"] = f'"{version}"'
    return headers


def _create(client, actor, phone: str = "13800138000", name: str = "客户 A"):
    return client.post(
        "/api/v1/contacts",
        json={
            "phone": phone,
            "default_region": "CN",
            "display_name": name,
            "source": "manual",
            "tags": ["lead", "vip"],
        },
        headers=_headers(actor["csrf"]),
    )


def test_contact_permissions_masking_and_normalization(client, contact_setup):
    client.cookies.clear()
    assert client.get("/api/v1/contacts").status_code == 401

    denied = contact_setup["switch"](contact_setup["actors"]["no_permission"])
    assert client.get("/api/v1/contacts").status_code == 403
    assert _create(client, denied).status_code == 403

    admin = contact_setup["switch"](contact_setup["actors"]["admin"])
    created = _create(client, admin)
    assert created.status_code == 201, created.text
    assert created.json()["data"]["phone"] == "+8613800138000"
    assert created.json()["data"]["phone_masked"].endswith("8000")
    assert created.json()["data"]["tags"] == ["lead", "vip"]

    replay = _create(client, admin, name="不会覆盖")
    assert replay.status_code == 200
    assert replay.json()["data"]["id"] == created.json()["data"]["id"]
    assert replay.json()["data"]["display_name"] == "客户 A"

    invalid = _create(client, admin, phone="not-a-phone")
    assert invalid.status_code == 400
    assert invalid.json()["error"]["code"] == "INVALID_REQUEST"

    masked = contact_setup["switch"](contact_setup["actors"]["masked"])
    listed = client.get("/api/v1/contacts?tag=vip", headers=ORIGIN)
    detail = client.get(
        f"/api/v1/contacts/{created.json()['data']['id']}",
        headers=ORIGIN,
    )
    assert listed.status_code == 200
    assert listed.json()["data"][0]["phone"].endswith("8000")
    assert "13800138000" not in detail.json()["data"]["phone"]
    assert masked["member_id"]


def test_contact_tenant_isolation_patch_and_cursor(client, contact_setup):
    admin = contact_setup["switch"](contact_setup["actors"]["admin"])
    created = _create(client, admin)
    for index in range(2):
        _create(client, admin, phone=f"1380013800{index + 1}", name=f"客户 {index}")

    first = client.get("/api/v1/contacts?limit=1", headers=ORIGIN)
    assert first.status_code == 200
    cursor = first.json()["page"]["next_cursor"]
    assert cursor
    second = client.get(
        f"/api/v1/contacts?limit=1&cursor={cursor}",
        headers=ORIGIN,
    )
    assert second.status_code == 200

    patched = client.patch(
        f"/api/v1/contacts/{created.json()['data']['id']}",
        json={"display_name": "客户 A2", "tags": ["customer"]},
        headers=_headers(admin["csrf"], version=1),
    )
    assert patched.status_code == 200
    assert patched.json()["data"]["version"] == 2

    other = contact_setup["switch"](contact_setup["actors"]["other"])
    hidden = client.get(
        f"/api/v1/contacts/{created.json()['data']['id']}",
        headers=ORIGIN,
    )
    assert hidden.status_code == 404
    assert other["member_id"]


def test_consent_history_latest_state_and_opt_out(client, contact_setup):
    admin = contact_setup["switch"](contact_setup["actors"]["admin"])
    contact_id = _create(client, admin).json()["data"]["id"]
    now = datetime.now(UTC).replace(tzinfo=None)

    grant = client.post(
        f"/api/v1/contacts/{contact_id}/consents",
        json={
            "channel": "whatsapp",
            "purpose": "marketing",
            "action": "grant",
            "source": "signed_form",
            "evidence_ref": "evidence-1",
            "policy_version": "policy-v1",
            "occurred_at": now.isoformat(),
        },
        headers=_headers(admin["csrf"]),
    )
    assert grant.status_code == 201, grant.text

    withdraw = client.post(
        f"/api/v1/contacts/{contact_id}/consents",
        json={
            "channel": "whatsapp",
            "purpose": "marketing",
            "action": "withdraw",
            "source": "member_request",
            "evidence_ref": "evidence-2",
            "policy_version": "policy-v1",
            "occurred_at": (now + timedelta(seconds=1)).isoformat(),
        },
        headers=_headers(admin["csrf"]),
    )
    assert withdraw.status_code == 201
    detail = client.get(
        f"/api/v1/contacts/{contact_id}",
        headers=ORIGIN,
    )
    # 写入口保持原语义：未来撤回落库即置位（保守，可能提前生效）。
    assert detail.json()["data"]["suppressed"] is True

    history = client.get(
        f"/api/v1/contacts/{contact_id}/consents",
        headers=ORIGIN,
    )
    assert [row["action"] for row in history.json()["data"]] == [
        "withdraw",
        "grant",
    ]

    late_grant = client.post(
        f"/api/v1/contacts/{contact_id}/consents",
        json={
            "channel": "whatsapp",
            "purpose": "marketing",
            "action": "grant",
            "source": "delayed_import",
            "evidence_ref": "evidence-older",
            "policy_version": "policy-v1",
            "occurred_at": now.isoformat(),
        },
        headers=_headers(admin["csrf"]),
    )
    assert late_grant.status_code == 201
    detail = client.get(
        f"/api/v1/contacts/{contact_id}",
        headers=ORIGIN,
    )
    # 未来撤回尚未生效，但共享抑制位按全部事件排序（保守置位）。
    assert detail.json()["data"]["suppressed"] is True

    future = client.post(
        f"/api/v1/contacts/{contact_id}/consents",
        json={
            "channel": "whatsapp",
            "purpose": "marketing",
            "action": "grant",
            "source": "bad",
            "evidence_ref": "future",
            "policy_version": "v1",
            "occurred_at": (now + timedelta(minutes=6)).isoformat(),
        },
        headers=_headers(admin["csrf"]),
    )
    assert future.status_code == 400

    opt_out = client.post(
        f"/api/v1/contacts/{contact_id}/opt-out",
        json={"channel": "whatsapp", "reason": "requested"},
        headers=_headers(admin["csrf"]),
    )
    assert opt_out.status_code == 204
    # opt_out 的 occurred_at 取服务器当前时间，已生效，抑制位此时才翻转。
    detail = client.get(
        f"/api/v1/contacts/{contact_id}",
        headers=ORIGIN,
    )
    assert detail.json()["data"]["suppressed"] is True


def test_concurrent_contact_creation_returns_the_same_contact(contact_setup, monkeypatch):
    tenant_id = contact_setup["tenant"]["id"]
    barrier = Barrier(2)
    thread_state = local()
    original_session = db.session

    def concurrent_session():
        session = original_session()

        def synchronize_first_lookup(execute_state):
            if execute_state.is_select and not getattr(thread_state, "looked_up", False):
                result = execute_state.invoke_statement()
                thread_state.looked_up = True
                barrier.wait(timeout=10)
                return result

        event.listen(session, "do_orm_execute", synchronize_first_lookup, retval=True)
        return session

    monkeypatch.setattr(db, "session", concurrent_session)

    def create(name):
        return service.create_contact(
            tenant_id, phone="13800138000", default_region="CN",
            display_name=name, source="manual", tags=[], full_phone=True,
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(create, ("first", "second")))

    assert results[0][0]["id"] == results[1][0]["id"]
    assert sorted(created for _, created in results) == [False, True]
    with original_session() as session:
        assert session.scalar(
            select(func.count()).select_from(Contact).where(Contact.tenant_id == tenant_id)
        ) == 1


def test_patch_contact_without_if_match_is_428(client, contact_setup):
    """PATCH /contacts/{id} 缺 If-Match → 428；带正确版本则不是 428。"""

    admin = contact_setup["switch"](contact_setup["actors"]["admin"])
    contact_id = _create(client, admin).json()["data"]["id"]
    path = f"/api/v1/contacts/{contact_id}"

    missing = client.patch(
        path,
        json={"display_name": "缺头改名"},
        headers=_headers(admin["csrf"]),
    )
    assert missing.status_code == 428, missing.text
    assert missing.json()["error"]["code"] == "PRECONDITION_REQUIRED"

    # 守卫顺序：空体校验在版本检查之前（contacts/api.py:149），
    # 所以「空 body + 缺 If-Match」必须是 400 INVALID_REQUEST，不能变成 428。
    empty_body = client.patch(path, json={}, headers=_headers(admin["csrf"]))
    assert empty_body.status_code == 400, empty_body.text
    assert empty_body.json()["error"]["code"] == "INVALID_REQUEST"

    with_version = client.patch(
        path,
        json={"display_name": "带头改名"},
        headers=_headers(admin["csrf"], version=1),
    )
    assert with_version.status_code != 428, with_version.text
    assert with_version.json()["data"]["display_name"] == "带头改名"


def test_patch_contact_stale_if_match_is_409(client, contact_setup):
    """PATCH /contacts/{id} 带过期 If-Match → 409 VERSION_CONFLICT。

    唯一来源是 contacts/service.py:261 的 `row.version != expected_version`；
    409 之后版本不能被推进，所以紧接着用当前版本改名的对照必须成功。
    """

    admin = contact_setup["switch"](contact_setup["actors"]["admin"])
    contact_id = _create(client, admin).json()["data"]["id"]
    path = f"/api/v1/contacts/{contact_id}"

    stale = client.patch(
        path,
        json={"display_name": "过期版本改名"},
        headers=_headers(admin["csrf"], version=99),
    )
    assert stale.status_code == 409, stale.text
    assert stale.json()["error"]["code"] == "VERSION_CONFLICT"

    current = client.patch(
        path,
        json={"display_name": "当前版本改名"},
        headers=_headers(admin["csrf"], version=1),
    )
    assert current.status_code == 200, current.text
    assert current.json()["data"]["display_name"] == "当前版本改名"


def test_create_contact_for_erased_number_is_409(client, contact_setup):
    """号码已进入擦除流程时再建联系人 → 409 STATE_CONFLICT。

    唯一来源是 contacts/service.py:216 的 `existing.erased_at is not None`；
    未擦除的同号码走的是 200 回放，所以对照片段必须仍是 200。
    """

    admin = contact_setup["switch"](contact_setup["actors"]["admin"])
    created = _create(client, admin)
    assert created.status_code == 201, created.text
    contact_id = created.json()["data"]["id"]

    with db.session() as session:
        row = session.get(Contact, (contact_setup["tenant"]["id"], contact_id))
        assert row is not None and row.erased_at is None
        row.erased_at = datetime.now(UTC).replace(tzinfo=None)
        session.commit()

    blocked = _create(client, admin)
    assert blocked.status_code == 409, blocked.text
    assert blocked.json()["error"]["code"] == "STATE_CONFLICT"


def test_patch_unknown_contact_is_404(client, contact_setup):
    """PATCH /contacts/{id} 未知 id → 404 RESOURCE_NOT_FOUND（contacts/service.py:444）。

    正向对照：同一路径换真实 id（If-Match 版本 1）必须 200，证明不是「一切都 404」。
    """

    admin = contact_setup["switch"](contact_setup["actors"]["admin"])
    unknown_id = str(uuid.uuid4())
    missing = client.patch(
        f"/api/v1/contacts/{unknown_id}",
        json={"display_name": "不存在的联系人"},
        headers=_headers(admin["csrf"], version=1),
    )
    assert missing.status_code == 404, missing.text
    assert missing.json()["error"]["code"] == "RESOURCE_NOT_FOUND"

    contact_id = _create(client, admin).json()["data"]["id"]
    present = client.patch(
        f"/api/v1/contacts/{contact_id}",
        json={"display_name": "存在"},
        headers=_headers(admin["csrf"], version=1),
    )
    assert present.status_code == 200, present.text


def test_consent_for_unknown_contact_is_404(client, contact_setup):
    """POST /contacts/{id}/consents 未知 id → 404（contacts/service.py:356 `_row`）。"""

    admin = contact_setup["switch"](contact_setup["actors"]["admin"])
    occurred_at = datetime.now(UTC).isoformat()
    body = {
        "channel": "whatsapp",
        "purpose": "marketing",
        "action": "grant",
        "source": "signed_form",
        "evidence_ref": "evidence-404",
        "policy_version": "policy-v1",
        "occurred_at": occurred_at,
    }
    unknown_id = str(uuid.uuid4())
    missing = client.post(
        f"/api/v1/contacts/{unknown_id}/consents",
        json=body,
        headers=_headers(admin["csrf"]),
    )
    assert missing.status_code == 404, missing.text
    assert missing.json()["error"]["code"] == "RESOURCE_NOT_FOUND"

    contact_id = _create(client, admin).json()["data"]["id"]
    accepted = client.post(
        f"/api/v1/contacts/{contact_id}/consents",
        json=body,
        headers=_headers(admin["csrf"]),
    )
    assert accepted.status_code == 201, accepted.text


def test_opt_out_unknown_contact_is_404(client, contact_setup):
    """POST /contacts/{id}/opt-out 未知 id → 404；真实 id → 204。"""

    admin = contact_setup["switch"](contact_setup["actors"]["admin"])
    unknown_id = str(uuid.uuid4())
    missing = client.post(
        f"/api/v1/contacts/{unknown_id}/opt-out",
        json={"channel": "whatsapp", "reason": "不存在"},
        headers=_headers(admin["csrf"]),
    )
    assert missing.status_code == 404, missing.text
    assert missing.json()["error"]["code"] == "RESOURCE_NOT_FOUND"

    contact_id = _create(client, admin).json()["data"]["id"]
    opted = client.post(
        f"/api/v1/contacts/{contact_id}/opt-out",
        json={"channel": "whatsapp", "reason": "requested"},
        headers=_headers(admin["csrf"]),
    )
    assert opted.status_code == 204, opted.text
