"""Run F20.02-B1 expiry retention acceptance through real Chrome."""

import argparse
import asyncio
import json
import subprocess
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


def _cleanup(*args: str) -> dict[str, Any]:
    completed = subprocess.run(
        [
            "docker",
            "exec",
            "-w",
            "/work/Service",
            "wa-api-t03-test",
            "python",
            "scripts/cleanup_expired_files.py",
            *args,
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(completed.stdout.strip().splitlines()[-1])


def _bytes_state(seed: dict[str, Any]) -> dict[str, bool]:
    code = (
        "import json;"
        "from pathlib import Path;"
        "from app.core.config import Settings;"
        "seed=json.loads(Path('/tmp/f2002b1-seed.json').read_text());"
        "root=Path(Settings().files_private_dir);"
        "print(json.dumps({key:(root / seed[key]).exists() for key in ("
        "'expired_storage_key','unexpired_storage_key',"
        "'contact_import_storage_key','unfinished_storage_key')}))"
    )
    completed = subprocess.run(
        [
            "docker",
            "exec",
            "-w",
            "/work/Service",
            "wa-api-t03-test",
            "python",
            "-c",
            code,
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(completed.stdout.strip())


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
        await browser.command("Network.clearBrowserCookies")
        await browser.command(
            "Emulation.setDeviceMetricsOverride",
            {
                "width": 1440,
                "height": 1100,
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

        await browser.command("Page.navigate", {"url": f"{args.base_url}/files"})
        await browser.wait(
            'document.body.innerText.includes("f2002b1-expired.csv")'
            '&&document.body.innerText.includes("已到期，等待清理")'
        )
        due_label_rows = await browser.evaluate(
            "[...document.querySelectorAll('.el-table__row')]"
            ".filter(row=>row.innerText.includes('已到期，等待清理')).length"
        )
        assert due_label_rows == 1, due_label_rows

        dry_run = _cleanup("--dry-run", "--batch-size", "20")
        assert dry_run["candidates"] == 1, dry_run
        assert dry_run["enqueued"] == 0, dry_run

        cleanup = _cleanup(
            "--process-jobs",
            "--batch-size",
            "20",
            "--max-runs",
            "20",
        )
        assert cleanup["enqueued"] == 1, cleanup
        assert cleanup["processed"] == 1, cleanup

        await browser.command("Page.reload", {"ignoreCache": True})
        await browser.wait(
            'document.body.innerText.includes("f2002b1-expired.csv")'
            '&&document.body.innerText.includes("已删除")'
            '&&document.body.innerText.includes("f2002b1-unexpired.csv")'
            '&&document.body.innerText.includes("f2002b1-contact-import.csv")'
        )
        listed = await _api(browser, "/api/v1/files?limit=100")
        assert listed["status"] == 200, listed
        files = {item["id"]: item for item in listed["body"]["data"]}
        states = _bytes_state(seed)
        assert files[seed["expired_file_id"]]["status"] == "deleted"
        assert files[seed["unexpired_file_id"]]["status"] == "ready"
        assert files[seed["contact_import_file_id"]]["status"] == "ready"
        assert files[seed["unfinished_file_id"]]["status"] == "ready"
        assert states == {
            "expired_storage_key": False,
            "unexpired_storage_key": True,
            "contact_import_storage_key": True,
            "unfinished_storage_key": True,
        }, states

        Path(args.screenshot).parent.mkdir(parents=True, exist_ok=True)
        await browser.screenshot(args.screenshot)
        evidence = {
            "tenant_code": seed["tenant_code"],
            "username": seed["username"],
            "dry_run": dry_run,
            "cleanup": cleanup,
            "due_label_rows_before_cleanup": due_label_rows,
            "expired_file_status": files[seed["expired_file_id"]]["status"],
            "unexpired_file_status": files[seed["unexpired_file_id"]]["status"],
            "contact_import_file_status": files[
                seed["contact_import_file_id"]
            ]["status"],
            "unfinished_owner_file_status": files[
                seed["unfinished_file_id"]
            ]["status"],
            **states,
        }
        Path(args.result).parent.mkdir(parents=True, exist_ok=True)
        Path(args.result).write_text(
            json.dumps(evidence, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(json.dumps(evidence, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
