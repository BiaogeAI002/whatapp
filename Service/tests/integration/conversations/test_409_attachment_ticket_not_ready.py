"""409 负向：`POST /api/v1/messages/{id}/attachment-tickets` —— 附件尚未就绪。

触发点（服务层，唯一 409 出处）：

    Service/app/modules/files/downloads.py:311-320
        if (
            message.kind != "media"
            or attachment.status != "ready"
            or attachment.file_id is None
        ):
            raise ServiceError("DOWNLOAD_FILE_NOT_READY", "消息附件尚未就绪", status_code=409)

消息或附件不存在时先撞 404（`:305-310`），权限不满足时在 409 之后是 403（`:330-339`）；
所以本文件只让「未就绪」这一项不成立，其余保持合法。

写法约束：每格配一条正控（ready 附件 → 200 + `cache-control: no-store`），
证明 409 来自就绪门而不是身份/权限/路由。

实测得到的两条约束事实（决定这两格只能这么构造）：
* `chk_message_attachments_status` 只接受
  pending_fetch/fetching/retrying/scanning/ready/rejected/failed，
  没有 `pending` —— 把状态写成 `'pending'` 会先撞 CHECK（3819），不是产品 409；
* `chk_message_attachments_file_shape`：status ∈ (ready, rejected) 时 file_id 必须非空
  ⇒ 服务层那个 `attachment.file_id is None` 分支**在 ready 行上不可达**，本文件不为它造用例。
"""

from sqlalchemy import text

from tests.integration.files.conftest import ORIGIN


def _issue(client, setup: dict):
    return client.post(
        f"/api/v1/messages/{setup['message_id']}/attachment-tickets",
        headers={**ORIGIN, "X-CSRF-Token": setup["csrf"]},
    )


def test_attachment_ticket_for_pending_attachment_is_409(
    client,
    inbound_media_ready,
    db_engine,
):
    setup = inbound_media_ready
    with db_engine.begin() as database:
        database.execute(
            text(
                "UPDATE message_attachments SET status = 'pending_fetch' "
                "WHERE message_id = UNHEX(REPLACE(:message_id, '-', ''))"
            ),
            {"message_id": setup["message_id"]},
        )

    response = _issue(client, setup)

    assert response.status_code == 409, response.text
    payload = response.json()
    assert payload["error"]["code"] == "DOWNLOAD_FILE_NOT_READY", payload
    assert payload["error"]["message"] == "消息附件尚未就绪", payload
    assert payload["error"]["details"] is None, payload
    assert "data" not in payload, payload


def test_attachment_ticket_on_non_media_message_is_409(
    client,
    inbound_media_ready,
    db_engine,
):
    setup = inbound_media_ready
    with db_engine.begin() as database:
        database.execute(
            text(
                "UPDATE messages SET kind = 'text' "
                "WHERE id = UNHEX(REPLACE(:message_id, '-', ''))"
            ),
            {"message_id": setup["message_id"]},
        )

    response = _issue(client, setup)

    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "DOWNLOAD_FILE_NOT_READY"


def test_attachment_ticket_without_file_id_is_409(
    client,
    inbound_media_ready,
    db_engine,
):
    """唯一能单独证 `downloads.py:311-315` 第一道门的形态。

    `file_id IS NULL` 且 status 非 ready 时：
      * 第一道门（:311）→ 409 `DOWNLOAD_FILE_NOT_READY`；
      * 若第一道门被去掉，会落到 `resolve_private_file_download_policy` 的文件查找，
        在没有 file_id 时先撞 404「文件不存在」——即断言对那道门敏感。
    其余两格（ready 附件改状态/改消息 kind）都由策略层第二道门兜住，同一 code/message，
    所以它们不构成对第一道门的证明；这一点在 RED 复刻里实测过。
    """
    setup = inbound_media_ready
    with db_engine.begin() as database:
        database.execute(
            text(
                "UPDATE message_attachments SET status = 'pending_fetch', file_id = NULL "
                "WHERE message_id = UNHEX(REPLACE(:message_id, '-', ''))"
            ),
            {"message_id": setup["message_id"]},
        )

    response = _issue(client, setup)

    assert response.status_code == 409, response.text
    payload = response.json()
    assert payload["error"]["code"] == "DOWNLOAD_FILE_NOT_READY", payload
    assert payload["error"]["message"] == "消息附件尚未就绪", payload


def test_attachment_ticket_on_ready_attachment_is_200_positive_control(
    client,
    inbound_media_ready,
):
    setup = inbound_media_ready

    response = _issue(client, setup)

    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    assert response.json()["data"]["ticket_url"].startswith("/api/v1/file-downloads/")
