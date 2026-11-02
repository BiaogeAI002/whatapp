"""Drive F21.03-B2 Contact privacy erase through Chrome DevTools."""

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
    await browser.wait('document.body.innerText.includes("F21.03-B2")')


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
    reason = f"F21.03-B2 Contact 擦除 {os.getpid()}"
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
        await browser.evaluate(
            "(function(){"
            "const option=[...document.querySelectorAll('.el-radio-button')]"
            ".find(e=>e.textContent.includes('主体擦除'));"
            "if(!option)throw Error('missing erase option');option.click();"
            "})()"
        )
        await browser.fill('[aria-label="隐私申请原因"]', reason)
        await browser.click("保存待审批请求")
        await browser.wait(f"!!{_card(reason)}")

        listed = await _api(browser, "/api/v1/privacy-requests?limit=100")
        assert listed["status"] == 200, listed
        request_row = next(
            item for item in listed["body"]["data"] if item["reason"] == reason
        )
        assert request_row["decision"] == "pending"
        assert request_row["action"] == "erase"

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
        for _ in range(160):
            candidate = await _api(
                browser,
                f"/api/v1/privacy-requests/{request_row['id']}/erase",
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
        assert status is not None, "new privacy erase did not enter queue"
        assert status["body"]["data"]["status"] == "succeeded", status
        assert status["body"]["data"]["counts"] == {
            "consents": 1,
            "conversations": 1,
            "files": 2,
            "identities": 1,
            "import_rows": 1,
            "keyword_hits": 1,
            "messages": 2,
        }
        assert status["body"]["data"]["files_deleted"] == 2

        await _open_privacy(browser, args.base_url)
        await browser.wait(
            'document.body.innerText.includes("擦除成功")'
        )
        await browser.wait(
            'document.body.innerText.includes("WhatsApp/Evolution")'
        )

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
            f"/api/v1/privacy-requests/{request_row['id']}/erase",
        )
        assert reviewer_status["status"] == 200, reviewer_status
        missing_contact = await _api(
            browser,
            f"/api/v1/contacts/{seed['contact_id']}",
        )
        assert missing_contact["status"] == 404, missing_contact
        generic_export_file = await _api(
            browser,
            f"/api/v1/files/{seed['export_file_id']}",
        )
        assert generic_export_file["status"] == 404, generic_export_file
        source_file = await _api(
            browser,
            f"/api/v1/files/{seed['source_file_id']}",
        )
        assert source_file["status"] == 200, source_file
        assert source_file["body"]["data"]["status"] == "deleted", source_file
        keep_file = await _api(
            browser,
            f"/api/v1/files/{seed['keep_file_id']}",
        )
        assert keep_file["status"] == 200, keep_file
        request_detail = await _api(
            browser,
            f"/api/v1/privacy-requests/{request_row['id']}",
        )
        assert request_detail["status"] == 200, request_detail
        assert (
            request_detail["body"]["data"]["reason"]
            == "[redacted after privacy erase]"
        )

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
            f"/api/v1/privacy-requests/{request_row['id']}/erase",
        )
        assert foreign["status"] == 404, foreign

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
            'document.body.innerText.includes("擦除成功")'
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
            "ERASE SECRET BODY",
            "wa_session",
            "X-CSRF-Token",
        ]
        assert all(value not in page_text for value in forbidden_values)
        assert (
            wrapper_has_no_erase_actions := (
                "重试擦除" not in page_text and "取消擦除" not in page_text
            )
        ), "erase mutation controls must remain hidden"

        screenshot_sha256 = hashlib.sha256(
            Path(args.screenshot).read_bytes()
        ).hexdigest()
        evidence = {
            "tenant_code": seed["tenant_code"],
            "contact_id": seed["contact_id"],
            "request_id": request_row["id"],
            "erase_status": status["body"]["data"]["status"],
            "counts": status["body"]["data"]["counts"],
            "files_deleted": status["body"]["data"]["files_deleted"],
            "request_reason_redacted": True,
            "contact_missing_status": missing_contact["status"],
            "source_file_status": source_file["body"]["data"]["status"],
            "export_file_status": generic_export_file["status"],
            "keep_file_status": keep_file["status"],
            "reviewer_status_code": reviewer_status["status"],
            "cross_tenant_status": foreign["status"],
            "mutation_controls_absent": wrapper_has_no_erase_actions,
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
