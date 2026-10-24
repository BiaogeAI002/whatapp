"""Drive T05-C K conversation read acceptance through Chrome DevTools."""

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

import websockets
from t03_browser_acceptance import Browser
from t05a_browser_acceptance import _api, _curl_api
from t05b_browser_acceptance import _login

logger = logging.getLogger(__name__)


async def _create_key(
    browser: Browser,
    csrf: str,
    connection_id: str,
    key_name: str,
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
                    "scopes": ["messages.read"],
                    "resource_scope": {"connection_ids": [connection_id]},
                    "expires_at": (
                        datetime.now(UTC) + timedelta(days=1)
                    ).isoformat().replace("+00:00", "Z"),
                }
            ),
        },
    )
    if response["status"] != 201:
        raise AssertionError(f"messages.read key creation failed: {response}")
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
        raise AssertionError(f"K conversation key revoke failed: {response}")


def _query(path: str, values: dict[str, Any]) -> str:
    return f"{path}?{urllib.parse.urlencode(values)}"


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:5174")
    parser.add_argument("--api-url", default="http://127.0.0.1:8100")
    parser.add_argument("--cdp-url", default="http://127.0.0.1:19223")
    parser.add_argument("--result", default="/tmp/t05c-browser.json")
    parser.add_argument("--screenshot", default="/tmp/t05c-k-conversation.png")
    parser.add_argument(
        "--reuse-session",
        action="store_true",
        help="reuse the current authenticated Chrome session instead of logging in again",
    )
    args = parser.parse_args()

    password = os.environ.get("T05C_PASSWORD") or os.environ.get("T05A_PASSWORD")
    totp_secret = os.environ.get("T05C_TOTP_SECRET") or os.environ.get("T05A_TOTP_SECRET")
    if not args.reuse_session and (not password or not totp_secret):
        raise SystemExit("T05C_PASSWORD and T05C_TOTP_SECRET are required")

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
        if args.reuse_session:
            await browser.command("Page.navigate", {"url": args.base_url})
            await browser.wait('document.readyState === "complete"')
        else:
            await browser.command("Network.clearBrowserCookies")
            assert password is not None
            assert totp_secret is not None
            await _login(browser, args.base_url, password, totp_secret)

        csrf_response = await _api(browser, "/api/v1/auth/csrf")
        if csrf_response["status"] != 200:
            raise AssertionError(f"CSRF read failed: {csrf_response}")
        csrf = csrf_response["body"]["data"]["token"]
        m_conversations = await _api(browser, "/api/v1/conversations?limit=20")
        if m_conversations["status"] != 200 or not m_conversations["body"]["data"]:
            raise AssertionError(f"conversation seed unavailable: {m_conversations}")
        seeded_conversation = m_conversations["body"]["data"][0]
        connection_id = seeded_conversation["connection_id"]

        started = datetime.now(UTC) - timedelta(seconds=5)
        key_id = ""
        revoked = False
        try:
            key_name = f"T05C acceptance {os.getpid()}"
            issued = await _create_key(
                browser,
                csrf,
                connection_id,
                key_name,
            )
            key_id = issued["key"]["id"]
            secret = issued["secret"]
            if not secret:
                raise AssertionError("one-time API key secret missing")

            k_list = _curl_api(args.api_url, secret, "/api/v1/conversations")
            if k_list["status"] != 200 or not k_list["body"]["data"]:
                raise AssertionError(f"K conversation list failed: {k_list}")
            k_conversation = k_list["body"]["data"][0]
            if "unread_count" in k_conversation or "assigned_membership_id" in k_conversation:
                raise AssertionError("K conversation view exposes member-only fields")

            conversation_id = k_conversation["id"]
            external_chat_search = _curl_api(
                args.api_url,
                secret,
                _query(
                    "/api/v1/conversations",
                    {"q": k_conversation["external_chat_id"]},
                ),
            )
            k_detail = _curl_api(
                args.api_url,
                secret,
                f"/api/v1/conversations/{conversation_id}",
            )
            k_messages = _curl_api(
                args.api_url,
                secret,
                f"/api/v1/conversations/{conversation_id}/messages",
            )
            if k_messages["status"] != 200 or not k_messages["body"]["data"]:
                raise AssertionError(f"K message history failed: {k_messages}")
            message_id = k_messages["body"]["data"][0]["id"]
            k_message = _curl_api(
                args.api_url,
                secret,
                f"/api/v1/messages/{message_id}",
            )
            outside_id = str(uuid.uuid4())
            outside = _curl_api(
                args.api_url,
                secret,
                f"/api/v1/conversations/{outside_id}",
            )
            connections_denied = _curl_api(
                args.api_url,
                secret,
                "/api/v1/connections",
            )
            unread_denied = _curl_api(
                args.api_url,
                secret,
                "/api/v1/conversations?unread=true",
            )
            reply_bases_denied = _curl_api(
                args.api_url,
                secret,
                f"/api/v1/conversations/{conversation_id}/reply-bases",
            )
            send_denied = _curl_api(
                args.api_url,
                secret,
                f"/api/v1/conversations/{conversation_id}/messages",
                method="POST",
                body={},
            )
            if (
                external_chat_search["status"] != 200
                or external_chat_search["body"]["data"] != []
                or k_detail["status"] != 200
                or k_message["status"] != 200
                or outside["status"] != 404
                or connections_denied["status"] != 403
                or unread_denied["status"] != 403
                or reply_bases_denied["status"] != 401
                or send_denied["status"] != 401
            ):
                raise AssertionError(
                    "unexpected K statuses: "
                    f"detail={k_detail['status']} message={k_message['status']} "
                    f"outside={outside['status']} connections={connections_denied['status']} "
                    f"unread={unread_denied['status']} reply_bases={reply_bases_denied['status']} "
                    f"send={send_denied['status']}"
                )

            ended = datetime.now(UTC) + timedelta(seconds=2)
            request_result = await _api(
                browser,
                _query(
                    "/api/v1/api-requests",
                    {
                        "from": started.isoformat().replace("+00:00", "Z"),
                        "to": ended.isoformat().replace("+00:00", "Z"),
                        "key_id": key_id,
                        "limit": 20,
                    },
                ),
            )
            if request_result["status"] != 200:
                raise AssertionError(f"request audit read failed: {request_result}")
            request_rows = request_result["body"]["data"]
            routes = {
                row["route"]
                for row in request_rows
            }
            expected_routes = {
                "/api/v1/conversations",
                "/api/v1/conversations/{id}",
                "/api/v1/conversations/{id}/messages",
                "/api/v1/messages/{id}",
            }
            if not expected_routes <= routes:
                raise AssertionError(
                    f"conversation routes missing from audit: {expected_routes - routes}"
                )

            await browser.command(
                "Page.navigate",
                {"url": f"{args.base_url}/api-requests"},
            )
            await browser.wait('document.body.innerText.includes("API 调用记录")')
            await browser.wait(
                'document.body.innerText.includes("/api/v1/conversations/{id}/messages")'
            )
            page_text = await browser.evaluate("document.body.innerText")
            if secret in page_text:
                raise AssertionError("API key secret leaked into request page")
            await browser.screenshot(args.screenshot)

            await _revoke_key(browser, csrf, key_id)
            revoked = True
            after_revoke = _curl_api(
                args.api_url,
                secret,
                f"/api/v1/conversations/{conversation_id}",
            )
            if after_revoke["status"] != 401:
                raise AssertionError(f"revoked key still accepted: {after_revoke['status']}")

            result = {
                "mfa_verified": True,
                "conversation_id": conversation_id,
                "message_id": message_id,
                "k_list_status": k_list["status"],
                "external_chat_search_status": external_chat_search["status"],
                "external_chat_search_results": len(external_chat_search["body"]["data"]),
                "k_detail_status": k_detail["status"],
                "k_message_history_status": k_messages["status"],
                "k_message_detail_status": k_message["status"],
                "outside_conversation_status": outside["status"],
                "connections_without_scope_status": connections_denied["status"],
                "unread_filter_status": unread_denied["status"],
                "reply_bases_status": reply_bases_denied["status"],
                "send_status": send_denied["status"],
                "member_fields_hidden": True,
                "audited_routes": sorted(routes),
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
