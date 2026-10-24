"""Drive T05-B request observability browser acceptance through Chrome DevTools."""

import argparse
import asyncio
import json
import logging
import os
import urllib.parse
import urllib.request
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pyotp
import websockets
from t03_browser_acceptance import Browser
from t05a_browser_acceptance import _api, _curl_api

logger = logging.getLogger(__name__)


async def _login(browser: Browser, base_url: str, password: str, totp_secret: str) -> None:
    await browser.command("Page.navigate", {"url": f"{base_url}/login"})
    await browser.wait('!!document.querySelector("#tenant-code")')
    await browser.fill("#tenant-code", "acme-t04")
    await browser.fill("#username", "dev-t05")
    await browser.fill("#current-password", password)
    await browser.evaluate('document.querySelector("form").requestSubmit()')
    await browser.wait('!!document.querySelector("#mfa-code")')
    await browser.fill("#mfa-code", pyotp.TOTP(totp_secret).now())
    await browser.click("验证并登录")
    await browser.wait('location.pathname === "/"')


async def _create_key(
    browser: Browser,
    csrf: str,
    connection_id: str,
    key_name: str,
    expires_at: str,
) -> dict[str, Any]:
    response = await _api(
        browser,
        "/api/v1/api-keys",
        {
            "method": "POST",
            "headers": {
                "Content-Type": "application/json",
                "X-CSRF-Token": csrf,
                "Idempotency-Key": str(uuid.uuid4()),
            },
            "body": json.dumps(
                {
                    "name": key_name,
                    "scopes": ["connections.read"],
                    "resource_scope": {"connection_ids": [connection_id]},
                    "expires_at": expires_at,
                }
            ),
        },
    )
    if response["status"] != 201:
        raise AssertionError(f"API key creation failed: {response}")
    return response["body"]["data"]


async def _revoke_key(browser: Browser, csrf: str, key_id: str) -> None:
    response = await _api(
        browser,
        f"/api/v1/api-keys/{key_id}",
        {
            "method": "DELETE",
            "headers": {"X-CSRF-Token": csrf},
        },
    )
    if response["status"] != 204:
        raise AssertionError(f"API key revoke failed: {response}")


