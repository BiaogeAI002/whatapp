"""Verify F21.03-B2 database, File and audit effects after browser acceptance."""

import argparse
import json
from pathlib import Path

from sqlalchemy import text

from app import db


def _scalar(connection, sql: str, **params):
    return connection.execute(text(sql), params).scalar_one()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", required=True)
    parser.add_argument("--result", required=True)
    args = parser.parse_args()
    seed = json.loads(Path(args.seed).read_text(encoding="utf-8"))
    result = json.loads(Path(args.result).read_text(encoding="utf-8"))
    request_id = result["request_id"]

    with db.session() as session:
        contact = session.execute(
            text(
                "SELECT phone_e164,display_name,tags,source,suppressed,erased_at "
                "FROM contacts WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:contact,'-',''))"
            ),
            {"tenant": seed["tenant_id"], "contact": seed["contact_id"]},
        ).one()
        assert contact.phone_e164 is None
        assert contact.display_name is None
        assert json.loads(contact.tags) == []
        assert contact.source == "privacy_erase"
        assert contact.suppressed == 1
        assert contact.erased_at is not None

        for table in (
            "contact_identities",
            "consent_events",
            "conversations",
            "messages",
            "keyword_hits",
        ):
            key = "contact_id" if table in {"contact_identities", "consent_events"} else "id"
            value = (
                seed["contact_id"]
                if key == "contact_id"
                else (
                    seed["conversation_id"]
                    if table == "conversations"
                    else seed["message_ids"][0]
                )
            )
            if table == "keyword_hits":
                count = _scalar(
                    session,
                    "SELECT COUNT(*) FROM keyword_hits "
                    "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                    "AND conversation_id=UNHEX(REPLACE(:value,'-',''))",
                    tenant=seed["tenant_id"],
                    value=seed["conversation_id"],
                )
            else:
                count = _scalar(
                    session,
                    f"SELECT COUNT(*) FROM {table} "
                    "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                    f"AND {key}=UNHEX(REPLACE(:value,'-',''))",
                    tenant=seed["tenant_id"],
                    value=value,
                )
            assert count == 0, table

        import_row = session.execute(
            text(
                "SELECT normalized_contact_ref,phone_ciphertext,display_name,variables "
                "FROM contact_import_rows "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND contact_id=UNHEX(REPLACE(:contact,'-',''))"
            ),
            {"tenant": seed["tenant_id"], "contact": seed["contact_id"]},
        ).one()
        assert tuple(import_row[:3]) == (None, None, None)
        assert json.loads(import_row.variables) == {}

        inbox = session.execute(
            text(
                "SELECT payload FROM connection_event_inbox "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"tenant": seed["tenant_id"], "id": seed["matching_inbox_id"]},
        ).scalar_one()
        assert json.loads(inbox) == {"redacted": "privacy_erase-v1"}
        keep_inbox = session.execute(
            text(
                "SELECT payload FROM connection_event_inbox "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"tenant": seed["tenant_id"], "id": seed["keep_inbox_id"]},
        ).scalar_one()
        assert "KEEP BODY" in keep_inbox

        reason = session.execute(
            text(
                "SELECT reason FROM privacy_requests "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND id=UNHEX(REPLACE(:id,'-',''))"
            ),
            {"tenant": seed["tenant_id"], "id": request_id},
        ).scalar_one()
        assert reason == "[redacted after privacy erase]"

        file_rows = {
            row.id: row.status
            for row in session.execute(
                text(
                    "SELECT HEX(id) AS id,status FROM files "
                    "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                    "AND id IN ("
                    "UNHEX(REPLACE(:source,'-','')),"
                    "UNHEX(REPLACE(:export,'-','')),"
                    "UNHEX(REPLACE(:keep,'-','')))"
                ),
                {
                    "tenant": seed["tenant_id"],
                    "source": seed["source_file_id"],
                    "export": seed["export_file_id"],
                    "keep": seed["keep_file_id"],
                },
            )
        }
        assert file_rows[seed["source_file_id"].replace("-", "").upper()] == "deleted"
        assert file_rows[seed["export_file_id"].replace("-", "").upper()] == "deleted"
        assert file_rows[seed["keep_file_id"].replace("-", "").upper()] == "ready"

        receipt = session.execute(
            text(
                "SELECT phase,files_total,files_deleted,evidence_sha256,completed_at "
                "FROM privacy_erase_receipts "
                "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                "AND request_id=UNHEX(REPLACE(:request,'-',''))"
            ),
            {"tenant": seed["tenant_id"], "request": request_id},
        ).one()
        assert receipt.phase == "succeeded"
        assert receipt.files_total == 2
        assert receipt.files_deleted == 2
        assert len(receipt.evidence_sha256) == 64
        assert receipt.completed_at is not None

        erase_audits = _scalar(
            session,
            "SELECT COUNT(*) FROM audit_logs "
            "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
            "AND resource_id=UNHEX(REPLACE(:request,'-','')) "
            "AND action='privacy_erase.complete' AND result='success'",
            tenant=seed["tenant_id"],
            request=request_id,
        )
        assert erase_audits == 1

    assert not Path(seed["source_file_path"]).exists()
    assert not Path(seed["export_file_path"]).exists()
    assert Path(seed["keep_file_path"]).exists()

    result.update(
        {
            "database_content_erased": True,
            "contact_tombstone_pii_free": True,
            "import_row_pii_scrubbed": True,
            "matching_inbox_redacted": True,
            "non_subject_inbox_retained": True,
            "request_reason_redacted": True,
            "files_deleted_on_disk": 2,
            "non_subject_file_retained": True,
            "receipt_phase": receipt.phase,
            "receipt_evidence_sha256": receipt.evidence_sha256,
            "erase_audit_count": erase_audits,
        }
    )
    Path(args.result).write_text(
        json.dumps(result, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "request_id": request_id,
                "receipt_sha256": receipt.evidence_sha256,
                "files_deleted": 2,
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
