"""Seed and verify F08.03-A developer downloads and read-only Job in Chrome."""

import argparse
import asyncio
import hashlib
import json
import subprocess
import urllib.request
import uuid
from datetime import UTC, datetime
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
from app.modules.connections.models import BusinessConnection, ProviderConfig
from app.modules.connections.service import (
    API_TEST_READ_CONNECTION_KIND,
    process_next_connection_job,
)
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


def _actor(
    keyring: SecretKeyring,
    *,
    tenant_id: str,
    suffix: str,
    label: str,
    password: str,
    permissions: tuple[str, ...],
) -> dict[str, Any]:
    user_id = str(uuid.uuid4())
    secret = pyotp.random_base32()
    user = User(
        id=user_id,
        email_normalized=f"f0803a-{suffix}-{label}@acceptance.invalid",
        password_hash=sec.hash_password(password),
        mfa_secret_ref=keyring.encrypt(secret, context=f"user-mfa:{user_id}"),
        disabled=False,
    )
    member = Membership(
        id=str(uuid.uuid4()),
        tenant_id=tenant_id,
        user_id=user_id,
        login_name=f"f0803a-{label}",
        display_name=f"F08.03-A {label}",
        status="active",
        authz_version=1,
    )
    role = Role(
        id=str(uuid.uuid4()),
        tenant_id=tenant_id,
        name=f"f0803a-{label}-{suffix}",
        enabled=True,
    )
    return {
        "user": user,
        "member": member,
        "role": role,
        "secret": secret,
        "permissions": permissions,
    }


def _seed(settings: Settings, instance: str) -> dict[str, Any]:
    database_url = settings.database_url
    if not database_url:
        raise SystemExit("DATABASE_URL is required")
    database = make_url(database_url).database or ""
    if not database.endswith("_test"):
        raise SystemExit("DATABASE_URL must target an isolated _test schema")

    suffix = uuid.uuid4().hex[:8]
    tenant_id = str(uuid.uuid4())
    password = "f0803a-acceptance-123"
    keyring = SecretKeyring.from_settings(settings)
    allowed = _actor(
        keyring,
        tenant_id=tenant_id,
        suffix=suffix,
        label="operator",
        password=password,
        permissions=("api_keys.read", "connections.read", "jobs.read"),
    )
    denied = _actor(
        keyring,
        tenant_id=tenant_id,
        suffix=suffix,
        label="denied",
        password=password,
        permissions=("jobs.read",),
    )
    tenant = Tenant(
        id=tenant_id,
        code=f"f0803a-{suffix}",
        name="F08.03-A developer acceptance",
        status="active",
        timezone="Pacific/Honolulu",
    )
    current = _now()
    with db.session() as session:
        session.add(tenant)
        session.add_all((allowed["user"], denied["user"]))
        session.flush()
        session.add_all(
            (
                allowed["member"],
                allowed["role"],
                denied["member"],
                denied["role"],
            )
        )
        session.flush()
        for actor in (allowed, denied):
            for code in actor["permissions"]:
                session.add(
                    RolePermission(
                        tenant_id=tenant_id,
                        role_id=actor["role"].id,
                        permission_code=code,
                    )
                )
            session.add(
                MemberRole(
                    tenant_id=tenant_id,
                    membership_id=actor["member"].id,
                    role_id=actor["role"].id,
                )
            )
        provider = ProviderConfig(
            tenant_id=tenant_id,
            provider="evolution",
            name=f"F08.03-A provider {suffix}",
            secret_ref=None,
            capabilities={"messaging": "unverified"},
            enabled=True,
        )
        session.add(provider)
        session.flush()
        connection = BusinessConnection(
            tenant_id=tenant_id,
            provider_config_id=provider.id,
            provider="evolution",
            external_business_id=instance,
            name="F08.03-A Evolution read-only",
            status="active",
            authorized_at=current,
            last_checked_at=current,
            last_error_code="ACCEPTANCE_SENTINEL",
        )
        session.add(connection)
        session.commit()
        connection_id = connection.id
        connection_version = connection.version

    return {
        "database": database,
        "tenant_id": tenant_id,
        "tenant_code": tenant.code,
        "password": password,
        "allowed_username": allowed["member"].login_name,
        "allowed_totp_secret": allowed["secret"],
        "denied_username": denied["member"].login_name,
        "denied_totp_secret": denied["secret"],
        "connection_id": connection_id,
        "connection_version": connection_version,
        "instance_fingerprint": hashlib.sha256(instance.encode()).hexdigest()[:16],
    }


