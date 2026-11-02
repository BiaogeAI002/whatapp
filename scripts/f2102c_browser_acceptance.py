"""Drive F21.02-C safe internal Job retry through Chrome DevTools."""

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
from sqlalchemy import select
from t03_browser_acceptance import Browser

from app import db
from app.core.config import Settings
from app.modules.developer.models import IdempotencyRecord
from app.modules.files.scanner import FakeScanner
from app.modules.files.service import (
    _claim_next_file_scan_job,
    process_file_scan_job,
)
from app.modules.identity.models import JobRun, Membership, Tenant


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


async def _csrf(browser: Browser) -> str:
    response = await _api(browser, "/api/v1/auth/csrf")
    assert response["status"] == 200, response
    return response["body"]["data"]["token"]


async def _login(
    browser: Browser,
    base_url: str,
    *,
    tenant_code: str,
    username: str,
    password: str,
    totp_secret: str | None,
) -> str:
    await browser.command("Network.clearBrowserCookies")
    await browser.command("Page.navigate", {"url": f"{base_url}/login"})
    await browser.wait('!!document.querySelector("#tenant-code")')
    await browser.fill("#tenant-code", tenant_code)
    await browser.fill("#username", username)
    await browser.fill("#current-password", password)
    await browser.evaluate('document.querySelector("form").requestSubmit()')
    if totp_secret is not None:
        await browser.wait('!!document.querySelector("#mfa-code")')
        await browser.fill("#mfa-code", pyotp.TOTP(totp_secret).now())
        await browser.click("验证并登录")
    await browser.wait('location.pathname === "/"')
    return await _csrf(browser)


async def _select_status(browser: Browser, label: str) -> None:
    await browser.evaluate(
        "(function(){"
        "const e=document.querySelector('.job-toolbar .el-select__wrapper');"
        'if(!e)throw Error("missing Job status select");e.click();'
        "})()"
    )
    await browser.wait(
        "[...document.querySelectorAll('.el-select-dropdown__item')]"
        f".some(e=>e.textContent.trim()==={json.dumps(label)})"
    )
    await browser.evaluate(
        "(function(){"
        "const e=[...document.querySelectorAll('.el-select-dropdown__item')]"
        f".find(e=>e.textContent.trim()==={json.dumps(label)});e.click();"
        "})()"
    )


async def _filter_jobs(
    browser: Browser,
    base_url: str,
    *,
    kind: str,
    status: str,
    expected_id: str,
) -> None:
    await browser.command("Page.navigate", {"url": f"{base_url}/jobs"})
    await browser.wait(
        'document.body.innerText.includes("F21.02-C · connected")'
    )
    await browser.fill('[aria-label="任务类型"]', kind)
    await browser.wait(
        "document.querySelector('[aria-label=\"任务类型\"]')"
        f".value==={json.dumps(kind)}"
    )
    await _select_status(browser, status)
    await browser.wait(
        "[...document.querySelectorAll('.el-select__selected-item')]"
        f".some(e=>e.textContent.trim()==={json.dumps(status)})"
    )
    await browser.click("查询")
    await browser.wait(
        "(function(){"
        "const rows=[...document.querySelectorAll('.runtime-table-card tbody tr')]"
        ".filter(e=>e.innerText.trim());"
        "return rows.length>0"
        f"&&rows.every(e=>e.innerText.includes({json.dumps(kind)}))"
        f"&&rows.some(e=>e.innerText.includes({json.dumps(expected_id)}));"
        "})()"
    )


