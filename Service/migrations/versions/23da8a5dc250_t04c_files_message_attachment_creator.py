"""t04c files message_attachment creator

Revision ID: 23da8a5dc250
Revises: 0a863d6da2fb
Create Date: 2026-11-25 13:37:31.582685

出站媒体复用上传三件套，所以 `files` 的两条 CHECK 必须放宽到允许
`purpose='message_attachment' AND created_by=<member>`；入站仍允许
`created_by IS NULL`。MySQL 不支持原地修改 CHECK，只能 drop + recreate。
`chk_files_purpose` 与 `fk_files_created_by` 不动。

已知限制：若已存在 `created_by` 非空的 `message_attachment` 行，`downgrade` 会在加回
旧 CHECK 时失败（数据不可逆），这是设计取舍不是 bug。
"""
from alembic import op

revision: str = '23da8a5dc250'
down_revision: str | None = '0a863d6da2fb'
branch_labels = None
depends_on = None

_OLD_CREATOR = (
    "(purpose IN ('contact_import','export') AND created_by IS NOT NULL) "
    "OR (purpose='message_attachment' AND created_by IS NULL)"
)
_NEW_CREATOR = (
    "(purpose IN ('contact_import','export') AND created_by IS NOT NULL) "
    "OR (purpose='message_attachment')"
)

_OLD_TERMINAL = (
    "(status='pending_upload' AND purpose='contact_import' "
    "AND sha256 IS NULL AND upload_token_hash IS NOT NULL "
    "AND upload_expires_at IS NOT NULL AND created_by IS NOT NULL) OR "
    "(status<>'pending_upload' AND sha256 IS NOT NULL "
    "AND upload_token_hash IS NULL AND created_by IS NOT NULL AND "
    "((purpose='contact_import' AND upload_expires_at IS NOT NULL) "
    "OR (purpose='export' AND upload_expires_at IS NULL))) OR "
    "(status<>'pending_upload' AND purpose='message_attachment' "
    "AND sha256 IS NOT NULL AND upload_token_hash IS NULL "
    "AND upload_expires_at IS NULL AND created_by IS NULL)"
)
_NEW_TERMINAL = (
    "(status='pending_upload' "
    "AND purpose IN ('contact_import','message_attachment') "
    "AND sha256 IS NULL AND upload_token_hash IS NOT NULL "
    "AND upload_expires_at IS NOT NULL AND created_by IS NOT NULL) OR "
    "(status<>'pending_upload' AND sha256 IS NOT NULL "
    "AND upload_token_hash IS NULL AND created_by IS NOT NULL AND "
    "((purpose='contact_import' AND upload_expires_at IS NOT NULL) "
    "OR (purpose='export' AND upload_expires_at IS NULL))) OR "
    "(status<>'pending_upload' AND purpose='message_attachment' "
    "AND sha256 IS NOT NULL AND upload_token_hash IS NULL)"
)

_CHECKS = (
    ("chk_files_creator_shape", _OLD_CREATOR, _NEW_CREATOR),
    ("chk_files_upload_terminal_shape", _OLD_TERMINAL, _NEW_TERMINAL),
)


def _replace_checks(pair_index: int) -> None:
    for name, old, new in _CHECKS:
        target = old if pair_index == 0 else new
        op.execute(f"ALTER TABLE files DROP CHECK {name}")
        op.execute(f"ALTER TABLE files ADD CONSTRAINT {name} CHECK ({target})")


def upgrade() -> None:
    _replace_checks(1)


def downgrade() -> None:
    _replace_checks(0)
