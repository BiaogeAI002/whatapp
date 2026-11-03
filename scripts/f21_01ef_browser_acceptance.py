"""Drive F21.01-E/F observability pages through real Chrome."""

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
    init: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return await browser.evaluate(
        "(async()=>{"
        f"const response=await fetch({json.dumps(path)},{json.dumps(init or {})});"
        "const text=await response.text();"
        "let body=null;try{body=text?JSON.parse(text):null}catch{body=text}"
        "return {status:response.status,body,"
        "cacheControl:response.headers.get('Cache-Control')};"
        "})()"
    )


async def _platform_ui_login(browser: Browser, seed: dict[str, Any]) -> None:
    await browser.wait(
        "[...document.querySelectorAll('button')]"
        ".some(e=>e.textContent.trim()==='平台登录')"
    )
    await browser.click("平台登录")
    await browser.wait("!!document.querySelector('.el-dialog input[type=\"email\"]')")
    await browser.fill('.el-dialog input[type="email"]', seed["platform_email"])
    await browser.fill(
        '.el-dialog input[type="password"]',
        seed["platform_password"],
    )
    await browser.click("登录并进入 MFA")
    await browser.wait(
        '!!document.querySelector('
        "'.el-dialog input[autocomplete=\"one-time-code\"]')"
    )
    await browser.fill(
        '.el-dialog input[autocomplete="one-time-code"]',
        pyotp.TOTP(seed["platform_totp_secret"]).now(),
    )
    await browser.click("验证平台会话")


async def _m_login(
    browser: Browser,
    base_url: str,
    seed: dict[str, Any],
) -> None:
    await browser.command("Network.clearBrowserCookies")
    await browser.command("Page.navigate", {"url": f"{base_url}/login"})
    await browser.wait('!!document.querySelector("#tenant-code")')
    await browser.fill("#tenant-code", seed["tenant_code"])
    await browser.fill("#username", seed["admin_username"])
    await browser.fill("#current-password", seed["admin_password"])
    await browser.evaluate('document.querySelector("form").requestSubmit()')
    await browser.wait('location.pathname === "/"')


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:5178")
    parser.add_argument("--cdp-url", default="http://127.0.0.1:19226")
    parser.add_argument("--seed", required=True)
    parser.add_argument("--result", required=True)
    parser.add_argument("--runtime-screenshot", required=True)
    parser.add_argument("--members-screenshot", required=True)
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
                "width": 1440,
                "height": 1180,
                "deviceScaleFactor": 1,
                "mobile": False,
            },
        )

        await browser.command("Page.navigate", {"url": f"{args.base_url}/runtime-logs"})
        await browser.wait('document.body.innerText.includes("运行日志")')
        await _platform_ui_login(browser, seed)
        await browser.wait(
            'document.body.innerText.includes("HTTP request finished")'
            '&&document.body.innerText.includes("Business request rejected")'
        )
        runtime_page_text = await browser.evaluate("document.documentElement.innerText")
        assert "raw-secret-value-must-not-leak" not in runtime_page_text
        assert "/api/v1/secret-should-not-leak" not in runtime_page_text
        runtime_api = await _api(
            browser,
            "/api/v1/platform-runtime-logs?limit=200",
        )
        assert runtime_api["status"] == 200, runtime_api
        assert runtime_api["cacheControl"] == "private, no-store", runtime_api
        runtime_rows = runtime_api["body"]["data"]
        runtime_requests = {row["request_id"] for row in runtime_rows}
        assert seed["runtime_request_ids"][0] in runtime_requests, runtime_rows
        assert seed["runtime_request_ids"][1] in runtime_requests, runtime_rows
        assert seed["runtime_request_ids"][2] in runtime_requests, runtime_rows
        serialized_runtime = json.dumps(runtime_rows, ensure_ascii=False)
        assert all(
            forbidden not in serialized_runtime
            for forbidden in (
                "raw-secret-value-must-not-leak",
                "/api/v1/secret-should-not-leak",
                '"msg"',
                '"path"',
            )
        )

        runtime_screenshot = Path(args.runtime_screenshot)
        runtime_screenshot.parent.mkdir(parents=True, exist_ok=True)
        await browser.screenshot(str(runtime_screenshot))

        await _m_login(browser, args.base_url, seed)
        await browser.command("Page.navigate", {"url": f"{args.base_url}/members"})
        await browser.wait(
            'document.body.innerText.includes("在线成员")'
            '&&document.body.innerText.includes("F21EF Online Admin")'
            '&&document.body.innerText.includes("F21EF Online Peer")'
        )
        members_page_text = await browser.evaluate("document.documentElement.innerText")
        online_card_text = await browser.evaluate(
            "(function(){"
            "const card=[...document.querySelectorAll('.el-card')]"
            ".find(e=>e.textContent.includes('在线成员'));"
            'if(!card)throw Error("missing online members card");'
            "return card.textContent;"
            "})()"
        )
        assert "本地演示" not in members_page_text
        assert seed["disabled_display_name"] not in online_card_text
        online_api = await _api(browser, "/api/v1/online-members?limit=200")
        assert online_api["status"] == 200, online_api
        assert online_api["cacheControl"] == "private, no-store", online_api
        online_rows = online_api["body"]["data"]
        online_ids = {row["id"] for row in online_rows}
        assert seed["admin_member_id"] in online_ids, online_rows
        assert seed["peer_member_id"] in online_ids, online_rows
        assert seed["disabled_member_id"] not in online_ids, online_rows
        assert all(
            set(row) == {"id", "display_name", "last_seen_at", "session_count"}
            for row in online_rows
        )

        members_screenshot = Path(args.members_screenshot)
        members_screenshot.parent.mkdir(parents=True, exist_ok=True)
        await browser.screenshot(str(members_screenshot))

        evidence = {
            "runtime_status": runtime_api["status"],
            "runtime_cache_control": runtime_api["cacheControl"],
            "runtime_request_ids_visible": sorted(
                runtime_requests.intersection(set(seed["runtime_request_ids"]))
            ),
            "runtime_secret_path_msg_absent": True,
            "online_status": online_api["status"],
            "online_cache_control": online_api["cacheControl"],
            "online_member_ids": sorted(online_ids),
            "disabled_member_absent": True,
            "demo_fallback_absent": True,
            "runtime_screenshot": str(runtime_screenshot),
            "runtime_screenshot_sha256": hashlib.sha256(
                runtime_screenshot.read_bytes()
            ).hexdigest(),
            "members_screenshot": str(members_screenshot),
            "members_screenshot_sha256": hashlib.sha256(
                members_screenshot.read_bytes()
            ).hexdigest(),
        }
        result = Path(args.result)
        result.parent.mkdir(parents=True, exist_ok=True)
        result.write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(evidence, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
