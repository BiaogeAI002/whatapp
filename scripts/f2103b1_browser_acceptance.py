"""Drive F21.03-B1 Contact privacy export through Chrome DevTools."""

import argparse
import asyncio
import hashlib
import json
import os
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
    await browser.wait('document.body.innerText.includes("F21.03-B1 · connected")')


def _card(reason: str) -> str:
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
        f"const card={_card(reason)};if(!card)throw Error('missing card');"
        "const button=[...card.querySelectorAll('button')].find("
        f"e=>e.textContent.trim()==={json.dumps(label)});"
        "if(!button)throw Error('missing action');button.click();"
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
    reason = f"F21.03-B1 Contact 数据副本 {os.getpid()}"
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
        await browser.click("新建隐私请求")
        await browser.wait('!!document.querySelector("[aria-label=\\"隐私主体 ID\\"]")')
        await browser.fill('[aria-label="隐私主体 ID"]', seed["contact_id"])
        await browser.fill('[aria-label="隐私申请原因"]', reason)
        await browser.click("保存待审批请求")
        await browser.wait(f"!!{_card(reason)}")

        listed = await _api(browser, "/api/v1/privacy-requests?limit=100")
        assert listed["status"] == 200, listed
        request_row = next(
            item for item in listed["body"]["data"] if item["reason"] == reason
        )
        assert request_row["decision"] == "pending"

        approver_csrf = await _login(
            browser,
            args.base_url,
            tenant_code=seed["tenant_code"],
            username=seed["approver_username"],
            password=seed["password"],
            totp_secret=seed["approver_totp_secret"],
        )
        await _open_privacy(browser, args.base_url)
        await _click_card_button(browser, reason=reason, label="批准")
        await browser.click("确认批准")
        status = None
        for _ in range(120):
            candidate = await _api(
                browser,
                f"/api/v1/privacy-requests/{request_row['id']}/export",
            )
            if (
                candidate["status"] == 200
                and candidate["body"]["data"]["status"] in {
                    "succeeded",
                    "failed",
                    "cancelled",
                }
            ):
                status = candidate
                break
            await asyncio.sleep(0.25)
        assert status is not None, "new privacy export did not enter queue"
        await browser.wait(
            'document.body.innerText.includes("导出成功")'
        )
        await browser.wait(
            "[...document.querySelectorAll('button')].some("
            "e=>e.textContent.trim()==='下载数据副本')"
        )

        export = status["body"]["data"]
        assert export["status"] == "succeeded", export
        assert export["download_available"] is True, export
        request_detail = await _api(
            browser,
            f"/api/v1/privacy-requests/{request_row['id']}",
        )
        assert request_detail["status"] == 200, request_detail
        request_row = request_detail["body"]["data"]

        requester_csrf = await _login(
            browser,
            args.base_url,
            tenant_code=seed["tenant_code"],
            username=seed["requester_username"],
            password=seed["password"],
            totp_secret=seed["requester_totp_secret"],
        )
        requester_ticket = await _api(
            browser,
            f"/api/v1/privacy-requests/{request_row['id']}/download-tickets",
            {
                "method": "POST",
                "headers": {"X-CSRF-Token": requester_csrf},
            },
        )
        assert requester_ticket["status"] == 200, requester_ticket
        report_response = await _api(
            browser,
            requester_ticket["body"]["data"]["ticket_url"],
        )
        assert report_response["status"] == 200, report_response
        assert report_response["cacheControl"] == "private, no-store"
        report = report_response["body"]
        encoded_report = json.dumps(report, ensure_ascii=False)
        assert report["subject"]["id"] == seed["contact_id"]
        assert "F21.03-B1 privacy export message" in encoded_report
        assert "OTHER TENANT SECRET" not in encoded_report
        assert report["counts"]["messages"] == 2
        assert report["counts"]["keyword_hits"] == 1

        approver_csrf = await _login(
            browser,
            args.base_url,
            tenant_code=seed["tenant_code"],
            username=seed["approver_username"],
            password=seed["password"],
            totp_secret=seed["approver_totp_secret"],
        )
        approver_ticket = await _api(
            browser,
            f"/api/v1/privacy-requests/{request_row['id']}/download-tickets",
            {
                "method": "POST",
                "headers": {"X-CSRF-Token": approver_csrf},
            },
        )
        assert approver_ticket["status"] == 200, approver_ticket
        old_ticket_url = approver_ticket["body"]["data"]["ticket_url"]
        await _login(
            browser,
            args.base_url,
            tenant_code=seed["tenant_code"],
            username=seed["approver_username"],
            password=seed["password"],
            totp_secret=seed["approver_totp_secret"],
        )
        reused = await _api(browser, old_ticket_url)
        assert reused["status"] == 403, reused

        reviewer_csrf = await _login(
            browser,
            args.base_url,
            tenant_code=seed["tenant_code"],
            username=seed["reviewer_username"],
            password=seed["password"],
            totp_secret=seed["reviewer_totp_secret"],
        )
        reviewer_status = await _api(
            browser,
            f"/api/v1/privacy-requests/{request_row['id']}/export",
        )
        assert reviewer_status["status"] == 200
        reviewer_denied = await _api(
            browser,
            f"/api/v1/privacy-requests/{request_row['id']}/download-tickets",
            {
                "method": "POST",
                "headers": {"X-CSRF-Token": reviewer_csrf},
            },
        )
        assert reviewer_denied["status"] == 403, reviewer_denied
        generic_file = await _api(browser, f"/api/v1/files/{export['file_id']}")
        assert generic_file["status"] == 404, generic_file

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
            f"/api/v1/privacy-requests/{request_row['id']}/export",
        )
        assert foreign["status"] == 404, foreign
        foreign_ticket = await _api(
            browser,
            f"/api/v1/privacy-requests/{request_row['id']}/download-tickets",
            {
                "method": "POST",
                "headers": {"X-CSRF-Token": other_csrf},
            },
        )
        assert foreign_ticket["status"] == 404, foreign_ticket

        await _login(
            browser,
            args.base_url,
            tenant_code=seed["tenant_code"],
            username=seed["approver_username"],
            password=seed["password"],
            totp_secret=seed["approver_totp_secret"],
        )
        await _open_privacy(browser, args.base_url)
        await browser.wait(
            'document.body.innerText.includes("导出成功")'
        )
        Path(args.screenshot).parent.mkdir(parents=True, exist_ok=True)
        await browser.screenshot(args.screenshot)
        page_text = await browser.evaluate("document.documentElement.innerText")
        forbidden_values = [
            seed["password"],
            seed["requester_totp_secret"],
            seed["approver_totp_secret"],
            seed["reviewer_totp_secret"],
            seed["other_totp_secret"],
            requester_csrf,
            approver_csrf,
            reviewer_csrf,
            other_csrf,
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
            "request_id": request_row["id"],
            "job_id": request_row["job_id"],
            "export_status": export["status"],
            "file_id": export["file_id"],
            "filename": export["filename"],
            "size_bytes": export["size_bytes"],
            "sha256": export["sha256"],
            "conversation_id": seed["conversation_id"],
            "message_count": report["counts"]["messages"],
            "keyword_hit_count": report["counts"]["keyword_hits"],
            "other_tenant_excluded": True,
            "requester_ticket_status": requester_ticket["status"],
            "approver_ticket_status": approver_ticket["status"],
            "cross_session_reuse_status": reused["status"],
            "reviewer_ticket_status": reviewer_denied["status"],
            "generic_file_status": generic_file["status"],
            "cross_tenant_status": foreign["status"],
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
