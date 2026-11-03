"""Drive F21.02-H1C Platform Job commands through Chrome DevTools."""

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
        "cacheControl:response.headers.get('Cache-Control'),"
        "etag:response.headers.get('ETag')};"
        "})()"
    )


async def _row_labels(browser: Browser, job_id: str) -> list[str]:
    return await browser.evaluate(
        "(function(){"
        "const row=[...document.querySelectorAll('tr')].find("
        f"e=>e.textContent.includes({json.dumps(job_id)}));"
        'if(!row)throw Error("missing platform Job row");'
        "return [...row.querySelectorAll('button')].map(e=>e.textContent.trim());"
        "})()"
    )


async def _click_row_action(browser: Browser, job_id: str, label: str) -> None:
    await browser.evaluate(
        "(function(){"
        "const row=[...document.querySelectorAll('tr')].find("
        f"e=>e.textContent.includes({json.dumps(job_id)}));"
        'if(!row)throw Error("missing platform Job row");'
        "const button=[...row.querySelectorAll('button')].find("
        f"e=>e.textContent.trim()==={json.dumps(label)});"
        'if(!button)throw Error("missing row action '+label+'");'
        "button.click();"
        "})()"
    )


async def _login(
    browser: Browser,
    *,
    email: str,
    password: str,
    totp_secret: str,
) -> None:
    await browser.wait(
        "[...document.querySelectorAll('button')]"
        ".some(e=>e.textContent.trim()==='平台登录')"
    )
    await browser.click("平台登录")
    await browser.wait("!!document.querySelector('.el-dialog input[type=\"email\"]')")
    await browser.fill('.el-dialog input[type="email"]', email)
    await browser.fill('.el-dialog input[type="password"]', password)
    await browser.click("登录并进入 MFA")
    await browser.wait(
        '!!document.querySelector('
        "'.el-dialog input[autocomplete=\"one-time-code\"]')"
    )
    await browser.fill(
        '.el-dialog input[autocomplete="one-time-code"]',
        pyotp.TOTP(totp_secret).now(),
    )
    await browser.click("验证平台会话")


