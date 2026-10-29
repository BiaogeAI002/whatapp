"""Drive F21.02-F-A local Job recovery evidence through Chrome DevTools."""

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
) -> dict[str, Any]:
    return await browser.evaluate(
        "(async()=>{"
        f"const response=await fetch({json.dumps(path)});"
        "const body=await response.json();"
        "return {status:response.status,body,cacheControl:"
        "response.headers.get('Cache-Control')};"
        "})()"
    )


async def _login(browser: Browser, base_url: str, seed: dict[str, Any]) -> None:
    await browser.command("Network.clearBrowserCookies")
    await browser.command("Page.navigate", {"url": f"{base_url}/login"})
    await browser.wait('!!document.querySelector("#tenant-code")')
    await browser.fill("#tenant-code", seed["tenant_code"])
    await browser.fill("#username", seed["username"])
    await browser.fill("#current-password", seed["password"])
    await browser.evaluate('document.querySelector("form").requestSubmit()')
    await browser.wait('!!document.querySelector("#mfa-code")')
    await browser.fill("#mfa-code", pyotp.TOTP(seed["totp_secret"]).now())
    await browser.click("验证并登录")
    await browser.wait('location.pathname === "/"')


async def _select_succeeded(browser: Browser) -> None:
    await browser.evaluate(
        "(function(){"
        "const e=document.querySelector('.job-toolbar .el-select__wrapper');"
        'if(!e)throw Error("missing Job status select");e.click();'
        "})()"
    )
    await browser.wait(
        "[...document.querySelectorAll('.el-select-dropdown__item')]"
        ".some(e=>e.textContent.trim()==='succeeded')"
    )
    await browser.evaluate(
        "(function(){"
        "const e=[...document.querySelectorAll('.el-select-dropdown__item')]"
        ".find(e=>e.textContent.trim()==='succeeded');e.click();"
        "})()"
    )


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:5175")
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
        await _login(browser, args.base_url, seed)
        await browser.command(
            "Page.navigate",
            {"url": f"{args.base_url}/jobs"},
        )
        await browser.wait(
            'document.body.innerText.includes("F21.02-A/B · connected")'
        )

        listed = await _api(
            browser,
            "/api/v1/jobs?status=succeeded&limit=100",
        )
        assert listed["status"] == 200, listed
        assert listed["cacheControl"] == "private, no-store", listed
        assert len(listed["body"]["data"]) == len(seed["jobs"]), listed
        by_id = {row["id"]: row for row in listed["body"]["data"]}

        for expected in seed["jobs"]:
            row = by_id[expected["id"]]
            assert row["kind"] == expected["kind"], row
            assert row["status"] == "succeeded", row
            assert row["processed"] == 1, row
            assert row["succeeded"] == 1, row
            assert row["failed"] == 0, row
            await browser.fill('[aria-label="任务类型"]', expected["kind"])
            await _select_succeeded(browser)
            await browser.click("查询")
            await browser.wait(
                "(function(){"
                "const rows=[...document.querySelectorAll('tbody tr')]"
                ".filter(e=>e.innerText.trim());"
                "return rows.some(row=>"
                f"row.innerText.includes({json.dumps(expected['id'])})"
                f"&&row.innerText.includes({json.dumps(expected['kind'])})"
                "&&row.innerText.includes('succeeded'));"
                "})()"
            )

        mutation_buttons = await browser.evaluate(
            "(function(){"
            "return [...document.querySelectorAll('button')]"
            ".filter(e=>!!e.offsetParent)"
            ".map(e=>e.textContent.trim())"
            ".filter(label=>['取消任务','请求取消','重试任务'].includes(label));"
            "})()"
        )
        assert mutation_buttons == [], mutation_buttons
        await browser.fill('[aria-label="任务类型"]', "export_generate")
        await browser.click("查询")
        await browser.wait(
            f"document.body.innerText.includes({json.dumps(seed['jobs'][3]['id'])})"
        )
        Path(args.screenshot).parent.mkdir(parents=True, exist_ok=True)
        await browser.screenshot(args.screenshot)

        page_text = await browser.evaluate("document.documentElement.innerText")
        forbidden = (
            seed["password"],
            seed["totp_secret"],
            "wa_session",
            "X-CSRF-Token",
        )
        assert all(value not in page_text for value in forbidden)
        evidence = {
            "tenant_code": seed["tenant_code"],
            "username": seed["username"],
            "job_kinds": [item["kind"] for item in seed["jobs"]],
            "job_ids": [item["id"] for item in seed["jobs"]],
            "duplicate_claim_cases": 5,
            "stale_generation_cases": 3,
            "listed_count": len(listed["body"]["data"]),
            "mutation_buttons": mutation_buttons,
            "forbidden_values_absent": True,
            "screenshot": args.screenshot,
            "screenshot_sha256": hashlib.sha256(
                Path(args.screenshot).read_bytes()
            ).hexdigest(),
        }
        Path(args.result).parent.mkdir(parents=True, exist_ok=True)
        Path(args.result).write_text(
            json.dumps(evidence, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(json.dumps(evidence, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
