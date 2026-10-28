"""Drive F21.02-B pending Job cancellation through Chrome DevTools."""

import argparse
import asyncio
import hashlib
import json
import urllib.request
import uuid
from pathlib import Path
from typing import Any

import pyotp
import websockets
from t03_browser_acceptance import Browser

from app.modules.files.service import _claim_next_file_scan_job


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


async def _create_pending_file_scan(
    browser: Browser,
    csrf: str,
) -> tuple[str, str, dict[str, Any]]:
    csv_text = "phone,display_name\n13900008881,Cancel Me\n"
    issued = await browser.evaluate(
        "(async()=>{"
        "const bytes=new TextEncoder().encode("
        f"{json.dumps(csv_text)}"
        ");"
        "const intentResponse=await fetch('/api/v1/files/upload-intents',{"
        "method:'POST',headers:{'Content-Type':'application/json',"
        f"'X-CSRF-Token':{json.dumps(csrf)},"
        f"'Idempotency-Key':{json.dumps(f'f2102b-upload-{uuid.uuid4().hex}')}"
        "},body:JSON.stringify({filename:'cancel.csv',mime:'text/csv',"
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
        "const hash=[...new Uint8Array(digest)].map(v=>v.toString(16).padStart(2,'0')).join('');"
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


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:5174")
    parser.add_argument("--cdp-url", default="http://127.0.0.1:19226")
    parser.add_argument("--seed", required=True)
    parser.add_argument("--result", required=True)
    parser.add_argument("--screenshot", required=True)
    args = parser.parse_args()

    seed = json.loads(Path(args.seed).read_text(encoding="utf-8"))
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

        await browser.command("Page.navigate", {"url": f"{args.base_url}/jobs"})
        await browser.wait(
            'document.body.innerText.includes("F21.02-A/B · connected")'
        )
        await browser.fill('[aria-label="任务类型"]', "file_scan")
        await _select_status(browser, "pending")
        await browser.click("查询")
        await browser.wait(f"document.body.innerText.includes({json.dumps(job_id)})")
        await browser.evaluate(
            "(function(){"
            "const row=[...document.querySelectorAll('tr')].find("
            f"e=>e.textContent.includes({json.dumps(job_id)}));"
            'if(!row)throw Error("missing target Job row");'
            "const button=[...row.querySelectorAll('button')].find("
            "e=>e.textContent.trim()==='取消任务');"
            'if(!button)throw Error("missing cancel button");button.click();'
            "})()"
        )
        await browser.wait(
            'document.body.innerText.includes("只停止尚未被 worker 领取的 pending Job")'
        )
        await browser.click("确认取消")
        await browser.wait(
            "(function(){"
            "const row=[...document.querySelectorAll('tr')].find("
            f"e=>e.textContent.includes({json.dumps(job_id)}));"
            'return !!row && row.textContent.includes("cancelled")'
            '&&!row.textContent.includes("pending");'
            "})()"
        )

        cancelled = await _api(browser, f"/api/v1/jobs/{job_id}")
        assert cancelled["status"] == 200, cancelled
        assert cancelled["body"]["data"]["status"] == "cancelled", cancelled
        assert cancelled["body"]["data"]["version"] == 2, cancelled
        claim = _claim_next_file_scan_job()
        assert claim is None, claim

        after_file = await _api(browser, f"/api/v1/files/{file_id}")
        assert after_file["status"] == 200, after_file
        assert after_file["body"]["data"] == before_file["body"]["data"], {
            "before": before_file["body"]["data"],
            "after": after_file["body"]["data"],
        }

        stale = await _api(
            browser,
            f"/api/v1/jobs/{job_id}/cancel",
            {
                "method": "POST",
                "headers": {
                    "X-CSRF-Token": csrf,
                    "If-Match": '"1"',
                },
            },
        )
        assert stale["status"] == 409, stale
        assert stale["body"]["error"]["code"] == "VERSION_CONFLICT", stale

        retry = await _api(
            browser,
            f"/api/v1/jobs/{job_id}/retry",
            {
                "method": "POST",
                "headers": {"X-CSRF-Token": csrf},
            },
        )
        assert retry["status"] in {404, 405}, retry
        retry_buttons = await browser.evaluate(
            "[...document.querySelectorAll('button')]"
            ".filter(e=>e.textContent.trim()==='重试').length"
        )
        assert retry_buttons == 0

        Path(args.screenshot).parent.mkdir(parents=True, exist_ok=True)
        await browser.screenshot(args.screenshot)

        await _login(
            browser,
            args.base_url,
            tenant_code=seed["tenant_code"],
            username=seed["reader_username"],
            password=seed["password"],
            totp_secret=seed["reader_totp_secret"],
        )
        await browser.command("Page.navigate", {"url": f"{args.base_url}/jobs"})
        await browser.wait(
            'document.body.innerText.includes("F21.02-A/B · connected")'
        )
        reader_cancel_buttons = await browser.evaluate(
            "[...document.querySelectorAll('button')]"
            ".filter(e=>e.textContent.trim()==='取消任务').length"
        )
        assert reader_cancel_buttons == 0
        denied = await _api(
            browser,
            f"/api/v1/jobs/{job_id}/cancel",
            {
                "method": "POST",
                "headers": {"If-Match": '"2"'},
            },
        )
        assert denied["status"] in {403, 428}, denied

        await _login(
            browser,
            args.base_url,
            tenant_code=seed["other_tenant_code"],
            username=seed["other_username"],
            password=seed["password"],
            totp_secret=seed["other_totp_secret"],
        )
        other_csrf = await _csrf(browser)
        foreign = await _api(
            browser,
            f"/api/v1/jobs/{job_id}/cancel",
            {
                "method": "POST",
                "headers": {
                    "X-CSRF-Token": other_csrf,
                    "If-Match": '"2"',
                },
            },
        )
        assert foreign["status"] == 404, foreign

        forbidden_values = [
            seed["password"],
            seed["operator_totp_secret"],
            seed["reader_totp_secret"],
            seed["other_totp_secret"],
            "wa_session",
            "X-CSRF-Token",
        ]
        page_text = await browser.evaluate("document.documentElement.innerText")
        assert all(value not in page_text for value in forbidden_values)

        screenshot_sha256 = hashlib.sha256(
            Path(args.screenshot).read_bytes()
        ).hexdigest()
        evidence = {
            "tenant_code": seed["tenant_code"],
            "operator_username": seed["operator_username"],
            "file_id": file_id,
            "job_id": job_id,
            "initial_status": created_job["status"],
            "final_status": cancelled["body"]["data"]["status"],
            "final_version": cancelled["body"]["data"]["version"],
            "stale_cancel_status": stale["status"],
            "reader_cancel_buttons": reader_cancel_buttons,
            "reader_direct_cancel_status": denied["status"],
            "cross_tenant_cancel_status": foreign["status"],
            "worker_claim_after_cancel": claim,
            "resource_unchanged": True,
            "retry_endpoint_status": retry["status"],
            "retry_buttons": retry_buttons,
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
