"""Drive F21.01-D notification log and controlled retry acceptance in Chrome."""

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


async def _api(browser: Browser, path: str, init: dict[str, Any] | None = None):
    return await browser.evaluate(
        "(async()=>{const r=await fetch("
        f"{json.dumps(path)},{json.dumps(init or {})});const t=await r.text();"
        "let b=null;try{b=t?JSON.parse(t):null}catch{b=t}"
        "return {status:r.status,body:b,cache:r.headers.get('Cache-Control')};})()"
    )


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:5176")
    parser.add_argument("--cdp-url", default="http://127.0.0.1:19228")
    parser.add_argument("--seed", required=True)
    parser.add_argument("--result", required=True)
    parser.add_argument("--screenshot", required=True)
    args = parser.parse_args()
    seed = json.loads(Path(args.seed).read_text(encoding="utf-8"))
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    target = next(
        item for item in json.load(opener.open(f"{args.cdp_url}/json/list"))
        if item["type"] == "page"
    )
    async with websockets.connect(target["webSocketDebuggerUrl"], max_size=10_000_000) as ws:
        browser = Browser(ws)
        await browser.command("Page.enable")
        await browser.command("Runtime.enable")
        await browser.command("Network.enable")
        await browser.command("Network.clearBrowserCookies")
        await browser.command(
            "Emulation.setDeviceMetricsOverride",
            {
                "width": 1440,
                "height": 1000,
                "deviceScaleFactor": 1,
                "mobile": False,
            },
        )
        await browser.command("Page.navigate", {"url": f"{args.base_url}/login"})
        await browser.wait('!!document.querySelector("#tenant-code")')
        await browser.fill("#tenant-code", seed["tenant_code"])
        await browser.fill("#username", seed["username"])
        await browser.fill("#current-password", seed["password"])
        await browser.evaluate('document.querySelector("form").requestSubmit()')
        await browser.wait('!!document.querySelector("#mfa-code")')
        await browser.fill("#mfa-code", pyotp.TOTP(seed["totp_secret"]).now())
        await browser.click("验证并登录")
        await browser.wait('location.pathname === "/"')
        await browser.command("Page.navigate", {"url": f"{args.base_url}/notification-logs"})
        await browser.wait('document.body.innerText.includes("F21.01-D · connected")')
        await browser.wait('document.body.innerText.includes("f***@example.invalid")')

        await browser.evaluate(
            "(function(){const row=[...document.querySelectorAll('tr')]"
            ".find(e=>e.textContent.includes('f***@example.invalid'));"
            'if(!row)throw Error("missing failed row");'
            '[...row.querySelectorAll("button")].find(e=>e.textContent.trim()==="详情").click()})()'
        )
        await browser.wait(
            "[...document.querySelectorAll('button')].some("
            "e=>e.textContent.trim()==='受控重试')"
        )
        await browser.click("受控重试")
        await browser.wait(
            "[...document.querySelectorAll('button')].some("
            "e=>e.textContent.trim()==='确认重试')"
        )
        await browser.click("确认重试")
        await browser.wait('document.body.innerText.includes("等待投递")')

        listed = await _api(browser, "/api/v1/notification-logs?limit=100")
        assert listed["status"] == 200, listed
        assert listed["cache"] == "private, no-store", listed
        rows = listed["body"]["data"]
        failed = next(row for row in rows if row["id"] == seed["failed_id"])
        unknown = next(row for row in rows if row["id"] == seed["unknown_id"])
        accepted = next(row for row in rows if row["id"] == seed["accepted_id"])
        assert failed["status"] == "pending", failed
        assert unknown["status"] == "unknown" and unknown["retryable"] is False
        assert accepted["status"] == "accepted", accepted
        page_text = await browser.evaluate("document.documentElement.innerText")
        serialized = json.dumps(listed, ensure_ascii=False)
        forbidden_values = [
            seed["password"],
            seed["totp_secret"],
            "accepted-token",
            "failed-token",
            "unknown-token",
            "payload_ciphertext",
        ]
        assert all(value not in page_text for value in forbidden_values)
        assert all(value not in serialized for value in forbidden_values)

        screenshot = Path(args.screenshot)
        screenshot.parent.mkdir(parents=True, exist_ok=True)
        await browser.screenshot(str(screenshot))
        evidence = {
            "tenant_code": seed["tenant_code"],
            "accepted_status": accepted["status"],
            "failed_after_retry": failed["status"],
            "unknown_status": unknown["status"],
            "unknown_retryable": unknown["retryable"],
            "cache_control": listed["cache"],
            "screenshot": str(screenshot),
            "screenshot_sha256": hashlib.sha256(screenshot.read_bytes()).hexdigest(),
            "sensitive_values_absent": True,
        }
        Path(args.result).parent.mkdir(parents=True, exist_ok=True)
        Path(args.result).write_text(json.dumps(evidence, ensure_ascii=False, indent=2))
        print(json.dumps(evidence, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
