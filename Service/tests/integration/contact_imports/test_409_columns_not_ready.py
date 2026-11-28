"""409 负向：`GET /api/v1/contact-imports/files/{file_id}/columns` —— 文件尚未就绪。

补的是此前确认的缺口：该端点此前只有 200 / 401 / 403 / 404 用例，
HTTP 层没有任何 409 用例；`_ready_row` 的就绪门只被 service 层
`files/test_file_handoff.py` 覆盖，没有人钉住本端点的 HTTP 响应。

触发点（服务层，与 `POST /contact-imports` 共用同一道就绪门）：

    Service/app/modules/files/handoff.py:59-67
        if (
            row.status != "ready"
            or row.sha256 is None
            or row.detected_mime not in ALLOWED_UPLOAD_MIMES
        ):
            raise ServiceError("FILE_NOT_READY", "联系人文件尚未通过扫描", status_code=409)

先决条件都在 409 之前：M 会话、`files.read`、CSRF、租户作用域；
文件不存在或跨租户时先撞 404
（`test_file_import_api.py::test_file_import_permissions_csrf_and_tenant_boundary`）。
所以本文件只让「未就绪」这一个条件不成立，其余全合法。

写法约束：配一条正控（ready 文件 → 200 + 列名），证明 409 来自就绪门而不是身份 / 权限 / 路由。
"""

from tests.integration.contact_imports.conftest import ORIGIN

CSV = b"Phone,Name,Company\n13800138000,Alice,Acme\n"


def _columns(client, file_id: str):
    return client.get(
        f"/api/v1/contact-imports/files/{file_id}/columns",
        headers=ORIGIN,
    )


def test_file_columns_on_unready_file_is_409(
    client,
    import_setup,
    make_ready_contact_file,
):
    admin = import_setup["switch"]("admin")
    scanning_id = make_ready_contact_file(
        actor=admin,
        content=CSV,
        status="scanning",
    )

    response = _columns(client, scanning_id)

    assert response.status_code == 409, response.text
    payload = response.json()
    assert payload["error"]["code"] == "FILE_NOT_READY", payload
    assert payload["error"]["message"] == "联系人文件尚未通过扫描", payload
    assert "data" not in payload, payload


def test_file_columns_on_ready_file_is_200_positive_control(
    client,
    import_setup,
    make_ready_contact_file,
):
    admin = import_setup["switch"]("admin")
    file_id = make_ready_contact_file(actor=admin, content=CSV)

    response = _columns(client, file_id)

    assert response.status_code == 200, response.text
    assert response.json()["data"] == {
        "file_id": file_id,
        "columns": ["Phone", "Name", "Company"],
        "suggested_mapping": {
            "phone": "Phone",
            "display_name": "Name",
            "first_name": None,
            "last_name": None,
            "other": None,
            "custom": {},
        },
    }
