"""Run F21.02-H1C-A domain verification through real UDP DNS and Chrome."""

import argparse
import asyncio
import hashlib
import json
import socket
import struct
import threading
import urllib.request
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pyotp
import websockets
from sqlalchemy.engine import make_url
from t03_browser_acceptance import Browser

from app import db
from app.core.config import Settings
from app.integrations.dns.client import SystemDnsTxtResolver, _read_name
from app.modules.identity import security as sec
from app.modules.identity.mfa_secrets import SecretKeyring
from app.modules.identity.models import (
    PlatformMemberRole,
    PlatformMembership,
    PlatformRole,
    PlatformRolePermission,
    Tenant,
    TenantDomain,
    User,
)
from app.modules.platform_jobs.domain_verification import (
    process_next_domain_verification,
)
from app.modules.platform_jobs.models import PlatformJobRun


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class _DnsServer:
    def __init__(self) -> None:
        self.socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.socket.bind(("127.0.0.1", 0))
        self.socket.settimeout(0.5)
        self.port = int(self.socket.getsockname()[1])
        self.records: dict[str, tuple[str, ...]] = {}
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._serve, daemon=True)

    @staticmethod
    def _rdata(value: str) -> bytes:
        raw = value.encode("utf-8")
        chunks = [raw[index : index + 255] for index in range(0, len(raw), 255)]
        return b"".join(bytes((len(chunk),)) + chunk for chunk in chunks)

    def _serve(self) -> None:
        while not self._stop.is_set():
            try:
                packet, source = self.socket.recvfrom(4096)
            except TimeoutError:
                continue
            except OSError:
                return
            try:
                host, question_end = _read_name(packet, 12)
                target = self.records.get(host, ())
                answers = b""
                records = ("unrelated-txt", *target)
                for value in records:
                    rdata = self._rdata(value)
                    answers += (
                        b"\xc0\x0c"
                        + struct.pack("!HHIH", 16, 1, 30, len(rdata))
                        + rdata
                    )
                response = (
                    packet[:2]
                    + struct.pack("!HHHHH", 0x8180, 1, len(records), 0, 0)
                    + packet[12 : question_end + 4]
                    + answers
                )
                self.socket.sendto(response, source)
            except (IndexError, OSError, struct.error, UnicodeError):
                continue

    def start(self) -> None:
        self._thread.start()

    def close(self) -> None:
        self._stop.set()
        self.socket.close()
        self._thread.join(timeout=2)


