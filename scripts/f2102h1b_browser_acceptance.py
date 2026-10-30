"""Seed and drive F21.02-H1B Platform Jobs page through Chrome DevTools."""

import argparse
import asyncio
import hashlib
import json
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
from app.modules.identity import security as sec
from app.modules.identity.mfa_secrets import SecretKeyring
from app.modules.identity.models import (
    PlatformMemberRole,
    PlatformMembership,
    PlatformRole,
    PlatformRolePermission,
    User,
)
from app.modules.platform_jobs.models import PlatformJobRun


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _platform_user(
    keyring: SecretKeyring,
    *,
    email: str,
    password: str,
    permissions: tuple[str, ...],
) -> dict[str, Any]:
    user_id = str(uuid.uuid4())
    membership_id = str(uuid.uuid4())
    secret = pyotp.random_base32()
    user = User(
        id=user_id,
        email_normalized=email,
        password_hash=sec.hash_password(password),
        mfa_secret_ref=keyring.encrypt(secret, context=f"user-mfa:{user_id}"),
        disabled=False,
    )
    membership = PlatformMembership(
        id=membership_id,
        user_id=user_id,
        display_name="F21.02-H1B Platform Operator",
        status="active",
        authz_version=1,
    )
    role = PlatformRole(
        code=f"f2102h1b-{uuid.uuid4().hex[:8]}",
        name="F21.02-H1B platform jobs reader",
        enabled=True,
    )
    return {
        "user": user,
        "membership": membership,
        "role": role,
        "permissions": permissions,
        "secret": secret,
    }


def _job(
    *,
    kind: str,
    status: str,
    created_at: datetime,
    initiator_id: str,
    error_code: str | None = None,
) -> PlatformJobRun:
    resource_id = str(uuid.uuid4())
    return PlatformJobRun(
        id=str(uuid.uuid4()),
        kind=kind,
        resource_type="template_version",
        resource_id=resource_id,
        initiator_type="platform_member",
        initiator_id=initiator_id,
        expected_resource_version=2,
        result_resource_type=(
            "template_version" if status == "succeeded" else None
        ),
        result_resource_id=resource_id if status == "succeeded" else None,
        processed=1 if status != "pending" else 0,
        succeeded=1 if status == "succeeded" else 0,
        failed=1 if status == "failed" else 0,
        status=status,
        attempt=1 if status != "pending" else 0,
        lease_until=None,
        lease_generation=1 if status != "pending" else 0,
        next_retry_at=None,
        error_code=error_code,
        created_at=created_at,
        updated_at=created_at,
        version=1,
    )


def _seed() -> dict[str, Any]:
    settings = Settings()
    database_url = settings.database_url
    if not database_url:
        raise SystemExit("DATABASE_URL is required")
    database = make_url(database_url).database or ""
    if not database.endswith("_test"):
        raise SystemExit("DATABASE_URL must target an isolated _test schema")
    keyring = SecretKeyring.from_settings(settings)
    password = "f2102h1b-acceptance-123"
    suffix = uuid.uuid4().hex[:8]
    reader = _platform_user(
        keyring,
        email=f"f2102h1b-reader-{suffix}@acceptance.invalid",
        password=password,
        permissions=("platform.jobs.read",),
    )
    denied = _platform_user(
        keyring,
        email=f"f2102h1b-denied-{suffix}@acceptance.invalid",
        password=password,
        permissions=(),
    )
    current = _now()
    failed = _job(
        kind="template_validation",
        status="failed",
        created_at=current,
        initiator_id=reader["membership"].id,
        error_code="PROVIDER_REJECTED",
    )
    succeeded = _job(
        kind="template_validation",
        status="succeeded",
        created_at=current + timedelta(seconds=1),
        initiator_id=reader["membership"].id,
    )
    pending = _job(
        kind="platform_file_scan",
        status="pending",
        created_at=current + timedelta(seconds=2),
        initiator_id=str(uuid.uuid4()),
    )

    with db.session() as session:
        session.add_all(
            [
                reader["user"],
                denied["user"],
            ]
        )
        session.flush()
        session.add_all(
            [
                reader["membership"],
                reader["role"],
                denied["membership"],
                denied["role"],
                failed,
                succeeded,
                pending,
            ]
        )
        session.flush()
        for actor in (reader, denied):
            session.add_all(
                [
                    PlatformRolePermission(
                        role_id=actor["role"].id,
                        permission_code=code,
                    )
                    for code in actor["permissions"]
                ]
            )
            session.add(
                PlatformMemberRole(
                    platform_membership_id=actor["membership"].id,
                    role_id=actor["role"].id,
                )
            )
        session.commit()

    return {
        "database": database,
        "reader_email": reader["user"].email_normalized,
        "reader_password": password,
        "reader_totp_secret": reader["secret"],
        "denied_email": denied["user"].email_normalized,
        "denied_password": password,
        "denied_totp_secret": denied["secret"],
        "failed_job_id": failed.id,
        "succeeded_job_id": succeeded.id,
        "pending_job_id": pending.id,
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
        "return {status:response.status,body,"
        "cacheControl:response.headers.get('Cache-Control')};"
        "})()"
    )