async def _api(
    browser: Browser, path: str, init: dict[str, Any] | None = None
) -> dict[str, Any]:
    return await browser.evaluate(
        "(async()=>{"
        f"const response=await fetch({json.dumps(path)},{json.dumps(init or {})});"
        "const text=await response.text();"
        "let body=null;try{body=text?JSON.parse(text):null}catch{body=text}"
        "return {status:response.status,body,"
        "disposition:response.headers.get('Content-Disposition'),"
        "cacheControl:response.headers.get('Cache-Control')};"
        "})()"
    )


async def _login(
    browser: Browser,
    base_url: str,
    *,
    tenant_code: str,
    username: str,
    password: str,
    totp_secret: str,
) -> str:
    await browser.command("Network.clearBrowserCookies")
    await browser.command("Page.navigate", {"url": f"{base_url}/login"})
    await browser.wait('!!document.querySelector("#tenant-code")')
    await browser.fill("#tenant-code", tenant_code)
    await browser.fill("#username", username)
    await browser.fill("#current-password", password)
    await browser.evaluate('document.querySelector("form").requestSubmit()')
    await browser.wait('!!document.querySelector("#mfa-code")')
    await browser.fill("#mfa-code", pyotp.TOTP(totp_secret).now())
    await browser.click("验证并登录")
    await browser.wait('location.pathname === "/"')
    csrf = await _api(browser, "/api/v1/auth/csrf")
    assert csrf["status"] == 200, csrf
    return str(csrf["body"]["data"]["token"])


def _pending_job(tenant_id: str, connection_id: str) -> str | None:
    with db.session() as session:
        return session.execute(
            select(JobRun.id).where(
                JobRun.tenant_id == tenant_id,
                JobRun.resource_id == connection_id,
                JobRun.kind == API_TEST_READ_CONNECTION_KIND,
                JobRun.status.in_(("pending", "retrying")),
            )
        ).scalar_one_or_none()


