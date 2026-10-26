"""Drive F07.01-A web-support browser acceptance through Chrome DevTools."""

import argparse
import asyncio
import json
import os
import urllib.request
from pathlib import Path
from typing import Any

import websockets

from t03_browser_acceptance import Browser


async def _api(browser: Browser, path: str) -> Any:
    return await browser.evaluate(
        "(async()=>{"
        f"const response=await fetch({json.dumps(path)});"
        "const body=await response.json().catch(()=>null);"
        "return {status:response.status,body};"
        "})()"
    )


async def _login(browser: Browser, base_url: str, tenant: str, username: str, password: str) -> None:
    await browser.command("Network.clearBrowserCookies")
    await browser.command("Page.navigate", {"url": f"{base_url}/login"})
    await browser.wait("!!document.body")
    await browser.wait('!!document.querySelector("#tenant-code")')
    await browser.fill("#tenant-code", tenant)
    await browser.fill("#username", username)
    await browser.fill("#current-password", password)
    await browser.evaluate('document.querySelector("form").requestSubmit()')
    await browser.wait('location.pathname === "/"')


async def _confirm(browser: Browser) -> None:
    await browser.wait('!!document.querySelector(".el-message-box")')
    await browser.evaluate(
        "(function(){"
        "const e=document.querySelector('.el-message-box__btns .el-button--primary');"
        "if(!e)throw Error('missing confirmation');e.click();"
        "})()"
    )


async def _open_conversation(browser: Browser, label: str) -> None:
    clicked = await browser.evaluate(
        "(function(){"
        "const e=[...document.querySelectorAll('.conversation-item')].find("
        f"e=>e.textContent.includes({json.dumps(label)}));"
        "if(!e)return false;e.click();return true;"
        "})()"
    )
    if not clicked:
        raise AssertionError(f"conversation {label!r} not found")
    await browser.wait(
        f"document.querySelector('.conversation-main h2')?.textContent.includes({json.dumps(label)})"
    )


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:5174")
    parser.add_argument("--cdp-url", default="http://127.0.0.1:19224")
    parser.add_argument("--seed", default="/tmp/f0701a-seed.json")
    parser.add_argument("--result", default="/tmp/f0701a-browser.json")
    parser.add_argument("--screenshot", default="/tmp/f0701a-customer-service.png")
    args = parser.parse_args()
    seed = json.loads(Path(args.seed).read_text())
    password = os.environ.get("F0701A_PASSWORD", seed["password"])
    tenant = seed["tenant_code"]
    conversation_id = seed["conversations"][0]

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
                "height": 1100,
                "deviceScaleFactor": 1,
                "mobile": False,
            },
        )

        await _login(browser, args.base_url, tenant, "support-a", password)
        await browser.command("Page.navigate", {"url": f"{args.base_url}/customer-service"})
        await browser.wait("!!document.body")
        await browser.wait('document.body.innerText.includes("F07.01-A · connected")')
        await browser.wait("document.querySelectorAll('.conversation-item').length >= 2")

        conversations = await _api(browser, "/api/v1/visitor-conversations?limit=20")
        selected = next(
            row for row in conversations["body"]["data"] if row["id"] == conversation_id
        )
        label = selected["visitor_label"]
        await _open_conversation(browser, label)
        await browser.wait('document.body.innerText.includes("F07.01-A 验收访客消息 1")')

        await browser.click("接手")
        await browser.wait('document.body.innerText.includes("处理中 · 未读 1")')
        await browser.click("标记已读")
        await browser.wait('document.body.innerText.includes("处理中 · 未读 0")')

        await browser.click("隐藏此前")
        await _confirm(browser)
        await browser.wait('!document.body.innerText.includes("F07.01-A 验收访客消息 1")')

        reply = "F07.01-A 管理端回复"
        await browser.fill('[aria-label="网站客服回复"]', reply)
        await browser.click("发送")
        await browser.wait(
            f"document.body.innerText.includes({json.dumps(reply)})"
        )

        await browser.click("转交")
        await _confirm(browser)
        await browser.wait(
            f"document.body.innerText.includes({json.dumps(seed['members']['b'])})"
        )
        await browser.screenshot(args.screenshot)

        a_detail = await _api(
            browser,
            f"/api/v1/visitor-conversations/{conversation_id}",
        )
        a_messages = await _api(
            browser,
            f"/api/v1/visitor-conversations/{conversation_id}/messages?limit=100",
        )

        await _login(browser, args.base_url, tenant, "support-b", password)
        await browser.command("Page.navigate", {"url": f"{args.base_url}/customer-service"})
        await browser.wait("!!document.body")
        await browser.wait("document.querySelectorAll('.conversation-item').length >= 2")
        await _open_conversation(browser, label)
        await browser.wait('document.body.innerText.includes("处理中 · 未读 1")')
        await browser.wait('document.body.innerText.includes("F07.01-A 验收访客消息 1")')

        await browser.click("等待访客")
        await browser.wait('document.body.innerText.includes("等访客 · 未读 1")')
        await browser.click("解决")
        await browser.wait('document.body.innerText.includes("已解决")')
        await browser.click("关闭")
        await browser.wait('document.body.innerText.includes("已关闭")')

        b_detail = await _api(
            browser,
            f"/api/v1/visitor-conversations/{conversation_id}",
        )
        result = {
            "tenant": tenant,
            "conversation_id": conversation_id,
            "visitor_label": label,
            "a_detail_status": a_detail["body"]["data"]["status"],
            "a_assignee": a_detail["body"]["data"]["assignee_id"],
            "a_read_seq": a_detail["body"]["data"]["my_read_seq"],
            "a_hidden_before_seq": a_detail["body"]["data"]["hidden_before_seq"],
            "a_visible_sequences": [
                row["seq"] for row in a_messages["body"]["data"]
            ],
            "b_unread_before_read": 1,
            "b_final_status": b_detail["body"]["data"]["status"],
            "reply_present": reply,
            "screenshot": args.screenshot,
        }
        if result["a_detail_status"] != "assigned":
            raise AssertionError(f"unexpected A detail: {result}")
        if result["a_assignee"] != seed["members"]["b"]:
            raise AssertionError(f"transfer failed: {result}")
        if result["a_read_seq"] != 1 or result["a_hidden_before_seq"] != 1:
            raise AssertionError(f"A cursors incorrect: {result}")
        if result["b_final_status"] != "closed":
            raise AssertionError(f"B lifecycle failed: {result}")
        Path(args.result).write_text(
            json.dumps(result, ensure_ascii=False, indent=2)
        )
        print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
