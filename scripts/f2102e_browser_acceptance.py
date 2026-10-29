"""Drive F21.02-E unknown message reconciliation through Chrome DevTools."""

import argparse
import asyncio
import hashlib
import json
import os
import subprocess
import sys
import urllib.request
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import websockets
from sqlalchemy import func, select
from t03_browser_acceptance import Browser

from app import db
from app.modules.connections.models import BusinessConnection  # noqa: F401
from app.modules.conversations.models import (
    DeliveryAttempt,
    Message,
    MessageReceipt,
    QuotaBucket,
    QuotaReservation,
)


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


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
    return csrf["body"]["data"]["token"]


async def _send(
    browser: Browser,
    seed: dict[str, Any],
    *,
    csrf: str,
    text: str,
) -> tuple[str, dict[str, Any]]:
    client_message_id = str(uuid.uuid4())
    response = await _api(
        browser,
        f"/api/v1/conversations/{seed['conversation_id']}/messages",
        {
            "method": "POST",
            "headers": {
                "Content-Type": "application/json",
                "X-CSRF-Token": csrf,
                "Idempotency-Key": client_message_id,
            },
            "body": json.dumps(
                {
                    "client_message_id": client_message_id,
                    "kind": "text",
                    "text": text,
                    "purpose": "service",
                    "business_basis": {
                        "type": "inbound_reply",
                        "id": seed["basis_id"],
                    },
                }
            ),
        },
    )
    assert response["status"] == 202, response
    return client_message_id, response["body"]["data"]


def _make_stale_submitting(
    tenant_id: str,
    message_ids: tuple[str, str],
) -> None:
    with db.session() as session:
        for message_id in message_ids:
            message = session.get(Message, (tenant_id, message_id))
            assert message is not None
            message.status = "submitting"
            message.dispatch_generation = 1
            message.version += 1
            session.add(
                DeliveryAttempt(
                    tenant_id=tenant_id,
                    message_id=message_id,
                    attempt=1,
                    dispatch_generation=1,
                    outcome=None,
                    rejection_retryable=False,
                    external_id=None,
                    error_code=None,
                    next_retry_at=None,
                    started_at=_now() - timedelta(minutes=5),
                    finished_at=None,
                )
            )
        session.commit()


def _run_reconciliation_worker() -> None:
    subprocess.run(
        [
            sys.executable,
            "-m",
            "app.workers.message_reconciliation_worker",
            "--once",
            "--older-than-seconds",
            "30",
        ],
        check=True,
        capture_output=True,
        text=True,
        env=os.environ.copy(),
    )


async def _reload_conversations(browser: Browser, base_url: str) -> None:
    await browser.command(
        "Page.navigate",
        {"url": f"{base_url}/conversations"},
    )
    await browser.wait(
        'document.body.innerText.includes("F06 · connected") && '
        "[...document.querySelectorAll('.conversation-message')].length >= 3"
    )