def _seed_platform_user(settings: Settings) -> dict[str, Any]:
    keyring = SecretKeyring.from_settings(settings)
    suffix = uuid.uuid4().hex[:8]
    password = "f2102h1ca-acceptance-123"
    secret = pyotp.random_base32()
    user_id = str(uuid.uuid4())
    membership_id = str(uuid.uuid4())
    role_id = str(uuid.uuid4())
    tenant_id = str(uuid.uuid4())
    permissions = (
        "platform.tenant.read",
        "platform.tenant.update",
        "platform.jobs.read",
    )
    with db.session() as session:
        user = User(
            id=user_id,
            email_normalized=f"f2102h1ca-{suffix}@acceptance.invalid",
            password_hash=sec.hash_password(password),
            mfa_secret_ref=keyring.encrypt(
                secret,
                context=f"user-mfa:{user_id}",
            ),
            disabled=False,
        )
        membership = PlatformMembership(
            id=membership_id,
            user_id=user_id,
            display_name="F21.02-H1C-A Domain Operator",
            status="active",
            authz_version=1,
        )
        role = PlatformRole(
            id=role_id,
            code=f"f2102h1ca-{suffix}",
            name="F21.02-H1C-A domain verifier",
            enabled=True,
        )
        tenant = Tenant(
            id=tenant_id,
            code=f"f2102h1ca-{suffix}",
            name="F21.02-H1C-A acceptance tenant",
            status="active",
            timezone="Pacific/Honolulu",
        )
        session.add_all((user, tenant))
        session.flush()
        session.add_all((membership, role))
        session.flush()
        session.add_all(
            [
                PlatformRolePermission(
                    role_id=role_id,
                    permission_code=code,
                )
                for code in permissions
            ]
        )
        session.add(
            PlatformMemberRole(
                platform_membership_id=membership_id,
                role_id=role_id,
            )
        )
        session.commit()
    return {
        "tenant_id": tenant_id,
        "email": user.email_normalized,
        "password": password,
        "totp_secret": secret,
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


async def _login(
    browser: Browser,
    *,
    base_url: str,
    seed: dict[str, Any],
) -> None:
    await browser.command(
        "Page.navigate",
        {"url": f"{base_url}/platform-jobs"},
    )
    await browser.wait(
        "[...document.querySelectorAll('button')]"
        ".some(e=>e.textContent.trim()==='平台登录')"
    )
    await browser.click("平台登录")
    await browser.wait("!!document.querySelector('.el-dialog input[type=\"email\"]')")
    await browser.fill('.el-dialog input[type="email"]', seed["email"])
    await browser.fill('.el-dialog input[type="password"]', seed["password"])
    await browser.click("登录并进入 MFA")
    await browser.wait(
        '!!document.querySelector('
        "'.el-dialog input[autocomplete=\"one-time-code\"]')"
    )
    await browser.fill(
        '.el-dialog input[autocomplete="one-time-code"]',
        pyotp.TOTP(seed["totp_secret"]).now(),
    )
    await browser.click("验证平台会话")
    await browser.wait(
        'document.body.innerText.includes("平台 P 会话已建立")'
    )


async def _create_and_verify_domain(
    browser: Browser,
    *,
    tenant_id: str,
    host: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    csrf = await _api(browser, "/api/v1/platform-auth/csrf")
    assert csrf["status"] == 200, csrf
    token = csrf["body"]["data"]["token"]
    domain = await _api(
        browser,
        f"/api/v1/tenants/{tenant_id}/domains",
        {
            "method": "POST",
            "headers": {
                "Content-Type": "application/json",
                "X-CSRF-Token": token,
            },
            "body": json.dumps({"host": host}),
        },
    )
    assert domain["status"] == 201, domain
    verify = await _api(
        browser,
        f"/api/v1/tenants/{tenant_id}/domains/{domain['body']['data']['id']}/verify",
        {
            "method": "POST",
            "headers": {
                "Content-Type": "application/json",
                "X-CSRF-Token": token,
            },
            "body": "{}",
        },
    )
    assert verify["status"] == 202, verify
    return domain["body"]["data"], verify["body"]["data"]


def _force_retry_due(job_id: str) -> None:
    with db.session() as session:
        job = session.get(PlatformJobRun, job_id)
        assert job is not None
        job.next_retry_at = _now() - timedelta(seconds=1)
        session.commit()


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:5175")
    parser.add_argument("--cdp-url", default="http://127.0.0.1:19226")
    parser.add_argument("--result", required=True, type=Path)
    parser.add_argument("--screenshot", required=True, type=Path)
    args = parser.parse_args()

    settings = Settings()
    database_url = settings.database_url
    if not database_url:
        raise SystemExit("DATABASE_URL is required")
    database = make_url(database_url).database or ""
    if not database.endswith("_test"):
        raise SystemExit("DATABASE_URL must target an isolated _test schema")

    seed = _seed_platform_user(settings)
    dns_server = _DnsServer()
    dns_server.start()
    resolver = SystemDnsTxtResolver(
        nameservers=("127.0.0.1",),
        port=dns_server.port,
        timeout_seconds=2,
    )
    try:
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
            await browser.command("Network.clearBrowserCookies")
            await browser.command(
                "Emulation.setDeviceMetricsOverride",
                {
                    "width": 1440,
                    "height": 1180,
                    "deviceScaleFactor": 1,
                    "mobile": False,
                },
            )
            await _login(browser, base_url=args.base_url, seed=seed)

            success_host = f"verify-{uuid.uuid4().hex[:8]}.example"
            success_domain, success_job = await _create_and_verify_domain(
                browser,
                tenant_id=seed["tenant_id"],
                host=success_host,
            )
            dns_server.records[success_host] = (
                success_domain["dns_verification_target"],
            )
            assert success_job["status"] == "pending"
            assert success_job["status_url"].endswith(
                f"/platform-jobs/{success_job['id']}"
            )
            assert process_next_domain_verification(
                resolver=resolver,
                settings=settings,
            )

            failure_host = f"retry-{uuid.uuid4().hex[:8]}.example"
            failure_domain, failure_job = await _create_and_verify_domain(
                browser,
                tenant_id=seed["tenant_id"],
                host=failure_host,
            )
            dns_server.records[failure_host] = ()
            for attempt in range(5):
                if attempt:
                    _force_retry_due(failure_job["id"])
                assert process_next_domain_verification(
                    resolver=resolver,
                    settings=settings,
                )

            await browser.command(
                "Page.navigate",
                {"url": f"{args.base_url}/platform-jobs"},
            )
            await browser.wait(
                f'document.body.innerText.includes({json.dumps(success_job["id"])})'
                f'&&document.body.innerText.includes({json.dumps(failure_job["id"])})'
            )
            page_state = await browser.evaluate(
                "(function(){"
                f"const success=[...document.querySelectorAll('tr')].find("
                f"e=>e.textContent.includes({json.dumps(success_job['id'])}));"
                f"const failed=[...document.querySelectorAll('tr')].find("
                f"e=>e.textContent.includes({json.dumps(failure_job['id'])}));"
                "return {success:success?.innerText||'',failed:failed?.innerText||'',"
                "buttons:[...document.querySelectorAll('button')]"
                ".map(e=>e.textContent.trim())};"
                "})()"
            )
            assert "succeeded" in page_state["success"], page_state
            assert "failed" in page_state["failed"], page_state
            assert not any(
                label in {"取消", "重试", "删除"} for label in page_state["buttons"]
            )

            with db.session() as session:
                success_row = session.get(
                    TenantDomain,
                    (seed["tenant_id"], success_domain["id"]),
                )
                failure_row = session.get(
                    TenantDomain,
                    (seed["tenant_id"], failure_domain["id"]),
                )
                success_run = session.get(PlatformJobRun, success_job["id"])
                failure_run = session.get(PlatformJobRun, failure_job["id"])
                assert success_row is not None and success_run is not None
                assert failure_row is not None and failure_run is not None
                assert success_row.verified_at is not None
                assert success_row.enabled is True
                assert failure_row.verified_at is None
                assert failure_row.enabled is False
                assert success_run.status == "succeeded"
                assert failure_run.status == "failed"
                assert failure_run.error_code == "DNS_RETRY_EXHAUSTED"

            args.screenshot.parent.mkdir(parents=True, exist_ok=True)
            await browser.screenshot(args.screenshot)
            result = {
                "status": "passed",
                "database": database,
                "dns_transport": "udp",
                "dns_port": dns_server.port,
                "success_job_id": success_job["id"],
                "failure_job_id": failure_job["id"],
                "success_domain_id": success_domain["id"],
                "failure_domain_id": failure_domain["id"],
                "success_job_status": "succeeded",
                "failure_job_status": "failed",
                "failure_error_code": "DNS_RETRY_EXHAUSTED",
                "verified_domain_enabled": True,
                "failed_domain_enabled": False,
                "mutation_controls_present": False,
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
    finally:
        dns_server.close()


if __name__ == "__main__":
    asyncio.run(main())