def _query(path: str, values: dict[str, Any]) -> str:
    return f"{path}?{urllib.parse.urlencode(values)}"


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:5174")
    parser.add_argument("--api-url", default="http://127.0.0.1:8100")
    parser.add_argument("--cdp-url", default="http://127.0.0.1:19223")
    parser.add_argument("--result", default="/tmp/t05b-browser.json")
    parser.add_argument("--screenshot", default="/tmp/t05b-api-requests.png")
    args = parser.parse_args()

    password = os.environ.get("T05B_PASSWORD") or os.environ.get("T05A_PASSWORD")
    totp_secret = os.environ.get("T05B_TOTP_SECRET") or os.environ.get("T05A_TOTP_SECRET")
    if not password or not totp_secret:
        raise SystemExit("T05B_PASSWORD and T05B_TOTP_SECRET are required")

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
        await _login(browser, args.base_url, password, totp_secret)

        csrf_response = await _api(browser, "/api/v1/auth/csrf")
        if csrf_response["status"] != 200:
            raise AssertionError(f"CSRF read failed: {csrf_response}")
        csrf = csrf_response["body"]["data"]["token"]
        connections = await _api(browser, "/api/v1/connections")
        if connections["status"] != 200 or not connections["body"]["data"]:
            raise AssertionError(f"connection seed unavailable: {connections}")
        connection_id = connections["body"]["data"][0]["id"]

        started = datetime.now(UTC) - timedelta(seconds=5)
        key_id = ""
        revoked = False
        try:
            key_name = f"T05B acceptance {os.getpid()}"
            issued = await _create_key(
                browser,
                csrf,
                connection_id,
                key_name,
                (datetime.now(UTC) + timedelta(days=1)).isoformat().replace("+00:00", "Z"),
            )
            key_id = issued["key"]["id"]
            secret = issued["secret"]
            if not secret:
                raise AssertionError("one-time API key secret missing")

            k_ok = _curl_api(args.api_url, secret, "/api/v1/connections")
            missing_id = str(uuid.uuid4())
            k_missing = _curl_api(
                args.api_url,
                secret,
                f"/api/v1/connections/{missing_id}",
            )
            if k_ok["status"] != 200 or k_missing["status"] != 404:
                raise AssertionError(
                    f"unexpected K statuses: ok={k_ok['status']} missing={k_missing['status']}"
                )

            ended = datetime.now(UTC) + timedelta(seconds=2)
            window = {
                "from": started.isoformat().replace("+00:00", "Z"),
                "to": ended.isoformat().replace("+00:00", "Z"),
                "key_id": key_id,
                "limit": 20,
            }
            request_result = await _api(
                browser,
                _query("/api/v1/api-requests", window),
            )
            usage_result = await _api(
                browser,
                _query(
                    "/api/v1/api-usage",
                    {
                        **window,
                        "group_by": "route",
                        "limit": 10,
                    },
                ),
            )
            if request_result["status"] != 200 or usage_result["status"] != 200:
                raise AssertionError(
                    f"observability API failed: requests={request_result} usage={usage_result}"
                )
            request_rows = request_result["body"]["data"]
            request_statuses = sorted(row["status_code"] for row in request_rows)
            trace_ids = {
                row["trace_id"]
                for row in request_rows
            }
            expected_traces = {
                k_ok["body"]["trace_id"],
                k_missing["body"]["trace_id"],
            }
            if request_statuses != [200, 404]:
                raise AssertionError(f"unexpected request statuses: {request_statuses}")
            if not expected_traces <= trace_ids:
                raise AssertionError(
                    f"request traces missing: expected={expected_traces} actual={trace_ids}"
                )

            usage = usage_result["body"]["data"]
            if usage["totals"]["request_count"] != 2:
                raise AssertionError(f"unexpected usage totals: {usage['totals']}")
            if {
                group["group_key"]: group["request_count"]
                for group in usage["groups"]
            } != {
                "/api/v1/connections": 1,
                "/api/v1/connections/{id}": 1,
            }:
                raise AssertionError(f"unexpected usage groups: {usage['groups']}")

            await browser.command(
                "Page.navigate",
                {"url": f"{args.base_url}/api-requests"},
            )
            await browser.wait('document.body.innerText.includes("API 调用记录")')
            await browser.wait(
                'document.body.innerText.includes("/api/v1/connections")'
            )
            page_text = await browser.evaluate("document.body.innerText")
            if "观测窗口" not in page_text or "成功率" not in page_text:
                raise AssertionError("usage summary did not render")
            if secret in page_text:
                raise AssertionError("API key secret leaked into observability page")
            await browser.screenshot(args.screenshot)

            await _revoke_key(browser, csrf, key_id)
            revoked = True
            after_revoke = _curl_api(args.api_url, secret, "/api/v1/connections")
            if after_revoke["status"] != 401:
                raise AssertionError(f"revoked key still accepted: {after_revoke['status']}")

            result = {
                "mfa_verified": True,
                "request_count": len(request_rows),
                "request_statuses": request_statuses,
                "request_trace_ids": sorted(trace_ids),
                "usage_totals": usage["totals"],
                "usage_route_groups": usage["groups"],
                "page_rendered": True,
                "secret_leaked": False,
                "key_revoked": revoked,
                "revoked_key_status": after_revoke["status"],
                "screenshot": args.screenshot,
            }
            Path(args.result).write_text(
                json.dumps(result, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            print(json.dumps(result, ensure_ascii=False))
        finally:
            if key_id and not revoked:
                try:
                    await _revoke_key(browser, csrf, key_id)
                except Exception as exc:  # noqa: BLE001
                    logger.warning("acceptance key cleanup failed: %s", type(exc).__name__)


if __name__ == "__main__":
    asyncio.run(main())
