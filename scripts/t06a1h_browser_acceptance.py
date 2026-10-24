"""Drive T06-A1H cursor, pagination and composer search acceptance."""

import argparse
import asyncio
import json
import urllib.request
from pathlib import Path
from typing import Any

import websockets
from t03_browser_acceptance import Browser


async def _set_value(browser: Browser, selector: str, value: str) -> None:
    await browser.evaluate(
        "(function(){"
        f"const e=document.querySelector({json.dumps(selector)});"
        "if(!e)throw Error('missing field');"
        "const setter=Object.getOwnPropertyDescriptor("
        "HTMLInputElement.prototype,'value').set;"
        f"setter.call(e,{json.dumps(value)});"
        "e.dispatchEvent(new Event('input',{bubbles:true}));"
        "})()"
    )


async def _api(browser: Browser, path: str) -> dict[str, Any]:
    return await browser.evaluate(
        "(async()=>{"
        f"const r=await fetch({json.dumps(path)},{{credentials:'include'}});"
        "const b=await r.json().catch(()=>null);"
        "return {status:r.status,body:b};"
        "})()"
    )


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:5175")
    parser.add_argument("--cdp-url", default="http://127.0.0.1:19223")
    parser.add_argument("--result", default="/tmp/t06a1h-browser.json")
    parser.add_argument(
        "--screenshot",
        default="/tmp/t06a1h-quick-replies-page.png",
    )
    args = parser.parse_args()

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

        await browser.command(
            "Page.navigate",
            {"url": f"{args.base_url}/quick-replies"},
        )
        await browser.wait(
            'document.body.innerText.includes("话术库") && '
            "[...document.querySelectorAll('button')]"
            ".some(e=>e.textContent.trim()==='加载更多话术')"
        )
        first_page_rows = await browser.evaluate(
            "document.querySelectorAll('.el-table__body tbody tr').length"
        )
        if first_page_rows != 100:
            raise AssertionError(f"expected 100 first-page rows, got {first_page_rows}")

        await browser.click("加载更多话术")
        await browser.wait(
            "document.querySelectorAll('.el-table__body tbody tr').length>100"
        )
        after_more_rows = await browser.evaluate(
            "document.querySelectorAll('.el-table__body tbody tr').length"
        )

        cursor_page = await _api(
            browser,
            "/api/v1/quick-replies?q=T06AH&limit=1",
        )
        cursor = cursor_page["body"]["page"]["next_cursor"]
        if cursor_page["status"] != 200 or not cursor:
            raise AssertionError(f"cursor page failed: {cursor_page}")
        changed_filter = await _api(
            browser,
            "/api/v1/quick-replies?q=Different&limit=1"
            f"&cursor={cursor}",
        )
        if changed_filter["status"] != 400:
            raise AssertionError(f"cursor was not filter-bound: {changed_filter}")
        await browser.screenshot(args.screenshot)

        await browser.command(
            "Page.navigate",
            {"url": f"{args.base_url}/conversations"},
        )
        await browser.wait(
            'document.body.innerText.includes("消息工作台") && '
            '!!document.querySelector(\'[aria-label="搜索话术"]\')'
        )
        await _set_value(browser, '[aria-label="搜索话术"]', "T06AH-101")
        await browser.click("搜索话术")
        await browser.wait(
            "(function(){"
            "const e=document.querySelector('[aria-label=\"选择话术\"]');"
            "return !!e&&[...e.options].some(o=>o.textContent.includes('T06AH-101'));"
            "})()"
        )
        matched_options = await browser.evaluate(
            "(function(){"
            "const e=document.querySelector('[aria-label=\"选择话术\"]');"
            "return [...e.options].filter(o=>o.textContent.includes('T06AH-101')).length;"
            "})()"
        )

        result = {
            "authenticated": True,
            "first_page_rows": first_page_rows,
            "after_load_more_rows": after_more_rows,
            "cursor_filter_mismatch_status": changed_filter["status"],
            "composer_search_match": matched_options,
            "screenshot": args.screenshot,
        }
        Path(args.result).write_text(
            json.dumps(result, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
