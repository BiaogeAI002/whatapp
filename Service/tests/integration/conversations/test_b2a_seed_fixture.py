"""B2-a seed 字节层验证：seed 产出「可下载的 PDF 附件消息」，前端走 iframe 分支。

只验证 seed 产出的数据形状（Message/MessageAttachment/FileRecord 三行 + 真实 PDF
字节 + downloadable 判定），不渲染 PDF 内容（内容层见 not_run 清册 B10）。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.modules.conversations.models import Message, MessageAttachment
from app.modules.files.models import FileRecord
from app.modules.files.storage import LocalPrivateStorage

SEED_SCRIPT = (
    Path(__file__).resolve().parents[4]
    / "vue"
    / "admin"
    / "media-picker-harness"
    / "seed_media_picker.py"
)
PDF_EXTERNAL_ID = "wamid.b2a-seed-pdf"


def test_seed_produces_downloadable_pdf_attachment(db_engine):
    settings = Settings()
    storage = LocalPrivateStorage(settings.files_private_dir)
    database_url = os.environ["DATABASE_URL"]

    service_dir = str(Path(__file__).resolve().parents[3])  # Service/
    env = {
        **os.environ,
        "DATABASE_URL": database_url,
        "PYTHONPATH": service_dir,
    }
    run = subprocess.run(
        [sys.executable, str(SEED_SCRIPT)],
        env=env,
        cwd=service_dir,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert run.returncode == 0, f"seed failed: {run.stderr}"
    seed_out = json.loads(run.stdout.strip().splitlines()[-1])
    assert seed_out["pdf_message_id"]

    # Query by the seeded external id across the seeded tenant.
    with Session(db_engine) as session:
        message = session.execute(
            select(Message).where(
                Message.external_message_id == PDF_EXTERNAL_ID
            )
        ).scalar_one()
        attachment = session.execute(
            select(MessageAttachment).where(
                MessageAttachment.tenant_id == message.tenant_id,
                MessageAttachment.message_id == message.id,
            )
        ).scalar_one()
        file_row = session.get(
            FileRecord, (message.tenant_id, attachment.file_id)
        )
        assert file_row is not None

        # 三行齐全且字段正确。
        assert message.kind == "media"
        assert message.direction == "inbound"
        assert attachment.media_type == "document"
        assert attachment.status == "ready"
        assert file_row.status == "ready"
        mime = file_row.detected_mime or file_row.declared_mime
        assert mime == "application/pdf"
        # downloadable 判定（status=ready 且 file=ready），前端据此走 iframe 分支。
        assert attachment.status == "ready" and file_row.status == "ready"

    # 真实字节写入 storage，可读回。
    with storage.open_quarantine(seed_out["pdf_storage_key"]) as stream:
        assert stream.read().startswith(b"%PDF-1.4")
