"""T04-C T1：`files` 两条 CHECK 必须允许出站媒体由上传成员创建。"""

from sqlalchemy import CheckConstraint

from app.modules.files.models import FileRecord


def _check_sql(name: str) -> str:
    checks = [
        constraint
        for constraint in FileRecord.__table__.constraints
        if isinstance(constraint, CheckConstraint) and constraint.name == name
    ]
    assert len(checks) == 1, checks
    return " ".join(str(checks[0].sqltext).split())


def test_message_attachment_creator_shape_allows_member():
    sql = _check_sql("chk_files_creator_shape")
    # 入站仍允许 created_by NULL（服务端拉取），但不再强制为 NULL——出站由 M 上传。
    assert "purpose='message_attachment' AND created_by IS NULL" not in sql
    assert "OR (purpose='message_attachment')" in sql
    # 联系人导入和导出仍必须是成员创建。
    assert "(purpose IN ('contact_import','export') AND created_by IS NOT NULL)" in sql


def test_pending_upload_terminal_shape_covers_message_attachment():
    sql = _check_sql("chk_files_upload_terminal_shape")
    # 上传三件套第一步就是 pending_upload，媒体用途必须被放行。
    assert (
        "status='pending_upload' AND purpose IN ('contact_import','message_attachment')"
        in sql
    )
    # 媒体终态不再要求 created_by IS NULL。
    assert "AND upload_expires_at IS NULL AND created_by IS NULL" not in sql
    # 联系人导入/导出的既有形状逐字保留。
    assert "(purpose='contact_import' AND upload_expires_at IS NOT NULL)" in sql
    assert "(purpose='export' AND upload_expires_at IS NULL)" in sql
