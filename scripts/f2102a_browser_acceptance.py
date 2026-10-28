"""Drive F21.02-A Job list/detail acceptance through Chrome DevTools."""

import argparse
import asyncio
import hashlib
import json
import urllib.request
import uuid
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


async def _select_status(browser: Browser, label: str) -> None:
    await browser.evaluate(
        "(function(){"
        "const e=document.querySelector('.job-toolbar .el-select__wrapper');"
        'if(!e)throw Error("missing Job status select");e.click();'
        "})()"
    )
    await browser.wait(
        "[...document.querySelectorAll('.el-select-dropdown__item')]"
        f".some(e=>e.textContent.trim()==={json.dumps(label)})"
    )
    await browser.evaluate(
        "(function(){"
        "const e=[...document.querySelectorAll('.el-select-dropdown__item')]"
        f".find(e=>e.textContent.trim()==={json.dumps(label)});e.click();"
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
            username=seed["operator_username"],
            password=seed["password"],
            totp_secret=seed["operator_totp_secret"],
        )
        invitation_email = f"f2102a-{uuid.uuid4().hex[:10]}@acceptance.invalid"
        issued = await _api(
            browser,
            "/api/v1/members/invitations",
            {
                "method": "POST",
                "headers": {
                    "Content-Type": "application/json",
                    "X-CSRF-Token": csrf,
                    "Idempotency-Key": f"f2102a-invitation-{uuid.uuid4().hex}",
                },
                "body": json.dumps(
                    {
                        "email": invitation_email,
                        "login_name": f"f2102a-invitee-{uuid.uuid4().hex[:8]}",
                        "organization_id": None,
                        "role_ids": [],
                    }
                ),
            },
        )
        assert issued["status"] == 202, issued
        job = issued["body"]["data"]
        assert job["kind"] == "member_invitation", job
        assert job["status"] == "succeeded", job
        job_id = job["id"]

        listed = await _api(
            browser,
            "/api/v1/jobs?kind=member_invitation&status=succeeded&limit=20",
        )
        assert listed["status"] == 200, listed
        assert listed["cacheControl"] == "private, no-store", listed
        matched = next(row for row in listed["body"]["data"] if row["id"] == job_id)
        assert matched["resource"]["type"] == "invitation", matched
        forbidden_job_keys = {
            "tenant_id",
            "initiator_id",
            "initiator_type",
            "lease_until",
            "lease_generation",
            "payload",
        }
        assert not forbidden_job_keys.intersection(matched), matched

        await browser.command("Page.navigate", {"url": f"{args.base_url}/jobs"})
        await browser.wait(
            'document.body.innerText.includes("F21.02-A · connected")'
        )
        await browser.fill('[aria-label="任务类型"]', "member_invitation")
        await _select_status(browser, "succeeded")
        await browser.click("查询")
        await browser.wait(f"document.body.innerText.includes({json.dumps(job_id)})")
        mutation_buttons = await browser.evaluate(
            "(function(){"
            "const labels=[...document.querySelectorAll('button')]"
            ".filter(e=>!!e.offsetParent)"
            ".map(e=>e.textContent.trim());"
            "return labels.filter(label=>"
            "['取消','重试','重试任务','删除','清空'].includes(label));"
            "})()"
        )
        assert mutation_buttons == [], mutation_buttons

        await browser.evaluate(
            "(function(){"
            "const row=[...document.querySelectorAll('tr')].find("
            f"e=>e.textContent.includes({json.dumps(job_id)}));"
            'if(!row)throw Error("missing target Job row");'
            "const button=[...row.querySelectorAll('button')].find("
            "e=>e.textContent.trim()==='详情');"
            'if(!button)throw Error("missing target Job detail button");button.click();'
            "})()"
        )
        await browser.wait(
            'document.body.innerText.includes("任务详情")'
            f"&&document.body.innerText.includes({json.dumps(job['resource']['id'])})"
        )
        Path(args.screenshot).parent.mkdir(parents=True, exist_ok=True)
        await browser.screenshot(args.screenshot)

        detail_only_csrf = await _login(
            browser,
            args.base_url,
            tenant_code=seed["tenant_code"],
            username=seed["detail_only_username"],
            password=seed["password"],
            totp_secret=None,
        )
        assert detail_only_csrf
        session_detail = await _api(browser, f"/api/v1/jobs/{job_id}")
        assert session_detail["status"] == 200, session_detail
        assert session_detail["body"]["data"]["id"] == job_id

        await _login(
            browser,
            args.base_url,
            tenant_code=seed["tenant_code"],
            username=seed["denied_username"],
            password=seed["password"],
            totp_secret=None,
        )
        denied = await _api(browser, "/api/v1/jobs")
        assert denied["status"] == 403, denied
        await browser.command("Page.navigate", {"url": f"{args.base_url}/jobs"})
        await browser.wait('document.body.innerText.includes("缺少 jobs.read 权限")')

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
            "/api/v1/jobs?kind=member_invitation&status=succeeded",
        )
        assert isolated["status"] == 200, isolated
        assert isolated["body"]["data"] == [], isolated
        cross_detail = await _api(browser, f"/api/v1/jobs/{job_id}")
        assert cross_detail["status"] == 404, cross_detail

        page_text = await browser.evaluate("document.documentElement.innerText")
        forbidden_values = [
            seed["password"],
            seed["operator_totp_secret"],
            seed["other_totp_secret"],
            issued["body"].get("invitation_token", ""),
            "wa_session",
            "X-CSRF-Token",
        ]
        assert all(value not in page_text for value in forbidden_values if value)
        assert all(
            value not in json.dumps(listed, ensure_ascii=False)
            for value in forbidden_values
            if value
        )

        screenshot_sha256 = hashlib.sha256(
            Path(args.screenshot).read_bytes()
        ).hexdigest()
        evidence = {
            "tenant_code": seed["tenant_code"],
            "operator_username": seed["operator_username"],
            "job_id": job_id,
            "job_kind": job["kind"],
            "job_status": job["status"],
            "job_resource_type": job["resource"]["type"],
            "list_status": listed["status"],
            "list_cache_control": listed["cacheControl"],
            "status_url": job["status_url"],
            "detail_without_jobs_read_status": session_detail["status"],
            "no_permission_list_status": denied["status"],
            "cross_tenant_list_count": len(isolated["body"]["data"]),
            "cross_tenant_detail_status": cross_detail["status"],
            "mutation_buttons": mutation_buttons,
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
