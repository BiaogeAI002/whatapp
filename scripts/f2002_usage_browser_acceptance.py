"""Verify F20.02 tenant storage usage through real Chrome and MySQL."""

import argparse
import asyncio
import json
import urllib.request
from pathlib import Path
from typing import Any

import websockets
from t03_browser_acceptance import Browser


async def _api(
    browser: Browser,
    path: str,
) -> dict[str, Any]:
    return await browser.evaluate(
        "(async()=>{"
        f"const response=await fetch({json.dumps(path)});"
        "const text=await response.text();"
        "let body=null;try{body=text?JSON.parse(text):null}catch{body=text}"
        "return {status:response.status,body};"
        "})()"
    )


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:5173")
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
        await browser.command("Network.clearBrowserCookies")
        await browser.command(
            "Emulation.setDeviceMetricsOverride",
            {
                "width": 1800,
                "height": 1100,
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
        await browser.wait('location.pathname === "/"')
        await browser.command("Page.navigate", {"url": f"{args.base_url}/files"})
        await browser.wait(
            'document.body.innerText.includes("全租户已存储字节")'
            '&&document.body.innerText.includes("f2002-usage-ready-00.csv")'
        )

        api_usage = await _api(browser, "/api/v1/files/usage")
        assert api_usage["status"] == 200, api_usage
        assert api_usage["body"]["data"] == seed["expected"], api_usage

        first_page = await _api(browser, "/api/v1/files?limit=20")
        assert first_page["status"] == 200, first_page
        assert len(first_page["body"]["data"]) == seed["first_page_rows"]

        all_files = await _api(browser, "/api/v1/files?limit=100")
        assert all_files["status"] == 200, all_files
        assert len(all_files["body"]["data"]) == seed["visible_total_rows"]

        kpis = await browser.evaluate(
            "[...document.querySelectorAll('.content-kpis strong')]"
            ".map(item=>item.textContent.trim())"
        )
        assert kpis == ["23", "1", "0", "290 B"], kpis
        no_demo = await browser.evaluate(
            '!document.body.innerText.includes("演示工作空间")'
        )
        assert no_demo is True

        Path(args.screenshot).parent.mkdir(parents=True, exist_ok=True)
        await browser.screenshot(args.screenshot)
        evidence = {
            "tenant_code": seed["tenant_code"],
            "username": seed["username"],
            "api_status": api_usage["status"],
            "api_usage": api_usage["body"]["data"],
            "kpi_values": kpis,
            "first_page_rows": len(first_page["body"]["data"]),
            "visible_total_rows": len(all_files["body"]["data"]),
            "pending_and_deleted_excluded": True,
            "tenant_b_expected": seed["tenant_b_expected"],
            "demo_fallback_absent": no_demo,
        }
        Path(args.result).parent.mkdir(parents=True, exist_ok=True)
        Path(args.result).write_text(
            json.dumps(evidence, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(json.dumps(evidence, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
