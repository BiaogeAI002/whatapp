"""Drive the authenticated F20.01-A API flow through headless Chrome."""

import argparse
import asyncio
import base64
import hashlib
import io
import json
import os
import urllib.request
import uuid
import zipfile
from pathlib import Path
from typing import Any

import websockets
from t03_browser_acceptance import Browser

CSV_BODY = "name,phone\nAlice,+8613800138000\n"
EICAR = (
    "X5O!P%@AP[4\\PZX54(P^)7CC)7}$"
    "EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"
)


def _infected_xlsx() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", b"<Types/>")
        archive.writestr("xl/workbook.xml", b"<workbook/>")
        archive.writestr("xl/worksheets/sheet1.xml", b"<worksheet/>")
        archive.writestr("eicar.txt", EICAR.encode())
    return buffer.getvalue()


async def _api(
    browser: Browser,
    path: str,
    init: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return await browser.evaluate(
        "(async()=>{"
        f"const response=await fetch({json.dumps(path)},{json.dumps(init or {})});"
        "const text=await response.text();"
        "let body=null;"
        "try{body=text?JSON.parse(text):null}catch{body=text}"
        "return {status:response.status,body};"
        "})()"
    )


async def _csrf(browser: Browser) -> str:
    response = await _api(browser, "/api/v1/auth/csrf")
    assert response["status"] == 200, response
    return response["body"]["data"]["token"]


def _headers(csrf: str, *, key: str | None = None) -> dict[str, str]:
    headers = {"X-CSRF-Token": csrf}
    if key is not None:
        headers["Idempotency-Key"] = key
    return headers


async def _intent(
    browser: Browser,
    csrf: str,
    *,
    filename: str,
    body: bytes,
    mime: str = "text/csv",
) -> dict[str, Any]:
    response = await _api(
        browser,
        "/api/v1/files/upload-intents",
        {
            "method": "POST",
            "headers": {
                **_headers(csrf, key=f"f20-{uuid.uuid4()}"),
                "Content-Type": "application/json",
            },
            "body": json.dumps(
                {
                    "filename": filename,
                    "mime": mime,
                    "size_bytes": len(body),
                    "purpose": "contact_import",
                }
            ),
        },
    )
    assert response["status"] == 201, response
    return response["body"]["data"]


async def _put(browser: Browser, csrf: str, url: str, body: bytes) -> dict[str, Any]:
    encoded = base64.b64encode(body).decode("ascii")
    options = (
        json.dumps({"method": "PUT", "headers": _headers(csrf)})[:-1]
        + ",body:bytes}"
    )
    return await browser.evaluate(
        "(async()=>{"
        f"const raw=atob({json.dumps(encoded)});"
        "const bytes=Uint8Array.from(raw,c=>c.charCodeAt(0));"
        f"const response=await fetch({json.dumps(url)},{options});"
        "const text=await response.text();"
        "let body=null;try{body=text?JSON.parse(text):null}catch{body=text}"
        "return {status:response.status,body};"
        "})()"
    )


async def _complete(
    browser: Browser,
    csrf: str,
    file_id: str,
    body: bytes,
) -> dict[str, Any]:
    return await _api(
        browser,
        f"/api/v1/files/{file_id}/complete",
        {
            "method": "POST",
            "headers": {
                **_headers(csrf),
                "Content-Type": "application/json",
            },
            "body": json.dumps(
                {"sha256": hashlib.sha256(body).hexdigest()}
            ),
        },
    )


async def _wait_status(
    browser: Browser,
    file_id: str,
    expected: set[str],
) -> dict[str, Any]:
    latest: dict[str, Any] = {}
    for _ in range(80):
        latest = await _api(browser, f"/api/v1/files/{file_id}")
        status = (
            latest.get("body", {}).get("data", {}).get("status")
            if isinstance(latest.get("body"), dict)
            else None
        )
        if status in expected:
            return latest
        await asyncio.sleep(0.25)
    raise AssertionError(f"file status did not reach {expected}: {latest}")


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:5174")
    parser.add_argument("--cdp-url", default="http://127.0.0.1:19224")
    parser.add_argument("--seed", default="/tmp/f2001a-seed.json")
    parser.add_argument("--result", required=True)
    parser.add_argument("--screenshot", required=True)
    args = parser.parse_args()

    seed = json.loads(Path(args.seed).read_text(encoding="utf-8"))
    password = os.environ.get("F2001A_PASSWORD", seed["password"])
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
        await browser.fill("#current-password", password)
        await browser.evaluate('document.querySelector("form").requestSubmit()')
        await browser.wait('location.pathname === "/"')
        csrf = await _csrf(browser)

        csv_bytes = CSV_BODY.encode()
        clean_intent = await _intent(
            browser,
            csrf,
            filename="f20-clean.csv",
            body=csv_bytes,
        )
        clean_put = await _put(
            browser,
            csrf,
            clean_intent["upload_url"],
            csv_bytes,
        )
        assert clean_put["status"] == 204, clean_put
        clean_complete = await _complete(
            browser,
            csrf,
            clean_intent["file_id"],
            csv_bytes,
        )
        assert clean_complete["status"] == 202, clean_complete
        clean_ready = await _wait_status(
            browser,
            clean_intent["file_id"],
            {"ready", "failed", "rejected"},
        )
        assert clean_ready["body"]["data"]["status"] == "ready", clean_ready
        replay = await _put(
            browser,
            csrf,
            clean_intent["upload_url"],
            csv_bytes,
        )
        assert replay["status"] == 404, replay
        assert replay["body"]["error"]["code"] == "UPLOAD_TOKEN_INVALID"

        mime_intent = await _intent(
            browser,
            csrf,
            filename="not-really.csv",
            body=b"\x89PNG\r\n\x1a\nnot-a-real-png",
        )
        mime_rejected = await _put(
            browser,
            csrf,
            mime_intent["upload_url"],
            b"\x89PNG\r\n\x1a\nnot-a-real-png",
        )
        assert mime_rejected["status"] == 400, mime_rejected
        assert mime_rejected["body"]["error"]["code"] == "FILE_TYPE_NOT_ALLOWED"

        infected_bytes = _infected_xlsx()
        infected_intent = await _intent(
            browser,
            csrf,
            filename="f20-eicar.xlsx",
            body=infected_bytes,
            mime=(
                "application/vnd.openxmlformats-officedocument."
                "spreadsheetml.sheet"
            ),
        )
        infected_put = await _put(
            browser,
            csrf,
            infected_intent["upload_url"],
            infected_bytes,
        )
        assert infected_put["status"] == 204, infected_put
        infected_complete = await _complete(
            browser,
            csrf,
            infected_intent["file_id"],
            infected_bytes,
        )
        assert infected_complete["status"] == 202, infected_complete
        infected_result = await _wait_status(
            browser,
            infected_intent["file_id"],
            {"ready", "failed", "rejected"},
        )
        assert infected_result["body"]["data"]["status"] == "rejected", infected_result
        assert infected_result["body"]["data"]["error_code"] == "FILE_INFECTED"

        listed = await _api(browser, "/api/v1/files?limit=100")
        assert listed["status"] == 200, listed
        evidence = {
            "clean_file_id": clean_intent["file_id"],
            "clean_status": clean_ready["body"]["data"]["status"],
            "clean_scan_engine": clean_ready["body"]["data"]["scan_engine"],
            "token_replay_status": replay["status"],
            "token_replay_code": replay["body"]["error"]["code"],
            "mime_mismatch_status": mime_rejected["status"],
            "mime_mismatch_code": mime_rejected["body"]["error"]["code"],
            "infected_file_id": infected_intent["file_id"],
            "infected_status": infected_result["body"]["data"]["status"],
            "infected_error_code": infected_result["body"]["data"]["error_code"],
            "list_count": len(listed["body"]["data"]),
        }
        serialized = json.dumps(
            {
                "clean": clean_ready,
                "mime": mime_rejected,
                "infected": infected_result,
                "list": listed,
            },
            ensure_ascii=False,
        )
        forbidden = ("storage_key", "upload_token_hash", "private-files", "/runtime/")
        leaked = [value for value in forbidden if value in serialized]
        if leaked:
            raise AssertionError(f"sensitive fields leaked: {leaked}")
        evidence["sensitive_fields_absent"] = True

        await browser.evaluate(
            "(function(){"
            "document.body.innerHTML='';"
            "const root=document.createElement('main');"
            "root.style.cssText='font-family:system-ui;padding:48px;background:#f7f8fa;"
            "min-height:100vh;box-sizing:border-box';"
            "root.innerHTML='<h1 style=\"margin:0 0 12px\">F20.01-A 私有文件核心验收</h1>"
            "<p style=\"color:#475569;margin:0 0 28px\">真实 M 会话 · Vite 同源 API · "
            "独立 file-scan-worker · ClamAV</p>"
            "<pre id=\"f20-evidence\" style=\"background:#0f172a;color:#dbeafe;"
            "padding:24px;border-radius:12px;line-height:1.65;font-size:16px;"
            "white-space:pre-wrap\"></pre>';"
            "root.querySelector('#f20-evidence').textContent="
            f"{json.dumps(json.dumps(evidence, ensure_ascii=False, indent=2))};"
            "document.body.appendChild(root);"
            "})()"
        )
        await browser.screenshot(args.screenshot)
        Path(args.result).write_text(
            json.dumps(evidence, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(json.dumps(evidence, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
