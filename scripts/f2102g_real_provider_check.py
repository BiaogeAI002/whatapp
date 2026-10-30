"""Run one real read-only Evolution check for F21.02-G acceptance."""

import argparse
import hashlib
import json
import subprocess
from pathlib import Path

import httpx
from sqlalchemy import select

from app import db
from app.core.config import Settings
from app.integrations.providers.evolution import EvolutionAdapter
from app.modules.connections.models import BusinessConnection, ProviderConfig
from app.modules.connections.service import (
    check_connection,
    process_next_connection_job,
)
from app.modules.identity.models import JobRun, Membership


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


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", required=True, type=Path)
    parser.add_argument("--result", required=True, type=Path)
    parser.add_argument("--container", default="wa-evolution-smoke")
    parser.add_argument("--base-url", default="http://127.0.0.1:8201")
    args = parser.parse_args()

    seed = json.loads(args.seed.read_text(encoding="utf-8"))
    environment = _container_environment(args.container)
    api_key = environment.get("AUTHENTICATION_API_KEY", "")
    if not api_key:
        raise SystemExit("Evolution smoke API key is unavailable")

    response = httpx.get(
        f"{args.base_url}/instance/fetchInstances",
        headers={"apikey": api_key},
        timeout=10.0,
    )
    response.raise_for_status()
    instances = response.json()
    if not isinstance(instances, list):
        raise SystemExit("Evolution instance response is invalid")
    selected = next(
        (
            item
            for item in instances
            if isinstance(item, dict)
            and (
                item.get("connectionStatus") == "open"
                or (
                    isinstance(item.get("instance"), dict)
                    and item["instance"].get("state") == "open"
                )
            )
        ),
        None,
    )
    if selected is None:
        raise SystemExit("No open Evolution smoke instance is available")
    instance = selected.get("name")
    if not isinstance(instance, str) or not instance:
        raise SystemExit("Evolution instance name is unavailable")

    with db.session() as session:
        provider = session.execute(
            select(ProviderConfig).where(
                ProviderConfig.tenant_id == seed["tenant_id"],
                ProviderConfig.enabled.is_(True),
            )
        ).scalars().first()
        member = session.execute(
            select(Membership).where(
                Membership.tenant_id == seed["tenant_id"],
                Membership.login_name == seed["operator_username"],
            )
        ).scalar_one()
        if provider is None:
            raise SystemExit("Acceptance provider config is unavailable")
        connection = BusinessConnection(
            tenant_id=seed["tenant_id"],
            provider_config_id=provider.id,
            provider="evolution",
            external_business_id=instance,
            name="F21.02-G real Evolution check",
            status="pending_authorization",
        )
        session.add(connection)
        session.commit()
        connection_id = connection.id
        initiator_id = member.id

    job = check_connection(
        seed["tenant_id"],
        connection_id,
        initiator_id=initiator_id,
    )
    adapter = EvolutionAdapter(
        base_url=args.base_url,
        api_key=api_key,
    )
    observed_state = ""
    try:
        assert process_next_connection_job(
            seed["tenant_id"],
            connection_id,
            settings=Settings(),
            adapter=adapter,
        )
        observed_state = adapter.fetch_status(instance)
    finally:
        adapter.close()

    with db.session() as session:
        run = session.get(JobRun, (seed["tenant_id"], job["id"]))
        connection = session.get(
            BusinessConnection,
            (seed["tenant_id"], connection_id),
        )
        assert run is not None
        assert connection is not None
        assert run.status == "succeeded"
        assert run.error_code is None
        assert connection.status in {"active", "verifying"}
        result = json.loads(args.result.read_text(encoding="utf-8"))
        result["real_provider_check"] = {
            "status": "passed",
            "container": args.container,
            "instance_fingerprint": hashlib.sha256(
                instance.encode("utf-8")
            ).hexdigest()[:16],
            "provider_state_after_check": observed_state,
            "normalized_connection_status": connection.status,
            "job_id": run.id,
            "job_status": run.status,
            "provider_write_performed": False,
        }
        args.result.write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(
            json.dumps(
                {"real_provider_check": result["real_provider_check"]},
                ensure_ascii=False,
            )
        )


if __name__ == "__main__":
    main()
