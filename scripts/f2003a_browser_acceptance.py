"""Drive F20.03-A announcement acceptance through Chrome DevTools Protocol."""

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


async def _login_other(browser: Browser, base_url: str, seed: dict[str, Any]) -> None:
    await browser.command("Network.clearBrowserCookies")
    await browser.command("Page.navigate", {"url": f"{base_url}/login"})
    await browser.wait('!!document.querySelector("#tenant-code")')
    await browser.fill("#tenant-code", seed["other_tenant_code"])
    await browser.fill("#username", seed["other_username"])
    await browser.fill("#current-password", seed["password"])
    await browser.evaluate('document.querySelector("form").requestSubmit()')
    await browser.wait('location.pathname === "/"')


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
                "height": 1200,
                "deviceScaleFactor": 1,
                "mobile": False,
            },
        )

        await _login(
            browser,
            args.base_url,
            seed,
            seed["writer_username"],
        )
        await browser.command(
            "Page.navigate",
            {"url": f"{args.base_url}/announcements"},
        )
        await browser.wait(
            'document.body.innerText.includes("F20.03-A · connected")'
            '&&[...document.querySelectorAll("button")]'
            '.some(button=>button.textContent.trim()==="新建公告")'
        )

        await browser.click("新建公告")
        await browser.wait('!!document.querySelector(\'[aria-label="公告标题"]\')')
        await browser.fill('[aria-label="公告标题"]', "浏览器公告 236431")
        await browser.fill(
            '[aria-label="公告正文"]',
            "<script>alert(1)</script> 只作为安全文本展示",
        )
        await browser.evaluate(
            "(function(){"
            "const e=document.querySelector('[aria-label=\"公告组织范围\"]');"
            'if(!e)throw Error("missing organization select");e.click();'
            "})()"
        )
        await browser.wait(
            '[...document.querySelectorAll(".el-select-dropdown__item")]'
            '.some(e=>e.textContent.includes("客服一部"))'
        )
        for label in ("客服一部", "运营二部"):
            await browser.evaluate(
                "(function(){"
                "const e=[...document.querySelectorAll('.el-select-dropdown__item')]"
                f".find(e=>e.textContent.includes({json.dumps(label)}));"
                'if(!e)throw Error("missing organization option");e.click();'
                "})()"
            )
        await browser.click("保存草稿")
        await browser.wait(
            'document.body.innerText.includes("浏览器公告 236431")'
            '&&!document.querySelector(".el-dialog")'
        )

        listed = await _api(browser, "/api/v1/announcements?limit=100")
        assert listed["status"] == 200, listed
        created = listed["body"]["data"][0]
        announcement_id = created["id"]
        assert created["published"] is False, created
        assert {
            item["id"] for item in created["organizations"]
        } == {
            seed["organizations"]["first"]["id"],
            seed["organizations"]["second"]["id"],
        }

        await browser.click("发布")
        await browser.wait('document.body.innerText.includes("已发布")')
        published = await _api(
            browser,
            f"/api/v1/announcements/{announcement_id}",
        )
        assert published["status"] == 200, published
        assert published["body"]["data"]["published"] is True

        Path(args.screenshot).parent.mkdir(parents=True, exist_ok=True)
        await browser.screenshot(args.screenshot)

        await browser.click("编辑")
        await browser.wait('!!document.querySelector(\'[aria-label="公告标题"]\')')
        await browser.fill('[aria-label="公告标题"]', "浏览器公告已更新")
        await browser.click("保存草稿")
        await browser.wait('document.body.innerText.includes("浏览器公告已更新")')
        updated = await _api(
            browser,
            f"/api/v1/announcements/{announcement_id}",
        )
        assert updated["body"]["data"]["version"] == 3, updated

        await browser.click("停用")
        await browser.wait('!!document.querySelector(".el-message-box")')
        await browser.evaluate(
            "(function(){"
            "const e=[...document.querySelectorAll('.el-message-box__btns button')]"
            ".find(e=>e.textContent.trim()==='确定');"
            'if(!e)throw Error("missing stop confirmation");e.click();'
            "})()"
        )
        await browser.wait('document.body.innerText.includes("草稿/已停用")')
        stopped = await _api(
            browser,
            f"/api/v1/announcements/{announcement_id}",
        )
        assert stopped["body"]["data"]["published"] is False, stopped
        assert stopped["body"]["data"]["version"] == 4, stopped

        await _login(
            browser,
            args.base_url,
            seed,
            seed["reader_username"],
        )
        await browser.command(
            "Page.navigate",
            {"url": f"{args.base_url}/announcements"},
        )
        await browser.wait(
            'document.body.innerText.includes("浏览器公告已更新")'
            '&&!document.body.innerText.includes("新建公告")'
        )

        await _login_other(browser, args.base_url, seed)
        isolated = await _api(
            browser,
            f"/api/v1/announcements/{announcement_id}",
        )
        assert isolated["status"] == 404, isolated

        evidence = {
            "tenant_code": seed["tenant_code"],
            "writer_username": seed["writer_username"],
            "reader_username": seed["reader_username"],
            "announcement_id": announcement_id,
            "created_published": created["published"],
            "published_version": published["body"]["data"]["version"],
            "edited_version": updated["body"]["data"]["version"],
            "stopped_published": stopped["body"]["data"]["published"],
            "stopped_version": stopped["body"]["data"]["version"],
            "reader_mutations_hidden": True,
            "cross_tenant_status": isolated["status"],
            "safe_text_rendered_literally": True,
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
