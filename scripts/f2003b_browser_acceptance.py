"""Drive F20.03-B dictionary acceptance through Chrome DevTools Protocol."""

import argparse
import asyncio
import json
import urllib.request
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


async def _login(
    browser: Browser,
    base_url: str,
    *,
    tenant_code: str,
    username: str,
    password: str,
) -> str:
    await browser.command("Network.clearBrowserCookies")
    await browser.command("Page.navigate", {"url": f"{base_url}/login"})
    await browser.wait('!!document.querySelector("#tenant-code")')
    await browser.fill("#tenant-code", tenant_code)
    await browser.fill("#username", username)
    await browser.fill("#current-password", password)
    await browser.evaluate('document.querySelector("form").requestSubmit()')
    await browser.wait('location.pathname === "/"')
    return await _csrf(browser)


async def _toggle(browser: Browser, code: str) -> None:
    await browser.evaluate(
        "(function(){"
        "const row=[...document.querySelectorAll('tr')]"
        f".find(row=>row.textContent.includes({json.dumps(code)}));"
        'if(!row)throw Error("missing dictionary row");'
        "const toggle=row.querySelector('.el-switch');"
        'if(!toggle)throw Error("missing dictionary toggle");toggle.click();'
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
                "height": 1100,
                "deviceScaleFactor": 1,
                "mobile": False,
            },
        )

        csrf = await _login(
            browser,
            args.base_url,
            tenant_code=seed["tenant_code"],
            username=seed["writer_username"],
            password=seed["password"],
        )
        await browser.command("Page.navigate", {"url": f"{args.base_url}/dictionaries"})
        await browser.wait(
            'document.body.innerText.includes("F20.03-B · connected")'
            '&&[...document.querySelectorAll("button")]'
            '.some(button=>button.textContent.trim()==="新增字典值")'
        )

        await browser.click("新增字典值")
        await browser.wait('!!document.querySelector(\'[aria-label="字典代码"]\')')
        await browser.fill('[aria-label="字典代码"]', " Offline_Event ")
        await browser.fill('[aria-label="字典标签"]', "线下活动")
        await browser.click("保存字典值")
        await browser.wait(
            'document.body.innerText.includes("offline_event")'
            '&&document.body.innerText.includes("线下活动")'
        )

        listed = await _api(browser, "/api/v1/dictionaries?limit=100")
        assert listed["status"] == 200, listed
        created = listed["body"]["data"][0]
        dictionary_id = created["id"]
        assert created["code"] == "offline_event", created
        assert created["version"] == 1, created
        assert "reference_count" not in created, created

        await browser.evaluate(
            "(function(){"
            "const row=[...document.querySelectorAll('tr')]"
            ".find(row=>row.textContent.includes('offline_event'));"
            "const button=[...row.querySelectorAll('button')]"
            ".find(button=>button.textContent.trim()==='编辑');"
            'if(!button)throw Error("missing edit button");button.click();'
            "})()"
        )
        await browser.wait('!!document.querySelector(\'[aria-label="字典标签"]\')')
        await browser.fill('[aria-label="字典标签"]', "线下会议")
        await browser.click("保存字典值")
        await browser.wait('document.body.innerText.includes("线下会议")')

        await _toggle(browser, "offline_event")
        await browser.wait(
            "fetch('/api/v1/dictionaries/'+"
            f"{json.dumps(dictionary_id)}"
            ").then(r=>r.json()).then(body=>body.data.enabled===false)"
        )
        await _toggle(browser, "offline_event")
        await browser.wait(
            "fetch('/api/v1/dictionaries/'+"
            f"{json.dumps(dictionary_id)}"
            ").then(r=>r.json()).then(body=>body.data.enabled===true)"
        )

        duplicate = await _api(
            browser,
            "/api/v1/dictionaries",
            {
                "method": "POST",
                "headers": {
                    "Content-Type": "application/json",
                    "X-CSRF-Token": csrf,
                    "Idempotency-Key": "dictionary-browser-duplicate-0001",
                },
                "body": json.dumps(
                    {
                        "category": "contact_source",
                        "code": "OFFLINE_EVENT",
                        "label": "重复来源",
                        "enabled": True,
                    }
                ),
            },
        )
        assert duplicate["status"] == 409, duplicate

        stale = await _api(
            browser,
            f"/api/v1/dictionaries/{dictionary_id}",
            {
                "method": "PATCH",
                "headers": {
                    "Content-Type": "application/json",
                    "X-CSRF-Token": csrf,
                    "If-Match": '"1"',
                },
                "body": json.dumps({"label": "陈旧更新"}),
            },
        )
        assert stale["status"] == 409, stale

        detail = await _api(browser, f"/api/v1/dictionaries/{dictionary_id}")
        assert detail["status"] == 200, detail
        final_row = detail["body"]["data"]
        assert final_row["label"] == "线下会议", final_row
        assert final_row["enabled"] is True, final_row
        assert final_row["version"] == 4, final_row

        Path(args.screenshot).parent.mkdir(parents=True, exist_ok=True)
        await browser.screenshot(args.screenshot)

        await _login(
            browser,
            args.base_url,
            tenant_code=seed["tenant_code"],
            username=seed["reader_username"],
            password=seed["password"],
        )
        await browser.command("Page.navigate", {"url": f"{args.base_url}/dictionaries"})
        await browser.wait(
            'document.body.innerText.includes("offline_event")'
            '&&!document.body.innerText.includes("新增字典值")'
        )

        await _login(
            browser,
            args.base_url,
            tenant_code=seed["other_tenant_code"],
            username=seed["other_username"],
            password=seed["password"],
        )
        isolated = await _api(browser, f"/api/v1/dictionaries/{dictionary_id}")
        assert isolated["status"] == 404, isolated

        evidence = {
            "tenant_code": seed["tenant_code"],
            "writer_username": seed["writer_username"],
            "reader_username": seed["reader_username"],
            "dictionary_id": dictionary_id,
            "normalized_code": created["code"],
            "created_version": created["version"],
            "duplicate_status": duplicate["status"],
            "stale_patch_status": stale["status"],
            "final_label": final_row["label"],
            "final_enabled": final_row["enabled"],
            "final_version": final_row["version"],
            "reader_mutations_hidden": True,
            "cross_tenant_status": isolated["status"],
            "fabricated_reference_count_absent": True,
            "screenshot": args.screenshot,
        }
        Path(args.result).parent.mkdir(parents=True, exist_ok=True)
        Path(args.result).write_text(
            json.dumps(evidence, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(json.dumps(evidence, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
