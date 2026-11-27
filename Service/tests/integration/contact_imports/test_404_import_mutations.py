"""404 资源不存在：contact-imports 两格（v8 口径）。

    PATCH /api/v1/contact-imports/{id}/row-resolutions   → `contact_imports/service.py:1132-1133`
    POST  /api/v1/contact-imports/{id}/confirm           → `contact_imports/service.py:1316-1317`

两处都是「取行 `None` → 404 `_NOT_FOUND`（联系人导入不存在）」，且都在
`_guard(mutation=True)`（401 → `contacts.import` 403 → CSRF）与 `If-Match`
（缺头 428）/ 请求体校验之后；因此负向请求带合法会话、CSRF、`If-Match: "1"`
与合法 body，只让 id 不存在。

正证：先用 `POST /contact-imports/manual` 建一份真实导入（202，`resource.id` 可取），
再用同一 path、同一 body、`If-Match: "1"` 请求 → 越过 404 落到 409
（导入尚在 `validating`，未到 ready）——证明 404 来自 id，不是权限/版本/形状。
"""

import uuid

ORIGIN = {"Origin": "http://testserver"}


def _headers(actor: dict, *, version: int | None = None, key: str | None = None) -> dict:
    value = {**ORIGIN, "X-CSRF-Token": actor["csrf"]}
    if version is not None:
        value["If-Match"] = f'"{version}"'
    if key is not None:
        value["Idempotency-Key"] = key
    return value


def _resolution_body() -> dict:
    return {
        "choices": [
            {
                "normalized_contact_ref": "a" * 64,
                "row_id": str(uuid.uuid4()),
            }
        ]
    }


def _confirm_body() -> dict:
    return {"source_hash": "a" * 64, "config_hash": "b" * 64}


def _create_manual_import(client, actor: dict) -> str:
    created = client.post(
        "/api/v1/contact-imports/manual",
        json={"rows": [{"phone": "+8613800138000"}]},
        headers=_headers(actor, key=f"nf-import-{uuid.uuid4().hex[:12]}"),
    )
    assert created.status_code == 202, created.text
    return created.json()["data"]["resource"]["id"]


def test_resolve_absent_contact_import_is_404(client, import_setup):
    actor = import_setup["switch"]("reader")
    absent_id = str(uuid.uuid4())

    missing = client.patch(
        f"/api/v1/contact-imports/{absent_id}/row-resolutions",
        json=_resolution_body(),
        headers=_headers(actor, version=1),
    )
    assert missing.status_code == 404, missing.text
    payload = missing.json()
    assert payload["error"]["code"] == "RESOURCE_NOT_FOUND", payload
    assert payload["error"]["message"] == "联系人导入不存在", payload
    assert "data" not in payload, payload
    assert payload["error"]["details"] is None, payload

    # 正证：真实导入（validating）越过 404，落到状态冲突 409。
    real_id = _create_manual_import(client, actor)
    found = client.patch(
        f"/api/v1/contact-imports/{real_id}/row-resolutions",
        json=_resolution_body(),
        headers=_headers(actor, version=1),
    )
    assert found.status_code == 409, found.text
    assert found.json()["error"]["code"] == "STATE_CONFLICT", found.text


def test_confirm_absent_contact_import_is_404(client, import_setup):
    actor = import_setup["switch"]("reader")
    absent_id = str(uuid.uuid4())

    missing = client.post(
        f"/api/v1/contact-imports/{absent_id}/confirm",
        json=_confirm_body(),
        headers=_headers(
            actor, version=1, key=f"nf-confirm-{uuid.uuid4().hex[:12]}"
        ),
    )
    assert missing.status_code == 404, missing.text
    payload = missing.json()
    assert payload["error"]["code"] == "RESOURCE_NOT_FOUND", payload
    assert payload["error"]["message"] == "联系人导入不存在", payload
    assert "data" not in payload, payload
    assert payload["error"]["details"] is None, payload

    # 正证：真实导入越过 404，落到「导入尚未准备确认」的 409。
    real_id = _create_manual_import(client, actor)
    found = client.post(
        f"/api/v1/contact-imports/{real_id}/confirm",
        json=_confirm_body(),
        headers=_headers(
            actor, version=1, key=f"nf-confirm-real-{uuid.uuid4().hex[:12]}"
        ),
    )
    assert found.status_code == 409, found.text
    assert found.json()["error"]["code"] == "STATE_CONFLICT", found.text
