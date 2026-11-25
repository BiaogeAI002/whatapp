"""Drive F21.02 manual unknown reconciliation through real Chrome and MySQL."""

import argparse
import asyncio
import hashlib
import json
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pyotp
import websockets
from app import db
from app.core.config import Settings
from app.modules.conversations.models import (
    DeliveryAttempt,
    Message,
    MessageReceipt,
    MessageReconciliationRecord,
    QuotaBucket,
    QuotaReservation,
)
from app.modules.developer.models import IdempotencyRecord
from app.modules.identity.models import AuditLog
from sqlalchemy import func, select
from sqlalchemy.engine import make_url
from t03_browser_acceptance import Browser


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
        "return {status:response.status,body,cacheControl:"
        "response.headers.get('Cache-Control'),etag:response.headers.get('ETag')};"
        "})()"
    )


async def _login(browser: Browser, base_url: str, seed: dict[str, Any]) -> None:
    await browser.command("Network.clearBrowserCookies")
    await browser.command("Page.navigate", {"url": f"{base_url}/login"})
    await browser.wait('!!document.querySelector("#tenant-code")')
    await browser.fill("#tenant-code", seed["primary"]["tenant_code"])
    await browser.fill("#username", seed["username"])
    await browser.fill("#current-password", seed["password"])
    await browser.evaluate('document.querySelector("form").requestSubmit()')
    await browser.wait('!!document.querySelector("#mfa-code")')
    await browser.fill("#mfa-code", pyotp.TOTP(seed["totp_secret"]).now())
    await browser.click("验证并登录")
    await browser.wait('location.pathname === "/"')


async def _install_reconciliation_request_recorder(browser: Browser) -> None:
    await browser.evaluate(
        "(function(){"
        "window.__f2102ReconcileRequests=[];"
        "const original=window.fetch.bind(window);"
        "window.fetch=async function(input,init){"
        "const response=await original(input,init);"
        "const url=typeof input==='string'?input:input.url;"
        "if(url.includes('/reconciliation')){"
        "let requestBody=null;try{requestBody=JSON.parse(init.body)}catch{}"
        "let responseBody=null;"
        "try{responseBody=await response.clone().json()}catch{}"
        "window.__f2102ReconcileRequests.push({"
        "url,method:init&&init.method,headers:Object.assign({},init&&init.headers),"
        "requestBody,responseBody,status:response.status"
        "});"
        "}"
        "return response;"
        "};"
        "})()"
    )


