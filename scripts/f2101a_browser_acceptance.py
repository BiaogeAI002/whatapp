"""Drive F21.01-A tenant audit acceptance through Chrome DevTools Protocol."""

import argparse
import asyncio
import hashlib
import json
import urllib.request
from datetime import UTC, datetime, timedelta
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


async def _csrf(browser: Browser) -> str:
    response = await _api(browser, "/api/v1/auth/csrf")
    assert response["status"] == 200, response
    return response["body"]["data"]["token"]


async def _login(
    browser: Browser,
    base_url: str,
    *,
    tenant_code: str,
    username: str,
    password: str,
    totp_secret: str | None,
) -> str:
    await browser.command("Network.clearBrowserCookies")
    await browser.command("Page.navigate", {"url": f"{base_url}/login"})
    await browser.wait('!!document.querySelector("#tenant-code")')
    await browser.fill("#tenant-code", tenant_code)
    await browser.fill("#username", username)
    await browser.fill("#current-password", password)
    await browser.evaluate('document.querySelector("form").requestSubmit()')
    if totp_secret is not None:
        await browser.wait('!!document.querySelector("#mfa-code")')
        await browser.fill("#mfa-code", pyotp.TOTP(totp_secret).now())
        await browser.click("验证并登录")
    await browser.wait('location.pathname === "/"')
    return await _csrf(browser)


