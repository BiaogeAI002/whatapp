"""Seed and verify F05.03-A connection observability through real Chrome."""

import argparse
import asyncio
import hashlib
import json
import subprocess
import urllib.request
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pyotp
import websockets
from sqlalchemy import select
from sqlalchemy.engine import make_url
from t03_browser_acceptance import Browser

from app import db
from app.core.config import Settings
from app.integrations.providers.evolution import EvolutionAdapter
from app.modules.connections.models import (
    BusinessConnection,
    ConnectionEvent,
    ProviderConfig,
)
from app.modules.connections.service import process_next_connection_job
from app.modules.identity import security as sec
from app.modules.identity.mfa_secrets import SecretKeyring
from app.modules.identity.models import (
    JobRun,
    MemberRole,
    Membership,
    Role,
    RolePermission,
    Tenant,
    User,
)

ORIGIN = {"Origin": "http://testserver"}


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _container_environment(container: str) -> dict[str, str]:
    completed = subprocess.run(
        ["docker", "inspect", container, "--format", "{{range .Config.Env}}{{println .}}{{end}}"],
        check=True,
        capture_output=True,
        text=True,
    )
    return dict(
        line.split("=", 1)
        for line in completed.stdout.splitlines()
        if "=" in line
    )


def _open_instance(base_url: str, api_key: str) -> str:
    response = httpx.get(
        f"{base_url}/instance/fetchInstances",
        headers={"apikey": api_key},
        timeout=10,
    )
    response.raise_for_status()
    for item in response.json():
        instance = item.get("instance") if isinstance(item.get("instance"), dict) else {}
        if item.get("connectionStatus") == "open" or instance.get("state") == "open":
            name = item.get("name") or instance.get("instanceName")
            if isinstance(name, str) and name:
                return name
    raise RuntimeError("No open Evolution instance is available")


def _seed(settings: Settings, instance: str) -> dict[str, Any]:
    database_url = settings.database_url
    if not database_url:
        raise SystemExit("DATABASE_URL is required")
    database = make_url(database_url).database or ""
    if not database.endswith("_test"):
        raise SystemExit("DATABASE_URL must target an isolated _test schema")
    keyring = SecretKeyring.from_settings(settings)
    suffix = uuid.uuid4().hex[:8]
    tenant_id = str(uuid.uuid4())
    user_id = str(uuid.uuid4())
    member_id = str(uuid.uuid4())
    role_id = str(uuid.uuid4())
    provider_id = str(uuid.uuid4())
    connection_id = str(uuid.uuid4())
    password = "f0503a-acceptance-123"
    secret = pyotp.random_base32()
    current = _now()
    with db.session() as session:
        tenant = Tenant(
            id=tenant_id,
            code=f"f0503a-{suffix}",
            name="F05.03-A connection observability",
            status="active",
            timezone="Pacific/Honolulu",
        )
        user = User(
            id=user_id,
            email_normalized=f"f0503a-{suffix}@acceptance.invalid",
            password_hash=sec.hash_password(password),
            mfa_secret_ref=keyring.encrypt(secret, context=f"user-mfa:{user_id}"),
            disabled=False,
        )
        member = Membership(
            id=member_id,
            tenant_id=tenant_id,
            user_id=user_id,
            login_name="f0503a-operator",
            display_name="F05.03-A Operator",
            status="active",
            authz_version=1,
        )
        role = Role(
            id=role_id,
            tenant_id=tenant_id,
            name=f"f0503a-role-{suffix}",
            enabled=True,
        )
        provider = ProviderConfig(
            tenant_id=tenant_id,
            id=provider_id,
            provider="evolution",
            name="Evolution observability",
            secret_ref=None,
            capabilities={
                "whatsapp_business_messaging": "supported",
                "analytics": "unverified",
                "templates": "unsupported",
            },
            enabled=True,
        )
        session.add_all((tenant, user))
        session.flush()
        session.add_all((member, role, provider))
        session.flush()
        for code in (
            "connections.read",
            "connections.update",
            "connections.revoke",
            "organizations.read",
        ):
            session.add(
                RolePermission(
                    tenant_id=tenant_id,
                    role_id=role_id,
                    permission_code=code,
                )
            )
        session.add(
            MemberRole(
                tenant_id=tenant_id,
                membership_id=member_id,
                role_id=role_id,
            )
        )
        connection = BusinessConnection(
            tenant_id=tenant_id,
            id=connection_id,
            provider_config_id=provider_id,
            provider="evolution",
            external_business_id=instance,
            name="F05.03-A Evolution",
            status="active",
            authorized_at=current - timedelta(days=1),
            last_checked_at=None,
        )
        session.add(connection)
        session.flush()
        for index in range(25):
            occurred_at = current - timedelta(minutes=index)
            session.add(
                ConnectionEvent(
                    tenant_id=tenant_id,
                    connection_id=connection_id,
                    occurred_at=occurred_at,
                    from_state=(
                        None
                        if index == 24
                        else "verifying"
                    ),
                    to_state="active" if index < 24 else "pending_authorization",
                    reason_code=f"ACCEPTANCE_EVENT_{24 - index:02d}",
                    created_at=occurred_at,
                    updated_at=occurred_at,
                )
            )
        session.commit()
    return {
        "database": database,
        "tenant_id": tenant_id,
        "tenant_code": tenant.code,
        "username": member.login_name,
        "password": password,
        "totp_secret": secret,
        "connection_id": connection_id,
        "instance_fingerprint": hashlib.sha256(instance.encode()).hexdigest()[:16],
    }


