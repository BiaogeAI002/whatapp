"""Run F21.02-I against one real Evolution outbound message."""

import argparse
import hashlib
import json
import subprocess
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import select

from app import db
from app.core.config import Settings
from app.integrations.providers.evolution import EvolutionAdapter
from app.modules.connections.models import BusinessConnection
from app.modules.conversations.models import (
    Message,
    QuotaBucket,
    QuotaReservation,
)
from app.workers import message_reconciliation_worker as worker


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _container_environment(container: str) -> dict[str, str]:
    completed = subprocess.run(
        [
            "docker",
            "inspect",
            container,
            "--format",
            "{{range .Config.Env}}{{println .}}{{end}}",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    result: dict[str, str] = {}
    for line in completed.stdout.splitlines():
        key, separator, value = line.partition("=")
        if separator:
            result[key] = value
    return result


def _seed_unknown_messages(
    seed: dict[str, object],
    *,
    instance: str,
    external_message_id: str,
) -> tuple[str, str]:
    tenant_id = str(seed["tenant_id"])
    connection_id = str(seed["connection_id"])
    conversation_id = str(seed["conversation_id"])
    basis_id = str(seed["basis_id"])
    current = _now()
    resolved_id = str(uuid.uuid4())
    missing_id = str(uuid.uuid4())

    with db.session() as session:
        connection = session.get(BusinessConnection, (tenant_id, connection_id))
        assert connection is not None
        connection.external_business_id = instance
        connection.status = "active"
        connection.updated_at = current
        bucket = session.execute(
            select(QuotaBucket).where(
                QuotaBucket.tenant_id == tenant_id,
                QuotaBucket.metric == "messages",
            )
        ).scalar_one()
        bucket.reserved = 2
        bucket.consumed = 0
        bucket.version += 1

        for seq, message_id, external_id in (
            (2, resolved_id, external_message_id),
            (
                3,
                missing_id,
                f"wamid.f2102i.missing.{uuid.uuid4().hex}",
            ),
        ):
            client_message_id = str(uuid.uuid4())
            message = Message(
                tenant_id=tenant_id,
                id=message_id,
                conversation_id=conversation_id,
                connection_id=connection_id,
                seq=seq,
                direction="outbound",
                kind="text",
                body=f"F21.02-I provider acceptance {seq}",
                external_message_id=external_id,
                status="unknown",
                client_message_id=client_message_id,
                purpose="service",
                initiator_type="member",
                initiator_id=str(seed["membership_id"]),
                business_basis_type="inbound_reply",
                business_basis_id=basis_id,
                policy_version="f21.02i-acceptance",
                recipient_snapshot_ciphertext="acceptance-ciphertext",
                intent_hash=hashlib.sha256(
                    client_message_id.encode("utf-8")
                ).hexdigest(),
                dispatch_generation=1,
                next_attempt_at=None,
                occurred_at=current,
                error_code="worker_lease_lost",
            )
            reservation = QuotaReservation(
                tenant_id=tenant_id,
                metric="messages",
                units=1,
                operation_id=message_id,
                period_start=bucket.period_start,
                status="reconciliation_required",
                expires_at=current + timedelta(days=1),
            )
            session.add_all((message, reservation))
        session.commit()
    return resolved_id, missing_id


def _state(tenant_id: str, resolved_id: str, missing_id: str) -> dict[str, object]:
    with db.session() as session:
        resolved = session.get(Message, (tenant_id, resolved_id))
        missing = session.get(Message, (tenant_id, missing_id))
        assert resolved is not None and missing is not None
        reservations = {
            row.operation_id: row.status
            for row in session.execute(
                select(QuotaReservation).where(
                    QuotaReservation.tenant_id == tenant_id,
                    QuotaReservation.operation_id.in_((resolved_id, missing_id)),
                )
            ).scalars()
        }
        bucket = session.execute(
            select(QuotaBucket).where(
                QuotaBucket.tenant_id == tenant_id,
                QuotaBucket.metric == "messages",
            )
        ).scalar_one()
    return {
        "resolved_status": resolved.status,
        "resolved_error_code": resolved.error_code,
        "missing_status": missing.status,
        "missing_error_code": missing.error_code,
        "resolved_reservation": reservations[resolved_id],
        "missing_reservation": reservations[missing_id],
        "bucket_reserved": bucket.reserved,
        "bucket_consumed": bucket.consumed,
        "bucket_limit": bucket.limit,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", required=True, type=Path)
    parser.add_argument("--result", required=True, type=Path)
    parser.add_argument("--container", default="wa-evolution-smoke")
    parser.add_argument("--base-url", default="http://127.0.0.1:8201")
    parser.add_argument("--instance", required=True)
    parser.add_argument("--external-message-id", required=True)
    args = parser.parse_args()

    seed = json.loads(args.seed.read_text(encoding="utf-8"))
    environment = _container_environment(args.container)
    api_key = environment.get("AUTHENTICATION_API_KEY", "")
    if not api_key:
        raise SystemExit("Evolution smoke API key is unavailable")

    resolved_id, missing_id = _seed_unknown_messages(
        seed,
        instance=args.instance,
        external_message_id=args.external_message_id,
    )
    adapter = EvolutionAdapter(base_url=args.base_url, api_key=api_key)
    try:
        processed = worker.run_once(
            settings=Settings(),
            adapter=adapter,
        )
    finally:
        adapter.close()
    state = _state(str(seed["tenant_id"]), resolved_id, missing_id)
    assert processed is True
    assert state["resolved_status"] == "read", state
    assert state["resolved_reservation"] == "consumed", state
    assert state["missing_status"] == "unknown", state
    assert state["missing_reservation"] == "reconciliation_required", state
    assert state["bucket_reserved"] == 1, state
    assert state["bucket_consumed"] == 1, state

    evidence = {
        "status": "passed",
        "provider": "evolution-v2.3.7",
        "instance_fingerprint": hashlib.sha256(
            args.instance.encode("utf-8")
        ).hexdigest()[:16],
        "external_id_fingerprint": hashlib.sha256(
            args.external_message_id.encode("utf-8")
        ).hexdigest()[:16],
        "resolved_message_id": resolved_id,
        "missing_message_id": missing_id,
        "worker_pass": processed,
        "state": state,
        "provider_write_performed": False,
        "unknown_without_external_result_preserved": True,
    }
    args.result.parent.mkdir(parents=True, exist_ok=True)
    args.result.write_text(
        json.dumps(evidence, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(evidence, ensure_ascii=False))


if __name__ == "__main__":
    main()
