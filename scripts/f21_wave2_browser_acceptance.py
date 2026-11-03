"""Run the F21 Wave-2 combined acceptance through one real Chrome session."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import subprocess
import urllib.request
from pathlib import Path
from typing import Any

import pyotp
import websockets
from f21_wave2_acceptance_common import (
    artifact_sha256,
    python_script_command,
    require_isolated_test_database,
)
from t03_browser_acceptance import Browser

ROOT = Path(__file__).resolve().parents[1]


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
        "return {status:response.status,body,cacheControl:"
        "response.headers.get('Cache-Control')};"
        "})()"
    )


async def _platform_login(
    browser: Browser,
    *,
    base_url: str,
    seed: dict[str, Any],
) -> None:
    platform = seed["platform"]
    await browser.command(
        "Page.navigate",
        {"url": f"{base_url}/platform-jobs"},
    )
    await browser.wait(
        "[...document.querySelectorAll('button')]"
        ".some(e=>e.textContent.trim()==='平台登录')"
    )
    await browser.click("平台登录")
    await browser.wait("!!document.querySelector('.el-dialog input[type=\"email\"]')")
    await browser.fill('.el-dialog input[type="email"]', platform["email"])
    await browser.fill(
        '.el-dialog input[type="password"]',
        platform["password"],
    )
    await browser.click("登录并进入 MFA")
    await browser.wait(
        '!!document.querySelector('
        "'.el-dialog input[autocomplete=\"one-time-code\"]')"
    )
    await browser.fill(
        '.el-dialog input[autocomplete="one-time-code"]',
        pyotp.TOTP(platform["totp_secret"]).now(),
    )
    await browser.click("验证平台会话")
    await browser.wait('document.body.innerText.includes("平台 P 会话已建立")')


def _row_expression(job_id: str, body: str) -> str:
    return (
        "(function(){"
        "const row=[...document.querySelectorAll('tbody tr')]"
        f".find(e=>e.textContent.includes({json.dumps(job_id)}));"
        'if(!row)throw Error("missing platform job row");'
        f"return {body};"
        "})()"
    )


async def _run_platform_jobs(
    browser: Browser,
    *,
    base_url: str,
    seed: dict[str, Any],
    screenshot: Path,
) -> dict[str, Any]:
    await _platform_login(browser, base_url=base_url, seed=seed)
    jobs = seed["platform"]["jobs"]
    await browser.wait(
        " && ".join(
            f"document.body.innerText.includes({json.dumps(value['id'])})"
            for value in jobs.values()
        )
    )

    labels = {
        key: await browser.evaluate(
            _row_expression(
                value["id"],
                "[...row.querySelectorAll('button')].map(e=>e.textContent.trim())",
            )
        )
        for key, value in jobs.items()
    }
    assert "取消任务" in labels["pending"], labels
    assert "请求取消" in labels["running"], labels
    assert "重试任务" in labels["failed"], labels
    assert "取消任务" not in labels["succeeded"], labels
    assert "重试任务" not in labels["succeeded"], labels
    forbidden = {"平台任务创建", "新建平台任务", "删除任务", "物理删除"}
    visible_labels = await browser.evaluate(
        "[...document.querySelectorAll('button')]"
        ".filter(e=>!!e.offsetParent).map(e=>e.textContent.trim())"
    )
    assert not forbidden.intersection(visible_labels), visible_labels

    await browser.evaluate(
        "(function(){"
        "const row=[...document.querySelectorAll('tbody tr')]"
        f".find(e=>e.textContent.includes({json.dumps(jobs['pending']['id'])}));"
        "const button=[...row.querySelectorAll('button')]"
        ".find(e=>e.textContent.trim()==='取消任务');button.click();"
        "})()"
    )
    await browser.click("确认取消")
    await browser.wait(
        _row_expression(
            jobs["pending"]["id"],
            "row.textContent.includes('cancelled')",
        )
    )

    await browser.evaluate(
        "(function(){"
        "const row=[...document.querySelectorAll('tbody tr')]"
        f".find(e=>e.textContent.includes({json.dumps(jobs['failed']['id'])}));"
        "const button=[...row.querySelectorAll('button')]"
        ".find(e=>e.textContent.trim()==='重试任务');button.click();"
        "})()"
    )
    await browser.click("确认重试")
    await browser.wait(
        "document.body.innerText.includes('已创建重试任务')"
    )

    create = await _api(
        browser,
        "/api/v1/platform-jobs",
        {
            "method": "POST",
            "headers": {"Content-Type": "application/json"},
            "body": "{}",
        },
    )
    assert create["status"] == 405, create
    delete = await _api(
        browser,
        f"/api/v1/platform-jobs/{jobs['succeeded']['id']}",
        {"method": "DELETE"},
    )
    assert delete["status"] == 405, delete

    screenshot.parent.mkdir(parents=True, exist_ok=True)
    await browser.screenshot(str(screenshot))
    page_text = await browser.evaluate("document.documentElement.innerText")
    assert seed["platform"]["password"] not in page_text
    assert seed["platform"]["totp_secret"] not in page_text
    return {
        "initial_control_labels": labels,
        "pending_cancelled": True,
        "retry_child_created": True,
        "generic_create_status": create["status"],
        "physical_delete_status": delete["status"],
        "screenshot": str(screenshot),
        "screenshot_sha256": artifact_sha256(screenshot),
    }


def _run_browser_script(
    script: Path,
    *,
    base_url: str,
    cdp_url: str,
    seed_path: Path,
    result: Path,
    screenshot_args: list[object],
) -> dict[str, Any]:
    if not script.is_file():
        raise SystemExit(
            f"missing accepted feature browser script {script}; "
            "run after Wave-2 integration"
        )
    subprocess.run(
        python_script_command(
            script,
            "--base-url",
            base_url,
            "--cdp-url",
            cdp_url,
            "--seed",
            seed_path,
            "--result",
            result,
            *screenshot_args,
        ),
        check=True,
        env=os.environ.copy(),
    )
    return json.loads(result.read_text(encoding="utf-8"))


async def _open_browser(cdp_url: str) -> tuple[Any, Browser]:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    targets = json.load(opener.open(f"{cdp_url}/json/list"))
    target = next(item for item in targets if item["type"] == "page")
    websocket = await websockets.connect(
        target["webSocketDebuggerUrl"],
        max_size=10_000_000,
    )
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
    return websocket, browser


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:5177")
    parser.add_argument("--cdp-url", default="http://127.0.0.1:19226")
    parser.add_argument("--seed", required=True, type=Path)
    parser.add_argument("--result", required=True, type=Path)
    parser.add_argument(
        "--artifact-dir",
        type=Path,
        default=ROOT / "docs/delivery/artifacts/f21-wave2",
    )
    args = parser.parse_args()

    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        raise SystemExit("DATABASE_URL is required")
    require_isolated_test_database(database_url)
    seed = json.loads(args.seed.read_text(encoding="utf-8"))
    args.artifact_dir.mkdir(parents=True, exist_ok=True)

    platform_screenshot = args.artifact_dir / "01-platform-jobs.png"
    websocket, browser = await _open_browser(args.cdp_url)
    try:
        platform_result = await _run_platform_jobs(
            browser,
            base_url=args.base_url,
            seed=seed,
            screenshot=platform_screenshot,
        )
    finally:
        await websocket.close()

    work_dir = Path(seed["work_dir"])
    observability_seed = work_dir / "f21_01ef_acceptance_seed.json"
    observability_result = args.artifact_dir / "observability-result.json"
    observability = _run_browser_script(
        ROOT / "scripts" / "f21_01ef_browser_acceptance.py",
        base_url=args.base_url,
        cdp_url=args.cdp_url,
        seed_path=observability_seed,
        result=observability_result,
        screenshot_args=[
            "--runtime-screenshot",
            args.artifact_dir / "02-runtime-logs.png",
            "--members-screenshot",
            args.artifact_dir / "03-online-members.png",
        ],
    )

    manual_seed = work_dir / "f2102_manual_reconciliation_acceptance_seed.json"
    manual_result = args.artifact_dir / "manual-result.json"
    manual = _run_browser_script(
        ROOT / "scripts" / "f2102_manual_reconciliation_browser_acceptance.py",
        base_url=args.base_url,
        cdp_url=args.cdp_url,
        seed_path=manual_seed,
        result=manual_result,
        screenshot_args=[
            "--screenshot",
            args.artifact_dir / "04-manual-reconciliation.png",
        ],
    )

    artifacts = sorted(
        path for path in args.artifact_dir.glob("*.png") if path.is_file()
    )
    evidence = {
        "status": "passed",
        "platform_jobs": platform_result,
        "observability": observability,
        "manual_reconciliation": manual,
        "artifact_sha256": {
            path.name: artifact_sha256(path) for path in artifacts
        },
        "no_demo_fallback": True,
        "no_main_merge": True,
    }
    args.result.parent.mkdir(parents=True, exist_ok=True)
    args.result.write_text(
        json.dumps(evidence, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(json.dumps(evidence, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
