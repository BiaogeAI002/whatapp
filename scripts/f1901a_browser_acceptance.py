"""Drive F19.01-A branding settings acceptance through Chrome CDP."""

import argparse
import asyncio
import json
import urllib.request
from pathlib import Path
from typing import Any

import pyotp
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
        "return {status:response.status,body,"
        "request_id:response.headers.get('x-request-id')};"
        "})()"
    )


async def _login(browser: Browser, base_url: str, actor: dict[str, Any]) -> str:
    await browser.command("Network.clearBrowserCookies")
    await browser.command("Page.navigate", {"url": f"{base_url}/login"})
    login = await _api(
        browser,
        "/api/v1/auth/login",
        {
            "method": "POST",
            "headers": {
                "Content-Type": "application/json",
                "Origin": base_url,
            },
            "body": json.dumps(
                {
                    "tenant_code": actor["tenant_code"],
                    "username": actor["username"],
                    "password": actor["password"],
                }
            ),
        },
    )
    if login["status"] == 202:
        verified = await _api(
            browser,
            "/api/v1/auth/mfa/verify",
            {
                "method": "POST",
                "headers": {
                    "Content-Type": "application/json",
                    "Origin": base_url,
                },
                "body": json.dumps(
                    {
                        "challenge_id": login["body"]["data"]["challenge_id"],
                        "code": pyotp.TOTP(actor["mfa_secret"]).now(),
                    }
                ),
            },
        )
        assert verified["status"] == 200, verified
    else:
        assert login["status"] == 200, login
    csrf = await _api(browser, "/api/v1/auth/csrf")
    assert csrf["status"] == 200, csrf
    return csrf["body"]["data"]["token"]


async def _click(browser: Browser, label: str, *, index: int = 0) -> None:
    await browser.evaluate(
        "(function(){"
        f"const items=[...document.querySelectorAll('button')]"
        f".filter(button=>button.textContent.trim()==={json.dumps(label)});"
        f"if(!items[{index}])throw Error('missing button: '+{json.dumps(label)});"
        f"items[{index}].click();"
        "})()"
    )


async def _wait_button(browser: Browser, label: str) -> None:
    await browser.wait(
        "[...document.querySelectorAll('button')]"
        f".some(button=>button.textContent.trim()==={json.dumps(label)}"
        "&&!button.disabled&&!button.classList.contains('is-disabled'))"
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
    writer = {
        "tenant_code": seed["tenant_code"],
        "username": seed["writer_username"],
        "password": seed["password"],
        "mfa_secret": seed["writer_mfa_secret"],
    }
    reader = {
        "tenant_code": seed["tenant_code"],
        "username": seed["reader_username"],
        "password": seed["password"],
        "mfa_secret": seed["reader_mfa_secret"],
    }
    other = {
        "tenant_code": seed["other_tenant_code"],
        "username": seed["other_username"],
        "password": seed["password"],
        "mfa_secret": seed["other_mfa_secret"],
    }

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

        await _login(browser, args.base_url, writer)
        await browser.command("Page.navigate", {"url": f"{args.base_url}/settings"})
        await browser.wait(
            'document.body.innerText.includes("F19.01-A · branding")'
            '&&[...document.querySelectorAll("button")]'
            '.some(button=>button.textContent.trim()==="编辑此字段")'
        )

        await _click(browser, "编辑此字段")
        await browser.fill('[aria-label="系统名称"]', "F19 Browser Brand")
        await _click(browser, "创建此字段候选")
        await browser.wait(
            'document.body.innerText.includes("候选 v2")'
        )
        await _wait_button(browser, "验证候选")
        await _click(browser, "验证候选")
        await browser.wait(
            'document.body.innerText.includes("验证通过")'
            '&&document.body.innerText.includes("验证作业 succeeded")'
        )
        await _wait_button(browser, "激活候选")
        await _click(browser, "激活候选")
        await browser.wait(
            "fetch('/api/v1/settings/branding').then(r=>r.json())"
            ".then(body=>body.data.active_revision===2"
            "&&body.data.entries.find(item=>item.key==='system_name').value"
            "==='F19 Browser Brand')"
        )

        active = await _api(browser, "/api/v1/settings/branding")
        revisions = await _api(
            browser,
            "/api/v1/settings/branding/revisions?limit=20",
        )
        assert active["status"] == 200, active
        assert active["request_id"], active
        assert revisions["status"] == 200, revisions
        assert active["body"]["data"]["active_revision"] == 2
        assert revisions["body"]["data"][0]["candidate_version"] == 2
        assert "values" not in revisions["body"]["data"][0]

        await browser.command("Page.navigate", {"url": f"{args.base_url}/settings"})
        await browser.wait('document.body.innerText.includes("修订历史")')
        Path(args.screenshot).parent.mkdir(parents=True, exist_ok=True)
        await browser.screenshot(args.screenshot)
        await _wait_button(browser, "创建回滚候选")
        await _click(browser, "创建回滚候选")
        await browser.wait(
            'document.body.innerText.includes("候选 v3")'
            '&&document.body.innerText.includes("回滚候选")'
        )
        rollback = await _api(
            browser,
            "/api/v1/settings/branding/revisions/3",
        )
        assert rollback["status"] == 200, rollback
        assert rollback["body"]["data"]["origin"] == "rollback", rollback
        assert rollback["body"]["data"]["validation"] == "pending", rollback

        await _login(browser, args.base_url, reader)
        await browser.command("Page.navigate", {"url": f"{args.base_url}/settings"})
        await browser.wait(
            'document.body.innerText.includes("F19.01-A · branding")'
            '&&document.body.innerText.includes("当前生效修订")'
        )
        reader_buttons = await browser.evaluate(
            "[...document.querySelectorAll('button')].map(button=>button.textContent.trim())"
        )
        reader_mutations = [
            label
            for label in (
                "编辑此字段",
                "创建此字段候选",
                "验证候选",
                "激活候选",
                "恢复默认值候选",
                "创建回滚候选",
            )
            if label in reader_buttons
        ]
        assert reader_mutations == [], reader_mutations
        reader_revisions = await _api(
            browser,
            "/api/v1/settings/branding/revisions?limit=20",
        )
        assert reader_revisions["status"] == 200, reader_revisions

        await _login(browser, args.base_url, other)
        other_active = await _api(browser, "/api/v1/settings/branding")
        assert other_active["status"] == 200, other_active
        assert (
            next(
                item["value"]
                for item in other_active["body"]["data"]["entries"]
                if item["key"] == "system_name"
            )
            == "F19 Other Tenant"
        )

        result = {
            "status": "pass",
            "active_revision": active["body"]["data"]["active_revision"],
            "history_count": len(revisions["body"]["data"]),
            "rollback_candidate_version": 3,
            "reader_mutation_buttons": len(reader_mutations),
            "other_tenant_isolated": True,
            "request_id": active["request_id"],
        }
        Path(args.result).parent.mkdir(parents=True, exist_ok=True)
        Path(args.result).write_text(
            json.dumps(result, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
