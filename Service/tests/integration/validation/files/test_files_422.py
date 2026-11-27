"""422 负向覆盖：files 5 格 —— 请求参数校验失败（VALIDATION_FAILED）。

    GET    /files                 ?limit=101    query limit ge=1,le=100  api.py:272
    GET    /files/{id}            id 非 UUID    path id: UUID           api.py:378
    DELETE /files/{id}            id 非 UUID    path id: UUID           api.py:250
    POST   /files/{id}/complete   id 非 UUID    path id: UUID           api.py:201
    POST   /files/{id}/download-tickets  id 非 UUID  path id: UUID      api.py:109

五格的 422 在进入 handler 之前（`app/core/errors.py:122-136`）。mutation 三格带合法
body/CSRF，负向成立靠 path 校验先于 handler 里的 `_guard`（权限 → CSRF → 查库）。
正向对照换真实文件：读 200、删除 204、complete 与 download-tickets 落门后业务码。
"""

import hashlib

ORIGIN = {"Origin": "http://testserver"}


def _headers(csrf: str, **extra: str) -> dict:
    return {**ORIGIN, "X-CSRF-Token": csrf, **extra}


def _assert_validation(response, field: str) -> None:
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_FAILED"
    fields = [detail["field"] for detail in error["details"]]
    assert any(name == field or name.endswith(f".{field}") for name in fields), fields


def test_file_list_rejects_out_of_range_limit(client, file_setup):
    file_setup["switch"]("reader")

    denied = client.get("/api/v1/files", params={"limit": 101}, headers=ORIGIN)
    _assert_validation(denied, "limit")

    allowed = client.get("/api/v1/files", params={"limit": 1}, headers=ORIGIN)
    assert allowed.status_code == 200, allowed.text


def test_file_detail_rejects_malformed_id(client, file_setup, ready_file_factory):
    file_id = ready_file_factory()

    denied = client.get("/api/v1/files/not-a-uuid", headers=ORIGIN)
    _assert_validation(denied, "id")

    file_setup["switch"]("reader")
    allowed = client.get(f"/api/v1/files/{file_id}", headers=ORIGIN)
    assert allowed.status_code == 200, allowed.text


def test_file_delete_rejects_malformed_id(client, file_setup, ready_file_factory):
    file_id = ready_file_factory()

    denied = client.delete("/api/v1/files/not-a-uuid", headers=ORIGIN)
    _assert_validation(denied, "id")

    admin = file_setup["switch"]("admin")
    detail = client.get(f"/api/v1/files/{file_id}", headers=ORIGIN)
    assert detail.status_code == 200, detail.text
    version = detail.json()["data"]["version"]
    allowed = client.delete(
        f"/api/v1/files/{file_id}",
        headers=_headers(
            admin["csrf"],
            **{"If-Match": f'"{version}"', "Idempotency-Key": "files422-delete-0001"},
        ),
    )
    assert allowed.status_code == 202, allowed.text
    assert allowed.json()["data"]["kind"] == "file_delete"


def test_file_complete_rejects_malformed_id(
    client,
    file_setup,
    ready_file_factory,
):
    content = b"name,phone\nAlice,+8613800138000\n"
    ready_id = ready_file_factory(content=content)
    admin = file_setup["switch"]("admin")

    denied = client.post(
        "/api/v1/files/not-a-uuid/complete",
        json={"sha256": hashlib.sha256(content).hexdigest()},
        headers=_headers(admin["csrf"]),
    )
    _assert_validation(denied, "id")

    allowed = client.post(
        f"/api/v1/files/{ready_id}/complete",
        json={"sha256": hashlib.sha256(content).hexdigest()},
        headers=_headers(admin["csrf"]),
    )
    assert allowed.status_code == 409, allowed.text
    assert allowed.json()["error"]["code"] == "STATE_CONFLICT"


def test_file_download_ticket_rejects_malformed_id(
    client,
    file_setup,
    ready_file_factory,
):
    file_id = ready_file_factory()
    reader = file_setup["switch"]("admin")

    denied = client.post(
        "/api/v1/files/not-a-uuid/download-tickets",
        headers=_headers(reader["csrf"]),
    )
    _assert_validation(denied, "id")

    allowed = client.post(
        f"/api/v1/files/{file_id}/download-tickets",
        headers=_headers(reader["csrf"]),
    )
    assert allowed.status_code == 200, allowed.text
