"""Run F20.01-B/F10.01-C acceptance through a real Chrome session."""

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


async def _login(browser: Browser, base_url: str, seed: dict[str, Any]) -> str:
    await browser.command("Page.navigate", {"url": f"{base_url}/login"})
    await browser.wait('!!document.querySelector("#tenant-code")')
    await browser.fill("#tenant-code", seed["tenant_code"])
    await browser.fill("#username", seed["username"])
    await browser.fill("#current-password", seed["password"])
    await browser.evaluate('document.querySelector("form").requestSubmit()')
    await browser.wait('location.pathname === "/"')
    return await _csrf(browser)


async def _wait_import(
    browser: Browser,
    import_id: str,
    predicate,
    *,
    label: str,
) -> dict[str, Any]:
    latest: dict[str, Any] = {}
    for _ in range(160):
        latest = await _api(browser, f"/api/v1/contact-imports/{import_id}")
        data = latest.get("body", {}).get("data") if isinstance(latest, dict) else None
        if latest.get("status") == 200 and isinstance(data, dict) and predicate(data):
            return data
        await asyncio.sleep(0.25)
    raise AssertionError(f"{label} did not reach expected state: {latest}")


async def _wait_download(download_dir: Path) -> Path:
    for _ in range(160):
        files = [
            path for path in download_dir.iterdir()
            if path.is_file() and not path.name.endswith((".crdownload", ".part"))
        ]
        if files:
            return max(files, key=lambda path: path.stat().st_mtime)
        await asyncio.sleep(0.25)
    raise AssertionError(f"download did not finish: {list(download_dir.iterdir())}")


