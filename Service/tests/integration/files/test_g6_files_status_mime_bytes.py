"""G6 下一批：files.status / files.detected_mime 必须字节精确。

两列的形态不同，所以断言也分开：

- `status` 是封闭 8 状态：raw 大写变体会被 `chk_files_status` 拒绝（mysql 3819），
  `FileView.status` 的 Literal 就不会再收到非法输入；拒绝后字节不变。
- `detected_mime` 值域开放（嗅探出的任意真实类型、导入用 csv/xls、隐私导出用
  json），所以只约束规范形：`'IMAGE/PNG'`、`' image/png'`、`'image/png '` 被
  `chk_files_detected_mime` 拒绝，但 `video/mp4`、`application/json`、`text/csv`
  与 NULL 仍然合法——防止有人把它当成封闭枚举再收紧一次。

FK 关闭只为免造父行；连接是池化的，关闭状态必须在同一连接的 finally 恢复。
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

STATUS_CONSTRAINT = "chk_files_status"
MIME_CONSTRAINT = "chk_files_detected_mime"

BAD_STATUS = {
    "upper": "UPPER(:v)",
    "leading_space": "CONCAT(' ', :v)",
    "trailing_space": "CONCAT(:v, ' ')",
    "mixed_case": "CONCAT(UPPER(SUBSTR(:v,1,1)), SUBSTR(:v,2))",
}
BAD_MIME = {
    "upper": "UPPER('image/png')",
    "leading_space": "CONCAT(' ', 'image/png')",
    "trailing_space": "CONCAT('image/png', ' ')",
    "mixed_case": "'Image/Png'",
}

_INSERT = (
    "INSERT INTO files (tenant_id,id,created_at,updated_at,version,purpose,"
    "storage_key,filename,declared_mime,detected_mime,size_bytes,status,sha256,"
    "upload_token_hash,upload_expires_at,created_by) VALUES "
    "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),:now,:now,1,"
    "'message_attachment',:storage,'photo.png','image/png',{mime},1024,{status},"
    ":sha,NULL,NULL,UNHEX(REPLACE(:member,'-','')))"
)


def _params(row: dict[str, Any]) -> dict[str, Any]:
    return {
        **row,
        "storage": f"tenants/{row['tenant']}/quarantine/{uuid.uuid4().hex}",
        "sha": uuid.uuid4().hex + uuid.uuid4().hex,
        "member": str(uuid.uuid4()),
    }


def _row() -> dict[str, Any]:
    return {
        "tenant": str(uuid.uuid4()),
        "id": str(uuid.uuid4()),
        "now": datetime.now(UTC).replace(tzinfo=None),
    }


def _exec(db_engine, statement: str, params: dict[str, Any]) -> None:
    with db_engine.begin() as conn:
        conn.exec_driver_sql("SET FOREIGN_KEY_CHECKS=0")
        try:
            conn.execute(text(statement), params)
        finally:
            conn.exec_driver_sql("SET FOREIGN_KEY_CHECKS=1")


def _stored(db_engine, column: str, row_id: str) -> str | None:
    with db_engine.connect() as conn:
        return conn.execute(
            text(
                f"SELECT HEX({column}) FROM files "
                "WHERE id = UNHEX(REPLACE(:id,'-',''))"
            ),
            {"id": row_id},
        ).scalar_one()


def _insert(
    db_engine,
    row: dict[str, Any],
    *,
    status: str = "'ready'",
    mime: str = "'image/png'",
) -> None:
    _exec(
        db_engine,
        _INSERT.format(status=status, mime=mime),
        _params(row),
    )


@pytest.mark.parametrize("name,expression", list(BAD_STATUS.items()))
def test_raw_insert_rejects_non_canonical_status(
    db_engine, clean_tables, name: str, expression: str
):
    row = _row()
    with pytest.raises(DBAPIError) as caught:
        _insert(db_engine, row, status=expression.replace(":v", "'ready'"))
    err = caught.value.orig
    assert err.args[0] == 3819, (name, err)
    assert STATUS_CONSTRAINT in str(err), (name, err)


@pytest.mark.parametrize("name,expression", list(BAD_MIME.items()))
def test_raw_insert_rejects_non_canonical_mime(
    db_engine, clean_tables, name: str, expression: str
):
    row = _row()
    with pytest.raises(DBAPIError) as caught:
        _insert(db_engine, row, mime=expression)
    err = caught.value.orig
    assert err.args[0] == 3819, (name, err)
    assert MIME_CONSTRAINT in str(err), (name, err)


def test_open_mime_domain_still_accepted(db_engine, clean_tables):
    """检测/导入/导出写入的真实类型不能被误收紧成 4 个可发送值。"""

    for literal in ("image/png", "video/mp4", "application/json", "text/csv"):
        row = _row()
        _insert(db_engine, row, mime=f"'{literal}'")
        assert _stored(db_engine, "detected_mime", row["id"]) == literal.encode().hex().upper()

    row = _row()
    _insert(db_engine, row, mime="NULL")
    assert _stored(db_engine, "detected_mime", row["id"]) is None


@pytest.mark.parametrize("value", ["ready", "scanning", "rejected", "deleted"])
def test_legal_status_values_still_accepted(db_engine, clean_tables, value: str):
    row = _row()
    _insert(db_engine, row, status=f"'{value}'")
    assert _stored(db_engine, "status", row["id"]) == value.encode().hex().upper()


def test_raw_update_rejects_upper_and_keeps_bytes(db_engine, clean_tables):
    row = _row()
    _insert(db_engine, row)

    for column, constraint, value in (
        ("status", STATUS_CONSTRAINT, "READY"),
        ("detected_mime", MIME_CONSTRAINT, "IMAGE/PNG"),
    ):
        with pytest.raises(DBAPIError) as caught:
            _exec(
                db_engine,
                f"UPDATE files SET {column} = :v "
                "WHERE id = UNHEX(REPLACE(:id,'-',''))",
                {"id": row["id"], "v": value},
            )
        err = caught.value.orig
        assert err.args[0] == 3819, (column, err)
        assert constraint in str(err), (column, err)

    assert _stored(db_engine, "status", row["id"]) == b"ready".hex().upper()
    assert _stored(db_engine, "detected_mime", row["id"]) == b"image/png".hex().upper()
