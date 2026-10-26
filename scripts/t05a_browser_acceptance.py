"""Drive T05-A API key browser acceptance through Chrome DevTools."""

import argparse
import asyncio
import json
import os
import subprocess
import urllib.request
from pathlib import Path
from typing import Any

import pyotp
import websockets
from t03_browser_acceptance import Browser


async def _api(browser: Browser, path: str, init: dict[str, Any] | None = None) -> Any:
    return await browser.evaluate(
        "(async()=>{"
        f"const response=await fetch({json.dumps(path)},{json.dumps(init or {})});"
        "const body=await response.json().catch(()=>null);"
        "return {status:response.status,body};"
        "})()"
    )


async def _m_plus_k_api(browser: Browser, secret: str, path: str) -> Any:
    return await _api(
        browser,
        path,
        {"headers": {"X-API-Key": secret}},
    )


def _curl_api(
    api_url: str,
    secret: str,
    path: str,
    *,
    method: str = "GET",
    body: dict[str, Any] | None = None,
) -> Any:
    config_lines = [
        f"header = {json.dumps(f'X-API-Key: {secret}')}",
        f"url = {json.dumps(f'{api_url}{path}')}",
        f"request = {json.dumps(method)}",
    ]
    if body is not None:
        config_lines.extend(
            [
                'header = "Content-Type: application/json"',
                f"data = {json.dumps(json.dumps(body, separators=(',', ':')))}",
            ]
        )
    completed = subprocess.run(
        [
            "curl",
            "--silent",
            "--show-error",
            "--connect-timeout",
            "5",
            "--max-time",
            "10",
            "--write-out",
            "\n%{http_code}",
            "--config",
            "-",
        ],
        input="\n".join(config_lines),
        text=True,
        capture_output=True,
        check=False,
    )
    if completed.returncode != 0:
        raise AssertionError(f"curl failed: {completed.stderr.strip()}")
    payload, status_text = completed.stdout.rsplit("\n", 1)
    status = int(status_text)
    response_body = json.loads(payload) if payload else None
    return {"status": status, "body": response_body}


def _assert_acceptance_statuses(result: dict[str, Any]) -> None:
    """Fail the run unless every frozen T05-A security boundary was observed."""
    expected = {
        "m_connection_status": 200,
        "k_connection_status": 200,
        "k_connection_count": 1,
        "ambiguous_m_plus_k_status": 401,
        "k_management_route_status": 401,
        "k_write_route_status": 401,
        "old_key_after_rotate_status": 401,
        "new_key_after_rotate_status": 200,
        "revoked_key_status": 401,
    }
    for field, expected_value in expected.items():
        if result.get(field) != expected_value:
            raise AssertionError(
                f"{field}: expected {expected_value}, got {result.get(field)!r}"
            )
    if not isinstance(result.get("m_connection_count"), int) or result[
        "m_connection_count"
    ] < 1:
        raise AssertionError(
            f"m_connection_count: expected at least 1, got {result.get('m_connection_count')!r}"
        )


