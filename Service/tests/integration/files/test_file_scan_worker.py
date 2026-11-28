"""F20.01-A `file_scan_worker` 出厂入口：pending 探测→租约领取→注入 scanner→落终态的胶水。

既有用例（`test_upload_complete_scan.py`）直接调用 service 的
`_claim_next_file_scan_job` + `process_file_scan_job`，worker 这 12 行胶水
（`has_pending_file_scan` 早退、`scanner` 注入、默认 ClamAV 选择、claim 元组透传）
从未被任何用例经过；本用例只补这一层，不重复验扫描逻辑。
"""

import hashlib
import uuid

from sqlalchemy import text

from app.modules.files.scanner import ScanResult
from app.workers import file_scan_worker
from tests.integration.files.conftest import ORIGIN

CSV_BODY = b"name,phone\nAlice,+8613800138000\n"


class RecordingScanner:
    """记录隔离区字节；engine 取独立值，证明 FileRecord 记的是注入件而非默认 ClamAV。"""

    def __init__(self) -> None:
        self.payloads: list[bytes] = []

    def scan(self, stream) -> ScanResult:
        self.payloads.append(stream.read())
        return ScanResult(status="clean", engine="recording")


def _headers(csrf: str, *, key: str | None = None) -> dict[str, str]:
    headers = {**ORIGIN, "X-CSRF-Token": csrf}
    if key is not None:
        headers["Idempotency-Key"] = key
    return headers


def _upload_and_complete(client, actor) -> tuple[str, str]:
    """走真实 API 造一个已 complete 的文件，返回 (file_id, 扫描 job_id)。"""

    created = client.post(
        "/api/v1/files/upload-intents",
        json={
            "filename": "contacts.csv",
            "mime": "text/csv",
            "size_bytes": len(CSV_BODY),
            "purpose": "contact_import",
        },
        headers=_headers(actor["csrf"], key=f"scan-worker-{uuid.uuid4()}"),
    )
    assert created.status_code == 201, created.text
    intent = created.json()["data"]
    uploaded = client.put(
        intent["upload_url"],
        content=CSV_BODY,
        headers=_headers(actor["csrf"]),
    )
    assert uploaded.status_code == 204, uploaded.text
    completed = client.post(
        f"/api/v1/files/{intent['file_id']}/complete",
        json={"sha256": hashlib.sha256(CSV_BODY).hexdigest()},
        headers=_headers(actor["csrf"]),
    )
    assert completed.status_code == 202, completed.text
    return intent["file_id"], completed.json()["data"]["id"]


def _rows(db_engine, file_id: str, job_id: str) -> tuple[dict, dict]:
    with db_engine.connect() as connection:
        file_row = dict(
            connection.execute(
                text(
                    "SELECT status,error_code,scan_engine,scan_checked_at "
                    "FROM files WHERE id=UNHEX(REPLACE(:id,'-',''))"
                ),
                {"id": file_id},
            )
            .mappings()
            .one()
        )
        job_row = dict(
            connection.execute(
                text(
                    "SELECT status,processed,succeeded,failed,attempt,"
                    "lease_generation,lease_until,error_code "
                    "FROM job_runs WHERE id=UNHEX(REPLACE(:id,'-',''))"
                ),
                {"id": job_id},
            )
            .mappings()
            .one()
        )
    return file_row, job_row


def test_run_once_claims_queued_scan_and_hands_quarantine_bytes_to_scanner(
    client, file_setup
):
    actor = file_setup["switch"]("admin")
    file_id, job_id = _upload_and_complete(client, actor)
    settings = client.app.state.settings
    scanner = RecordingScanner()

    assert file_scan_worker.run_once(settings=settings, scanner=scanner) is True

    # 胶水把隔离区真实字节交给注入的 scanner，而不是只把调用转给 service。
    assert scanner.payloads == [CSV_BODY]
    file_row, job_row = _rows(file_setup["db_engine"], file_id, job_id)
    assert (file_row["status"], file_row["error_code"]) == ("ready", None)
    assert file_row["scan_engine"] == "recording"
    assert file_row["scan_checked_at"] is not None
    assert (job_row["status"], job_row["processed"], job_row["succeeded"]) == (
        "succeeded",
        1,
        1,
    )
    assert job_row["failed"] == 0
    assert job_row["error_code"] is None
    assert job_row["lease_until"] is None

    # 队列排空后走 `has_pending_file_scan` 早退分支：同一入口第二次返回 False。
    assert file_scan_worker.run_once(settings=settings, scanner=scanner) is False
    assert scanner.payloads == [CSV_BODY]
