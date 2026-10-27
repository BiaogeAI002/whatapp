"""Run F10.01-B file contact-import acceptance through real Chrome."""

import argparse
import asyncio
import base64
import io
import json
import urllib.request
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

import websockets
import xlwt
from openpyxl import Workbook
from t03_browser_acceptance import Browser

CSV_MIME = "text/csv"
XLS_MIME = "application/vnd.ms-excel"
XLSX_MIME = (
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
)


def _rows(phone: int) -> list[list[Any]]:
    return [
        ["Phone", "Name", "first_name", "Company"],
        [f"{phone}", "Alice", "Alice", "Acme"],
        [f"{phone}", "Alice", "Alicia", "Acme"],
        [f"{phone + 1}", "Bob", "Bob", "Globex"],
    ]


def _csv_bytes(phone: int) -> bytes:
    rows = _rows(phone)
    return (
        "\n".join(",".join(str(value) for value in row) for row in rows)
        + "\n"
    ).encode()


def _xls_bytes(phone: int) -> bytes:
    workbook = xlwt.Workbook()
    sheet = workbook.add_sheet("Contacts")
    for row_index, row in enumerate(_rows(phone)):
        for column_index, value in enumerate(row):
            sheet.write(row_index, column_index, value)
    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()


def _xlsx_bytes(phone: int) -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Contacts"
    for row in _rows(phone):
        sheet.append(row)
    output = io.BytesIO()
    workbook.save(output)
    workbook.close()
    return output.getvalue()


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


def _mutation_headers(csrf: str, idempotency_key: str | None = None) -> dict[str, str]:
    headers = {
        "X-CSRF-Token": csrf,
        "Content-Type": "application/json",
    }
    if idempotency_key is not None:
        headers["Idempotency-Key"] = idempotency_key
    return headers


async def _set_file(
    browser: Browser,
    *,
    name: str,
    mime: str,
    content: bytes,
) -> None:
    encoded = base64.b64encode(content).decode("ascii")
    await browser.evaluate(
        "(function(){"
        "const input=document.querySelector('[data-testid=\"contact-file-input\"]');"
        "if(!input)throw Error('missing contact file input');"
        f"const raw=atob({json.dumps(encoded)});"
        "const bytes=Uint8Array.from(raw,c=>c.charCodeAt(0));"
        f"const file=new File([bytes],{json.dumps(name)},{{type:{json.dumps(mime)}}});"
        "const transfer=new DataTransfer();"
        "transfer.items.add(file);"
        "input.files=transfer.files;"
        "input.dispatchEvent(new Event('change',{bubbles:true}));"
        "})()"
    )


async def _wait_import(
    browser: Browser,
    import_id: str,
    predicate: Callable[[dict[str, Any]], bool],
    *,
    label: str,
) -> dict[str, Any]:
    latest: dict[str, Any] = {}
    for _ in range(160):
        response = await _api(browser, f"/api/v1/contact-imports/{import_id}")
        latest = response
        body = response.get("body")
        data = body.get("data") if isinstance(body, dict) else None
        if response["status"] == 200 and isinstance(data, dict) and predicate(data):
            return data
        await asyncio.sleep(0.25)
    raise AssertionError(f"{label} did not reach expected state: {latest}")


async def _login(browser: Browser, base_url: str, seed: dict[str, Any]) -> str:
    await browser.command("Page.navigate", {"url": f"{base_url}/login"})
    await browser.wait('!!document.querySelector("#tenant-code")')
    await browser.fill("#tenant-code", seed["tenant_code"])
    await browser.fill("#username", seed["username"])
    await browser.fill("#current-password", seed["password"])
    await browser.evaluate('document.querySelector("form").requestSubmit()')
    await browser.wait('location.pathname === "/"')
    return await _csrf(browser)


async def _start_file_mode(browser: Browser) -> None:
    await browser.wait(
        '!!document.querySelector(\'[data-testid="file-mode"]\')'
    )
    await browser.evaluate(
        'document.querySelector(\'[data-testid="file-mode"]\').click()'
    )
    await browser.wait(
        '!!document.querySelector(\'[data-testid="contact-file-input"]\')'
    )


