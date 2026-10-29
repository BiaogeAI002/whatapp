"""Drive F21.02-D local in-flight cancellation through Chrome DevTools."""

import argparse
import asyncio
import hashlib
import json
import urllib.request
from pathlib import Path
from typing import Any

import pyotp
import websockets
from app import db
from app.core.config import Settings
from app.modules.files.scanner import FakeScanner
from app.modules.files.service import process_file_scan_job
from app.modules.identity.models import JobRun
from sqlalchemy import func, select
from t03_browser_acceptance import Browser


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
        'document.body.innerText.includes("F21.02-D · connected")'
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


async def _click_row_action(
    browser: Browser,
    *,
    job_id: str,
    label: str,
) -> None:
    await browser.evaluate(
        "(function(){"
        "const row=[...document.querySelectorAll('tr')].find("
        f"e=>e.textContent.includes({json.dumps(job_id)}));"
        'if(!row)throw Error("missing Job row");'
        "const button=[...row.querySelectorAll('button')].find("
        f"e=>e.textContent.trim()==={json.dumps(label)});"
        'if(!button)throw Error("missing Job action");button.click();'
        "})()"
    )


def _job_state(tenant_id: str, job_id: str) -> dict[str, Any]:
    with db.session() as session:
        job = session.get(JobRun, (tenant_id, job_id))
        assert job is not None
        children = session.execute(
            select(func.count()).select_from(JobRun).where(
                JobRun.tenant_id == tenant_id,
                JobRun.retry_of_job_id == job_id,
            )
        ).scalar_one()
        return {
            "status": job.status,
            "version": job.version,
            "error_code": job.error_code,
            "cancel_requested_at": (
                job.cancel_requested_at.isoformat()
                if job.cancel_requested_at is not None
                else None
            ),
            "retry_children": children,
        }


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:5174")
    parser.add_argument("--cdp-url", default="http://127.0.0.1:19226")
    parser.add_argument("--seed", required=True)
    parser.add_argument("--result", required=True)
    parser.add_argument("--screenshot", required=True)
    args = parser.parse_args()

    seed = json.loads(Path(args.seed).read_text(encoding="utf-8"))
    settings = Settings()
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
        job_id = seed["job_id"]
        file_id = seed["file_id"]
        await _filter_jobs(
            browser,
            args.base_url,
            kind="file_scan",
            status="running",
            expected_id=job_id,
        )
        await _click_row_action(
            browser,
            job_id=job_id,
            label="请求取消",
        )
        await browser.wait(
            'document.body.innerText.includes("只提交停止请求，不会伪装成已撤回副作用")'
        )
        await browser.click("确认请求取消")
        await browser.wait(
            'document.body.innerText.includes("取消请求已提交")'
        )
        Path(args.screenshot).parent.mkdir(parents=True, exist_ok=True)
        await browser.screenshot(args.screenshot)

        accepted = await _api(browser, f"/api/v1/jobs/{job_id}")
        assert accepted["status"] == 200, accepted
        accepted_job = accepted["body"]["data"]
        assert accepted_job["status"] == "running", accepted_job
        assert accepted_job["cancel_requested_at"] is not None, accepted_job
        assert accepted_job["version"] == 2, accepted_job

        replay = await _api(
            browser,
            f"/api/v1/jobs/{job_id}/cancel",
            {
                "method": "POST",
                "headers": {
                    "X-CSRF-Token": csrf,
                    "If-Match": f'"{accepted_job["version"]}"',
                },
            },
        )
        assert replay["status"] == 202, replay
        assert replay["body"]["data"]["version"] == 2, replay

        assert process_file_scan_job(
            seed["tenant_id"],
            file_id,
            job_id,
            seed["job_generation"],
            settings=settings,
            scanner=FakeScanner("clean"),
        ) is True
        final_job = await _api(browser, f"/api/v1/jobs/{job_id}")
        assert final_job["status"] == 200, final_job
        final_data = final_job["body"]["data"]
        assert final_data["status"] == "cancelled", final_data
        file_state = await _api(browser, f"/api/v1/files/{file_id}")
        assert file_state["status"] == 200, file_state
        assert file_state["body"]["data"]["status"] == "failed", file_state
        assert (
            file_state["body"]["data"]["error_code"]
            == "FILE_SCAN_CANCELLED"
        ), file_state
        db_state = _job_state(seed["tenant_id"], job_id)
        assert db_state["retry_children"] == 0, db_state

        external_id = seed["external_job_id"]
        await _filter_jobs(
            browser,
            args.base_url,
            kind="connection_revoke",
            status="running",
            expected_id=external_id,
        )
        external_buttons = await browser.evaluate(
            "[...document.querySelectorAll('button')]"
            ".filter(e=>['请求取消','取消任务'].includes(e.textContent.trim())).length"
        )
        assert external_buttons == 0
        external_denied = await _api(
            browser,
            f"/api/v1/jobs/{external_id}/cancel",
            {
                "method": "POST",
                "headers": {
                    "X-CSRF-Token": csrf,
                    "If-Match": '"1"',
                },
            },
        )
        assert external_denied["status"] == 409, external_denied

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
            status="cancelled",
            expected_id=job_id,
        )
        reader_buttons = await browser.evaluate(
            "[...document.querySelectorAll('button')]"
            ".filter(e=>['请求取消','取消任务'].includes(e.textContent.trim())).length"
        )
        assert reader_buttons == 0
        reader_csrf = await _csrf(browser)
        reader_denied = await _api(
            browser,
            f"/api/v1/jobs/{job_id}/cancel",
            {
                "method": "POST",
                "headers": {
                    "X-CSRF-Token": reader_csrf,
                    "If-Match": f'"{final_data["version"]}"',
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
            f"/api/v1/jobs/{job_id}/cancel",
            {
                "method": "POST",
                "headers": {
                    "X-CSRF-Token": await _csrf(browser),
                    "If-Match": f'"{final_data["version"]}"',
                },
            },
        )
        assert foreign["status"] == 404, foreign

        page_text = await browser.evaluate("document.documentElement.innerText")
        forbidden_values = [
            seed["password"],
            seed["operator_totp_secret"],
            seed["reader_totp_secret"],
            seed["other_totp_secret"],
            csrf,
            reader_csrf,
            "wa_session",
            "X-CSRF-Token",
        ]
        assert all(value not in page_text for value in forbidden_values)

        screenshot_sha256 = hashlib.sha256(
            Path(args.screenshot).read_bytes()
        ).hexdigest()
        evidence = {
            "tenant_code": seed["tenant_code"],
            "operator_username": seed["operator_username"],
            "file_id": file_id,
            "job_id": job_id,
            "running_status_after_request": accepted_job["status"],
            "cancel_requested_at_present": True,
            "cancel_request_version": accepted_job["version"],
            "repeated_cancel_status": replay["status"],
            "repeated_cancel_version": replay["body"]["data"]["version"],
            "worker_final_status": final_data["status"],
            "file_final_status": file_state["body"]["data"]["status"],
            "file_final_error_code": file_state["body"]["data"]["error_code"],
            "retry_children": db_state["retry_children"],
            "external_cancel_buttons": external_buttons,
            "external_direct_cancel_status": external_denied["status"],
            "reader_cancel_buttons": reader_buttons,
            "reader_direct_cancel_status": reader_denied["status"],
            "cross_tenant_cancel_status": foreign["status"],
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
