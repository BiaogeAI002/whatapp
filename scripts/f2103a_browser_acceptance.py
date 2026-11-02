"""Drive F21.03-A privacy request review through Chrome DevTools."""

import argparse
import asyncio
import hashlib
import json
import urllib.request
from pathlib import Path
from typing import Any

import pyotp
import websockets
from sqlalchemy import select
from t03_browser_acceptance import Browser

from app import db
from app.core.config import Settings
from app.modules.identity.models import JobRun, Tenant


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
        "cacheControl:response.headers.get('Cache-Control'),"
        "etag:response.headers.get('ETag')};"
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


async def _open_privacy(browser: Browser, base_url: str) -> None:
    await browser.command("Page.navigate", {"url": f"{base_url}/privacy"})
    await browser.wait('document.body.innerText.includes("F21.03-A · adapter-ready")')


def _request_card_expression(reason: str) -> str:
    return (
        "[...document.querySelectorAll('.privacy-request-list .el-card')]"
        f".find(e=>e.textContent.includes({json.dumps(reason)}))"
    )


async def _click_card_button(
    browser: Browser,
    *,
    reason: str,
    label: str,
) -> None:
    await browser.evaluate(
        "(function(){"
        f"const card={_request_card_expression(reason)};"
        'if(!card)throw Error("missing privacy request card");'
        "const button=[...card.querySelectorAll('button')].find("
        f"e=>e.textContent.trim()==={json.dumps(label)});"
        'if(!button)throw Error("missing privacy request action");button.click();'
        "})()"
    )


async def _select_action(browser: Browser, label: str) -> None:
    await browser.evaluate(
        "(function(){"
        "const option=[...document.querySelectorAll('.el-radio-button')].find("
        f"e=>e.textContent.trim()==={json.dumps(label)});"
        'if(!option)throw Error("missing privacy action");option.click();'
        "})()"
    )


async def _create_request(
    browser: Browser,
    *,
    subject_id: str,
    action: str,
    reason: str,
) -> None:
    await browser.click("新建隐私请求")
    await browser.wait('!!document.querySelector("[aria-label=\\"隐私主体 ID\\"]")')
    await browser.fill('[aria-label="隐私主体 ID"]', subject_id)
    await _select_action(browser, action)
    await browser.fill('[aria-label="隐私申请原因"]', reason)
    await browser.click("保存待审批请求")
    await browser.wait(
        f"document.body.innerText.includes({json.dumps(reason)})"
    )


async def _find_request(
    browser: Browser,
    reason: str,
) -> dict[str, Any]:
    response = await _api(browser, "/api/v1/privacy-requests?limit=100")
    assert response["status"] == 200, response
    matches = [
        item
        for item in response["body"]["data"]
        if item["reason"] == reason
    ]
    assert len(matches) == 1, matches
    return matches[0]


def _privacy_jobs(tenant_id: str) -> list[JobRun]:
    with db.session() as session:
        return list(
            session.scalars(
                select(JobRun).where(
                    JobRun.tenant_id == tenant_id,
                    JobRun.kind.in_(("privacy_export", "privacy_erase")),
                )
            )
        )


