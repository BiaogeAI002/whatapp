"""Drive T06-A2F keyword rule, hit baseline and scan acceptance through Chrome."""

import argparse
import asyncio
import json
import os
import subprocess
import urllib.parse
import urllib.request
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import websockets
from sqlalchemy.engine import make_url
from t03_browser_acceptance import Browser

TENANT_CODE = "acme-t03"
USERNAME = "m-keywords-acceptance"


def _env_value(path: Path, key: str) -> str:
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith(f"{key}="):
            return line.split("=", 1)[1].strip()
    raise AssertionError(f"{key} missing from {path}")


def _connection_instance(
    database_url: str,
    tenant_code: str,
    connection_id: str,
) -> str:
    database = make_url(database_url).database
    query = (
        "SELECT bc.external_business_id "
        f"FROM {database}.business_connections bc "
        f"JOIN {database}.tenants t ON t.id=bc.tenant_id "
        "WHERE t.code=:tenant_code "
        "AND bc.id=UNHEX(REPLACE(:connection_id,'-','')) "
        "AND bc.external_business_id IS NOT NULL LIMIT 1"
    ).replace(":tenant_code", repr(tenant_code)).replace(
        ":connection_id",
        repr(connection_id),
    )
    value = subprocess.check_output(
        [
            "docker",
            "exec",
            "infra-mysql-1",
            "mysql",
            "-uroot",
            "-proot",
            "-N",
            "-B",
            "-e",
            query,
        ],
        text=True,
        stderr=subprocess.DEVNULL,
    ).strip()
    if not value:
        raise AssertionError("active connection instance is unavailable")
    return value


async def _set_value(browser: Browser, selector: str, value: str) -> None:
    await browser.evaluate(
        "(function(){"
        f"const e=document.querySelector({json.dumps(selector)});"
        "if(!e)throw Error('missing field '+"
        f"{json.dumps(selector)}"
        ");"
        "const proto=e instanceof HTMLTextAreaElement?"
        "HTMLTextAreaElement.prototype:HTMLInputElement.prototype;"
        "const setter=Object.getOwnPropertyDescriptor(proto,'value').set;"
        f"setter.call(e,{json.dumps(value)});"
        "e.dispatchEvent(new Event('input',{bubbles:true}));"
        "})()"
    )