async def _wait_for_secret(browser: Browser, previous: str | None = None) -> str:
    expression = (
        "(function(){"
        "const e=document.querySelector('.api-key-secret-box code');"
        "if(!e||e.offsetParent===null)return null;"
        "const value=e.textContent.trim();"
        f"return value && value!=={json.dumps(previous)} ? value : null;"
        "})()"
    )
    await browser.wait(f"!!{expression}")
    secret = await browser.evaluate(expression)
    if not isinstance(secret, str) or not secret:
        raise AssertionError("one-time secret did not become visible")
    return secret


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:5174")
    parser.add_argument("--api-url", default="http://127.0.0.1:8100")
    parser.add_argument("--cdp-url", default="http://127.0.0.1:19223")
    parser.add_argument("--result", default="/tmp/t05a-browser.json")
    parser.add_argument("--screenshot", default="/tmp/t05a-api-keys.png")
    args = parser.parse_args()

    password = os.environ.get("T05A_PASSWORD")
    totp_secret = os.environ.get("T05A_TOTP_SECRET")
    if not password or not totp_secret:
        raise SystemExit("T05A_PASSWORD and T05A_TOTP_SECRET are required")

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
        await browser.fill("#tenant-code", "acme-t04")
        await browser.fill("#username", "dev-t05")
        await browser.fill("#current-password", password)
        await browser.evaluate('document.querySelector("form").requestSubmit()')
        await browser.wait('!!document.querySelector("#mfa-code")')
        await browser.fill("#mfa-code", pyotp.TOTP(totp_secret).now())
        await browser.click("验证并登录")
        await browser.wait('location.pathname === "/"')

        await browser.command(
            "Page.navigate",
            {"url": f"{args.base_url}/api-keys"},
        )
        await browser.wait('document.body.innerText.includes("API 密钥")')
        await browser.wait(
            "[...document.querySelectorAll('button')].some("
            "e=>e.textContent.trim()==='创建密钥')"
        )
        await browser.click("创建密钥")
        await browser.wait('!!document.querySelector(".el-dialog input[maxlength=\\"80\\"]")')
        key_name = f"T05 acceptance {os.getpid()}"
        await browser.fill(
            '.el-dialog input[maxlength="80"]',
            key_name,
        )
        await browser.evaluate(
            "(function(){"
            "const e=document.querySelector('.el-dialog .el-select__wrapper');"
            'if(!e)throw Error("missing connection select");e.click();'
            "})()"
        )
        await browser.wait(
            "[...document.querySelectorAll('.el-select-dropdown__item')].length > 0"
        )
        await browser.evaluate(
            "(function(){"
            "const e=[...document.querySelectorAll('.el-select-dropdown__item')].at(-1);"
            "e.click();"
            "})()"
        )
        await browser.click("生成密钥")
        original_secret = await _wait_for_secret(browser)

        m_connections = await _api(browser, "/api/v1/connections")
        ambiguous_m_plus_k = await _m_plus_k_api(
            browser,
            original_secret,
            "/api/v1/connections",
        )
        k_connections = _curl_api(
            args.api_url,
            original_secret,
            "/api/v1/connections",
        )
        k_detail_denied = _curl_api(
            args.api_url,
            original_secret,
            "/api/v1/api-keys",
        )
        k_write_denied = _curl_api(
            args.api_url,
            original_secret,
            "/api/v1/connections",
            method="POST",
            body={},
        )
        await browser.click("我已保存")
        await browser.wait(
            "(function(){"
            "const e=document.querySelector('.api-key-secret-box code');"
            "return !e || !e.textContent.trim();"
            "})()"
        )

        rotate = await browser.evaluate(
            "(function(){"
            "const row=[...document.querySelectorAll('tr')].find("
            f"e=>e.textContent.includes({json.dumps(key_name)}));"
            "if(!row)return false;"
            "const e=[...row.querySelectorAll('button')].find("
            "e=>e.textContent.trim()==='轮换');"
            "if(!e)return false;e.click();return true;"
            "})()"
        )
        if not rotate:
            raise AssertionError("rotate action missing")
        rotated_secret = await _wait_for_secret(browser, original_secret)
        old_key = _curl_api(args.api_url, original_secret, "/api/v1/connections")
        new_key = _curl_api(args.api_url, rotated_secret, "/api/v1/connections")
        await browser.click("我已保存")

        revoke = await browser.evaluate(
            "(function(){"
            "const row=[...document.querySelectorAll('tr')].find("
            f"e=>e.textContent.includes({json.dumps(key_name)}));"
            "if(!row)return false;"
            "const e=[...row.querySelectorAll('button')].find("
            "e=>e.textContent.trim()==='撤销');"
            "if(!e)return false;e.click();return true;"
            "})()"
        )
        if not revoke:
            raise AssertionError("revoke action missing")
        await browser.wait('!!document.querySelector(".el-message-box")')
        await browser.evaluate(
            "(function(){"
            "const e=document.querySelector('.el-message-box__btns .el-button--primary');"
            "if(!e)throw Error('missing confirm');e.click();"
            "})()"
        )
        await browser.wait(
            "(function(){"
            "const row=[...document.querySelectorAll('tr')].find("
            f"e=>e.textContent.includes({json.dumps(key_name)}));"
            "return !!row && row.textContent.includes('已撤销') && "
            "![...row.querySelectorAll('button')].some("
            "e=>e.textContent.trim()==='撤销');"
            "})()"
        )
        revoked_key = _curl_api(args.api_url, rotated_secret, "/api/v1/connections")
        await browser.screenshot(args.screenshot)

        result = {
            "mfa_verified": True,
            "m_connection_status": m_connections["status"],
            "m_connection_count": len(m_connections["body"]["data"]),
            "k_connection_status": k_connections["status"],
            "k_connection_count": len(k_connections["body"]["data"]),
            "ambiguous_m_plus_k_status": ambiguous_m_plus_k["status"],
            "k_management_route_status": k_detail_denied["status"],
            "k_write_route_status": k_write_denied["status"],
            "old_key_after_rotate_status": old_key["status"],
            "new_key_after_rotate_status": new_key["status"],
            "revoked_key_status": revoked_key["status"],
            "secret_cleared_after_modal": True,
            "screenshot": args.screenshot,
        }
        _assert_acceptance_statuses(result)
        Path(args.result).write_text(
            json.dumps(result, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
