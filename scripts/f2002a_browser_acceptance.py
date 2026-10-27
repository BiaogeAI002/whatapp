"""Drive F20.02-A reference guards and safe deletion through real Chrome."""

import argparse
import asyncio
import json
import urllib.request
import uuid
from pathlib import Path
from typing import Any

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
        "return {status:response.status,body};"
        "})()"
    )


async def _csrf(browser: Browser) -> str:
    response = await _api(browser, "/api/v1/auth/csrf")
    assert response["status"] == 200, response
    return response["body"]["data"]["token"]


def _delete_init(csrf: str, key: str) -> dict[str, Any]:
    return {
        "method": "DELETE",
        "headers": {
            "X-CSRF-Token": csrf,
            "If-Match": '"1"',
            "Idempotency-Key": key,
        },
    }


async def _wait_file(
    browser: Browser,
    file_id: str,
    expected: set[str],
) -> dict[str, Any]:
    latest: dict[str, Any] = {}
    for _ in range(100):
        latest = await _api(browser, f"/api/v1/files/{file_id}")
        status = (
            latest.get("body", {}).get("data", {}).get("status")
            if isinstance(latest.get("body"), dict)
            else None
        )
        if status in expected:
            return latest
        await asyncio.sleep(0.2)
    raise AssertionError(f"file did not reach {expected}: {latest}")


async def _wait_job(browser: Browser, status_url: str) -> dict[str, Any]:
    latest: dict[str, Any] = {}
    for _ in range(100):
        latest = await _api(browser, status_url)
        status = (
            latest.get("body", {}).get("data", {}).get("status")
            if isinstance(latest.get("body"), dict)
            else None
        )
        if status in {"succeeded", "failed", "cancelled"}:
            return latest
        await asyncio.sleep(0.2)
    raise AssertionError(f"job did not finish: {latest}")


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:5173")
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
        await browser.fill("#tenant-code", seed["tenant_code"])
        await browser.fill("#username", seed["username"])
        await browser.fill("#current-password", seed["password"])
        await browser.evaluate('document.querySelector("form").requestSubmit()')
        await browser.wait('location.pathname === "/"')
        csrf = await _csrf(browser)

        await browser.command("Page.navigate", {"url": f"{args.base_url}/files"})
        await browser.wait(
            'document.body.innerText.includes("F20.02-A")'
            '&&document.body.innerText.includes("f2002a-ui-delete.csv")'
            '&&document.body.innerText.includes("被引用，不能删除")'
            '&&document.body.innerText.includes("当前页面已接入后端 API")'
        )
        listed = await _api(browser, "/api/v1/files?limit=100")
        assert listed["status"] == 200, listed
        listed_by_id = {
            item["id"]: item
            for item in listed["body"]["data"]
        }
        import_file = listed_by_id[seed["import_file_id"]]
        export_file = listed_by_id[seed["export_file_id"]]
        assert import_file["references"][0]["type"] == "contact_import"
        assert export_file["references"][0]["type"] == "export"

        referenced = await _api(
            browser,
            f"/api/v1/files/{seed['import_file_id']}",
            _delete_init(csrf, f"f2002a-referenced-{uuid.uuid4()}"),
        )
        assert referenced["status"] == 409, referenced
        assert referenced["body"]["error"]["code"] == "RESOURCE_IN_USE"

        scanning = await _api(
            browser,
            f"/api/v1/files/{seed['scanning_file_id']}",
            _delete_init(csrf, f"f2002a-scanning-{uuid.uuid4()}"),
        )
        assert scanning["status"] == 409, scanning
        assert scanning["body"]["error"]["code"] == "FILE_STATE_CONFLICT"

        cross_tenant = await _api(
            browser,
            f"/api/v1/files/{uuid.uuid4()}",
            _delete_init(csrf, f"f2002a-cross-tenant-{uuid.uuid4()}"),
        )
        assert cross_tenant["status"] == 404, cross_tenant

        replay_key = f"f2002a-replay-{uuid.uuid4()}"
        accepted = await _api(
            browser,
            f"/api/v1/files/{seed['api_file_id']}",
            _delete_init(csrf, replay_key),
        )
        replay = await _api(
            browser,
            f"/api/v1/files/{seed['api_file_id']}",
            _delete_init(csrf, replay_key),
        )
        assert accepted["status"] == replay["status"] == 202, (accepted, replay)
        assert accepted["body"]["data"]["id"] == replay["body"]["data"]["id"]
        api_job = await _wait_job(
            browser,
            accepted["body"]["data"]["status_url"],
        )
        assert api_job["body"]["data"]["status"] == "succeeded", api_job
        api_file = await _wait_file(browser, seed["api_file_id"], {"deleted"})
        assert api_file["body"]["data"]["status"] == "deleted"

        clicked = await browser.evaluate(
            "(()=>{"
            "const row=[...document.querySelectorAll('.el-table__row')]"
            f".find(item=>item.innerText.includes({json.dumps('f2002a-ui-delete.csv')}));"
            "if(!row)return false;"
            "const button=[...row.querySelectorAll('button')]"
            ".find(item=>item.innerText.trim()==='删除');"
            "if(!button)return false;button.click();return true;"
            "})()"
        )
        assert clicked is True
        await _wait_file(browser, seed["ui_file_id"], {"deleted"})
        await browser.wait(
            'document.body.innerText.includes("已删除")'
        )
        connected_banner_visible = await browser.evaluate(
            'document.body.innerText.includes("当前页面已接入后端 API")'
        )
        deleted_status_visible = await browser.evaluate(
            'document.body.innerText.includes("已删除")'
        )
        Path(args.screenshot).parent.mkdir(parents=True, exist_ok=True)
        await browser.screenshot(args.screenshot)

        evidence = {
            "tenant_code": seed["tenant_code"],
            "username": seed["username"],
            "import_reference_status": referenced["status"],
            "import_reference_code": referenced["body"]["error"]["code"],
            "export_reference_type": export_file["references"][0]["type"],
            "scanning_status": scanning["status"],
            "scanning_code": scanning["body"]["error"]["code"],
            "cross_tenant_status": cross_tenant["status"],
            "api_delete_status": accepted["status"],
            "idempotent_replay_same_job": (
                accepted["body"]["data"]["id"]
                == replay["body"]["data"]["id"]
            ),
            "api_job_status": api_job["body"]["data"]["status"],
            "api_file_status": api_file["body"]["data"]["status"],
            "browser_clicked_delete": clicked,
            "connected_banner_visible": connected_banner_visible,
            "deleted_status_visible": deleted_status_visible,
            "ui_file_id": seed["ui_file_id"],
            "api_file_id": seed["api_file_id"],
            "import_file_id": seed["import_file_id"],
            "scanning_file_id": seed["scanning_file_id"],
            "export_file_id": seed["export_file_id"],
        }
        Path(args.result).parent.mkdir(parents=True, exist_ok=True)
        Path(args.result).write_text(
            json.dumps(evidence, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(json.dumps(evidence, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