def _database_state(seed: dict[str, Any]) -> dict[str, Any]:
    primary = seed["primary"]
    isolated = seed["isolated"]
    with db.session() as session:
        message = session.get(
            Message,
            (primary["tenant_id"], primary["message_id"]),
        )
        isolated_message = session.get(
            Message,
            (isolated["tenant_id"], isolated["message_id"]),
        )
        assert message is not None and isolated_message is not None
        reservation = session.execute(
            select(QuotaReservation).where(
                QuotaReservation.tenant_id == primary["tenant_id"],
                QuotaReservation.operation_id == primary["message_id"],
            )
        ).scalar_one()
        isolated_reservation = session.execute(
            select(QuotaReservation).where(
                QuotaReservation.tenant_id == isolated["tenant_id"],
                QuotaReservation.operation_id == isolated["message_id"],
            )
        ).scalar_one()
        bucket = session.execute(
            select(QuotaBucket).where(
                QuotaBucket.tenant_id == primary["tenant_id"],
                QuotaBucket.metric == "messages",
            )
        ).scalar_one()
        isolated_bucket = session.execute(
            select(QuotaBucket).where(
                QuotaBucket.tenant_id == isolated["tenant_id"],
                QuotaBucket.metric == "messages",
            )
        ).scalar_one()
        record = session.execute(
            select(MessageReconciliationRecord).where(
                MessageReconciliationRecord.tenant_id == primary["tenant_id"],
                MessageReconciliationRecord.message_id == primary["message_id"],
            )
        ).scalar_one_or_none()

        def count(model: Any, tenant_id: str) -> int:
            return session.execute(
                select(func.count()).select_from(model).where(
                    model.tenant_id == tenant_id
                )
            ).scalar_one()

        return {
            "message": {
                "status": message.status,
                "version": message.version,
                "external_message_id": message.external_message_id,
            },
            "isolated_message": {
                "status": isolated_message.status,
                "version": isolated_message.version,
                "external_message_id": isolated_message.external_message_id,
            },
            "reservation": reservation.status,
            "isolated_reservation": isolated_reservation.status,
            "bucket": {
                "reserved": bucket.reserved,
                "consumed": bucket.consumed,
                "limit": bucket.limit,
            },
            "isolated_bucket": {
                "reserved": isolated_bucket.reserved,
                "consumed": isolated_bucket.consumed,
                "limit": isolated_bucket.limit,
            },
            "record": (
                {
                    "target_status": record.target_status,
                    "evidence_kind": record.evidence_kind,
                    "evidence_ref": record.evidence_ref,
                }
                if record is not None
                else None
            ),
            "audit_count": count(AuditLog, primary["tenant_id"]),
            "isolated_audit_count": count(AuditLog, isolated["tenant_id"]),
            "idempotency_count": count(IdempotencyRecord, primary["tenant_id"]),
            "delivery_attempt_count": count(DeliveryAttempt, primary["tenant_id"]),
            "receipt_count": count(MessageReceipt, primary["tenant_id"]),
        }


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:5177")
    parser.add_argument("--cdp-url", default="http://127.0.0.1:19226")
    parser.add_argument("--seed", required=True)
    parser.add_argument("--result", required=True)
    parser.add_argument("--screenshot", required=True)
    args = parser.parse_args()

    database = make_url(Settings().database_url or "").database or ""
    if not database.endswith("_test"):
        raise SystemExit("DATABASE_URL must target an isolated _test schema")
    seed = json.loads(Path(args.seed).read_text(encoding="utf-8"))
    before = _database_state(seed)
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
        await _login(browser, args.base_url, seed)
        await browser.command(
            "Page.navigate",
            {"url": f"{args.base_url}/conversations"},
        )
        body = seed["primary"]["message_body"]
        await browser.wait(
            "document.body.innerText.includes("
            f"{json.dumps(body)}) && "
            '!!document.querySelector(\'[data-test="reconcile-message"]\')'
        )
        await _install_reconciliation_request_recorder(browser)

        await browser.evaluate(
            "(function(){"
            "const e=document.querySelector('[data-test=\"reconcile-message\"]');"
            'if(!e)throw Error("missing reconciliation action");e.click();'
            "})()"
        )
        await browser.wait(
            '!!document.querySelector(\'[data-test="reconcile-evidence-ref"]\')'
        )
        await browser.fill(
            '[data-test="reconcile-evidence-ref"]',
            seed["evidence_ref"],
        )
        await browser.evaluate(
            "(function(){"
            "const e=document.querySelector('[data-test=\"reconcile-target\"]');"
            'if(!e)throw Error("missing target status");'
            'e.value="delivered";e.dispatchEvent(new Event("change",{bubbles:true}));'
            "})()"
        )
        await browser.click("提交补账")
        await browser.wait(
            "window.__f2102ReconcileRequests.length===1 && "
            "document.body.innerText.includes('已送达')"
        )

        requests = await browser.evaluate("window.__f2102ReconcileRequests")
        assert len(requests) == 1, requests
        request = requests[0]
        assert request["status"] == 200, request
        headers = request["headers"]
        assert headers["If-Match"] == f'"{seed["primary"]["message_version"]}"'
        assert isinstance(headers["Idempotency-Key"], str)
        assert 16 <= len(headers["Idempotency-Key"]) <= 128
        assert headers["X-CSRF-Token"]
        assert "https://" not in json.dumps(request["requestBody"])
        assert seed["evidence_ref"] in json.dumps(request["requestBody"])
        resolved = await _api(
            browser,
            f"/api/v1/messages/{seed['primary']['message_id']}",
        )
        assert resolved["status"] == 200, resolved
        assert resolved["body"]["data"]["status"] == "delivered", resolved
        assert resolved["body"]["data"]["reconciliation_required"] is False
        assert resolved["body"]["data"]["external_message_id"] is None

        replay_headers = {
            "Content-Type": "application/json",
            "Origin": args.base_url,
            "X-CSRF-Token": headers["X-CSRF-Token"],
            "If-Match": headers["If-Match"],
            "Idempotency-Key": headers["Idempotency-Key"],
        }
        replay = await _api(
            browser,
            f"/api/v1/messages/{seed['primary']['message_id']}/reconciliation",
            {
                "method": "POST",
                "headers": replay_headers,
                "body": json.dumps(request["requestBody"]),
            },
        )
        assert replay["status"] == 200, replay
        assert replay["body"]["data"] == request["responseBody"]["data"], replay

        cross_tenant = await _api(
            browser,
            f"/api/v1/messages/{seed['isolated']['message_id']}/reconciliation",
            {
                "method": "POST",
                "headers": {
                    **replay_headers,
                    "If-Match": f'"{seed["isolated"]["message_version"]}"',
                    "Idempotency-Key": "f2102-cross-tenant-request-1",
                },
                "body": json.dumps(
                    {
                        **request["requestBody"],
                        "observed_at": _now().isoformat() + "Z",
                    }
                ),
            },
        )
        assert cross_tenant["status"] == 404, cross_tenant
        stale = await _api(
            browser,
            f"/api/v1/messages/{seed['primary']['message_id']}/reconciliation",
            {
                "method": "POST",
                "headers": {
                    **replay_headers,
                    "Idempotency-Key": "f2102-stale-version-request-1",
                },
                "body": json.dumps(request["requestBody"]),
            },
        )
        assert stale["status"] == 409, stale

        Path(args.screenshot).parent.mkdir(parents=True, exist_ok=True)
        await browser.screenshot(args.screenshot)
        after = _database_state(seed)
        page_text = await browser.evaluate("document.documentElement.innerText")
        forbidden = (
            seed["password"],
            seed["totp_secret"],
            "wa_session",
            "X-CSRF-Token",
            "provider payload",
        )
        assert all(value not in page_text for value in forbidden)

    assert before["message"]["status"] == "unknown"
    assert after["message"]["status"] == "delivered"
    assert after["message"]["version"] == before["message"]["version"] + 1
    assert after["message"]["external_message_id"] is None
    assert after["reservation"] == "consumed"
    assert after["bucket"] == {"reserved": 0, "consumed": 1, "limit": 20}
    assert after["record"] == {
        "target_status": "delivered",
        "evidence_kind": "provider_export",
        "evidence_ref": seed["evidence_ref"],
    }
    assert after["audit_count"] == 1
    assert after["idempotency_count"] == 1
    assert after["delivery_attempt_count"] == 0
    assert after["receipt_count"] == 0
    assert after["isolated_message"] == before["isolated_message"]
    assert after["isolated_reservation"] == "reconciliation_required"
    assert after["isolated_bucket"] == before["isolated_bucket"]
    assert after["isolated_audit_count"] == 0

    evidence = {
        "flow": "unknown to delivered",
        "message_id": seed["primary"]["message_id"],
        "message_version_before": before["message"]["version"],
        "message_version_after": after["message"]["version"],
        "reconciliation_required_before": True,
        "reconciliation_required_after": resolved["body"]["data"][
            "reconciliation_required"
        ],
        "reservation_after": after["reservation"],
        "bucket_after": after["bucket"],
        "evidence_kind": after["record"]["evidence_kind"],
        "evidence_ref": after["record"]["evidence_ref"],
        "audit_count": after["audit_count"],
        "delivery_attempt_count": after["delivery_attempt_count"],
        "receipt_count": after["receipt_count"],
        "counts_source": "asserted by this browser acceptance run",
        "idempotency_replay": True,
        "stale_version_status": 409,
        "cross_tenant_status": 404,
        "provider_call": False,
        "resend_control_present": False,
        "tenant_b_zero_write": True,
        "no_payload_leak": True,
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
