"""Run DEC16/F20.02-B2A private File download acceptance through Chrome."""

import argparse
import asyncio
import base64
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
        "const buffer=await response.arrayBuffer();"
        "const text=new TextDecoder().decode(buffer);"
        "let body=null;try{body=text?JSON.parse(text):null}catch{body=text}"
        "return {status:response.status,body,bytes:"
        "Array.from(new Uint8Array(buffer))};"
        "})()"
    )


async def _csrf(browser: Browser) -> str:
    response = await _api(browser, "/api/v1/auth/csrf")
    assert response["status"] == 200, response
    return response["body"]["data"]["token"]


async def _login(
    browser: Browser,
    base_url: str,
    seed: dict[str, Any],
    username: str,
) -> str:
    await browser.command("Network.clearBrowserCookies")
    await browser.command("Page.navigate", {"url": f"{base_url}/login"})
    await browser.wait('!!document.querySelector("#tenant-code")')
    await browser.fill("#tenant-code", seed["tenant_code"])
    await browser.fill("#username", username)
    await browser.fill("#current-password", seed["password"])
    await browser.evaluate('document.querySelector("form").requestSubmit()')
    await browser.wait('location.pathname === "/"')
    return await _csrf(browser)


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:5174")
    parser.add_argument("--cdp-url", default="http://127.0.0.1:19226")
    parser.add_argument("--seed", required=True)
    parser.add_argument("--result", required=True)
    parser.add_argument("--screenshot", required=True)
    args = parser.parse_args()

    seed = json.loads(Path(args.seed).read_text(encoding="utf-8"))
    expected_bytes = list(base64.b64decode(seed["csv_base64"]))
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
            seed,
            seed["admin_username"],
        )
        await browser.command("Page.navigate", {"url": f"{args.base_url}/files"})
        await browser.wait(
            'document.body.innerText.includes("private-download-source.csv")'
            '&&[...document.querySelectorAll("button")]'
            '.some(button=>button.innerText.trim()==="私有下载")'
        )

        ticket = await _api(
            browser,
            f"/api/v1/files/{seed['file_id']}/download-tickets",
            {
                "method": "POST",
                "headers": {"X-CSRF-Token": csrf},
            },
        )
        assert ticket["status"] == 200, ticket
        ticket_url = ticket["body"]["data"]["ticket_url"]
        full = await _api(browser, ticket_url)
        assert full["status"] == 200, full
        assert full["bytes"] == expected_bytes
        ranged = await _api(
            browser,
            ticket_url,
            {"headers": {"Range": "bytes=0-9"}},
        )
        assert ranged["status"] == 206, ranged
        assert len(ranged["bytes"]) == 10

        await browser.evaluate(
            "window.__openedPrivateDownload=null;"
            "window.open=(url,target,features)=>{"
            "window.__openedPrivateDownload={url,target,features};"
            "return {closed:false};"
            "};"
        )
        clicked = await browser.evaluate(
            "(()=>{"
            "const button=[...document.querySelectorAll('button')]"
            ".find(item=>item.innerText.trim()==='私有下载');"
            "if(!button)return false;button.click();return true;"
            "})()"
        )
        assert clicked is True
        await browser.wait("!!window.__openedPrivateDownload")
        opened = await browser.evaluate("window.__openedPrivateDownload")
        assert opened["url"].startswith("/api/v1/file-downloads/"), opened
        assert opened["target"] == "_blank", opened

        await _login(
            browser,
            args.base_url,
            seed,
            seed["reader_username"],
        )
        reader_denied = await _api(
            browser,
            f"/api/v1/files/{seed['file_id']}/download-tickets",
            {
                "method": "POST",
                "headers": {"X-CSRF-Token": await _csrf(browser)},
            },
        )
        assert reader_denied["status"] == 403, reader_denied
        assert (
            reader_denied["body"]["error"]["code"]
            == "DOWNLOAD_SUBJECT_MISMATCH"
        )

        admin_csrf = await _login(
            browser,
            args.base_url,
            seed,
            seed["admin_username"],
        )
        rebound = await _api(browser, ticket_url)
        assert rebound["status"] == 403, rebound
        assert rebound["body"]["error"]["code"] == "DOWNLOAD_SUBJECT_MISMATCH"

        await browser.command("Page.navigate", {"url": f"{args.base_url}/files"})
        await browser.wait(
            'document.body.innerText.includes("private-download-source.csv")'
            '&&document.body.innerText.includes("私有下载")'
        )
        Path(args.screenshot).parent.mkdir(parents=True, exist_ok=True)
        await browser.screenshot(args.screenshot)
        evidence = {
            "tenant_code": seed["tenant_code"],
            "admin_username": seed["admin_username"],
            "reader_username": seed["reader_username"],
            "file_id": seed["file_id"],
            "ticket_issue_status": ticket["status"],
            "ticket_expires_at": ticket["body"]["data"]["expires_at"],
            "full_download_bytes": len(full["bytes"]),
            "range_status": ranged["status"],
            "range_bytes": len(ranged["bytes"]),
            "ui_open_target": opened["target"],
            "ui_ticket_url_template": "/api/v1/file-downloads/{ticket}",
            "reader_status": reader_denied["status"],
            "reader_error": reader_denied["body"]["error"]["code"],
            "new_session_status": rebound["status"],
            "new_session_error": rebound["body"]["error"]["code"],
            "admin_csrf_present": bool(admin_csrf),
        }
        Path(args.result).parent.mkdir(parents=True, exist_ok=True)
        Path(args.result).write_text(
            json.dumps(evidence, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(json.dumps(evidence, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
