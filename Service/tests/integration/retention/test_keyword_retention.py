"""DEC05 keyword hit, rule-version, and scan retention."""

import json
import uuid
from datetime import datetime, timedelta

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.connections.models import BusinessConnection, ProviderConfig
from app.modules.conversations.models import Contact, Conversation, Message


def _rid() -> str:
    return str(uuid.uuid4())


def _exists(db_engine, table: str, tenant_id: str, row_id: str) -> bool:
    with db_engine.connect() as connection:
        return bool(
            connection.execute(
                text(
                    f"SELECT COUNT(*) FROM {table} "
                    "WHERE tenant_id=UNHEX(REPLACE(:tenant,'-','')) "
                    "AND id=UNHEX(REPLACE(:id,'-',''))"
                ),
                {"tenant": tenant_id, "id": row_id},
            ).scalar_one()
        )


def test_keyword_cleanup_preserves_current_and_referenced_versions(
    db_engine,
    make_tenant,
    make_user,
    make_membership,
):
    from app.modules.retention.keywords import purge_keyword_retention

    now = datetime(2026, 10, 25, 12, 0, 0)
    hit_cutoff = now - timedelta(days=90)
    version_cutoff = now - timedelta(days=365)
    before_hit_cutoff = hit_cutoff - timedelta(microseconds=1)
    before_version_cutoff = version_cutoff - timedelta(microseconds=1)
    tenant = make_tenant()
    user = make_user()
    member = make_membership(
        tenant_id=tenant["id"],
        user_id=user["id"],
        status="active",
    )

    with Session(db_engine) as session:
        provider = ProviderConfig(
            tenant_id=tenant["id"],
            provider="evolution",
            name="Retention provider",
            secret_ref=None,
            capabilities={"messaging": "unverified"},
            enabled=True,
        )
        session.add(provider)
        session.flush()
        connection = BusinessConnection(
            tenant_id=tenant["id"],
            provider_config_id=provider.id,
            provider="evolution",
            external_business_id=f"retention-{uuid.uuid4().hex[:10]}",
            name="Retention connection",
            status="active",
            authorized_at=now,
            last_checked_at=now,
        )
        contact = Contact(
            tenant_id=tenant["id"],
            phone_e164=f"+86139{uuid.uuid4().int % 10**8:08d}",
            display_name="Retention Contact",
            source="provider",
            suppressed=False,
        )
        session.add_all((connection, contact))
        session.flush()
        conversation = Conversation(
            tenant_id=tenant["id"],
            connection_id=connection.id,
            contact_id=contact.id,
            external_chat_id=f"retention-{uuid.uuid4().hex[:8]}@s.whatsapp.net",
            last_message_at=now,
            last_inbound_at=now,
            last_message_seq=1,
            archived=False,
            starred=False,
        )
        session.add(conversation)
        session.flush()
        message = Message(
            tenant_id=tenant["id"],
            conversation_id=conversation.id,
            connection_id=connection.id,
            seq=1,
            direction="inbound",
            kind="text",
            body="retention",
            external_message_id=f"retention-{uuid.uuid4().hex}",
            occurred_at=now,
        )
        session.add(message)
        session.commit()
        conversation_id = conversation.id
        message_id = message.id

    rule_id = _rid()
    versions = {version: _rid() for version in range(1, 6)}
    old_hit = _rid()
    recent_hit = _rid()
    scan_ids = {
        "old_terminal": (_rid(), _rid()),
        "cutoff_terminal": (_rid(), _rid()),
        "running": (_rid(), _rid()),
        "recent_terminal": (_rid(), _rid()),
    }

    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO keyword_rules "
                "(tenant_id,id,created_at,updated_at,version,phrase,mode,enabled,"
                "rule_version,created_by) VALUES "
                "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:rule,'-','')),"
                ":created,:created,1,'retention','contains',1,4,"
                "UNHEX(REPLACE(:member,'-','')))"
            ),
            {
                "tenant": tenant["id"],
                "rule": rule_id,
                "created": before_version_cutoff,
                "member": member["id"],
            },
        )
        for version, version_id in versions.items():
            created_at = now if version == 5 else before_version_cutoff
            connection.execute(
                text(
                    "INSERT INTO keyword_rule_versions "
                    "(tenant_id,id,created_at,updated_at,version,rule_id,rule_version,"
                    "phrase,mode,created_by) VALUES "
                    "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),"
                    ":created,:created,1,UNHEX(REPLACE(:rule,'-','')),:rule_version,"
                    "'retention','contains',UNHEX(REPLACE(:member,'-','')))"
                ),
                {
                    "tenant": tenant["id"],
                    "id": version_id,
                    "created": created_at,
                    "rule": rule_id,
                    "rule_version": version,
                    "member": member["id"],
                },
            )

        for row_id, rule_version, hit_seq, matched_at in (
            (old_hit, 2, 1, before_hit_cutoff),
            (recent_hit, 3, 2, now),
        ):
            connection.execute(
                text(
                    "INSERT INTO keyword_hits "
                    "(tenant_id,id,created_at,updated_at,version,rule_id,rule_version,"
                    "message_id,conversation_id,hit_seq,matched_at) VALUES "
                    "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:id,'-','')),"
                    ":matched,:matched,1,UNHEX(REPLACE(:rule,'-','')),:rule_version,"
                    "UNHEX(REPLACE(:message,'-','')),UNHEX(REPLACE(:conversation,'-','')),"
                    ":hit_seq,:matched)"
                ),
                {
                    "tenant": tenant["id"],
                    "id": row_id,
                    "matched": matched_at,
                    "rule": rule_id,
                    "rule_version": rule_version,
                    "message": message_id,
                    "conversation": conversation_id,
                    "hit_seq": hit_seq,
                },
            )

        scan_times = {
            "old_terminal": (before_hit_cutoff, "succeeded"),
            "cutoff_terminal": (hit_cutoff, "succeeded"),
            "running": (before_hit_cutoff, "running"),
            "recent_terminal": (now, "failed"),
        }
        for name, (job_id, scan_id) in scan_ids.items():
            updated_at, status = scan_times[name]
            connection.execute(
                text(
                    "INSERT INTO job_runs "
                    "(tenant_id,id,created_at,updated_at,version,kind,resource_type,"
                    "resource_id,initiator_type,initiator_id,expected_resource_version,"
                    "result_resource_type,result_resource_id,processed,succeeded,failed,"
                    "status,attempt,lease_until,lease_generation,next_retry_at,error_code) "
                    "VALUES (UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:job,'-','')),"
                    ":created,:updated,1,'keyword_scan','keyword_scan',"
                    "UNHEX(REPLACE(:resource,'-','')),'member',"
                    "UNHEX(REPLACE(:member,'-','')),1,NULL,NULL,1,"
                    "IF(:status='succeeded',1,0),IF(:status='failed',1,0),:status,1,"
                    "NULL,1,NULL,NULL)"
                ),
                {
                    "tenant": tenant["id"],
                    "job": job_id,
                    "created": updated_at,
                    "updated": updated_at,
                    "resource": _rid(),
                    "member": member["id"],
                    "status": status,
                },
            )
            connection.execute(
                text(
                    "INSERT INTO keyword_scan_runs "
                    "(tenant_id,id,created_at,updated_at,version,job_id,requested_by,mode,"
                    "from_at,to_at,rule_versions,started_at,finished_at,"
                    "last_success_watermark) VALUES "
                    "(UNHEX(REPLACE(:tenant,'-','')),UNHEX(REPLACE(:scan,'-','')),"
                    ":created,:updated,1,UNHEX(REPLACE(:job,'-','')),"
                    "UNHEX(REPLACE(:member,'-','')),'range',:from_at,:to_at,:versions,"
                    ":started,:finished,:watermark)"
                ),
                {
                    "tenant": tenant["id"],
                    "scan": scan_id,
                    "created": updated_at,
                    "updated": updated_at,
                    "job": job_id,
                    "member": member["id"],
                    "from_at": updated_at - timedelta(hours=1),
                    "to_at": updated_at,
                    "versions": json.dumps({rule_id: 4}),
                    "started": updated_at - timedelta(minutes=30),
                    "finished": (
                        updated_at
                        if status in {"succeeded", "failed"}
                        else None
                    ),
                    "watermark": (
                        updated_at if status == "succeeded" else None
                    ),
                },
            )

    dry_run = purge_keyword_retention(
        hit_retain_days=90,
        version_retain_days=365,
        batch_size=2,
        now=now,
        dry_run=True,
    )
    assert dry_run == {
        "keyword_hits": 1,
        "keyword_rule_versions": 2,
        "keyword_scan_runs": 1,
    }
    assert _exists(db_engine, "keyword_hits", tenant["id"], old_hit)

    assert purge_keyword_retention(
        hit_retain_days=90,
        version_retain_days=365,
        batch_size=2,
        now=now,
    ) == dry_run
    assert not _exists(db_engine, "keyword_hits", tenant["id"], old_hit)
    assert not _exists(db_engine, "keyword_rule_versions", tenant["id"], versions[1])
    assert not _exists(db_engine, "keyword_rule_versions", tenant["id"], versions[2])
    assert _exists(db_engine, "keyword_rule_versions", tenant["id"], versions[3])
    assert _exists(db_engine, "keyword_rule_versions", tenant["id"], versions[4])
    assert _exists(db_engine, "keyword_rule_versions", tenant["id"], versions[5])
    assert not _exists(
        db_engine,
        "keyword_scan_runs",
        tenant["id"],
        scan_ids["old_terminal"][1],
    )
    assert _exists(
        db_engine,
        "keyword_scan_runs",
        tenant["id"],
        scan_ids["cutoff_terminal"][1],
    )
    assert _exists(
        db_engine,
        "keyword_scan_runs",
        tenant["id"],
        scan_ids["running"][1],
    )
    assert _exists(
        db_engine,
        "keyword_scan_runs",
        tenant["id"],
        scan_ids["recent_terminal"][1],
    )