async def _select_success_result(browser: Browser) -> None:
    await browser.evaluate(
        "(function(){"
        "const e=document.querySelector('.audit-toolbar .el-select__wrapper');"
        'if(!e)throw Error("missing audit result select");e.click();'
        "})()"
    )
    await browser.wait(
        "[...document.querySelectorAll('.el-select-dropdown__item')]"
        ".some(e=>e.textContent.trim()==='成功')"
    )
    await browser.evaluate(
        "(function(){"
        "const e=[...document.querySelectorAll('.el-select-dropdown__item')]"
        ".find(e=>e.textContent.trim()==='成功');e.click();"
        "})()"
    )


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:5174")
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

        csrf = await _login(
            browser,
            args.base_url,
            tenant_code=seed["tenant_code"],
            username=seed["approver_username"],
            password=seed["password"],
            totp_secret=seed["approver_totp_secret"],
        )
        expires_at = (
            datetime.now(UTC) + timedelta(hours=2)
        ).isoformat().replace("+00:00", "Z")
        approved = await _api(
            browser,
            f"/api/v1/support-access-requests/{seed['support_request_id']}/approve",
            {
                "method": "POST",
                "headers": {
                    "Content-Type": "application/json",
                    "X-CSRF-Token": csrf,
                    "If-Match": '"1"',
                },
                "body": json.dumps(
                    {
                        "allowed_actions": ["members.read"],
                        "resource_scope": {},
                        "expires_at": expires_at,
                    }
                ),
            },
        )
        assert approved["status"] == 201, approved

        listed = await _api(
            browser,
            "/api/v1/audit-logs?"
            f"actor={seed['approver_member_id']}"
            "&action=support_access.approve&result=success&limit=20",
        )
        assert listed["status"] == 200, listed
        assert listed["cacheControl"] == "private, no-store", listed
        rows = listed["body"]["data"]
        assert len(rows) == 1, rows
        audit = rows[0]
        assert audit["actor_id"] == seed["approver_member_id"], audit
        assert audit["action"] == "support_access.approve", audit
        assert audit["result"] == "success", audit
        assert audit["redacted_diff"]["allowed_actions"] == ["members.read"], audit
        assert audit["trace_id"] != "-", audit
        forbidden_keys = {
            "password",
            "token",
            "secret",
            "cookie",
            "authorization",
            "mfa",
            "otp",
        }
        assert not forbidden_keys.intersection(
            key.lower() for key in audit["redacted_diff"]
        ), audit

        await browser.command("Page.navigate", {"url": f"{args.base_url}/audit-logs"})
        await browser.wait(
            'document.body.innerText.includes("F21.01-A · connected")'
            '&&document.body.innerText.includes("support_access.approve")'
        )
        await browser.fill('[aria-label="审计主体 ID"]', seed["approver_member_id"])
        await browser.fill('[aria-label="审计动作"]', "support_access.approve")
        await _select_success_result(browser)
        await browser.click("查询")
        await browser.wait(
            'document.body.innerText.includes("support_access.approve")'
            f"&&document.body.innerText.includes({json.dumps(audit['trace_id'])})"
        )
        mutation_buttons = await browser.evaluate(
            "(function(){"
            "const labels=[...document.querySelectorAll('button')]"
            ".filter(e=>!!e.offsetParent)"
            ".map(e=>e.textContent.trim());"
            "return labels.filter(label=>"
            "['新建审计日志','编辑','删除','清空','导出审计']"
            ".includes(label));"
            "})()"
        )
        assert mutation_buttons == [], mutation_buttons

        Path(args.screenshot).parent.mkdir(parents=True, exist_ok=True)
        await browser.screenshot(args.screenshot)
        page_text = await browser.evaluate("document.documentElement.innerText")
        forbidden_values = [
            seed["password"],
            seed["approver_totp_secret"],
            seed["reader_totp_secret"],
            seed["other_totp_secret"],
            "wa_session",
            "X-CSRF-Token",
        ]
        assert all(value not in page_text for value in forbidden_values), forbidden_values
        assert all(
            value not in json.dumps(listed, ensure_ascii=False)
            for value in forbidden_values
        ), listed

        await _login(
            browser,
            args.base_url,
            tenant_code=seed["tenant_code"],
            username=seed["reader_username"],
            password=seed["password"],
            totp_secret=seed["reader_totp_secret"],
        )
        await browser.command("Page.navigate", {"url": f"{args.base_url}/audit-logs"})
        await browser.wait(
            'document.body.innerText.includes("support_access.approve")'
            '&&document.body.innerText.includes("F21.01-A · connected")'
        )

        await _login(
            browser,
            args.base_url,
            tenant_code=seed["tenant_code"],
            username=seed["denied_username"],
            password=seed["password"],
            totp_secret=None,
        )
        await browser.command("Page.navigate", {"url": f"{args.base_url}/audit-logs"})
        await browser.wait(
            'document.body.innerText.includes("缺少 audit.read 权限")'
        )
        denied = await _api(browser, "/api/v1/audit-logs")
        assert denied["status"] == 403, denied

        await _login(
            browser,
            args.base_url,
            tenant_code=seed["other_tenant_code"],
            username=seed["other_username"],
            password=seed["password"],
            totp_secret=seed["other_totp_secret"],
        )
        isolated = await _api(
            browser,
            f"/api/v1/audit-logs?actor={seed['approver_member_id']}",
        )
        assert isolated["status"] == 200, isolated
        assert isolated["body"]["data"] == [], isolated

        screenshot_sha256 = hashlib.sha256(
            Path(args.screenshot).read_bytes()
        ).hexdigest()
        evidence = {
            "tenant_code": seed["tenant_code"],
            "approver_username": seed["approver_username"],
            "approver_member_id": seed["approver_member_id"],
            "support_request_id": seed["support_request_id"],
            "approval_status": approved["status"],
            "audit_id": audit["id"],
            "audit_trace_id": audit["trace_id"],
            "audit_action": audit["action"],
            "audit_result": audit["result"],
            "audit_cache_control": listed["cacheControl"],
            "ui_filter_rows": len(rows),
            "mutation_buttons": mutation_buttons,
            "reader_page_visible": True,
            "no_permission_api_status": denied["status"],
            "cross_tenant_row_count": len(isolated["body"]["data"]),
            "forbidden_values_absent": True,
            "screenshot": args.screenshot,
            "screenshot_sha256": screenshot_sha256,
        }
        Path(args.result).parent.mkdir(parents=True, exist_ok=True)
        Path(args.result).write_text(
            json.dumps(evidence, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(json.dumps(evidence, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