def _suspend_tenant(tenant_id: str) -> None:
    with db.session() as session:
        tenant = session.get(Tenant, tenant_id)
        assert tenant is not None
        tenant.status = "suspended"
        session.commit()


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:5174")
    parser.add_argument("--cdp-url", default="http://127.0.0.1:19226")
    parser.add_argument("--seed", required=True)
    parser.add_argument("--result", required=True)
    parser.add_argument("--screenshot", required=True)
    args = parser.parse_args()

    seed = json.loads(Path(args.seed).read_text(encoding="utf-8"))
    Settings()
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

        requester_csrf = await _login(
            browser,
            args.base_url,
            tenant_code=seed["tenant_code"],
            username=seed["requester_username"],
            password=seed["password"],
            totp_secret=seed["requester_totp_secret"],
        )
        await _open_privacy(browser, args.base_url)
        approve_reason = "主体要求擦除验收数据"
        reject_reason = "主体要求导出验收副本"
        await _create_request(
            browser,
            subject_id=seed["contact_id"],
            action="主体擦除",
            reason=approve_reason,
        )
        await _create_request(
            browser,
            subject_id=seed["contact_id"],
            action="数据导出",
            reason=reject_reason,
        )
        approved_request = await _find_request(browser, approve_reason)
        rejected_request = await _find_request(browser, reject_reason)
        assert approved_request["decision"] == "pending", approved_request
        assert rejected_request["decision"] == "pending", rejected_request
        assert _privacy_jobs(seed["tenant_id"]) == []

        approver_csrf = await _login(
            browser,
            args.base_url,
            tenant_code=seed["tenant_code"],
            username=seed["approver_username"],
            password=seed["password"],
            totp_secret=seed["approver_totp_secret"],
        )
        await _open_privacy(browser, args.base_url)
        await _click_card_button(
            browser,
            reason=approve_reason,
            label="批准",
        )
        await browser.wait(
            'document.body.innerText.includes("批准会在同一事务创建 pending privacy Job")'
        )
        await browser.click("确认批准")
        await browser.wait(
            f"{_request_card_expression(approve_reason)}"
            '.textContent.includes("privacy_erase")'
        )
        approved_request = await _find_request(browser, approve_reason)
        assert approved_request["decision"] == "approved", approved_request
        assert approved_request["job_id"] is not None, approved_request
        jobs = _privacy_jobs(seed["tenant_id"])
        assert len(jobs) == 1, jobs
        assert jobs[0].id == approved_request["job_id"], jobs[0]
        assert jobs[0].kind == "privacy_erase", jobs[0]
        assert jobs[0].status == "pending", jobs[0]

        stale = await _api(
            browser,
            f"/api/v1/privacy-requests/{approved_request['id']}/approve",
            {
                "method": "POST",
                "headers": {
                    "X-CSRF-Token": approver_csrf,
                    "If-Match": '"1"',
                },
            },
        )
        assert stale["status"] == 409, stale
        assert stale["body"]["error"]["code"] == "VERSION_CONFLICT", stale
        assert len(_privacy_jobs(seed["tenant_id"])) == 1

        await _click_card_button(
            browser,
            reason=reject_reason,
            label="驳回",
        )
        await browser.wait('!!document.querySelector("[aria-label=\\"驳回原因\\"]")')
        await browser.fill('[aria-label="驳回原因"]', "证明材料不足")
        await browser.click("确认驳回")
        await browser.wait(
            f"{_request_card_expression(reject_reason)}"
            '.textContent.includes("rejected")'
        )
        rejected_request = await _find_request(browser, reject_reason)
        assert rejected_request["decision"] == "rejected", rejected_request
        assert rejected_request["job_id"] is None, rejected_request
        assert len(_privacy_jobs(seed["tenant_id"])) == 1

        self_reason = "审批人不得批准自己的请求"
        created_self = await _api(
            browser,
            "/api/v1/privacy-requests",
            {
                "method": "POST",
                "headers": {
                    "Content-Type": "application/json",
                    "X-CSRF-Token": approver_csrf,
                    "Idempotency-Key": "f2103a-self-approval-0001",
                },
                "body": json.dumps(
                    {
                        "subject_type": "contact",
                        "subject_id": seed["contact_id"],
                        "action": "export",
                        "reason": self_reason,
                    }
                ),
            },
        )
        assert created_self["status"] == 201, created_self
        self_approval = await _api(
            browser,
            (
                "/api/v1/privacy-requests/"
                f"{created_self['body']['data']['id']}/approve"
            ),
            {
                "method": "POST",
                "headers": {
                    "X-CSRF-Token": approver_csrf,
                    "If-Match": '"1"',
                },
            },
        )
        assert self_approval["status"] == 403, self_approval
        assert self_approval["body"]["error"]["code"] == "FORBIDDEN", self_approval

        unsupported = await _api(
            browser,
            "/api/v1/privacy-requests",
            {
                "method": "POST",
                "headers": {
                    "Content-Type": "application/json",
                    "X-CSRF-Token": approver_csrf,
                    "Idempotency-Key": "f2103a-visitor-unsupported-0001",
                },
                "body": json.dumps(
                    {
                        "subject_type": "visitor",
                        "subject_id": seed["contact_id"],
                        "action": "erase",
                        "reason": "visitor source waits for T09",
                    }
                ),
            },
        )
        assert unsupported["status"] == 409, unsupported
        assert unsupported["body"]["error"]["code"] == "STATE_CONFLICT", unsupported
        assert len(_privacy_jobs(seed["tenant_id"])) == 1

        Path(args.screenshot).parent.mkdir(parents=True, exist_ok=True)
        await browser.screenshot(args.screenshot)

        other_csrf = await _login(
            browser,
            args.base_url,
            tenant_code=seed["other_tenant_code"],
            username=seed["other_username"],
            password=seed["password"],
            totp_secret=seed["other_totp_secret"],
        )
        foreign = await _api(
            browser,
            f"/api/v1/privacy-requests/{approved_request['id']}",
            {"headers": {"Origin": args.base_url}},
        )
        assert foreign["status"] == 404, foreign
        foreign_approval = await _api(
            browser,
            f"/api/v1/privacy-requests/{approved_request['id']}/approve",
            {
                "method": "POST",
                "headers": {
                    "X-CSRF-Token": other_csrf,
                    "If-Match": f'"{approved_request["version"]}"',
                },
            },
        )
        assert foreign_approval["status"] == 404, foreign_approval

        await _login(
            browser,
            args.base_url,
            tenant_code=seed["tenant_code"],
            username=seed["reader_username"],
            password=seed["password"],
            totp_secret=seed["reader_totp_secret"],
        )
        await _open_privacy(browser, args.base_url)
        await browser.wait(
            'document.body.innerText.includes("缺少 privacy.review 权限")'
        )
        reader_csrf = await _csrf(browser)
        reader_denied = await _api(
            browser,
            "/api/v1/privacy-requests?limit=20",
            {"headers": {"Origin": args.base_url}},
        )
        assert reader_denied["status"] == 403, reader_denied
        reader_create = await _api(
            browser,
            "/api/v1/privacy-requests",
            {
                "method": "POST",
                "headers": {
                    "Content-Type": "application/json",
                    "X-CSRF-Token": reader_csrf,
                    "Idempotency-Key": "f2103a-reader-denied-0001",
                },
                "body": json.dumps(
                    {
                        "subject_type": "contact",
                        "subject_id": seed["contact_id"],
                        "action": "export",
                        "reason": "reader must not create privacy requests",
                    }
                ),
            },
        )
        assert reader_create["status"] == 403, reader_create

        _suspend_tenant(seed["tenant_id"])
        restricted_csrf = await _login(
            browser,
            args.base_url,
            tenant_code=seed["tenant_code"],
            username=seed["approver_username"],
            password=seed["password"],
            totp_secret=seed["approver_totp_secret"],
        )
        await _open_privacy(browser, args.base_url)
        await browser.wait(
            'document.body.innerText.includes("缺少 privacy.review 权限")'
        )
        restricted = await _api(
            browser,
            "/api/v1/privacy-requests?limit=20",
            {
                "headers": {
                    "Origin": args.base_url,
                    "X-CSRF-Token": restricted_csrf,
                }
            },
        )
        assert restricted["status"] == 403, restricted

        page_text = await browser.evaluate("document.documentElement.innerText")
        forbidden_values = [
            seed["password"],
            seed["requester_totp_secret"],
            seed["approver_totp_secret"],
            seed["other_totp_secret"],
            requester_csrf,
            approver_csrf,
            other_csrf,
            restricted_csrf,
            "wa_session",
            "X-CSRF-Token",
        ]
        assert all(value not in page_text for value in forbidden_values)

        screenshot_sha256 = hashlib.sha256(
            Path(args.screenshot).read_bytes()
        ).hexdigest()
        evidence = {
            "tenant_code": seed["tenant_code"],
            "contact_id": seed["contact_id"],
            "requester": seed["requester_username"],
            "approver": seed["approver_username"],
            "approved_request_id": approved_request["id"],
            "approved_job_id": approved_request["job_id"],
            "approved_job_kind": jobs[0].kind,
            "approved_job_status": jobs[0].status,
            "creation_job_count": 0,
            "rejected_request_id": rejected_request["id"],
            "rejected_job_id": rejected_request["job_id"],
            "privacy_job_count_after_all_denials": len(
                _privacy_jobs(seed["tenant_id"])
            ),
            "stale_approval_status": stale["status"],
            "self_approval_status": self_approval["status"],
            "unsupported_subject_status": unsupported["status"],
            "cross_tenant_detail_status": foreign["status"],
            "cross_tenant_approval_status": foreign_approval["status"],
            "reader_list_status": reader_denied["status"],
            "reader_create_status": reader_create["status"],
            "restricted_list_status": restricted["status"],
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
