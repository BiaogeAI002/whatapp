"""Run F10.03-A contact export acceptance through a real Chrome session."""

import argparse
import asyncio
import json
import shutil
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


async def _wait_download(download_dir: Path, previous: set[str]) -> Path:
    for _ in range(160):
        files = [
            path
            for path in download_dir.iterdir()
            if path.is_file()
            and path.name not in previous
            and not path.name.endswith((".crdownload", ".part"))
        ]
        if files:
            return max(files, key=lambda path: path.stat().st_mtime)
        await asyncio.sleep(0.25)
    raise AssertionError("contact export download did not finish")


async def _open_export(browser: Browser, *, include_full_phone: bool) -> None:
    await browser.click("导出联系人")
    await browser.wait('!!document.querySelector(\'[aria-label="导出标签"]\')')
    await browser.fill('[aria-label="导出标签"]', "vip")
    if include_full_phone:
        await browser.wait(
            '!!document.querySelector(\'[aria-label="导出完整号码"]\')'
        )
        await browser.evaluate(
            'document.querySelector(\'[aria-label="导出完整号码"]\').click()'
        )
    else:
        hidden = await browser.evaluate(
            '!document.querySelector(\'[aria-label="导出完整号码"]\')'
        )
        assert hidden is True
    await browser.click("开始导出")


async def _export_via_api(
    browser: Browser,
    csrf: str,
) -> tuple[str, str]:
    created = await _api(
        browser,
        "/api/v1/exports",
        {
            "method": "POST",
            "headers": {
                "X-CSRF-Token": csrf,
                "Idempotency-Key": "f1003a-browser-range-export",
                "Content-Type": "application/json",
            },
            "body": json.dumps(
                {
                    "dataset": "contacts",
                    "filters": {"tag": "vip"},
                    "include_full_phone": True,
                }
            ),
        },
    )
    assert created["status"] == 202, created
    job = created["body"]["data"]
    for _ in range(80):
        job_response = await _api(browser, job["status_url"])
        job = job_response["body"]["data"]
        if job["status"] in {"succeeded", "failed"}:
            break
        await asyncio.sleep(0.25)
    assert job["status"] == "succeeded", job

    export_id = job["resource"]["id"]
    detail = await _api(browser, f"/api/v1/exports/{export_id}")
    assert detail["status"] == 200, detail
    assert detail["body"]["data"]["file_id"]
    ticket = await _api(
        browser,
        f"/api/v1/exports/{export_id}/download-tickets",
        {
            "method": "POST",
            "headers": {"X-CSRF-Token": csrf},
        },
    )
    assert ticket["status"] == 200, ticket
    return export_id, ticket["body"]["data"]["ticket_url"]


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:5173")
    parser.add_argument("--cdp-url", default="http://127.0.0.1:19226")
    parser.add_argument("--seed", required=True)
    parser.add_argument("--download-dir", required=True)
    parser.add_argument("--result", required=True)
    parser.add_argument("--screenshot", required=True)
    args = parser.parse_args()

    seed = json.loads(Path(args.seed).read_text(encoding="utf-8"))
    download_dir = Path(args.download_dir)
    shutil.rmtree(download_dir, ignore_errors=True)
    download_dir.mkdir(parents=True, exist_ok=True)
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
        await browser.command(
            "Page.setDownloadBehavior",
            {"behavior": "allow", "downloadPath": str(download_dir)},
        )

        await _login(
            browser,
            args.base_url,
            seed,
            seed["masked_username"],
        )
        await browser.command(
            "Page.navigate",
            {"url": f"{args.base_url}/contacts"},
        )
        await browser.wait(
            'document.body.innerText.includes("F10-A/F10.03-A · connected")'
        )

        before = {path.name for path in download_dir.iterdir()}
        await _open_export(browser, include_full_phone=False)
        masked_file = await _wait_download(download_dir, before)
        masked_bytes = masked_file.read_bytes()
        masked_text = masked_bytes.decode("utf-8-sig")
        assert masked_bytes.startswith(b"\xef\xbb\xbf")
        assert "'=SUM(1,1)" in masked_text
        assert "Acceptance Alice" in masked_text
        assert "+8613900030301" not in masked_text
        assert "Lead Only" not in masked_text
        assert "Erased Contact" not in masked_text

        csrf = await _login(
            browser,
            args.base_url,
            seed,
            seed["admin_username"],
        )
        await browser.command(
            "Page.navigate",
            {"url": f"{args.base_url}/contacts"},
        )
        await browser.wait(
            'document.body.innerText.includes("F10-A/F10.03-A · connected")'
        )
        before = {path.name for path in download_dir.iterdir()}
        await _open_export(browser, include_full_phone=True)
        full_file = await _wait_download(download_dir, before)
        full_bytes = full_file.read_bytes()
        full_text = full_bytes.decode("utf-8-sig")
        assert "+8613900030301" in full_text
        assert "+8613900030302" in full_text
        assert "+86****0301" in full_text
        assert "Erased Contact" not in full_text

        export_id, ticket_url = await _export_via_api(browser, csrf)
        ranged = await browser.evaluate(
            "(async()=>{"
            f"const r=await fetch({json.dumps(ticket_url)},"
            "{headers:{Range:'bytes=0-9'}});"
            "const b=await r.arrayBuffer();"
            "return {status:r.status,length:b.byteLength,range:"
            "r.headers.get('Content-Range')};"
            "})()"
        )
        assert ranged["status"] == 206, ranged
        assert ranged["length"] == 10, ranged
        head = await browser.evaluate(
            "(async()=>{"
            f"const r=await fetch({json.dumps(ticket_url)},"
            "{method:'HEAD'});"
            "return {status:r.status,length:r.headers.get('Content-Length')};"
            "})()"
        )
        assert head["status"] == 200, head

        await _login(
            browser,
            args.base_url,
            seed,
            seed["admin_username"],
        )
        denied = await _api(browser, ticket_url)
        assert denied["status"] == 403, denied
        assert (
            denied["body"]["error"]["code"]
            == "DOWNLOAD_SUBJECT_MISMATCH"
        ), denied

        await browser.command(
            "Page.navigate",
            {"url": f"{args.base_url}/contacts"},
        )
        await browser.wait(
            'document.body.innerText.includes("F10-A/F10.03-A · connected")'
        )
        await browser.wait(
            'document.body.innerText.includes("Acceptance Alice")'
            '&&document.body.innerText.includes("vip")'
        )
        await asyncio.sleep(1)
        await browser.click("导出联系人")
        await browser.wait('!!document.querySelector(\'[aria-label="导出标签"]\')')
        await asyncio.sleep(1)
        await browser.screenshot(args.screenshot)

        evidence = {
            "tenant_code": seed["tenant_code"],
            "masked_username": seed["masked_username"],
            "admin_username": seed["admin_username"],
            "masked_filename": masked_file.name,
            "masked_bytes": len(masked_bytes),
            "full_filename": full_file.name,
            "full_bytes": len(full_bytes),
            "formula_sanitized": True,
            "erased_excluded": True,
            "lead_filter_excluded": True,
            "range_export_id": export_id,
            "range_status": ranged["status"],
            "range_bytes": ranged["length"],
            "head_status": head["status"],
            "second_session_status": denied["status"],
            "second_session_error": denied["body"]["error"]["code"],
            "log_path_template": "/file-downloads/{ticket}",
        }
        Path(args.result).parent.mkdir(parents=True, exist_ok=True)
        Path(args.result).write_text(
            json.dumps(evidence, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(json.dumps(evidence, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
