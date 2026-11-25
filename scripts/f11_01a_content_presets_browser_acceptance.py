"""Verify F11.01 local content preset reuse in real Chrome."""

from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import json
import os
import urllib.request
from pathlib import Path

import websockets
from f11_01a_acceptance_common import load_seed
from f11_01a_browser_acceptance import _login
from t03_browser_acceptance import Browser


async def _api(browser: Browser, path: str) -> dict:
    return await browser.evaluate(
        "(async()=>{"
        f"const response=await fetch({json.dumps(path)},{{credentials:'include'}});"
        "if(!response.ok)throw Error('HTTP '+response.status);"
        "return await response.json();"
        "})()"
    )


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:5177")
    parser.add_argument("--cdp-url", default="http://127.0.0.1:19226")
    parser.add_argument("--seed", required=True)
    parser.add_argument("--result", required=True)
    parser.add_argument("--screenshot", required=True)
    args = parser.parse_args()

    seed = load_seed(Path(args.seed))
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    targets = json.load(opener.open(f"{args.cdp_url}/json/list"))
    target = next(item for item in targets if item["type"] == "page")
    suffix = str(os.getpid())
    preset_name = f"Preset acceptance {suffix}"
    campaign_name = f"Preset campaign {suffix}"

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
        await _login(
            browser,
            args.base_url,
            seed,
            seed["primary"]["tenant_code"],
        )

        await browser.command(
            "Page.navigate",
            {"url": f"{args.base_url}/campaigns"},
        )
        await browser.wait('document.body.innerText.includes("本地内容预设")')
        await browser.fill('[aria-label="预设名称"]', preset_name)
        await browser.fill('[aria-label="预设正文"]', "Hello {{first_name}} v1")
        await browser.fill('[aria-label="预设语言"]', "zh-CN")
        await browser.fill('[aria-label="预设变量"]', "first_name")
        await browser.click("保存预设")
        await browser.wait(
            f"document.body.innerText.includes({json.dumps(preset_name)})"
        )

        await browser.evaluate(
            "(function(){"
            "const row=[...document.querySelectorAll('tr')].find("
            f"row=>row.textContent.includes({json.dumps(preset_name)}));"
            'if(!row)throw Error("missing preset row");'
            'const button=[...row.querySelectorAll("button")].find('
            'item=>item.textContent.trim()==="选择");'
            'if(!button)throw Error("missing preset select");button.click();'
            "})()"
        )
        await browser.wait('document.body.innerText.includes("新建活动草稿")')
        await browser.fill('[aria-label="活动名称"]', campaign_name)
        await browser.fill('[aria-label="收件人标签"]', "vip")
        await browser.click("保存活动")
        await browser.wait(
            f"document.body.innerText.includes({json.dumps(campaign_name)})"
        )

        await browser.evaluate(
            "(function(){"
            "const row=[...document.querySelectorAll('tr')].find("
            f"row=>row.textContent.includes({json.dumps(preset_name)}));"
            'if(!row)throw Error("missing preset row");'
            'const button=[...row.querySelectorAll("button")].find('
            'item=>item.textContent.trim()==="编辑");'
            'if(!button)throw Error("missing preset edit");button.click();'
            "})()"
        )
        await browser.fill('[aria-label="预设正文"]', "Hello {{first_name}} v2")
        await browser.click("保存预设")
        await browser.wait(
            "(async()=>{"
            "const data=await (await fetch('/api/v1/content-presets?limit=100',"
            "{credentials:'include'})).json();"
            f"return data.data.some(row=>row.name==={json.dumps(preset_name)}"
            "&&row.version===2);"
            "})()"
        )

        presets = await _api(browser, "/api/v1/content-presets?limit=100")
        campaigns = await _api(browser, "/api/v1/campaigns?limit=100")
        preset = next(
            row for row in presets["data"] if row["name"] == preset_name
        )
        campaign = next(
            row for row in campaigns["data"] if row["name"] == campaign_name
        )
        assert preset["version"] == 2
        assert preset["provider_approved"] is False
        assert campaign["content_preset_id"] == preset["id"]
        assert campaign["content_preset_version"] == 1

        await browser.evaluate(
            "(function(){"
            "const row=[...document.querySelectorAll('tr')].find("
            f"row=>row.textContent.includes({json.dumps(campaign_name)}));"
            'if(!row)throw Error("missing campaign row");'
            'const button=[...row.querySelectorAll("button")].find('
            'item=>item.textContent.trim()==="编辑");'
            'if(!button)throw Error("missing campaign edit");button.click();'
            "})()"
        )
        await browser.wait(
            "(()=>{"
            'const area=document.querySelector(\'textarea[aria-label="固定预设快照"]\');'
            "return !!area&&area.value.includes('Hello {{first_name}} v1');"
            "})()"
        )
        campaign_dialog_body = await browser.evaluate("document.body.innerText")
        assert f"{preset_name} · v1" in campaign_dialog_body
        fixed_screenshot = await browser.command(
            "Page.captureScreenshot",
            {"format": "png", "captureBeyondViewport": True},
        )
        fixed_screenshot_bytes = base64.b64decode(fixed_screenshot["data"])
        Path(args.screenshot).write_bytes(fixed_screenshot_bytes)
        await browser.evaluate(
            "(function(){"
            "const button=[...document.querySelectorAll('.el-dialog button')].find("
            'item=>item.textContent.trim()==="取消");'
            'if(button)button.click();'
            "})()"
        )

        await browser.evaluate(
            "(function(){"
            "const row=[...document.querySelectorAll('tr')].find("
            f"row=>row.textContent.includes({json.dumps(preset_name)}));"
            'if(!row)throw Error("missing preset row");'
            'const button=[...row.querySelectorAll("button")].find('
            'item=>item.textContent.trim()==="归档");'
            'if(!button)throw Error("missing preset archive");button.click();'
            "})()"
        )
        await browser.wait(
            "(async()=>{"
            "const data=await (await fetch('/api/v1/content-presets?limit=100',"
            "{credentials:'include'})).json();"
            f"return data.data.some(row=>row.name==={json.dumps(preset_name)}"
            "&&!row.enabled);"
            "})()"
        )
        await browser.wait(
            "[...document.querySelectorAll('tr')].some("
            f"row=>row.textContent.includes({json.dumps(preset_name)})"
            "&&row.textContent.includes('已归档'))"
        )
        body = await browser.evaluate("document.body.innerText")
        assert "已归档" in body
        assert "计划发送" not in body
        assert "立即发送" not in body
        await asyncio.sleep(2.5)

        archived_screenshot = await browser.command(
            "Page.captureScreenshot",
            {"format": "png", "captureBeyondViewport": True},
        )
        archived_screenshot_bytes = base64.b64decode(archived_screenshot["data"])
        archived_path = Path(args.screenshot).with_name(
            f"{Path(args.screenshot).stem}-archived{Path(args.screenshot).suffix}"
        )
        archived_path.write_bytes(archived_screenshot_bytes)
        evidence = {
            "status": "passed",
            "preset": {
                "id": preset["id"],
                "version": preset["version"],
                "provider_approved": preset["provider_approved"],
                "archived": True,
            },
            "campaign": {
                "id": campaign["id"],
                "content_preset_id": campaign["content_preset_id"],
                "content_preset_version": campaign["content_preset_version"],
            },
            "scope_guard": {
                "media_controls": False,
                "schedule_or_send_controls": False,
            },
            "fixed_snapshot_screenshot_sha256": hashlib.sha256(
                fixed_screenshot_bytes
            ).hexdigest(),
            "archived_screenshot_sha256": hashlib.sha256(
                archived_screenshot_bytes
            ).hexdigest(),
        }
        Path(args.result).write_text(
            json.dumps(evidence, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(args.result)


if __name__ == "__main__":
    asyncio.run(main())