def _connection_facts(tenant_id: str, connection_id: str) -> dict[str, Any]:
    with db.session() as session:
        row = session.get(BusinessConnection, (tenant_id, connection_id))
        assert row is not None
        return {
            "status": row.status,
            "version": row.version,
            "last_checked_at": row.last_checked_at.isoformat() if row.last_checked_at else None,
            "last_error_code": row.last_error_code,
        }


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:5175")
    parser.add_argument("--cdp-url", default="http://127.0.0.1:19226")
    parser.add_argument("--container", default="wa-evolution-smoke")
    parser.add_argument("--evolution-url", default="http://127.0.0.1:8201")
    parser.add_argument("--result", required=True, type=Path)
    parser.add_argument("--screenshot", required=True, type=Path)
    parser.add_argument("--download-dir", default=Path("/tmp/f0803a-downloads"), type=Path)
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
        target["webSocketDebuggerUrl"], max_size=10_000_000
    ) as websocket:
        browser = Browser(websocket)
        await browser.command("Page.enable")
        await browser.command("Runtime.enable")
        await browser.command("Network.enable")
        args.download_dir.mkdir(parents=True, exist_ok=True)
        for path in args.download_dir.iterdir():
            if path.is_file():
                path.unlink()
        await browser.command(
            "Browser.setDownloadBehavior",
            {
                "behavior": "allow",
                "downloadPath": str(args.download_dir),
                "eventsEnabled": True,
            },
        )
        await browser.command(
            "Emulation.setDeviceMetricsOverride",
            {
                "width": 1440,
                "height": 1180,
                "deviceScaleFactor": 1,
                "mobile": False,
            },
        )
        await _login(
            browser,
            args.base_url,
            tenant_code=seed["tenant_code"],
            username=seed["allowed_username"],
            password=seed["password"],
            totp_secret=seed["allowed_totp_secret"],
        )
        await browser.command(
            "Page.navigate", {"url": f"{args.base_url}/developer"}
        )
        await browser.wait(
            'document.body.innerText.includes("文档与只读测试")'
            '&&document.body.innerText.includes("F08.03-A")'
            '&&document.body.innerText.includes("F08.03-A Evolution read-only")'
        )
        page_text = await browser.evaluate("document.documentElement.innerText")
        for forbidden in ("sandbox_send", "recipient", "请求体", "额度管理"):
            assert forbidden not in page_text
        await browser.click("下载 API 契约")
        await browser.click("下载只读示例")
        downloaded = (
            args.download_dir / "whatsapp-platform-openapi-3.1.json",
            args.download_dir / "whatsapp-platform-demo-f08.03a.json",
        )
        for _ in range(80):
            if all(path.exists() and path.stat().st_size > 0 for path in downloaded):
                break
            await asyncio.sleep(0.1)
        assert all(path.exists() and path.stat().st_size > 0 for path in downloaded)
        downloaded_specification = json.loads(downloaded[0].read_text(encoding="utf-8"))
        downloaded_demo = json.loads(downloaded[1].read_text(encoding="utf-8"))
        assert "/api/v1/api-tests" in downloaded_specification["paths"]
        assert downloaded_demo["version"] == "f08.03a"

        specification = await _api(browser, "/api/v1/developer/specification")
        demo = await _api(browser, "/api/v1/developer/demo")
        assert specification["status"] == 200, specification
        assert specification["cacheControl"] == "private, no-store"
        assert "whatsapp-platform-openapi-3.1.json" in specification["disposition"]
        assert demo["status"] == 200, demo
        assert demo["cacheControl"] == "private, no-store"
        assert demo["body"]["version"] == "f08.03a"

        before = _connection_facts(seed["tenant_id"], seed["connection_id"])
        await browser.click("运行只读测试")
        job_id = ""
        for _ in range(80):
            job_id = _pending_job(seed["tenant_id"], seed["connection_id"]) or ""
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
            f'document.body.innerText.includes({json.dumps(job_id)})'
            '&&document.body.innerText.includes("succeeded")'
            '&&document.body.innerText.includes("api_test_read_connection")'
        )
        after = _connection_facts(seed["tenant_id"], seed["connection_id"])
        assert after == before, {"before": before, "after": after}
        args.screenshot.parent.mkdir(parents=True, exist_ok=True)
        await browser.screenshot(str(args.screenshot))

        denied_csrf = await _login(
            browser,
            args.base_url,
            tenant_code=seed["tenant_code"],
            username=seed["denied_username"],
            password=seed["password"],
            totp_secret=seed["denied_totp_secret"],
        )
        await browser.command(
            "Page.navigate", {"url": f"{args.base_url}/developer"}
        )
        await browser.wait(
            'document.body.innerText.includes("缺少 api_keys.read 权限")'
            '&&document.body.innerText.includes("需要 api_keys.read 与 connections.read 权限")'
        )
        denied_text = await browser.evaluate("document.documentElement.innerText")
        assert "下载 API 契约" not in denied_text
        assert "运行只读测试" not in denied_text
        denied_get = await _api(browser, "/api/v1/developer/specification")
        denied_post = await _api(
            browser,
            "/api/v1/api-tests",
            {
                "method": "POST",
                "headers": {
                    "Content-Type": "application/json",
                    "X-CSRF-Token": denied_csrf,
                },
                "body": json.dumps(
                    {
                        "connection_id": seed["connection_id"],
                        "scenario": "read_connection",
                    }
                ),
            },
        )
        assert denied_get["status"] == 403, denied_get
        assert denied_post["status"] == 403, denied_post
        assert denied_get["body"]["trace_id"]
        assert denied_post["body"]["trace_id"]

    result = {
        "status": "passed",
        "database": seed["database"],
        "tenant_code": seed["tenant_code"],
        "connection_id": seed["connection_id"],
        "instance_fingerprint": seed["instance_fingerprint"],
        "job_id": job_id,
        "job_kind": API_TEST_READ_CONNECTION_KIND,
        "job_status": "succeeded",
        "artifact_downloads": {
            "specification": specification["status"],
            "demo": demo["status"],
            "clicked_files": [path.name for path in downloaded],
        },
        "connection_facts_before": before,
        "connection_facts_after": after,
        "provider_write_performed": False,
        "denied_get_status": denied_get["status"],
        "denied_post_status": denied_post["status"],
        "denied_trace_ids_present": True,
        "screenshot": str(args.screenshot),
        "screenshot_sha256": hashlib.sha256(args.screenshot.read_bytes()).hexdigest(),
    }
    args.result.parent.mkdir(parents=True, exist_ok=True)
    args.result.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