async def _wait_for_child(
    browser: Browser,
    source_id: str,
) -> dict[str, Any]:
    for _ in range(40):
        listed = await _api(browser, "/api/v1/platform-jobs?limit=100")
        assert listed["status"] == 200, listed
        child = next(
            (
                row
                for row in listed["body"]["data"]
                if row.get("retry_of_job_id") == source_id
            ),
            None,
        )
        if child is not None:
            return child
        await asyncio.sleep(0.25)
    raise AssertionError("retry child was not visible")


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:5177")
    parser.add_argument("--cdp-url", default="http://127.0.0.1:19226")
    parser.add_argument("--seed", required=True, type=Path)
    parser.add_argument("--result", required=True, type=Path)
    parser.add_argument("--cancel-screenshot", required=True, type=Path)
    parser.add_argument("--retry-screenshot", required=True, type=Path)
    args = parser.parse_args()
    seed = json.loads(args.seed.read_text(encoding="utf-8"))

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
            {"url": f"{args.base_url}/platform-jobs"},
        )
        await browser.wait('document.body.innerText.includes("平台任务")')
        await _login(
            browser,
            email=seed["platform_email"],
            password=seed["platform_password"],
            totp_secret=seed["platform_totp_secret"],
        )
        await browser.wait(
            'document.body.innerText.includes("F21.02-H1C · domain commands")'
            f'&&document.body.innerText.includes({json.dumps(seed["pending_job_id"])})'
            f'&&document.body.innerText.includes({json.dumps(seed["failed_job_id"])})'
            f'&&document.body.innerText.includes({json.dumps(seed["unknown_job_id"])})'
        )

        pending_labels = await _row_labels(browser, seed["pending_job_id"])
        failed_labels = await _row_labels(browser, seed["failed_job_id"])
        unknown_labels = await _row_labels(browser, seed["unknown_job_id"])
        assert pending_labels == ["详情", "取消任务"], pending_labels
        assert failed_labels == ["详情", "重试任务"], failed_labels
        assert unknown_labels == ["详情"], unknown_labels

        pending_before = await _api(
            browser,
            f"/api/v1/platform-jobs/{seed['pending_job_id']}",
        )
        assert pending_before["status"] == 200, pending_before
        counters_before = (
            pending_before["body"]["data"]["processed"],
            pending_before["body"]["data"]["succeeded"],
            pending_before["body"]["data"]["failed"],
        )
        assert counters_before == (3, 1, 2), counters_before

        await _click_row_action(browser, seed["pending_job_id"], "取消任务")
        await browser.wait(
            'document.body.innerText.includes("pending/retrying 会立即取消")'
        )
        await browser.click("确认取消")
        await browser.wait(
            f'document.body.innerText.includes({json.dumps(seed["pending_job_id"])})'
            '&&document.body.innerText.includes("取消请求时间")'
        )
        cancelled = await _api(
            browser,
            f"/api/v1/platform-jobs/{seed['pending_job_id']}",
        )
        assert cancelled["status"] == 200, cancelled
        cancelled_data = cancelled["body"]["data"]
        assert cancelled_data["status"] == "cancelled", cancelled
        counters_after = (
            cancelled_data["processed"],
            cancelled_data["succeeded"],
            cancelled_data["failed"],
        )
        assert counters_after == counters_before, (counters_before, counters_after)
        assert cancelled_data["error_code"] == "JOB_CANCELLED", cancelled_data
        assert cancelled["cacheControl"] == "private, no-store", cancelled
        page_text = await browser.evaluate("document.body.innerText")
        assert "JOB_CANCELLED" in page_text
        assert all(
            fragment in page_text
            for fragment in ("3 processed", "1 succeeded", "2 failed")
        )
        args.cancel_screenshot.parent.mkdir(parents=True, exist_ok=True)
        await browser.screenshot(str(args.cancel_screenshot))

        csrf = await _api(browser, "/api/v1/platform-auth/csrf")
        replay = await _api(
            browser,
            f"/api/v1/platform-jobs/{seed['pending_job_id']}/cancel",
            {
                "method": "POST",
                "headers": {
                    "X-CSRF-Token": csrf["body"]["data"]["token"],
                    "If-Match": f'"{cancelled["body"]["data"]["version"]}"',
                },
            },
        )
        assert replay["status"] == 200, replay
        assert replay["body"]["data"]["status"] == "cancelled", replay

        await _click_row_action(browser, seed["failed_job_id"], "重试任务")
        await browser.wait(
            'document.body.innerText.includes("DNS_RETRY_EXHAUSTED")'
        )
        await browser.click("确认重试")
        child = await _wait_for_child(browser, seed["failed_job_id"])
        assert child["status"] == "pending", child
        await browser.wait(
            f'document.body.innerText.includes({json.dumps(child["id"])})'
        )
        failed_after = await _row_labels(browser, seed["failed_job_id"])
        assert failed_after == ["详情"], failed_after
        args.retry_screenshot.parent.mkdir(parents=True, exist_ok=True)
        await browser.screenshot(str(args.retry_screenshot))

        create = await _api(
            browser,
            "/api/v1/platform-jobs",
            {
                "method": "POST",
                "headers": {"X-CSRF-Token": csrf["body"]["data"]["token"]},
            },
        )
        delete = await _api(
            browser,
            f"/api/v1/platform-jobs/{child['id']}",
            {
                "method": "DELETE",
                "headers": {"X-CSRF-Token": csrf["body"]["data"]["token"]},
            },
        )
        tenant_jobs = await _api(browser, "/api/v1/jobs")
        assert create["status"] == 405, create
        assert delete["status"] == 405, delete
        assert tenant_jobs["status"] == 401, tenant_jobs

        result = {
            "database": seed["database"],
            "pending_job_id": seed["pending_job_id"],
            "failed_job_id": seed["failed_job_id"],
            "unknown_job_id": seed["unknown_job_id"],
            "retry_child_id": child["id"],
            "pending_actions": pending_labels,
            "failed_actions": failed_labels,
            "unknown_actions": unknown_labels,
            "failed_actions_after_retry": failed_after,
            "cancel_status": cancelled["body"]["data"]["status"],
            "cancel_error_code": cancelled_data["error_code"],
            "pending_counters_before": {
                "processed": counters_before[0],
                "succeeded": counters_before[1],
                "failed": counters_before[2],
            },
            "cancelled_counters_after": {
                "processed": counters_after[0],
                "succeeded": counters_after[1],
                "failed": counters_after[2],
            },
            "cancel_replay_status": replay["status"],
            "cancel_cache_control": cancelled["cacheControl"],
            "create_status": create["status"],
            "delete_status": delete["status"],
            "p_cookie_to_tenant_jobs_status": tenant_jobs["status"],
            "cancel_screenshot": str(args.cancel_screenshot),
            "cancel_screenshot_sha256": hashlib.sha256(
                args.cancel_screenshot.read_bytes()
            ).hexdigest(),
            "retry_screenshot": str(args.retry_screenshot),
            "retry_screenshot_sha256": hashlib.sha256(
                args.retry_screenshot.read_bytes()
            ).hexdigest(),
            "generic_create_or_delete_exposed": False,
            "unknown_retry_control_visible": False,
        }
        args.result.parent.mkdir(parents=True, exist_ok=True)
        args.result.write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n"
        )
        print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
