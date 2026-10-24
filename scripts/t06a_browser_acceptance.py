"""Drive T06-A1 quick reply acceptance through Chrome DevTools."""

import argparse
import asyncio
import json
import urllib.request
import uuid
from pathlib import Path
from typing import Any

import websockets
from t03_browser_acceptance import Browser


async def _set_value(browser: Browser, selector: str, value: str) -> None:
    await browser.evaluate(
        "(function(){"
        f"const e=document.querySelector({json.dumps(selector)});"
        "if(!e)throw Error('missing field '+"
        f"{json.dumps(selector)}"
        ");"
        "const proto=e instanceof HTMLTextAreaElement?"
        "HTMLTextAreaElement.prototype:HTMLInputElement.prototype;"
        "const setter=Object.getOwnPropertyDescriptor(proto,'value').set;"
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


async def _click_row_action(browser: Browser, row_text: str, action: str) -> None:
    await browser.evaluate(
        "(function(){"
        f"const row=[...document.querySelectorAll('tr')].find("
        f"e=>e.textContent.includes({json.dumps(row_text)}));"
        "if(!row)throw Error('missing row');"
        f"const button=[...row.querySelectorAll('button')].find("
        f"e=>e.textContent.trim()==={json.dumps(action)});"
        "if(!button)throw Error('missing row action');button.click();"
        "})()"
    )


async def _confirm_dialog(browser: Browser) -> None:
    await browser.evaluate(
        "(function(){"
        "const box=document.querySelector('.el-message-box');"
        "if(!box)throw Error('missing confirm dialog');"
        "const button=[...box.querySelectorAll('button')].find("
        "e=>e.classList.contains('el-button--primary'));"
        "if(!button)throw Error('missing confirm button');button.click();"
        "})()"
    )


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:5175")
    parser.add_argument("--cdp-url", default="http://127.0.0.1:19223")
    parser.add_argument("--result", default="/tmp/t06a-browser.json")
    parser.add_argument(
        "--screenshot",
        default="/tmp/t06a-quick-replies.png",
    )
    parser.add_argument(
        "--conversation-screenshot",
        default="/tmp/t06a-quick-reply-draft.png",
    )
    args = parser.parse_args()

    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    targets = json.load(opener.open(f"{args.cdp_url}/json/list"))
    target = next(item for item in targets if item["type"] == "page")
    suffix = uuid.uuid4().hex[:8]
    title = f"T06A 验收话术 {suffix}"
    updated_title = f"{title} 已更新"
    body = f"您好，这是 T06-A1 草稿话术 {suffix}。"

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
            'document.body.innerText.includes("话术库") || '
            'location.pathname === "/login"'
        )
        if await browser.evaluate('location.pathname === "/login"'):
            raise AssertionError("current browser session is not authenticated")

        await browser.wait(
            "document.body.innerText.includes('F07.02') && "
            "[...document.querySelectorAll('button')]"
            ".some(e=>e.textContent.trim()==='新建话术')"
        )
        await browser.click("新建话术")
        await browser.wait(
            "!!document.querySelector('[aria-label=\"话术标题\"]')"
        )
        await _set_value(browser, '[aria-label="话术标题"]', title)
        await _set_value(browser, '[aria-label="话术分类"]', "浏览器验收")
        await _set_value(browser, '[aria-label="话术正文"]', body)
        await browser.click("保存话术")
        await browser.wait(
            f"document.body.innerText.includes({json.dumps(title)})"
        )

        created_list = await _api(
            browser,
            f"/api/v1/quick-replies?q={title}&limit=100",
        )
        if created_list["status"] != 200 or len(created_list["body"]["data"]) != 1:
            raise AssertionError(f"quick reply create failed: {created_list}")
        created = created_list["body"]["data"][0]

        await _click_row_action(browser, title, "编辑")
        await browser.wait(
            "!!document.querySelector('[aria-label=\"话术标题\"]')"
        )
        await _set_value(browser, '[aria-label="话术标题"]', updated_title)
        updated_body = f"{body} 已更新。"
        await _set_value(browser, '[aria-label="话术正文"]', updated_body)
        await browser.click("保存话术")
        await browser.wait(
            f"document.body.innerText.includes({json.dumps(updated_title)})"
        )
        await browser.screenshot(args.screenshot)

        await browser.command(
            "Page.navigate",
            {"url": f"{args.base_url}/conversations"},
        )
        await browser.wait(
            "document.body.innerText.includes('消息工作台') && "
            "!!document.querySelector('[aria-label=\"选择话术\"]')"
        )
        conversations = await _api(
            browser,
            "/api/v1/conversations?limit=100",
        )
        if conversations["status"] != 200 or not conversations["body"]["data"]:
            raise AssertionError(f"conversation seed unavailable: {conversations}")
        conversation_id = conversations["body"]["data"][0]["id"]
        before_messages = await _api(
            browser,
            f"/api/v1/conversations/{conversation_id}/messages?limit=100",
        )
        if before_messages["status"] != 200:
            raise AssertionError(f"message read failed: {before_messages}")
        before_count = len(before_messages["body"]["data"])

        await _set_value(
            browser,
            '[aria-label="回复内容"] textarea',
            "已有草稿",
        )
        await browser.evaluate(
            "(function(){"
            "const e=document.querySelector('[aria-label=\"选择话术\"]');"
            f"e.value={json.dumps(created['id'])};"
            "e.dispatchEvent(new Event('change',{bubbles:true}));"
            "})()"
        )
        await browser.wait(
            'document.body.innerText.includes("当前草稿非空，确定替换为所选话术吗？")'
        )
        await _confirm_dialog(browser)
        await browser.wait(
            "document.querySelector('[aria-label=\"回复内容\"] textarea').value"
            f"==={json.dumps(updated_body)}"
        )
        after_messages = await _api(
            browser,
            f"/api/v1/conversations/{conversation_id}/messages?limit=100",
        )
        if after_messages["status"] != 200:
            raise AssertionError(f"post-insert message read failed: {after_messages}")
        after_count = len(after_messages["body"]["data"])
        if after_count != before_count:
            raise AssertionError(
                f"quick reply insertion created a message: {before_count}->{after_count}"
            )
        await browser.screenshot(args.conversation_screenshot)

        await browser.command(
            "Page.navigate",
            {"url": f"{args.base_url}/quick-replies"},
        )
        await browser.wait(
            f"document.body.innerText.includes({json.dumps(updated_title)})"
        )
        await _click_row_action(browser, updated_title, "停用")
        await browser.wait(
            'document.body.innerText.includes("停用后")'
        )
        await _confirm_dialog(browser)
        await browser.wait(
            "(function(){"
            f"const row=[...document.querySelectorAll('tr')].find("
            f"e=>e.textContent.includes({json.dumps(updated_title)}));"
            "return !!row&&row.textContent.includes('已停用');"
            "})()"
        )
        disabled_detail = await _api(
            browser,
            f"/api/v1/quick-replies/{created['id']}",
        )
        if (
            disabled_detail["status"] != 200
            or disabled_detail["body"]["data"]["enabled"] is not False
        ):
            raise AssertionError(f"quick reply disable failed: {disabled_detail}")
        await browser.screenshot(args.screenshot)

        result = {
            "authenticated": True,
            "quick_reply_id": created["id"],
            "created_title": title,
            "updated_title": updated_title,
            "disabled": True,
            "final_resource_enabled": disabled_detail["body"]["data"]["enabled"],
            "conversation_id": conversation_id,
            "message_count_before_insert": before_count,
            "message_count_after_insert": after_count,
            "draft_inserted_without_send": before_count == after_count,
            "screenshot": args.screenshot,
            "conversation_screenshot": args.conversation_screenshot,
        }
        Path(args.result).write_text(
            json.dumps(result, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