async def _run_file_import(
    browser: Browser,
    *,
    filename: str,
    mime: str,
    content: bytes,
) -> dict[str, Any]:
    await _start_file_mode(browser)
    await _set_file(browser, name=filename, mime=mime, content=content)
    await browser.wait(
        "[...document.querySelectorAll('button')].some("
        "e=>e.textContent.trim()==='上传并扫描'&&!e.disabled)"
    )
    await browser.click("上传并扫描")
    await browser.wait('document.body.innerText.includes("映射列")')
    await browser.click("添加自定义列")
    await browser.wait(
        '!!document.querySelector(\'[aria-label="自定义变量键"]\')'
    )
    await browser.fill('[aria-label="自定义变量键"]', "company")
    await browser.wait(
        "[...document.querySelectorAll('button')].some("
        "e=>e.textContent.trim()==='创建文件导入'&&!e.disabled)"
    )
    await browser.click("创建文件导入")
    await browser.wait('new URL(location.href).searchParams.has("import_id")')
    import_id = await browser.evaluate(
        'new URL(location.href).searchParams.get("import_id")'
    )

    validating = await _wait_import(
        browser,
        import_id,
        lambda data: data["status"] in {"ready", "failed"},
        label=f"{filename} validation",
    )
    assert validating["status"] == "ready", validating
    before_resolution = validating["counts"]["conflict"]

    if before_resolution:
        await browser.wait('!!document.querySelector("select.native-select")')
        await browser.evaluate(
            "(function(){"
            "const select=document.querySelector('select.native-select');"
            "const choices=[...select.options].filter(option=>option.value);"
            "if(!choices.length)throw Error('missing conflict choice');"
            "select.value=choices[choices.length-1].value;"
            "select.dispatchEvent(new Event('change',{bubbles:true}));"
            "})()"
        )
        await browser.click("提交冲突选择")

    ready = await _wait_import(
        browser,
        import_id,
        lambda data: data["status"] == "ready" and data["counts"]["conflict"] == 0,
        label=f"{filename} conflict resolution",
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
        label=f"{filename} apply",
    )
    assert completed["status"] == "completed", completed

    rows_response = await _api(
        browser,
        f"/api/v1/contact-imports/{import_id}/rows?limit=100",
    )
    assert rows_response["status"] == 200, rows_response
    rows = rows_response["body"]["data"]
    selected = [row for row in rows if row["selected"]]
    assert selected and all(row["contact_id"] for row in selected), rows

    await browser.command("Page.reload")
    await browser.wait(
        'document.body.innerText.includes("completed")'
    )
    return {
        "filename": filename,
        "import_id": import_id,
        "source_kind": completed["source_kind"],
        "before_resolution_conflicts": before_resolution,
        "ready_counts": ready["counts"],
        "completed_counts": completed["counts"],
        "selected_rows": len(selected),
        "selected_contacts": sorted({row["contact_id"] for row in selected}),
        "refresh_restored": True,
    }


async def _verify_unready_file(browser: Browser, csrf: str) -> dict[str, Any]:
    intent = await _api(
        browser,
        "/api/v1/files/upload-intents",
        {
            "method": "POST",
            "headers": _mutation_headers(
                csrf,
                f"f10b-unready-{uuid.uuid4()}",
            ),
            "body": json.dumps(
                {
                    "filename": "unready.csv",
                    "mime": CSV_MIME,
                    "size_bytes": 24,
                    "purpose": "contact_import",
                }
            ),
        },
    )
    assert intent["status"] == 201, intent
    file_id = intent["body"]["data"]["file_id"]
    rejected = await _api(
        browser,
        "/api/v1/contact-imports",
        {
            "method": "POST",
            "headers": _mutation_headers(
                csrf,
                f"f10b-unready-import-{uuid.uuid4()}",
            ),
            "body": json.dumps(
                {
                    "file_id": file_id,
                    "mapping": {"phone": "Phone"},
                    "default_region": "CN",
                }
            ),
        },
    )
    assert rejected["status"] == 409, rejected
    assert rejected["body"]["error"]["code"] == "FILE_NOT_READY", rejected
    return {
        "file_id": file_id,
        "status": rejected["status"],
        "error_code": rejected["body"]["error"]["code"],
    }


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:5173")
    parser.add_argument("--cdp-url", default="http://127.0.0.1:19225")
    parser.add_argument("--seed", default="/tmp/f1001b-seed.json")
    parser.add_argument("--result", required=True)
    parser.add_argument("--screenshot", required=True)
    args = parser.parse_args()

    seed = json.loads(Path(args.seed).read_text(encoding="utf-8"))
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    targets = json.load(opener.open(f"{args.cdp_url}/json/list"))
    target = next(item for item in targets if item["type"] == "page")
    async with websockets.connect(
        target["webSocketDebuggerUrl"],
        max_size=20_000_000,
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
        csrf = await _login(browser, args.base_url, seed)
        unready = await _verify_unready_file(browser, csrf)

        fixtures = [
            (
                "f10b-contacts.csv",
                CSV_MIME,
                _csv_bytes(18800138100),
            ),
            (
                "f10b-contacts.xls",
                XLS_MIME,
                _xls_bytes(18800138200),
            ),
            (
                "f10b-contacts.xlsx",
                XLSX_MIME,
                _xlsx_bytes(18800138300),
            ),
        ]
        results: list[dict[str, Any]] = []
        for filename, mime, content in fixtures:
            await browser.command(
                "Page.navigate",
                {"url": f"{args.base_url}/contact-imports"},
            )
            await browser.wait(
                'document.body.innerText.includes("F10.01-B · connected")'
            )
            results.append(
                await _run_file_import(
                    browser,
                    filename=filename,
                    mime=mime,
                    content=content,
                )
            )

        await browser.screenshot(args.screenshot)
        evidence = {
            "tenant_code": seed["tenant_code"],
            "username": seed["username"],
            "formats": results,
            "unready_file": unready,
            "manual_and_permission_regressions": "automated_tests",
            "cross_tenant": "automated_tests",
            "worker": "contact-import-worker + file-scan-worker + ClamAV",
        }
        Path(args.result).write_text(
            json.dumps(evidence, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(json.dumps(evidence, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
