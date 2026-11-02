"""Drive F21.02-G external connection Job recovery through Chrome DevTools."""

import argparse
import asyncio
import hashlib
import json
import urllib.request
from pathlib import Path
from typing import Any

import pyotp
import websockets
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
    return await _csrf(browser)


async def _open_unknown_job(
    browser: Browser,
    base_url: str,
    job_id: str,
) -> None:
    await browser.command("Page.navigate", {"url": f"{base_url}/jobs"})
    await browser.wait(
        'document.body.innerText.includes("F21.02-G · connected")'
    )
    await browser.wait(
        "(function(){"
        "const rows=[...document.querySelectorAll('.runtime-table-card tbody tr')]"
        ".filter(e=>e.innerText.trim());"
        "return rows.length>0"
        f"&&rows.some(e=>e.innerText.includes({json.dumps(job_id)}));"
        "})()"
    )


async def _row_action_labels(browser: Browser, job_id: str) -> list[str]:
    return await browser.evaluate(
        "(function(){"
        "const row=[...document.querySelectorAll('tr')].find("
        f"e=>e.textContent.includes({json.dumps(job_id)}));"
        'if(!row)throw Error("missing Job row");'
        "return [...row.querySelectorAll('button')].map(e=>e.textContent.trim());"
        "})()"
    )


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:5175")
    parser.add_argument("--cdp-url", default="http://127.0.0.1:19226")
    parser.add_argument("--seed", required=True, type=Path)
    parser.add_argument("--result", required=True, type=Path)
    parser.add_argument("--screenshot", required=True, type=Path)
    args = parser.parse_args()

    seed = json.loads(args.seed.read_text(encoding="utf-8"))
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
        csrf = await _login(
            browser,
            args.base_url,
            tenant_code=seed["tenant_code"],
            username=seed["operator_username"],
            password=seed["password"],
            totp_secret=seed["operator_totp_secret"],
        )
        unknown_job_id = seed["unknown_revoke_job_id"]
        await _open_unknown_job(browser, args.base_url, unknown_job_id)
        await browser.wait(
            'document.body.innerText.includes('
            '"外部结果未知，需核对 provider 后再决定是否重新发起")'
        )
        await browser.wait(
            'document.body.innerText.includes("EXTERNAL_RESULT_UNKNOWN")'
        )

        labels = await _row_action_labels(browser, unknown_job_id)
        assert labels == ["详情"], labels

        listed = await _api(
            browser,
            "/api/v1/jobs?kind=connection_revoke&status=failed&limit=100",
        )
        assert listed["status"] == 200, listed
        listed_ids = {item["id"] for item in listed["body"]["data"]}
        assert unknown_job_id in listed_ids
        assert seed["other_tenant_job_id"] not in listed_ids

        permission_job = await _api(
            browser,
            f"/api/v1/jobs/{seed['permission_failed_job_id']}",
        )
        assert permission_job["status"] == 200, permission_job
        assert (
            permission_job["body"]["data"]["error_code"]
            == "INITIATOR_PERMISSION_REVOKED"
        )

        retry_job = await _api(
            browser,
            f"/api/v1/jobs/{seed['retry_exhausted_job_id']}",
        )
        assert retry_job["status"] == 200, retry_job
        assert (
            retry_job["body"]["data"]["error_code"]
            == "PROVIDER_RETRY_EXHAUSTED"
        )

        detail = await _api(browser, f"/api/v1/jobs/{unknown_job_id}")
        version = detail["body"]["data"]["version"]
        cancel = await _api(
            browser,
            f"/api/v1/jobs/{unknown_job_id}/cancel",
            {
                "method": "POST",
                "headers": {
                    "X-CSRF-Token": csrf,
                    "If-Match": f'"{version}"',
                },
            },
        )
        assert cancel["status"] == 409, cancel
        retry = await _api(
            browser,
            f"/api/v1/jobs/{unknown_job_id}/retry",
            {
                "method": "POST",
                "headers": {
                    "X-CSRF-Token": csrf,
                    "If-Match": f'"{version}"',
                    "Idempotency-Key": "f2102g-unknown-retry-denied",
                },
            },
        )
        assert retry["status"] == 409, retry

        args.screenshot.parent.mkdir(parents=True, exist_ok=True)
        await browser.screenshot(args.screenshot)
        page_text = await browser.evaluate("document.documentElement.innerText")
        assert "外部 revoke 的 unknown 不会自动重放" in page_text

        public_seed = {
            key: value
            for key, value in seed.items()
            if key not in {"password", "operator_totp_secret"}
        }
        result = {
            **public_seed,
            "browser": {
                "base_url": args.base_url,
                "unknown_label_visible": True,
                "unknown_error_code_visible": True,
                "row_actions": labels,
                "cross_tenant_job_absent": seed["other_tenant_job_id"]
                not in listed_ids,
                "cancel_status": cancel["status"],
                "retry_status": retry["status"],
                "screenshot": str(args.screenshot),
                "screenshot_sha256": hashlib.sha256(
                    args.screenshot.read_bytes()
                ).hexdigest(),
            },
            "real_provider_check": {
                "status": "not_run",
                "reason": "No disposable active Evolution instance was supplied.",
            },
            "full_ac2102_closed": False,
            "platform_jobs_covered": False,
            "provider_active_reconciliation_covered": False,
        }
        args.result.parent.mkdir(parents=True, exist_ok=True)
        args.result.write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