async def _api(
    browser: Browser,
    path: str,
    *,
    method: str = "GET",
    body: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    init = {
        "method": method,
        "headers": headers or {},
    }
    if body is not None:
        init["headers"] = {
            **init["headers"],
            "Content-Type": "application/json",
        }
        init["body"] = json.dumps(body, ensure_ascii=False)
    return await browser.evaluate(
        "(async()=>{"
        f"const r=await fetch({json.dumps(path)},{json.dumps(init)});"
        "const b=await r.json().catch(()=>null);"
        "return {status:r.status,body:b};"
        "})()"
    )


async def _click_row_action(browser: Browser, row_text: str, action: str) -> None:
    await browser.evaluate(
        "(function(){"
        f"const row=[...document.querySelectorAll('tr')].find("
        f"e=>e.textContent.includes({json.dumps(row_text)}));"
        "if(!row)throw Error('missing row');"
        f"const button=[...row.querySelectorAll('button')].find("
        f"e=>e.textContent.trim()==={json.dumps(action)});"
        "if(!button)throw Error('missing row action');button.click();"
        "})()"
    )


async def _confirm_dialog(browser: Browser) -> None:
    await browser.evaluate(
        "(function(){"
        "const box=document.querySelector('.el-message-box');"
        "if(!box)throw Error('missing confirm dialog');"
        "const button=[...box.querySelectorAll('button')].find("
        "e=>e.classList.contains('el-button--primary'));"
        "if(!button)throw Error('missing confirm button');button.click();"
        "})()"
    )


async def _submit_scan(browser: Browser) -> None:
    await browser.click("立即扫描")
    await browser.wait('!!document.querySelector(\'[aria-label="扫描开始时间"]\')')
    await browser.click("提交扫描")


async def _wait_scan_succeeded(browser: Browser) -> None:
    await browser.wait(
        "document.body.innerText.includes('扫描 Job') && "
        "document.body.innerText.includes('succeeded')"
    )


async def _inject_text(
    browser: Browser,
    connection_id: str,
    instance: str,
    webhook_token: str,
    *,
    message_id: str,
    text: str,
    phone_suffix: str,
) -> dict[str, Any]:
    payload = {
        "event": "messages.upsert",
        "instance": instance,
        "date_time": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "data": {
            "key": {
                "remoteJid": f"86138{phone_suffix}@s.whatsapp.net",
                "fromMe": False,
                "id": message_id,
            },
            "pushName": "T06A2F Browser",
            "message": {"conversation": text},
            "messageTimestamp": int(datetime.now(UTC).timestamp()),
        },
    }
    return await _api(
        browser,
        f"/api/v1/webhooks/provider/{connection_id}",
        method="POST",
        body=payload,
        headers={"X-WA-Webhook-Token": webhook_token},
    )


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:5176")
    parser.add_argument("--cdp-url", default="http://127.0.0.1:19223")
    parser.add_argument("--result", default="/tmp/t06a2f-browser.json")
    parser.add_argument("--rules-screenshot", default="/tmp/t06a2f-keyword-rules.png")
    parser.add_argument("--hits-screenshot", default="/tmp/t06a2f-keyword-hits.png")
    parser.add_argument("--scan-screenshot", default="/tmp/t06a2f-keyword-scan.png")
    args = parser.parse_args()

    suffix = uuid.uuid4().hex[:8]
    password = os.environ.get("T06A2F_PASSWORD")
    if not password:
        raise SystemExit("T06A2F_PASSWORD is required")
    phrase_v1 = f"T06A2F-{suffix}-报价"
    phrase_v2 = f"T06A2F-{suffix}-询价"
    webhook_token = _env_value(
        Path("infra/t03/.env.local"),
        "EVOLUTION_WEBHOOK_TOKEN",
    )
    database_url = _env_value(
        Path("infra/t03/.env.local"),
        "DATABASE_URL",
    )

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
                "height": 1200,
                "deviceScaleFactor": 1,
                "mobile": False,
            },
        )

        await browser.command("Page.navigate", {"url": f"{args.base_url}/login"})
        await browser.wait('!!document.querySelector("#tenant-code")')
        await browser.fill("#tenant-code", TENANT_CODE)
        await browser.fill("#username", USERNAME)
        await browser.fill("#current-password", password)
        await browser.evaluate('document.querySelector("form").requestSubmit()')
        await browser.wait('location.pathname === "/"')

        connections = await _api(browser, "/api/v1/connections?limit=100")
        if connections["status"] != 200:
            raise AssertionError(f"connection read failed: {connections}")
        connection = next(
            (
                row
                for row in connections["body"]["data"]
                if row["status"] == "active"
            ),
            None,
        )
        if connection is None:
            raise AssertionError("active connection unavailable")
        instance = _connection_instance(
            database_url,
            TENANT_CODE,
            connection["id"],
        )

        controlled_id = f"t06a2f-controlled-{suffix}-1"
        scheduled = await _inject_text(
            browser,
            connection["id"],
            instance,
            webhook_token,
            message_id=controlled_id,
            text=f"扫描前消息 {phrase_v1}",
            phone_suffix=f"{int(suffix, 16) % 10**8:08d}",
        )
        if scheduled["status"] not in {200, 201, 202}:
            raise AssertionError(f"controlled webhook failed: {scheduled}")

        await browser.command(
            "Page.navigate",
            {"url": f"{args.base_url}/keyword-rules"},
        )
        await browser.wait(
            "document.body.innerText.includes('F09 · connected') && "
            "[...document.querySelectorAll('button')]"
            ".some(e=>e.textContent.trim()==='新建规则')"
        )
        await browser.click("新建规则")
        await browser.wait('!!document.querySelector(\'[aria-label="关键词短语"]\')')
        await _set_value(browser, '[aria-label="关键词短语"]', phrase_v1)
        await browser.click("保存规则")
        await browser.wait(
            f"document.body.innerText.includes({json.dumps(phrase_v1)})"
        )
        rules_result = await _api(
            browser,
            "/api/v1/keyword-rules?"
            + urllib.parse.urlencode({"q": phrase_v1, "limit": 100}),
        )
        if rules_result["status"] != 200 or len(rules_result["body"]["data"]) != 1:
            raise AssertionError(f"rule creation failed: {rules_result}")
        rule = rules_result["body"]["data"][0]
        await browser.screenshot(args.rules_screenshot)

        await browser.command(
            "Page.navigate",
            {"url": f"{args.base_url}/keyword-hits"},
        )
        await browser.wait(
            "document.body.innerText.includes('F09 · connected') && "
            "[...document.querySelectorAll('button')]"
            ".some(e=>e.textContent.trim()==='立即扫描')"
        )
        await _submit_scan(browser)
        await _wait_scan_succeeded(browser)
        first_scan_screenshot = args.scan_screenshot
        await browser.screenshot(first_scan_screenshot)

        await _set_value(browser, '[aria-label="正文查询"]', phrase_v1)
        await browser.click("查询命中")
        await browser.wait(
            f"document.body.innerText.includes({json.dumps(phrase_v1)})"
        )
        await browser.screenshot(args.hits_screenshot)
        first_hits = await _api(
            browser,
            "/api/v1/keyword-hits?"
            + urllib.parse.urlencode({"content_query": phrase_v1, "limit": 100}),
        )
        if first_hits["status"] != 200 or len(first_hits["body"]["data"]) != 1:
            raise AssertionError(f"scan did not create one hit: {first_hits}")
        if first_hits["body"]["data"][0]["rule_version"] != 1:
            raise AssertionError("scan hit did not use rule version 1")

        await browser.command(
            "Page.navigate",
            {"url": f"{args.base_url}/keyword-rules"},
        )
        await browser.wait(
            f"document.body.innerText.includes({json.dumps(phrase_v1)})"
        )
        await _click_row_action(browser, phrase_v1, "编辑")
        await browser.wait('!!document.querySelector(\'[aria-label="关键词短语"]\')')
        await _set_value(browser, '[aria-label="关键词短语"]', phrase_v2)
        await browser.click("保存规则")
        await browser.wait(
            f"document.body.innerText.includes({json.dumps(phrase_v2)})"
        )
        updated = await _api(
            browser,
            f"/api/v1/keyword-rules/{rule['id']}",
        )
        if (
            updated["status"] != 200
            or updated["body"]["data"]["rule_version"] != 2
        ):
            raise AssertionError(f"rule version update failed: {updated}")

        await browser.command(
            "Page.navigate",
            {"url": f"{args.base_url}/keyword-hits"},
        )
        await browser.wait(
            "document.body.innerText.includes('新增') && "
            "[...document.querySelectorAll('button')]"
            ".some(e=>e.textContent.trim()==='从现在起看新增')"
        )
        await browser.click("从现在起看新增")
        await browser.wait("document.body.innerText.includes('新增0')")

        second_id = f"t06a2f-controlled-{suffix}-2"
        delivered = await _inject_text(
            browser,
            connection["id"],
            instance,
            webhook_token,
            message_id=second_id,
            text=f"规则更新后 {phrase_v2}",
            phone_suffix=f"{(int(suffix, 16) + 1) % 10**8:08d}",
        )
        if delivered["status"] not in {200, 201, 202}:
            raise AssertionError(f"post-baseline webhook failed: {delivered}")
        await _set_value(browser, '[aria-label="正文查询"]', phrase_v2)
        await browser.click("查询命中")
        await browser.wait(
            f"document.body.innerText.includes({json.dumps(phrase_v2)}) && "
            "document.body.innerText.includes('新增1')"
        )
        new_hits = await _api(
            browser,
            "/api/v1/keyword-hits?"
            + urllib.parse.urlencode({"content_query": phrase_v2, "limit": 100}),
        )
        if new_hits["status"] != 200 or len(new_hits["body"]["data"]) != 1:
            raise AssertionError(f"post-baseline hit failed: {new_hits}")
        if new_hits["body"]["data"][0]["rule_version"] != 2:
            raise AssertionError("new hit did not use rule version 2")

        summary_before_scan = await _api(
            browser,
            "/api/v1/keyword-monitor/summary",
        )
        await _submit_scan(browser)
        await _wait_scan_succeeded(browser)
        summary_after_scan = await _api(
            browser,
            "/api/v1/keyword-monitor/summary",
        )
        if (
            summary_before_scan["status"] != 200
            or summary_after_scan["status"] != 200
            or summary_before_scan["body"]["data"]["hit_count"]
            != summary_after_scan["body"]["data"]["hit_count"]
        ):
            raise AssertionError("scan replay duplicated hits")

        await browser.command(
            "Page.navigate",
            {"url": f"{args.base_url}/keyword-rules"},
        )
        await browser.wait(
            f"document.body.innerText.includes({json.dumps(phrase_v2)})"
        )
        await _click_row_action(browser, phrase_v2, "停用")
        await browser.wait("!!document.querySelector('.el-message-box')")
        await _confirm_dialog(browser)
        await browser.wait(
            "(function(){"
            f"const row=[...document.querySelectorAll('tr')].find("
            f"e=>e.textContent.includes({json.dumps(phrase_v2)}));"
            "return !!row&&row.textContent.includes('已停用');"
            "})()"
        )

        third_id = f"t06a2f-controlled-{suffix}-3"
        ignored = await _inject_text(
            browser,
            connection["id"],
            instance,
            webhook_token,
            message_id=third_id,
            text=f"停用后不应命中 {phrase_v2}",
            phone_suffix=f"{(int(suffix, 16) + 2) % 10**8:08d}",
        )
        if ignored["status"] not in {200, 201, 202}:
            raise AssertionError(f"post-disable webhook failed: {ignored}")
        disabled_hits = await _api(
            browser,
            "/api/v1/keyword-hits?"
            + urllib.parse.urlencode({"content_query": phrase_v2, "limit": 100}),
        )
        if (
            disabled_hits["status"] != 200
            or len(disabled_hits["body"]["data"]) != 1
        ):
            raise AssertionError(f"disabled rule produced a hit: {disabled_hits}")

        result = {
            "authenticated": True,
            "tenant_code": TENANT_CODE,
            "username": USERNAME,
            "connection_id": connection["id"],
            "rule_id": rule["id"],
            "phrase_v1": phrase_v1,
            "phrase_v2": phrase_v2,
            "rule_version_after_edit": 2,
            "scan_created_historical_hit": len(first_hits["body"]["data"]),
            "scan_rule_version": first_hits["body"]["data"][0]["rule_version"],
            "baseline_explicit": True,
            "post_baseline_new_count": 1,
            "post_baseline_hit_version": new_hits["body"]["data"][0][
                "rule_version"
            ],
            "second_scan_hit_count_before": summary_before_scan["body"]["data"][
                "hit_count"
            ],
            "second_scan_hit_count_after": summary_after_scan["body"]["data"][
                "hit_count"
            ],
            "disabled_rule_rejected_new_hit": True,
            "screenshots": [
                first_scan_screenshot,
                args.rules_screenshot,
                args.hits_screenshot,
            ],
        }
        Path(args.result).write_text(
            json.dumps(result, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