async def _open_structured_input(browser: Browser, text: str) -> None:
    await browser.wait(
        '[...document.querySelectorAll("input[type=radio]")]'
        '.some(e=>e.value==="structured")'
    )
    await browser.evaluate(
        "(function(){"
        "const radio=[...document.querySelectorAll('input[type=radio]')]"
        ".find(e=>e.value==='structured');"
        "if(!radio)throw Error('missing structured mode');radio.click();"
        "})()"
    )
    await browser.wait('!!document.querySelector(\'[aria-label="结构化联系人行"]\')')
    await browser.fill('[aria-label="结构化联系人行"]', text)


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:5173")
    parser.add_argument("--cdp-url", default="http://127.0.0.1:19226")
    parser.add_argument("--seed", default="/tmp/f1001c-seed.json")
    parser.add_argument("--download-dir", default="/tmp/f1001c-downloads")
    parser.add_argument("--result", required=True)
    parser.add_argument("--screenshot", required=True)
    args = parser.parse_args()

    download_dir = Path(args.download_dir)
    shutil.rmtree(download_dir, ignore_errors=True)
    download_dir.mkdir(parents=True, exist_ok=True)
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
        await browser.command(
            "Page.setDownloadBehavior",
            {"behavior": "allow", "downloadPath": str(download_dir)},
        )
        csrf = await _login(browser, args.base_url, seed)

        await browser.command(
            "Page.navigate",
            {"url": f"{args.base_url}/contact-imports"},
        )
        await browser.wait(
            'document.body.innerText.includes("F10.01-B/C · connected")'
        )
        await _open_structured_input(
            browser,
            "phone,display_name,first_name\n"
            "13900007701,Alice,Alice\n"
            "13900007701,Alice,Alicia\n"
            "13900007702,Valid Contact,Bob\n"
            'bad,"=SUM(1,1)",Error\n',
        )
        await browser.click("开始校验")
        await browser.wait('new URL(location.href).searchParams.has("import_id")')
        import_id = await browser.evaluate(
            'new URL(location.href).searchParams.get("import_id")'
        )
        ready = await _wait_import(
            browser,
            import_id,
            lambda data: data["status"] == "ready",
            label="import validation",
        )
        assert ready["counts"]["error"] >= 1, ready
        assert ready["counts"]["conflict"] >= 1, ready

        await browser.wait('!!document.querySelector("select.native-select")')
        await browser.evaluate(
            "(function(){"
            "const select=document.querySelector('select.native-select');"
            "const choices=[...select.options].filter(option=>option.value);"
            "select.value=choices[choices.length-1].value;"
            "select.dispatchEvent(new Event('change',{bubbles:true}));"
            "})()"
        )
        await browser.click("提交冲突选择")
        await _wait_import(
            browser,
            import_id,
            lambda data: data["status"] == "ready" and data["counts"]["conflict"] == 0,
            label="import conflict resolution",
        )
        await browser.wait(
            "[...document.querySelectorAll('button')].some("
            "e=>e.textContent.trim()==='确认导入'&&!e.disabled)"
        )
        await browser.click("确认导入")
        completed = await _wait_import(
            browser,
            import_id,
            lambda data: data["status"] in {"completed", "failed"},
            label="import apply",
        )
        assert completed["status"] == "completed", completed

        await browser.wait(
            "[...document.querySelectorAll('button')].some("
            "e=>e.textContent.trim()==='下载错误清单'&&!e.disabled)"
        )
        await browser.click("下载错误清单")
        downloaded = await _wait_download(download_dir)
        body = downloaded.read_bytes()
        csv_text = body.decode("utf-8-sig")
        assert body.startswith(b"\xef\xbb\xbf")
        assert "'=SUM(1,1)" in csv_text
        assert "PHONE_INVALID" in csv_text
        assert "VARIABLE_CONFLICT" in csv_text
        assert "Valid Contact" not in csv_text

        csrf = await _csrf(browser)
        export_job = await _api(
            browser,
            "/api/v1/exports",
            {
                "method": "POST",
                "headers": {
                    "X-CSRF-Token": csrf,
                    "Idempotency-Key": "f1001c-browser-range-export",
                    "Content-Type": "application/json",
                },
                "body": json.dumps(
                    {
                        "dataset": "import_errors",
                        "filters": {"import_id": import_id},
                    }
                ),
            },
        )
        assert export_job["status"] == 202, export_job
        export_id = export_job["body"]["data"]["resource"]["id"]

        for _ in range(80):
            detail = await _api(browser, f"/api/v1/exports/{export_id}")
            if detail["body"]["data"]["status"] == "succeeded":
                break
            await asyncio.sleep(0.25)
        else:
            raise AssertionError(f"export detail did not succeed: {detail}")

        ticket = await _api(
            browser,
            f"/api/v1/exports/{export_id}/download-tickets",
            {
                "method": "POST",
                "headers": {"X-CSRF-Token": csrf},
            },
        )
        assert ticket["status"] == 200, ticket
        ticket_url = ticket["body"]["data"]["ticket_url"]
        ranged = await browser.evaluate(
            "(async()=>{"
            f"const r=await fetch({json.dumps(ticket_url)},{{headers:{{Range:'bytes=0-9'}}}});"
            "const b=await r.arrayBuffer();"
            "return {status:r.status,length:b.byteLength,range:r.headers.get('Content-Range')};"
            "})()"
        )
        assert ranged == {
            "status": 206,
            "length": 10,
            "range": f"bytes 0-9/{len(body)}",
        }, ranged
        head = await browser.evaluate(
            "(async()=>{"
            f"const r=await fetch({json.dumps(ticket_url)},{{method:'HEAD'}});"
            "return {status:r.status,length:r.headers.get('Content-Length')};"
            "})()"
        )
        assert head["status"] == 200, head

        await browser.command("Network.clearBrowserCookies")
        await _login(browser, args.base_url, seed)
        denied = await _api(browser, ticket_url)
        assert denied["status"] == 403, denied
        assert denied["body"]["error"]["code"] == "DOWNLOAD_SUBJECT_MISMATCH"

        await browser.command(
            "Page.navigate",
            {"url": f"{args.base_url}/contact-imports?import_id={import_id}"},
        )
        await browser.wait('document.body.innerText.includes("completed")')
        await browser.screenshot(args.screenshot)

        evidence = {
            "tenant_code": seed["tenant_code"],
            "import_id": import_id,
            "import_counts": completed["counts"],
            "download_filename": downloaded.name,
            "download_bytes": len(body),
            "download_formula_sanitized": True,
            "range_status": ranged["status"],
            "range_bytes": ranged["length"],
            "head_status": head["status"],
            "second_session_status": denied["status"],
            "second_session_error": denied["body"]["error"]["code"],
            "log_path_template": "/file-downloads/{ticket}",
        }
        Path(args.result).write_text(
            json.dumps(evidence, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(json.dumps(evidence, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