async def _platform_ui_login(
    browser: Browser,
    *,
    email: str,
    password: str,
    totp_secret: str,
) -> None:
    await browser.wait(
        "[...document.querySelectorAll('button')]"
        ".some(e=>e.textContent.trim()==='平台登录')"
    )
    await browser.click("平台登录")
    await browser.wait("!!document.querySelector('.el-dialog input[type=\"email\"]')")
    await browser.fill('.el-dialog input[type="email"]', email)
    await browser.fill('.el-dialog input[type="password"]', password)
    await browser.click("登录并进入 MFA")
    await browser.wait(
        '!!document.querySelector('
        "'.el-dialog input[autocomplete=\"one-time-code\"]')"
    )
    await browser.fill(
        '.el-dialog input[autocomplete="one-time-code"]',
        pyotp.TOTP(totp_secret).now(),
    )
    await browser.click("验证平台会话")


async def _row_action_labels(browser: Browser, job_id: str) -> list[str]:
    return await browser.evaluate(
        "(function(){"
        "const row=[...document.querySelectorAll('tr')].find("
        f"e=>e.textContent.includes({json.dumps(job_id)}));"
        'if(!row)throw Error("missing platform Job row");'
        "return [...row.querySelectorAll('button')].map(e=>e.textContent.trim());"
        "})()"
    )


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:5175")
    parser.add_argument("--cdp-url", default="http://127.0.0.1:19226")
    parser.add_argument("--result", required=True, type=Path)
    parser.add_argument("--screenshot", required=True, type=Path)
    args = parser.parse_args()

    seed = _seed()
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
        await browser.command(
            "Page.navigate",
            {"url": f"{args.base_url}/platform-jobs"},
        )
        await browser.wait('document.body.innerText.includes("平台任务")')
        await _platform_ui_login(
            browser,
            email=seed["reader_email"],
            password=seed["reader_password"],
            totp_secret=seed["reader_totp_secret"],
        )
        await browser.wait(
            'document.body.innerText.includes("F21.02-H1B · connected")'
            f'&&document.body.innerText.includes({json.dumps(seed["failed_job_id"])})'
            f'&&document.body.innerText.includes({json.dumps(seed["pending_job_id"])})'
        )

        labels = await _row_action_labels(browser, seed["failed_job_id"])
        assert labels == ["详情"], labels
        await browser.evaluate(
            "(function(){"
            "const row=[...document.querySelectorAll('tr')].find("
            f"e=>e.textContent.includes({json.dumps(seed['failed_job_id'])}));"
            "const button=[...row.querySelectorAll('button')].find("
            "e=>e.textContent.trim()==='详情');button.click();"
            "})()"
        )
        await browser.wait(
            'document.body.innerText.includes("PROVIDER_REJECTED")'
            '&&document.body.innerText.includes("平台任务详情")'
        )
        args.screenshot.parent.mkdir(parents=True, exist_ok=True)
        await browser.screenshot(args.screenshot)

        listed = await _api(
            browser,
            "/api/v1/platform-jobs?kind=template_validation&limit=100",
        )
        assert listed["status"] == 200, listed
        assert listed["cacheControl"] == "private, no-store", listed
        assert {
            seed["failed_job_id"],
            seed["succeeded_job_id"],
        }.issubset({row["id"] for row in listed["body"]["data"]})
        detail = await _api(
            browser,
            f"/api/v1/platform-jobs/{seed['failed_job_id']}",
        )
        assert detail["status"] == 200, detail
        assert detail["body"]["data"]["resource"]["url"] is None
        tenant_jobs = await _api(browser, "/api/v1/jobs")
        assert tenant_jobs["status"] == 401, tenant_jobs

        await browser.command("Network.clearBrowserCookies")
        await browser.command(
            "Page.navigate",
            {"url": f"{args.base_url}/platform-jobs"},
        )
        await browser.wait(
            'document.body.innerText.includes("请先建立平台 P 会话")'
        )
        await _platform_ui_login(
            browser,
            email=seed["denied_email"],
            password=seed["denied_password"],
            totp_secret=seed["denied_totp_secret"],
        )
        await browser.wait(
            'document.body.innerText.includes("缺少 platform.jobs.read 权限")'
        )

        result = {
            "database": seed["database"],
            "failed_job_id": seed["failed_job_id"],
            "succeeded_job_id": seed["succeeded_job_id"],
            "pending_job_id": seed["pending_job_id"],
            "row_actions": labels,
            "list_cache_control": listed["cacheControl"],
            "resource_url_is_null": detail["body"]["data"]["resource"]["url"]
            is None,
            "m_jobs_status_from_p_cookie": tenant_jobs["status"],
            "missing_permission_message_visible": True,
            "screenshot": str(args.screenshot),
            "screenshot_sha256": hashlib.sha256(
                args.screenshot.read_bytes()
            ).hexdigest(),
            "mutation_controls_present": False,
        }
        args.result.parent.mkdir(parents=True, exist_ok=True)
        args.result.write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