async def _create_pending_file_scan(
    browser: Browser,
    csrf: str,
) -> tuple[str, str, dict[str, Any]]:
    csv_text = "phone,display_name\n13900008882,Retry Me\n"
    issued = await browser.evaluate(
        "(async()=>{"
        "const bytes=new TextEncoder().encode("
        f"{json.dumps(csv_text)}"
        ");"
        "const intentResponse=await fetch('/api/v1/files/upload-intents',{"
        "method:'POST',headers:{'Content-Type':'application/json',"
        f"'X-CSRF-Token':{json.dumps(csrf)},"
        f"'Idempotency-Key':{json.dumps(f'f2102c-upload-{uuid.uuid4().hex}')}"
        "},body:JSON.stringify({filename:'retry.csv',mime:'text/csv',"
        "size_bytes:bytes.byteLength,purpose:'contact_import'})});"
        "const intent=await intentResponse.json();"
        "if(!intentResponse.ok)return {status:intentResponse.status,body:intent};"
        "const fileId=intent.data.file_id;"
        "const putResponse=await fetch(intent.data.upload_url,{"
        "method:'PUT',headers:{'Content-Type':'text/csv',"
        f"'X-CSRF-Token':{json.dumps(csrf)}"
        "},body:bytes});"
        "if(!putResponse.ok)return {status:putResponse.status,body:await putResponse.text()};"
        "const digest=await crypto.subtle.digest('SHA-256',bytes);"
        "const hash=[...new Uint8Array(digest)]"
        ".map(v=>v.toString(16).padStart(2,'0')).join('');"
        "const completeResponse=await fetch('/api/v1/files/'+fileId+'/complete',{"
        "method:'POST',headers:{'Content-Type':'application/json',"
        f"'X-CSRF-Token':{json.dumps(csrf)}"
        "},body:JSON.stringify({sha256:hash})});"
        "const complete=await completeResponse.json();"
        "return {status:completeResponse.status,body:complete,fileId,hash};"
        "})()"
    )
    assert issued["status"] == 202, issued
    return issued["fileId"], issued["body"]["data"]["id"], issued["body"]["data"]


def _force_retry_due(tenant_id: str, job_id: str) -> None:
    with db.session() as session:
        run = session.get(JobRun, (tenant_id, job_id))
        assert run is not None
        run.next_retry_at = datetime.now(UTC).replace(tzinfo=None) - timedelta(
            seconds=1
        )
        session.commit()


def _fail_file_scan_three_times(
    *,
    file_id: str,
    job_id: str,
    settings: Settings,
) -> None:
    for attempt in range(3):
        claim = _claim_next_file_scan_job()
        assert claim is not None, f"missing scan claim on attempt {attempt + 1}"
        tenant_id, claimed_file_id, claimed_job_id, generation = claim
        assert claimed_file_id == file_id, claim
        assert claimed_job_id == job_id, claim
        assert process_file_scan_job(
            tenant_id,
            file_id,
            job_id,
            generation,
            settings=settings,
            scanner=FakeScanner(
                "error",
                error_code="FILE_SCAN_UNAVAILABLE",
            ),
        ) is True
        if attempt < 2:
            _force_retry_due(tenant_id, job_id)
    with db.session() as session:
        run = session.get(JobRun, (tenant_id, job_id))
        assert run is not None
        assert run.status == "failed", run.status
        assert run.attempt == 3, run.attempt


def _owner_membership_id(tenant_code: str, username: str) -> str:
    with db.session() as session:
        tenant = session.execute(
            select(Tenant).where(Tenant.code == tenant_code)
        ).scalar_one()
        membership = session.execute(
            select(Membership).where(
                Membership.tenant_id == tenant.id,
                Membership.login_name == username,
            )
        ).scalar_one()
        return str(membership.id)


def _create_unsupported_failed_job(
    *,
    tenant_code: str,
    owner_username: str,
) -> str:
    owner_id = _owner_membership_id(tenant_code, owner_username)
    with db.session() as session:
        tenant = session.execute(
            select(Tenant).where(Tenant.code == tenant_code)
        ).scalar_one()
        unsupported = JobRun(
            tenant_id=tenant.id,
            kind="connection_revoke",
            resource_type="connection",
            resource_id=str(uuid.uuid4()),
            initiator_type="member",
            initiator_id=owner_id,
            expected_resource_version=1,
            processed=1,
            succeeded=0,
            failed=1,
            status="failed",
            attempt=1,
            error_code="UNSAFE_EXTERNAL_RESULT",
        )
        session.add(unsupported)
        session.commit()
        return str(unsupported.id)


def _retry_child(source_job_id: str) -> JobRun:
    with db.session() as session:
        child = session.execute(
            select(JobRun).where(JobRun.retry_of_job_id == source_job_id)
        ).scalar_one()
        return child


