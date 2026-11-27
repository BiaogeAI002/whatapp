"""422 负向覆盖：contact-imports 6 格 —— 请求参数校验失败（VALIDATION_FAILED）。

    POST  /contact-imports/manual               body 缺 rows    api.py:99
    GET   /contact-imports/files/{fid}/columns  fid 非 UUID     api.py:157
    GET   /contact-imports/{id}                 id 非 UUID      api.py:173
    GET   /contact-imports/{id}/rows            id 非 UUID      api.py:186
    PATCH /contact-imports/{id}/row-resolutions id 非 UUID      api.py:229
    POST  /contact-imports/{id}/confirm         id 非 UUID      api.py:272

六格的 422 都在进入 handler 之前（`app/core/errors.py:122-136`）。mutation 两格
带合法 body + 合法 If-Match/Idempotency-Key，负向成立完全靠 path 校验先于
handler 里的 `_guard`（权限 → CSRF → 版本检查）——所以这两格的「正向对照」
落在门后业务码（409）而不是成功码，用来证明非 422 的那一次确实进了 handler。
"""

import uuid

ORIGIN = {"Origin": "http://testserver"}
ZERO_HASH = "0" * 64

MANUAL_BODY = {
    "rows": [
        {
            "phone": "13900001234",
            "display_name": "客户 A",
            "variables": {"first_name": "A"},
        }
    ],
    "default_region": "CN",
}


def _headers(actor: dict, **extra: str) -> dict:
    return {**ORIGIN, "X-CSRF-Token": actor["csrf"], **extra}


def _assert_validation(response, field: str) -> None:
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_FAILED"
    fields = [detail["field"] for detail in error["details"]]
    assert any(name == field or name.endswith(f".{field}") for name in fields), fields


def _create_import(client, import_setup, *, key: str) -> dict:
    admin = import_setup["switch"]("admin")
    created = client.post(
        "/api/v1/contact-imports/manual",
        json=MANUAL_BODY,
        headers=_headers(admin, **{"Idempotency-Key": key}),
    )
    assert created.status_code == 202, created.text
    import_id = created.json()["data"]["resource"]["id"]
    detail = client.get(f"/api/v1/contact-imports/{import_id}", headers=ORIGIN)
    assert detail.status_code == 200, detail.text
    return detail.json()["data"]


def test_manual_import_rejects_missing_rows(client, import_setup):
    admin = import_setup["switch"]("admin")

    denied = client.post(
        "/api/v1/contact-imports/manual",
        json={"default_region": "CN"},
        headers=_headers(admin, **{"Idempotency-Key": "ci422-manual-denied-0001"}),
    )
    _assert_validation(denied, "rows")

    allowed = client.post(
        "/api/v1/contact-imports/manual",
        json=MANUAL_BODY,
        headers=_headers(admin, **{"Idempotency-Key": "ci422-manual-0001"}),
    )
    assert allowed.status_code == 202, allowed.text


def test_import_detail_rejects_malformed_id(client, import_setup):
    imported = _create_import(client, import_setup, key="ci422-detail-0001")

    denied = client.get("/api/v1/contact-imports/not-a-uuid", headers=ORIGIN)
    _assert_validation(denied, "id")

    allowed = client.get(f"/api/v1/contact-imports/{imported['id']}", headers=ORIGIN)
    assert allowed.status_code == 200, allowed.text


def test_import_rows_rejects_malformed_id(client, import_setup):
    imported = _create_import(client, import_setup, key="ci422-rows-00001")

    denied = client.get("/api/v1/contact-imports/not-a-uuid/rows", headers=ORIGIN)
    _assert_validation(denied, "id")

    allowed = client.get(f"/api/v1/contact-imports/{imported['id']}/rows", headers=ORIGIN)
    assert allowed.status_code == 200, allowed.text


def test_import_file_columns_rejects_malformed_id(
    client,
    import_setup,
    make_ready_contact_file,
):
    admin = import_setup["switch"]("admin")

    denied = client.get("/api/v1/contact-imports/files/not-a-uuid/columns", headers=ORIGIN)
    _assert_validation(denied, "file_id")

    file_id = make_ready_contact_file(
        actor=admin,
        content=b"phone,name\n+8613800138000,Alice\n",
    )
    allowed = client.get(f"/api/v1/contact-imports/files/{file_id}/columns", headers=ORIGIN)
    assert allowed.status_code == 200, allowed.text


def test_row_resolutions_rejects_malformed_id(client, import_setup):
    imported = _create_import(client, import_setup, key="ci422-resolve-0001")
    admin = import_setup["switch"]("admin")
    body = {
        "choices": [
            {
                "normalized_contact_ref": ZERO_HASH,
                "row_id": str(uuid.uuid4()),
            }
        ]
    }

    denied = client.patch(
        "/api/v1/contact-imports/not-a-uuid/row-resolutions",
        json=body,
        headers=_headers(
            admin,
            **{"If-Match": f'"{imported["version"]}"', "Idempotency-Key": "ci422-resolve-0001"},
        ),
    )
    _assert_validation(denied, "id")

    allowed = client.patch(
        f"/api/v1/contact-imports/{imported['id']}/row-resolutions",
        json=body,
        headers=_headers(admin, **{"If-Match": f'"{imported["version"]}"'}),
    )
    assert allowed.status_code == 409, allowed.text
    assert allowed.json()["error"]["code"] == "STATE_CONFLICT"


def test_import_confirm_rejects_malformed_id(client, import_setup):
    imported = _create_import(client, import_setup, key="ci422-confirm-0001")
    admin = import_setup["switch"]("admin")
    body = {"source_hash": ZERO_HASH, "config_hash": ZERO_HASH}

    denied = client.post(
        "/api/v1/contact-imports/not-a-uuid/confirm",
        json=body,
        headers=_headers(
            admin,
            **{"If-Match": f'"{imported["version"]}"', "Idempotency-Key": "ci422-confirm-0001"},
        ),
    )
    _assert_validation(denied, "id")

    allowed = client.post(
        f"/api/v1/contact-imports/{imported['id']}/confirm",
        json=body,
        headers=_headers(
            admin,
            **{"If-Match": f'"{imported["version"]}"', "Idempotency-Key": "ci422-confirm-0002"},
        ),
    )
    assert allowed.status_code == 409, allowed.text
    assert allowed.json()["error"]["code"] == "STATE_CONFLICT"
