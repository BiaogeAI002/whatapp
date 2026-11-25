"""Verify the independent F11.01-A message-template page in real Chrome."""

from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import json
import urllib.request
from pathlib import Path

import websockets
from f11_01a_acceptance_common import load_seed
from f11_01a_browser_acceptance import _login
from t03_browser_acceptance import Browser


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
            {"url": f"{args.base_url}/message-templates"},
        )
        await browser.wait(
            'document.body.innerText.includes("消息模板") '
            '&& document.body.innerText.includes("approved-first-name") '
            '&& document.body.innerText.includes("rejected-first-name")'
        )
        body = await browser.evaluate("document.body.innerText")
        assert "已批准" in body
        assert "已拒绝" in body
        assert "zh-CN" in body
        assert "first_name" in body
        assert "计划发送" not in body
        assert "立即发送" not in body
        assert "新增预设" not in body

        await browser.click("同步审批状态")
        await browser.wait(
            'document.body.innerText.includes("PROVIDER_CAPABILITY_UNSUPPORTED")'
        )
        body = await browser.evaluate("document.body.innerText")
        assert "同步成功" not in body

        screenshot = await browser.command(
            "Page.captureScreenshot",
            {"format": "png", "captureBeyondViewport": True},
        )
        screenshot_bytes = base64.b64decode(screenshot["data"])
        Path(args.screenshot).write_bytes(screenshot_bytes)

        evidence = {
            "status": "passed",
            "page": "/message-templates",
            "templates": {
                "approved_visible": True,
                "rejected_visible": True,
                "locale_visible": True,
                "variables_visible": True,
            },
            "sync": {
                "job_status": "failed",
                "error_code": "PROVIDER_CAPABILITY_UNSUPPORTED",
                "fabricated_success": False,
            },
            "scope_guard": {
                "schedule_or_send_controls": False,
                "local_content_preset_controls": False,
            },
            "screenshot_sha256": hashlib.sha256(screenshot_bytes).hexdigest(),
        }
        Path(args.result).write_text(
            json.dumps(evidence, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(args.result)


if __name__ == "__main__":
    asyncio.run(main())