def _retry_idempotency_key(child_id: str) -> str:
    with db.session() as session:
        key = session.execute(
            select(IdempotencyRecord.key).where(
                IdempotencyRecord.operation == "job.retry",
                IdempotencyRecord.resource_id == child_id,
            )
        ).scalar_one()
        return str(key)


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:5174")
    parser.add_argument("--cdp-url", default="http://127.0.0.1:19226")
    parser.add_argument("--seed", required=True)
    parser.add_argument("--result", required=True)
    parser.add_argument("--screenshot", required=True)
    args = parser.parse_args()

    seed = json.loads(Path(args.seed).read_text(encoding="utf-8"))
    private_dir = (
        Path(__file__).resolve().parents[1] / "Service/runtime/private-files"
    )
    settings = Settings(files_private_dir=str(private_dir))
    unsupported_id = _create_unsupported_failed_job(
        tenant_code=seed["tenant_code"],
        owner_username=seed["operator_username"],
    )

    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    targets = json.load(opener.open(f"{args.cdp_url}/json/list"))
    target = next(item for item in targets if item["type"] == "page")
    async with websockets.connect(
        target["webSocketDebuggerUrl"],
        max_size=10_000_000,
    ) as ws:
        browser = Browser(ws)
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

        csrf = await _login(
            browser,
            args.base_url,
            tenant_code=seed["tenant_code"],
            username=seed["operator_username"],
            password=seed["password"],
            totp_secret=seed["operator_totp_secret"],
        )
        file_id, job_id, created_job = await _create_pending_file_scan(
            browser,
            csrf,
        )
        assert created_job["status"] == "pending", created_job
        before_file = await _api(browser, f"/api/v1/files/{file_id}")
        assert before_file["status"] == 200, before_file
        before_identity = {
            "size_bytes": before_file["body"]["data"]["size_bytes"],
            "sha256": before_file["body"]["data"]["sha256"],
        }

        _fail_file_scan_three_times(
            file_id=file_id,
            job_id=job_id,
            settings=settings,
        )
        failed_source = await _api(browser, f"/api/v1/jobs/{job_id}")
        assert failed_source["status"] == 200, failed_source
        source_before = failed_source["body"]["data"]
        assert source_before["status"] == "failed", source_before

        await _filter_jobs(
            browser,
            args.base_url,
            kind="file_scan",
            status="failed",
            expected_id=job_id,
        )
        await browser.evaluate(
            "(function(){"
            "const row=[...document.querySelectorAll('tr')].find("
            f"e=>e.textContent.includes({json.dumps(job_id)}));"
            'if(!row)throw Error("missing failed Job row");'
            "const button=[...row.querySelectorAll('button')].find("
            "e=>e.textContent.trim()==='重试任务');"
            'if(!button)throw Error("missing retry button");button.click();'
            "})()"
        )
        await browser.wait(
            'document.body.innerText.includes("创建新的 pending Job")'
        )
        assert "不会重放未知外部结果" in await browser.evaluate(
            "document.body.innerText"
        )
        await browser.click("确认重试")
        await browser.wait(
            'document.body.innerText.includes("重试来源")'
        )

        child = _retry_child(job_id)
        child_id = str(child.id)
        await browser.wait(f"document.body.innerText.includes({json.dumps(child_id)})")
        source_after = await _api(browser, f"/api/v1/jobs/{job_id}")
        assert source_after["status"] == 200, source_after
        assert source_after["body"]["data"] == source_before, {
            "before": source_before,
            "after": source_after["body"]["data"],
        }
        after_file = await _api(browser, f"/api/v1/files/{file_id}")
        assert after_file["status"] == 200, after_file
        assert after_file["body"]["data"]["status"] == "retrying", after_file
        assert {
            "size_bytes": after_file["body"]["data"]["size_bytes"],
            "sha256": after_file["body"]["data"]["sha256"],
        } == before_identity

        Path(args.screenshot).parent.mkdir(parents=True, exist_ok=True)
        await browser.screenshot(args.screenshot)

        idempotency_key = _retry_idempotency_key(child_id)
        retry_headers = {
            "X-CSRF-Token": csrf,
            "If-Match": f'"{source_before["version"]}"',
            "Idempotency-Key": idempotency_key,
        }
        replay = await _api(
            browser,
            f"/api/v1/jobs/{job_id}/retry",
            {"method": "POST", "headers": retry_headers},
        )
        assert replay["status"] == 200, replay
        assert replay["body"]["data"]["id"] == child_id, replay

        duplicate = await _api(
            browser,
            f"/api/v1/jobs/{job_id}/retry",
            {
                "method": "POST",
                "headers": {
                    **retry_headers,
                    "Idempotency-Key": f"f2102c-duplicate-{uuid.uuid4().hex}",
                },
            },
        )
        assert duplicate["status"] == 409, duplicate

        unsupported = await _api(
            browser,
            f"/api/v1/jobs/{unsupported_id}/retry",
            {
                "method": "POST",
                "headers": {
                    "X-CSRF-Token": csrf,
                    "If-Match": '"1"',
                    "Idempotency-Key": f"f2102c-unsupported-{uuid.uuid4().hex}",
                },
            },
        )
        assert unsupported["status"] == 409, unsupported

        await _filter_jobs(
            browser,
            args.base_url,
            kind="connection_revoke",
            status="failed",
            expected_id=unsupported_id,
        )
        unsupported_buttons = await browser.evaluate(
            "[...document.querySelectorAll('button')]"
            ".filter(e=>e.textContent.trim()==='重试任务').length"
        )
        assert unsupported_buttons == 0

        page_text = await browser.evaluate("document.documentElement.innerText")
        forbidden_values = [
            seed["password"],
            seed["operator_totp_secret"],
            seed["reader_totp_secret"],
            seed["other_totp_secret"],
            idempotency_key,
            "wa_session",
            "X-CSRF-Token",
        ]
        assert all(value not in page_text for value in forbidden_values)

        claim = _claim_next_file_scan_job()
        assert claim is not None, "retry child was not claimable"
        _, claimed_file_id, claimed_job_id, _ = claim
        assert claimed_file_id == file_id
        assert claimed_job_id == child_id

        await _login(
            browser,
            args.base_url,
            tenant_code=seed["tenant_code"],
            username=seed["reader_username"],
            password=seed["password"],
            totp_secret=seed["reader_totp_secret"],
        )
        await _filter_jobs(
            browser,
            args.base_url,
            kind="file_scan",
            status="failed",
            expected_id=job_id,
        )
        reader_retry_buttons = await browser.evaluate(
            "[...document.querySelectorAll('button')]"
            ".filter(e=>e.textContent.trim()==='重试任务').length"
        )
        assert reader_retry_buttons == 0
        reader_denied = await _api(
            browser,
            f"/api/v1/jobs/{job_id}/retry",
            {
                "method": "POST",
                "headers": {
                    "X-CSRF-Token": await _csrf(browser),
                    "If-Match": f'"{source_before["version"]}"',
                    "Idempotency-Key": f"f2102c-reader-{uuid.uuid4().hex}",
                },
            },
        )
        assert reader_denied["status"] == 403, reader_denied

        await _login(
            browser,
            args.base_url,
            tenant_code=seed["other_tenant_code"],
            username=seed["other_username"],
            password=seed["password"],
            totp_secret=seed["other_totp_secret"],
        )
        foreign = await _api(
            browser,
            f"/api/v1/jobs/{job_id}/retry",
            {
                "method": "POST",
                "headers": {
                    "X-CSRF-Token": await _csrf(browser),
                    "If-Match": f'"{source_before["version"]}"',
                    "Idempotency-Key": f"f2102c-foreign-{uuid.uuid4().hex}",
                },
            },
        )
        assert foreign["status"] == 404, foreign

        screenshot_sha256 = hashlib.sha256(
            Path(args.screenshot).read_bytes()
        ).hexdigest()
        evidence = {
            "tenant_code": seed["tenant_code"],
            "operator_username": seed["operator_username"],
            "file_id": file_id,
            "source_job_id": job_id,
            "retry_job_id": child_id,
            "source_initial_status": created_job["status"],
            "source_failed_status": source_before["status"],
            "source_version": source_before["version"],
            "source_unchanged_after_retry": True,
            "file_status_after_retry": after_file["body"]["data"]["status"],
            "file_bytes_unchanged": True,
            "idempotent_replay_status": replay["status"],
            "duplicate_key_status": duplicate["status"],
            "unsupported_kind_status": unsupported["status"],
            "unsupported_retry_buttons": unsupported_buttons,
            "reader_retry_buttons": reader_retry_buttons,
            "reader_direct_retry_status": reader_denied["status"],
            "cross_tenant_retry_status": foreign["status"],
            "worker_claimed_job_id": claimed_job_id,
            "forbidden_values_absent": True,
            "screenshot": args.screenshot,
            "screenshot_sha256": screenshot_sha256,
        }
        Path(args.result).parent.mkdir(parents=True, exist_ok=True)
        Path(args.result).write_text(
            json.dumps(evidence, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(json.dumps(evidence, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
