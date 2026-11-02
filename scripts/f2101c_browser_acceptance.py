"""Drive F21.01-C authentication-failure audit acceptance through real Chrome."""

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


async def _login_request(
    browser: Browser,
    *,
    tenant_code: str,
    username: str,
    password: str,
) -> dict[str, Any]:
    return await _api(
        browser,
        "/api/v1/auth/login",
        {
            "method": "POST",
            "headers": {"Content-Type": "application/json"},
            "body": json.dumps(
                {
                    "tenant_code": tenant_code,
                    "username": username,
                    "password": password,
                }
            ),
        },
    )


async def _platform_login_request(
    browser: Browser,
    *,
    email: str,
    password: str,
) -> dict[str, Any]:
    return await _api(
        browser,
        "/api/v1/platform-auth/login",
        {
            "method": "POST",
            "headers": {"Content-Type": "application/json"},
            "body": json.dumps({"email": email, "password": password}),
        },
    )


async def _select_action(browser: Browser, label: str) -> None:
    await browser.evaluate(
        "(function(){"
        "const e=document.querySelector("
        "'.platform-audit-toolbar [aria-label=\"平台审计动作\"]');"
        'if(!e)throw Error("missing platform audit action select");'
        "e.closest('.el-select').querySelector('.el-select__wrapper').click();"
        "})()"
    )
    await browser.wait(
        f"[...document.querySelectorAll('.el-select-dropdown__item')]"
        f".some(e=>e.textContent.trim()==={json.dumps(label)})"
    )
    await browser.evaluate(
        "(function(){"
        f"const e=[...document.querySelectorAll('.el-select-dropdown__item')]"
        f".find(e=>e.textContent.trim()==={json.dumps(label)});e.click();"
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
        await browser.command(
            "Page.navigate",
            {"url": f"{args.base_url}/platform-audit-logs"},
        )
        await browser.wait(
            'document.body.innerText.includes("平台认证失败审计")'
        )

        password_failure = await _login_request(
            browser,
            tenant_code=seed["tenant_code"],
            username=seed["tenant_username"],
            password="wrong-f2101c-password",
        )
        assert password_failure["status"] == 401, password_failure

        tenant_challenge = await _login_request(
            browser,
            tenant_code=seed["tenant_code"],
            username=seed["tenant_username"],
            password=seed["tenant_password"],
        )
        assert tenant_challenge["status"] == 202, tenant_challenge
        current_code = pyotp.TOTP(seed["tenant_totp_secret"]).now()
        wrong_code = "000000" if current_code != "000000" else "999999"
        mfa_failure = await _api(
            browser,
            "/api/v1/auth/mfa/verify",
            {
                "method": "POST",
                "headers": {"Content-Type": "application/json"},
                "body": json.dumps(
                    {
                        "challenge_id": tenant_challenge["body"]["data"][
                            "challenge_id"
                        ],
                        "code": wrong_code,
                    }
                ),
            },
        )
        assert mfa_failure["status"] == 401, mfa_failure

        platform_attempts = []
        for _ in range(6):
            platform_attempts.append(
                await _platform_login_request(
                    browser,
                    email=seed["missing_platform_email"],
                    password="wrong-f2101c-platform-password",
                )
            )
        assert [item["status"] for item in platform_attempts] == [
            401,
            401,
            401,
            401,
            401,
            429,
        ], platform_attempts

        await _platform_ui_login(browser, seed)
        await browser.wait(
            'document.body.innerText.includes("F21.01-C · connected")'
            '&&document.body.innerText.includes("auth.mfa_failed")'
            '&&document.body.innerText.includes("auth.rate_limited")'
        )

        listed = await _api(
            browser,
            "/api/v1/platform-audit-logs?result=failure&limit=100",
        )
        assert listed["status"] == 200, listed
        assert listed["cacheControl"] == "private, no-store", listed
        rows = listed["body"]["data"]
        assert any(
            row["action"] == "auth.login_failed"
            and row["target_tenant_id"] == seed["tenant_id"]
            and row["redacted_metadata"]
            == {
                "realm": "tenant",
                "stage": "password",
                "reason": "invalid_password",
            }
            for row in rows
        ), rows
        assert any(
            row["action"] == "auth.login_failed"
            and row["target_tenant_id"] is None
            and row["redacted_metadata"]
            == {
                "realm": "platform",
                "stage": "password",
                "reason": "user_not_found",
            }
            for row in rows
        ), rows
        mfa_row = next(
            row
            for row in rows
            if row["action"] == "auth.mfa_failed"
            and row["target_tenant_id"] == seed["tenant_id"]
        )
        assert mfa_row["redacted_metadata"] == {
            "realm": "tenant",
            "stage": "mfa",
            "reason": "invalid_code",
        }, mfa_row
        limited_row = next(
            row for row in rows if row["action"] == "auth.rate_limited"
        )
        assert limited_row["target_tenant_id"] is None, limited_row
        assert limited_row["redacted_metadata"] == {
            "realm": "platform",
            "stage": "password",
            "reason": "throttle_locked",
        }, limited_row

        await _select_action(browser, "MFA 失败")
        await browser.fill('[aria-label="目标租户 ID"]', seed["tenant_id"])
        await browser.click("查询")
        await browser.wait(
            f"document.body.innerText.includes({json.dumps(mfa_row['trace_id'])})"
        )
        mutation_buttons = await browser.evaluate(
            "(function(){"
            "const labels=[...document.querySelectorAll('button')]"
            ".filter(e=>!!e.offsetParent).map(e=>e.textContent.trim());"
            "return labels.filter(label=>"
            "['删除','清空','导出审计','重试登录']"
            ".includes(label));"
            "})()"
        )
        assert mutation_buttons == [], mutation_buttons

        screenshot = Path(args.screenshot)
        screenshot.parent.mkdir(parents=True, exist_ok=True)
        await browser.screenshot(str(screenshot))
        page_text = await browser.evaluate("document.documentElement.innerText")
        serialized = json.dumps(listed, ensure_ascii=False)
        forbidden_values = [
            seed["tenant_username"],
            seed["tenant_password"],
            seed["tenant_totp_secret"],
            seed["platform_email"],
            seed["platform_password"],
            seed["platform_totp_secret"],
            seed["missing_platform_email"],
            "wa_platform_session",
            "X-CSRF-Token",
        ]
        assert all(value not in page_text for value in forbidden_values)
        assert all(value not in serialized for value in forbidden_values)

        await browser.command("Network.clearBrowserCookies")
        unauthorized = await _api(browser, "/api/v1/platform-audit-logs")
        assert unauthorized["status"] == 401, unauthorized

        evidence = {
            "tenant_code": seed["tenant_code"],
            "tenant_password_failure_status": password_failure["status"],
            "tenant_mfa_failure_status": mfa_failure["status"],
            "platform_attempt_statuses": [
                item["status"] for item in platform_attempts
            ],
            "platform_ui_login": True,
            "audit_row_count": len(rows),
            "audit_actions": sorted({row["action"] for row in rows}),
            "tenant_failure_audit_id": next(
                row["id"]
                for row in rows
                if row["action"] == "auth.login_failed"
                and row["target_tenant_id"] == seed["tenant_id"]
            ),
            "mfa_failure_audit_id": mfa_row["id"],
            "rate_limited_audit_id": limited_row["id"],
            "mfa_failure_trace_id": mfa_row["trace_id"],
            "audit_cache_control": listed["cacheControl"],
            "ui_filter_rows_visible": True,
            "mutation_buttons": mutation_buttons,
            "forbidden_values_absent": True,
            "unauthorized_after_cookie_clear": unauthorized["status"],
            "screenshot": str(screenshot),
            "screenshot_sha256": hashlib.sha256(
                screenshot.read_bytes()
            ).hexdigest(),
        }
        result = Path(args.result)
        result.parent.mkdir(parents=True, exist_ok=True)
        result.write_text(
            json.dumps(evidence, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(json.dumps(evidence, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