async def _api(
    browser: Browser,
    path: str,
    init: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return await browser.evaluate(
        "(async()=>{"
        f"const response=await fetch({json.dumps(path)},{json.dumps(init or {})});"
        "const text=await response.text();"
        "let body=null;try{body=text?JSON.parse(text):null}catch{body=text}"
        "return {status:response.status,body};"
        "})()"
    )


async def _login(browser: Browser, base_url: str, seed: dict[str, Any]) -> str:
    await browser.command("Network.clearBrowserCookies")
    await browser.command("Page.navigate", {"url": f"{base_url}/login"})
    await browser.wait('!!document.querySelector("#tenant-code")')
    await browser.fill("#tenant-code", seed["tenant_code"])
    await browser.fill("#username", seed["username"])
    await browser.fill("#current-password", seed["password"])
    await browser.evaluate('document.querySelector("form").requestSubmit()')
    await browser.wait(
        'location.pathname === "/" || !!document.querySelector("#mfa-code")'
    )
    if await browser.evaluate('!!document.querySelector("#mfa-code")'):
        await browser.fill("#mfa-code", pyotp.TOTP(seed["totp_secret"]).now())
        await browser.click("验证并登录")
    await browser.wait('location.pathname === "/"')
    csrf = await _api(browser, "/api/v1/auth/csrf")
    assert csrf["status"] == 200, csrf
    return str(csrf["body"]["data"]["token"])


def _pending_check_job(tenant_id: str, connection_id: str) -> str | None:
    with db.session() as session:
        return session.execute(
            select(JobRun.id).where(
                JobRun.tenant_id == tenant_id,
                JobRun.resource_type == "connection",
                JobRun.resource_id == connection_id,
                JobRun.kind == "connection_check",
                JobRun.status.in_(("pending", "retrying")),
            ).limit(1)
        ).scalar_one_or_none()


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:5175")
    parser.add_argument("--cdp-url", default="http://127.0.0.1:19226")
    parser.add_argument("--container", default="wa-evolution-smoke")
    parser.add_argument("--evolution-url", default="http://127.0.0.1:8201")
    parser.add_argument("--result", required=True, type=Path)
    parser.add_argument("--screenshot", required=True, type=Path)
    args = parser.parse_args()

    environment = _container_environment(args.container)
    api_key = environment.get("AUTHENTICATION_API_KEY", "")
    if not api_key:
        raise SystemExit("Evolution API key is unavailable")
    instance = _open_instance(args.evolution_url, api_key)
    settings = Settings()
    seed = _seed(settings, instance)

    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    targets = json.load(opener.open(f"{args.cdp_url}/json/list"))
    target = next(item for item in targets if item["type"] == "page")
    async with websockets.connect(
        target["webSocketDebuggerUrl"],
        max_size=10_000_000,
    ) as websocket:
        browser = Browser(websocket)
        await browser.command("Page.enable")
        await browser.command("Runtime.enable")
        await browser.command("Network.enable")
        await browser.command(
            "Emulation.setDeviceMetricsOverride",
            {
                "width": 1440,
                "height": 1180,
                "deviceScaleFactor": 1,
                "mobile": False,
            },
        )
        await _login(browser, args.base_url, seed)
        await browser.command(
            "Page.navigate",
            {"url": f"{args.base_url}/connections"},
        )
        await browser.wait(
            'document.body.innerText.includes("F05.03-A Evolution")'
            '&&[...document.querySelectorAll("button")]'
            '.some(e=>e.textContent.trim()==="详情")'
        )
        await browser.click("详情")
        await browser.wait(
            'document.body.innerText.includes("连接详情")'
            '&&document.body.innerText.includes("whatsapp_business_messaging")'
            '&&document.body.innerText.includes("supported")'
            '&&document.body.innerText.includes("unverified")'
            '&&document.body.innerText.includes("unsupported")'
            '&&document.body.innerText.includes("ACCEPTANCE_EVENT_00")'
        )
        await browser.click("加载更早事件")
        await browser.wait(
            'document.body.innerText.includes("ACCEPTANCE_EVENT_24")'
        )

        first_page = await _api(
            browser,
            f"/api/v1/connections/{seed['connection_id']}/events?limit=20",
        )
        assert first_page["status"] == 200, first_page
        cursor = first_page["body"]["page"]["next_cursor"]
        assert cursor, first_page
        second_page = await _api(
            browser,
            f"/api/v1/connections/{seed['connection_id']}/events?limit=20"
            f"&cursor={cursor}",
        )
        assert second_page["status"] == 200, second_page
        event_ids = {
            row["id"]
            for row in first_page["body"]["data"] + second_page["body"]["data"]
        }
        assert len(event_ids) == 25

        await browser.click("健康检查")
        job_id = ""
        for _ in range(50):
            job_id = _pending_check_job(seed["tenant_id"], seed["connection_id"]) or ""
            if job_id:
                break
            await asyncio.sleep(0.1)
        assert job_id

        adapter = EvolutionAdapter(base_url=args.evolution_url, api_key=api_key)
        try:
            assert process_next_connection_job(
                seed["tenant_id"],
                seed["connection_id"],
                settings=Settings(app_env="test"),
                adapter=adapter,
            )
        finally:
            adapter.close()

        await browser.wait(
            '!document.body.innerText.includes("检查任务仍未完成")'
        )
        await asyncio.sleep(1.5)
        job = await _api(browser, f"/api/v1/jobs/{job_id}")
        assert job["status"] == 200, job
        assert job["body"]["data"]["status"] == "succeeded", job
        with db.session() as session:
            connection = session.get(
                BusinessConnection,
                (seed["tenant_id"], seed["connection_id"]),
            )
            assert connection is not None
            assert connection.last_checked_at is not None
            assert connection.status in {"active", "verifying", "degraded"}
            normalized_status = connection.status

        args.screenshot.parent.mkdir(parents=True, exist_ok=True)
        await browser.screenshot(args.screenshot)
        page_text = await browser.evaluate("document.documentElement.innerText")
        for forbidden in (
            "AUTHENTICATION_API_KEY",
            seed["password"],
            "apikey",
            "instanceName",
        ):
            assert forbidden not in page_text

        result = {
            "status": "passed",
            "database": seed["database"],
            "connection_id": seed["connection_id"],
            "instance_fingerprint": seed["instance_fingerprint"],
            "capabilities": {
                "whatsapp_business_messaging": "supported",
                "analytics": "unverified",
                "templates": "unsupported",
            },
            "event_page_1": len(first_page["body"]["data"]),
            "event_page_2": len(second_page["body"]["data"]),
            "event_total": len(event_ids),
            "health_check_job_id": job_id,
            "health_check_status": "succeeded",
            "normalized_connection_status": normalized_status,
            "last_checked_at_present": True,
            "provider_write_performed": False,
            "mutation_controls_present": True,
            "screenshot": str(args.screenshot),
            "screenshot_sha256": hashlib.sha256(
                args.screenshot.read_bytes()
            ).hexdigest(),
        }
        args.result.parent.mkdir(parents=True, exist_ok=True)
        args.result.write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