def _state(
    tenant_id: str,
    *,
    resolved_id: str,
    unresolved_id: str,
) -> dict[str, Any]:
    with db.session() as session:
        resolved = session.get(Message, (tenant_id, resolved_id))
        unresolved = session.get(Message, (tenant_id, unresolved_id))
        assert resolved is not None and unresolved is not None
        reservations = {
            reservation.operation_id: reservation
            for reservation in session.execute(
                select(QuotaReservation).where(
                    QuotaReservation.tenant_id == tenant_id,
                    QuotaReservation.operation_id.in_(
                        (resolved_id, unresolved_id)
                    ),
                )
            ).scalars()
        }
        bucket = session.execute(
            select(QuotaBucket).where(
                QuotaBucket.tenant_id == tenant_id,
                QuotaBucket.metric == "messages",
            )
        ).scalar_one()
        receipt_count = session.execute(
            select(func.count()).select_from(MessageReceipt).where(
                MessageReceipt.tenant_id == tenant_id
            )
        ).scalar_one()
        attempt_count = session.execute(
            select(func.count()).select_from(DeliveryAttempt).where(
                DeliveryAttempt.tenant_id == tenant_id,
                DeliveryAttempt.message_id.in_((resolved_id, unresolved_id)),
            )
        ).scalar_one()
    return {
        "resolved": {
            "status": resolved.status,
            "external_message_id": resolved.external_message_id,
            "error_code": resolved.error_code,
            "version": resolved.version,
        },
        "unresolved": {
            "status": unresolved.status,
            "external_message_id": unresolved.external_message_id,
            "error_code": unresolved.error_code,
            "version": unresolved.version,
        },
        "reservations": {
            "resolved": reservations[resolved_id].status,
            "unresolved": reservations[unresolved_id].status,
        },
        "bucket": {
            "reserved": bucket.reserved,
            "consumed": bucket.consumed,
            "limit": bucket.limit,
        },
        "receipt_count": receipt_count,
        "attempt_count": attempt_count,
    }


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:5174")
    parser.add_argument("--cdp-url", default="http://127.0.0.1:19226")
    parser.add_argument("--seed", required=True)
    parser.add_argument("--result", required=True)
    parser.add_argument("--screenshot", required=True)
    parser.add_argument(
        "--webhook-token",
        default=os.environ.get(
            "EVOLUTION_WEBHOOK_TOKEN",
            "wa-t03-local-webhook-token",
        ),
    )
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
        csrf = await _login(browser, args.base_url, seed)
        await browser.command(
            "Page.navigate",
            {"url": f"{args.base_url}/conversations"},
        )
        await browser.wait(
            'document.body.innerText.includes("F06 · connected")'
        )

        resolved_text = f"F21.02-E resolved {uuid.uuid4().hex[:8]}"
        unresolved_text = f"F21.02-E unresolved {uuid.uuid4().hex[:8]}"
        resolved_client_id, resolved = await _send(
            browser,
            seed,
            csrf=csrf,
            text=resolved_text,
        )
        unresolved_client_id, unresolved = await _send(
            browser,
            seed,
            csrf=csrf,
            text=unresolved_text,
        )
        _make_stale_submitting(
            seed["tenant_id"],
            (resolved["id"], unresolved["id"]),
        )
        _run_reconciliation_worker()
        await _reload_conversations(browser, args.base_url)
        await browser.wait(
            "(function(){"
            "const text=document.body.innerText;"
            f"return text.includes({json.dumps(resolved_text)})"
            f"&&text.includes({json.dumps(unresolved_text)})"
            '&&(text.match(/待对账/g)||[]).length>=2'
            "&&text.includes('不会自动重发，等待可信回执或 external ID');"
            "})()"
        )
        retry_buttons = await browser.evaluate(
            "[...document.querySelectorAll('button')]"
            ".filter(e=>['重试发送','重新发送'].includes(e.textContent.trim())).length"
        )
        assert retry_buttons == 0

        external_id = f"wamid.f2102e.{uuid.uuid4().hex}"
        webhook_payload = {
            "event": "messages.update",
            "instance": seed["instance"],
            "date_time": _now().isoformat() + "Z",
            "data": [
                {
                    "key": {
                        "id": external_id,
                        "remoteJid": seed["external_chat_id"],
                        "fromMe": True,
                    },
                    "correlationRef": resolved_client_id,
                    "update": {"status": 4},
                }
            ],
        }
        webhook = await browser.evaluate(
            "(async()=>{"
            f"const response=await fetch('/api/v1/webhooks/provider/{seed['connection_id']}',"
            "{method:'POST',headers:{'Content-Type':'application/json',"
            f"'X-WA-Webhook-Token':{json.dumps(args.webhook_token)}}},"
            "body:JSON.stringify("
            f"{json.dumps(webhook_payload)}"
            ")});"
            "return {status:response.status,body:await response.json()};"
            "})()"
        )
        assert webhook["status"] == 200, webhook
        await _reload_conversations(browser, args.base_url)
        await browser.wait(
            "(function(){"
            f"const resolved=[...document.querySelectorAll('.conversation-message')]"
            f".find(e=>e.querySelector('p')?.textContent==={json.dumps(resolved_text)});"
            f"const unresolved=[...document.querySelectorAll('.conversation-message')]"
            f".find(e=>e.querySelector('p')?.textContent==={json.dumps(unresolved_text)});"
            "return resolved?.innerText.includes('已读')"
            "&&unresolved?.innerText.includes('待对账');"
            "})()"
        )
        state = _state(
            seed["tenant_id"],
            resolved_id=resolved["id"],
            unresolved_id=unresolved["id"],
        )
        assert state["resolved"]["status"] == "read", state
        assert state["resolved"]["external_message_id"] == external_id, state
        assert state["unresolved"]["status"] == "unknown", state
        assert state["reservations"] == {
            "resolved": "consumed",
            "unresolved": "reconciliation_required",
        }, state
        assert state["bucket"]["reserved"] == 1, state
        assert state["bucket"]["consumed"] == 1, state
        assert state["receipt_count"] == 1, state
        assert state["attempt_count"] == 2, state

        page_text = await browser.evaluate("document.documentElement.innerText")
        forbidden_values = (
            seed["password"],
            csrf,
            args.webhook_token,
            "X-CSRF-Token",
            "X-WA-Webhook-Token",
        )
        assert all(value not in page_text for value in forbidden_values)
        Path(args.screenshot).parent.mkdir(parents=True, exist_ok=True)
        await browser.screenshot(args.screenshot)

        evidence = {
            "tenant_code": seed["tenant_code"],
            "username": seed["username"],
            "conversation_id": seed["conversation_id"],
            "resolved_message_id": resolved["id"],
            "unresolved_message_id": unresolved["id"],
            "worker_cli": "--once --older-than-seconds 30",
            "unknown_rendered": True,
            "reconciliation_explanation_rendered": True,
            "retry_buttons": retry_buttons,
            "trusted_correlation_status": webhook["status"],
            "resolved_state": state["resolved"],
            "unresolved_state": state["unresolved"],
            "reservation_states": state["reservations"],
            "quota_bucket": state["bucket"],
            "message_receipts": state["receipt_count"],
            "delivery_attempts": state["attempt_count"],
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
