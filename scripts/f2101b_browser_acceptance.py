"""Drive F21.01-B permission audit acceptance through Chrome DevTools."""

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
        "return {status:response.status,body};"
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
        csrf = await _api(browser, "/api/v1/auth/csrf")
        assert csrf["status"] == 200, csrf
        token = csrf["body"]["data"]["token"]

        updated = await _api(
            browser,
            f"/api/v1/roles/{seed['target_role_id']}",
            {
                "method": "PATCH",
                "headers": {
                    "Content-Type": "application/json",
                    "X-CSRF-Token": token,
                    "If-Match": f'"{seed["target_role_version"]}"',
                },
                "body": json.dumps(
                    {
                        "permission_codes": [],
                        "enabled": False,
                    }
                ),
            },
        )
        assert updated["status"] == 200, updated

        audit = await _api(
            browser,
            "/api/v1/audit-logs?action=role.update&limit=20",
        )
        assert audit["status"] == 200, audit
        rows = [
            row
            for row in audit["body"]["data"]
            if row["resource_id"] == seed["target_role_id"]
        ]
        assert len(rows) == 1, rows
        row = rows[0]
        assert row["actor_id"] == seed["admin_member_id"], row
        assert row["redacted_diff"] == {
            "changed_fields": ["permission_codes", "enabled"],
            "before": {
                "name": "F21.01-B revoke target",
                "permission_codes": ["files.write"],
                "enabled": True,
            },
            "after": {
                "name": "F21.01-B revoke target",
                "permission_codes": [],
                "enabled": False,
            },
        }, row

        await browser.command(
            "Page.navigate",
            {"url": f"{args.base_url}/audit-logs"},
        )
        await browser.wait(
            'document.body.innerText.includes("F21.01-A · connected")'
        )
        await browser.fill('[aria-label="审计动作"]', "role.update")
        await browser.click("查询")
        await browser.wait(
            "(function(){"
            f"return document.body.innerText.includes({json.dumps(seed['target_role_id'])})"
            "&&document.body.innerText.includes('role.update');"
            "})()"
        )
        await browser.evaluate(
            "(function(){"
            "const row=[...document.querySelectorAll('tbody tr')].find("
            f"e=>e.innerText.includes({json.dumps(seed['target_role_id'])}));"
            'if(!row)throw Error("missing audit row");'
            "const button=[...row.querySelectorAll('button')].find("
            "e=>e.textContent.trim()==='详情');"
            'if(!button)throw Error("missing detail button");button.click();'
            "})()"
        )
        await browser.wait(
            'document.body.innerText.includes("审计事件详情")'
            '&&document.body.innerText.includes("changed_fields")'
        )
        Path(args.screenshot).parent.mkdir(parents=True, exist_ok=True)
        await browser.screenshot(args.screenshot)

        page_text = await browser.evaluate("document.documentElement.innerText")
        forbidden = (
            seed["password"],
            seed["totp_secret"],
            token,
            "wa_session",
            "X-CSRF-Token",
        )
        assert all(value not in page_text for value in forbidden)
        evidence = {
            "tenant_code": seed["tenant_code"],
            "username": seed["username"],
            "actor_id": row["actor_id"],
            "target_role_id": seed["target_role_id"],
            "target_member_id": seed["target_member_id"],
            "action": row["action"],
            "result": row["result"],
            "trace_id": row["trace_id"],
            "changed_fields": row["redacted_diff"]["changed_fields"],
            "permission_before": row["redacted_diff"]["before"]["permission_codes"],
            "permission_after": row["redacted_diff"]["after"]["permission_codes"],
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
