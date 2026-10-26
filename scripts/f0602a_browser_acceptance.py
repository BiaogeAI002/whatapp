"""Drive the F06.02A admin reply flow through Chrome DevTools."""

import argparse
import asyncio
import json
import os
import urllib.request
import uuid
from pathlib import Path
from typing import Any

import websockets
from t03_browser_acceptance import Browser


async def _set_textarea(browser: Browser, selector: str, value: str) -> None:
    await browser.evaluate(
        "(function(){"
        f"const e=document.querySelector({json.dumps(selector)});"
        'if(!e)throw Error("missing textarea "+'
        f"{json.dumps(selector)}"
        ");"
        'const setter=Object.getOwnPropertyDescriptor('
        'HTMLTextAreaElement.prototype,"value").set;'
        f"setter.call(e,{json.dumps(value)});"
        'e.dispatchEvent(new Event("input",{bubbles:true}));'
        "})()"
    )


async def _api(browser: Browser, path: str, init: dict[str, Any] | None = None) -> Any:
    return await browser.evaluate(
        "(async()=>{"
        f"const response=await fetch({json.dumps(path)},{json.dumps(init or {})});"
        "const body=await response.json().catch(()=>null);"
        "return {status:response.status,body};"
        "})()"
    )


def _assert_delivery_verdict(result: dict[str, Any]) -> None:
    """Require idempotent queueing and a real provider delivery acknowledgement."""
    expected = {
        "first_response_status": 202,
        "replay_response_status": 202,
        "replay_same_message": True,
    }
    for field, expected_value in expected.items():
        if result.get(field) != expected_value:
            raise AssertionError(
                f"{field}: expected {expected_value!r}, got {result.get(field)!r}"
            )
    message = result.get("final_message")
    status = message.get("status") if isinstance(message, dict) else None
    if status not in {"delivered", "read"}:
        raise AssertionError(
            f"final_message: expected delivered/read, got {message!r}"
        )


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:5174")
    parser.add_argument("--cdp-url", default="http://127.0.0.1:19223")
    parser.add_argument("--result", default="/tmp/f0602a-browser.json")
    parser.add_argument("--screenshot", default="/tmp/f0602a-browser.png")
    parser.add_argument("--verify-only", action="store_true")
    parser.add_argument("--contact-index", type=int, default=-1)
    parser.add_argument(
        "--expect-text",
        default="F06.02A browser acceptance 9c5f0288",
    )
    args = parser.parse_args()

    password = os.environ.get("F0602A_PASSWORD")
    tenant = os.environ.get("F0602A_TENANT", "acme-t04")
    username = os.environ.get("F0602A_USERNAME", "m-t04")
    if not password:
        raise SystemExit("F0602A_PASSWORD is required")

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
                "width": 1440,
                "height": 1180,
                "deviceScaleFactor": 1,
                "mobile": False,
            },
        )

        await browser.command("Page.navigate", {"url": f"{args.base_url}/login"})
        await browser.wait('!!document.querySelector("#tenant-code")')
        await browser.fill("#tenant-code", tenant)
        await browser.fill("#username", username)
        await browser.fill("#current-password", password)
        await browser.evaluate('document.querySelector("form").requestSubmit()')
        await browser.wait('location.pathname === "/"')

        await browser.command(
            "Page.navigate",
            {"url": f"{args.base_url}/conversations"},
        )
        await browser.wait(
            'document.body.innerText.includes("消息工作台") && '
            'document.body.innerText.includes("F06 · connected")'
        )
        await browser.wait(
            "[...document.querySelectorAll('.conversation-thread')].length > 0"
        )
        await browser.evaluate(
            "(function(){"
            "const rows=[...document.querySelectorAll('.conversation-thread')];"
            f"const row=rows.at({args.contact_index})||rows[0];"
            "if(!row)throw Error('no conversation row');row.click();"
            "})()"
        )
        await browser.wait(
            '!!document.querySelector(\'[aria-label="回复内容"] textarea\')'
        )
        await browser.wait(
            "[...document.querySelectorAll('button')].some("
            "e=>e.textContent.trim()==='发送回复')"
        )
        if args.verify_only:
            await browser.evaluate(
                "(function(){"
                "const e=[...document.querySelectorAll('button')].find("
                "e=>e.textContent.trim()==='刷新');"
                "if(e)e.click();"
                "})()"
            )
            await browser.wait(
                "(function(){"
                "const expected="
                f"{json.dumps(args.expect_text)};"
                "return [...document.querySelectorAll('.conversation-message')].some("
                "e=>e.querySelector('p')?.textContent?.trim()===expected);"
                "})()"
            )
            await browser.wait(
                "(function(){"
                "const expected="
                f"{json.dumps(args.expect_text)};"
                "const node=[...document.querySelectorAll('.conversation-message')].find("
                "e=>e.querySelector('p')?.textContent?.trim()===expected);"
                "return Boolean(node && node.innerText.includes('已读'));"
                "})()"
            )
            await browser.screenshot(args.screenshot)
            result = {
                "tenant": tenant,
                "username": username,
                "expected_text": args.expect_text,
                "read_visible": True,
                "screenshot": args.screenshot,
            }
            Path(args.result).write_text(
                json.dumps(result, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            print(json.dumps(result, ensure_ascii=False))
            return

        conversation_id = await browser.evaluate(
            "(async()=>{"
            "const result=await (await fetch('/api/v1/conversations?limit=100')).json();"
            "const selected=[...document.querySelectorAll('.conversation-thread')]"
            ".find(e=>e.classList.contains('selected'));"
            "const label=selected?.querySelector('strong')?.textContent?.trim();"
            "return result.data.find(e=>e.contact_display_name===label)?.id||"
            "result.data[0]?.id;"
            "})()"
        )
        if not conversation_id:
            raise AssertionError("conversation id not found")
        bases_response = await _api(
            browser,
            f"/api/v1/conversations/{conversation_id}/reply-bases",
        )
        assert bases_response["status"] == 200, bases_response
        bases = bases_response["body"]["data"]["bases"]
        assert bases, "no inbound reply basis"
        basis_id = bases[0]["id"]

        client_message_id = str(uuid.uuid4())
        text = f"F06.02A browser acceptance {client_message_id[:8]}"
        body = {
            "client_message_id": client_message_id,
            "kind": "text",
            "text": text,
            "purpose": "service",
            "business_basis": {
                "type": "inbound_reply",
                "id": basis_id,
            },
        }
        await browser.evaluate(
            f"window.__f0602aBody={json.dumps(body)}"
        )
        await browser.evaluate(
            "(function(){"
            "Object.defineProperty(globalThis.crypto,'randomUUID',{"
            f"configurable:true,value:()=>{json.dumps(client_message_id)}"
            "});"
            "})()"
        )
        await _set_textarea(
            browser,
            '[aria-label="回复内容"] textarea',
            text,
        )
        await browser.click("发送回复")
        await browser.wait(
            f"document.body.innerText.includes({json.dumps(text)})"
        )

        csrf_response = await _api(browser, "/api/v1/auth/csrf")
        csrf = csrf_response["body"]["data"]["token"]
        first_response = await _api(
            browser,
            f"/api/v1/conversations/{conversation_id}/messages",
            {
                "method": "POST",
                "headers": {
                    "Content-Type": "application/json",
                    "X-CSRF-Token": csrf,
                    "Idempotency-Key": client_message_id,
                },
                "body": json.dumps(body, ensure_ascii=False),
            },
        )
        assert first_response["status"] == 202, first_response
        replay_response = await _api(
            browser,
            f"/api/v1/conversations/{conversation_id}/messages",
            {
                "method": "POST",
                "headers": {
                    "Content-Type": "application/json",
                    "X-CSRF-Token": csrf,
                    "Idempotency-Key": f"{client_message_id}-replay",
                },
                "body": json.dumps(body, ensure_ascii=False),
            },
        )
        assert replay_response["status"] == 202, replay_response
        first_message = first_response["body"]["data"]
        replay_message = replay_response["body"]["data"]
        assert first_message["id"] == replay_message["id"]

        final_messages: dict[str, Any] = {}
        for _ in range(30):
            current = await _api(
                browser,
                f"/api/v1/conversations/{conversation_id}/messages?limit=100",
            )
            matched = next(
                (
                    row
                    for row in current["body"]["data"]
                    if row["id"] == first_message["id"]
                ),
                None,
            )
            final_messages = {
                "trace_id": current["body"]["trace_id"],
                "message": matched,
            }
            if matched and matched.get("status") in {"delivered", "read"}:
                break
            await asyncio.sleep(1)

        await browser.evaluate(
            "(function(){"
            "const e=[...document.querySelectorAll('button')].find("
            "e=>e.textContent.trim()==='刷新');"
            "if(e)e.click();"
            "})()"
        )
        await asyncio.sleep(1)
        await browser.screenshot(args.screenshot)
        result = {
            "tenant": tenant,
            "username": username,
            "conversation_id": conversation_id,
            "basis_id": basis_id,
            "client_message_id": client_message_id,
            "message_id": first_message["id"],
            "text": text,
            "ui_screenshot": args.screenshot,
            "first_response_status": first_response["status"],
            "replay_response_status": replay_response["status"],
            "replay_same_message": first_message["id"] == replay_message["id"],
            "final_message_trace_id": final_messages["trace_id"],
            "final_message": final_messages["message"],
        }
        _assert_delivery_verdict(result)
        Path(args.result).write_text(
            json.dumps(result, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
