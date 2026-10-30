"""Verify F21.02-I provider reconciliation through the real conversations page."""

import argparse
import asyncio
import hashlib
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


async def _login(browser: Browser, base_url: str, seed: dict[str, Any]) -> str:
    await browser.command("Network.clearBrowserCookies")
    await browser.command("Page.navigate", {"url": f"{base_url}/login"})
    await browser.wait('!!document.querySelector("#tenant-code")')
    await browser.fill("#tenant-code", seed["tenant_code"])
    await browser.fill("#username", seed["username"])
    await browser.fill("#current-password", seed["password"])
    await browser.evaluate('document.querySelector("form").requestSubmit()')
    await browser.wait('location.pathname === "/"')
    csrf = await _api(browser, "/api/v1/auth/csrf")
    assert csrf["status"] == 200, csrf
    return str(csrf["body"]["data"]["token"])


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
        csrf = await _login(browser, args.base_url, seed)
        await browser.command(
            "Page.navigate",
            {"url": f"{args.base_url}/conversations"},
        )
        await browser.wait(
            'document.body.innerText.includes("F06 · connected") && '
            "[...document.querySelectorAll('.conversation-message')].length >= 3"
        )
        page_state = await browser.evaluate(
            "(function(){"
            "const messages=[...document.querySelectorAll('.conversation-message')];"
            "const read=messages.find("
            "e=>e.querySelector('p')?.textContent==='F21.02-I provider acceptance 2');"
            "const unknown=messages.find("
            "e=>e.querySelector('p')?.textContent==='F21.02-I provider acceptance 3');"
            "return {"
            "read_text:read?.innerText||'',"
            "unknown_text:unknown?.innerText||'',"
            "retry_buttons:[...document.querySelectorAll('button')]"
            ".filter(e=>['重试发送','重新发送'].includes(e.textContent.trim())).length,"
            "page_text:document.documentElement.innerText"
            "};"
            "})()"
        )
        assert "已读" in page_state["read_text"], page_state
        assert "待对账" in page_state["unknown_text"], page_state
        assert page_state["retry_buttons"] == 0, page_state
        forbidden_presence = {
            "password": seed["password"] in page_state["page_text"],
            "csrf": csrf in page_state["page_text"],
            "provider_external_id_prefix": (
                "wamid.f2102i." in page_state["page_text"]
            ),
            "csrf_header_name": "X-CSRF-Token" in page_state["page_text"],
        }
        assert not any(forbidden_presence.values()), forbidden_presence

        screenshot = Path(args.screenshot)
        screenshot.parent.mkdir(parents=True, exist_ok=True)
        await browser.screenshot(str(screenshot))
        result_path = Path(args.result)
        evidence = json.loads(result_path.read_text(encoding="utf-8"))
        evidence["browser_acceptance"] = {
            "status": "passed",
            "base_url": args.base_url,
            "read_status_rendered": True,
            "unknown_status_rendered": True,
            "reconciliation_copy_rendered": "待对账" in page_state["unknown_text"],
            "retry_buttons": page_state["retry_buttons"],
            "forbidden_values_absent": True,
            "forbidden_value_checks": forbidden_presence,
            "screenshot": args.screenshot,
            "screenshot_sha256": hashlib.sha256(
                screenshot.read_bytes()
            ).hexdigest(),
        }
        result_path.write_text(
            json.dumps(evidence, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(json.dumps(evidence["browser_acceptance"], ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
