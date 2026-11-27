"""F05 文件直传 —— 404 一格：未知 token 的 PUT /file-uploads/{token}。

出口层级（L2 资源取行）：
  * `service.store_upload` 按 `(tenant_id, created_by, upload_token_hash, status=pending_upload)`
    取上传记录，取不到 → 404 `UPLOAD_TOKEN_INVALID`「上传凭据无效或已使用」
    （`app/modules/files/service.py:53/586`）。

门清单（§7.4，逐门说明是被绕开还是被前置返回挡住）：
  1. `dependencies=[Depends(M_SESSION)]` → 401；本用例带完整会话。
  2. `_guard(request, "files.write", mutation=True)` → 缺权限 403 + Origin/CSRF 校验；
     actor 持 `FILE_PERMISSIONS`（含 files.write），带对 Origin 与 X-CSRF-Token。
  3. 422 参数门：`token` 是纯 `str` 路径参数（不校验类型），body 用 `content=` 传原始字节，
     所以不存在形状门抢在 404 之前。
  取行之后还有过期/状态门（409/410 一类），只对「取得到行」的 token 生效，
  未知 token 必然先落 404。

正向对照：先用同一 actor 申请上传意图（`POST /files/upload-intents`，201），
再拿它给的 `upload_url` 原样 PUT 一段字节 → 204，证明 404 来自 token 取行而不是别的门。
"""

import uuid

_ORIGIN = {"Origin": "http://testserver"}
_CODE = "UPLOAD_TOKEN_INVALID"
_MESSAGE = "上传凭据无效或已使用"


def _headers(csrf: str, *, key: str | None = None) -> dict:
    value = {**_ORIGIN, "X-CSRF-Token": csrf}
    if key is not None:
        value["Idempotency-Key"] = key
    return value


def test_upload_with_unknown_token_returns_not_found(client, file_setup):
    actor = file_setup["switch"]("admin")

    response = client.put(
        f"/api/v1/file-uploads/{uuid.uuid4().hex}",
        content=b"unknown-token-payload",
        headers=_headers(actor["csrf"]),
    )
    assert response.status_code == 404, response.text
    payload = response.json()
    assert payload["error"]["code"] == _CODE, payload
    assert payload["error"]["message"] == _MESSAGE, payload
    assert payload["error"]["details"] is None, payload

    # 正向对照：申请真实上传意图，再按它给的 upload_url PUT → 204。
    intent = client.post(
        "/api/v1/files/upload-intents",
        json={
            "filename": "404-upload.pdf",
            "mime": "application/pdf",
            "size_bytes": 5,
            "purpose": "message_attachment",
        },
        headers=_headers(actor["csrf"], key="file-404-upload-123456"),
    )
    assert intent.status_code == 201, intent.text
    upload_url = intent.json()["data"]["upload_url"]
    assert upload_url.startswith("/api/v1/file-uploads/"), intent.text

    allowed = client.put(upload_url, content=b"%PDF-", headers=_headers(actor["csrf"]))
    assert allowed.status_code == 204, allowed.text
