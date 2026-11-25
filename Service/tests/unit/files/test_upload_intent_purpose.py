"""T04-C T1：上传意图按用途分支的 MIME 闭集。"""

import pytest
from pydantic import ValidationError

from app.modules.files.schemas import (
    MESSAGE_ATTACHMENT_MIMES,
    UPLOAD_MIMES_BY_PURPOSE,
    UploadIntentRequest,
)


def _body(**overrides):
    body = {
        "filename": "IMG_0001.png",
        "mime": "image/png",
        "size_bytes": 1024,
        "purpose": "message_attachment",
    }
    body.update(overrides)
    return body


def test_upload_intent_accepts_message_attachment():
    request = UploadIntentRequest(**_body())
    assert request.purpose == "message_attachment"


def test_upload_intent_still_rejects_other_purposes():
    with pytest.raises(ValidationError):
        UploadIntentRequest(**_body(purpose="export"))


def test_message_attachment_mime_whitelist_is_closed():
    assert UPLOAD_MIMES_BY_PURPOSE["message_attachment"] == MESSAGE_ATTACHMENT_MIMES
    assert "image/jpeg" in MESSAGE_ATTACHMENT_MIMES
    assert "image/png" in MESSAGE_ATTACHMENT_MIMES
    assert "image/webp" in MESSAGE_ATTACHMENT_MIMES
    # 联系人导入的 CSV/XLSX 不因媒体用途被顺带放开。
    assert "text/csv" not in MESSAGE_ATTACHMENT_MIMES
    assert UPLOAD_MIMES_BY_PURPOSE["contact_import"] == frozenset(
        {
            "text/csv",
            "application/vnd.ms-excel",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        }
    )
