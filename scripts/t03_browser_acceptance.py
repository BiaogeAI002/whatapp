"""Drive T03 admin acceptance through Chrome DevTools Protocol until the QR step."""

import argparse
import asyncio
import base64
import json
import os
import urllib.request
from pathlib import Path
from typing import Any

import websockets


class Browser:
    def __init__(self, ws: Any) -> None:
        self.ws = ws
        self.sequence = 0

    async def command(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        self.sequence += 1
        ident = self.sequence
        await self.ws.send(json.dumps({"id": ident, "method": method, "params": params or {}}))
        while True:
            message = json.loads(await self.ws.recv())
            if message.get("id") == ident:
                if "error" in message:
                    raise RuntimeError(message["error"])
                return message.get("result", {})

    async def evaluate(self, expression: str) -> Any:
        result = await self.command(
            "Runtime.evaluate",
            {"expression": expression, "awaitPromise": True, "returnByValue": True},
        )
        if "exceptionDetails" in result:
            raise RuntimeError(result["exceptionDetails"])
        return result.get("result", {}).get("value")

    async def wait(self, expression: str) -> None:
        for _ in range(120):
            if await self.evaluate(expression):
                return
            await asyncio.sleep(0.25)
        raise AssertionError((expression, await self.evaluate("document.body.innerText")))

    async def fill(self, selector: str, value: str) -> None:
        await self.evaluate(
            "(function(){"
            f"const e=document.querySelector({json.dumps(selector)});"
            'if(!e)throw Error("missing field "+'
            f"{json.dumps(selector)}"
            ");"
            'const prototype=e instanceof HTMLTextAreaElement'
            ' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;'
            'const setter=Object.getOwnPropertyDescriptor(prototype,"value").set;'
            f"setter.call(e,{json.dumps(value)});"
            'e.dispatchEvent(new Event("input",{bubbles:true}));'
            "})()"
        )

    async def click(self, label: str) -> None:
        await self.evaluate(
            "(function(){"
            "const e=[...document.querySelectorAll('button')].find("
            f"e=>e.textContent.trim()==={json.dumps(label)}"
            ');if(!e)throw Error("missing button '+label+'");e.click();'
            "})()"
        )

    async def screenshot(self, path: str) -> None:
        result = await self.command(
            "Page.captureScreenshot", {"format": "png", "captureBeyondViewport": True}
        )
        Path(path).write_bytes(base64.b64decode(result["data"]))


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:5173")
    parser.add_argument("--cdp-url", default="http://127.0.0.1:19223")
    parser.add_argument("--result", default="/tmp/t03-browser-acceptance.json")
    parser.add_argument("--screenshot", default="/tmp/t03-browser-connections.png")
    parser.add_argument("--qr", default="/tmp/t03-browser-qr.png")
    args = parser.parse_args()

    password = os.environ.get("T03_PASSWORD")
    if not password:
        raise SystemExit("T03_PASSWORD is required")

    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    target = json.load(opener.open(f"{args.cdp_url}/json/list"))[0]
    async with websockets.connect(target["webSocketDebuggerUrl"], max_size=10_000_000) as ws:
        browser = Browser(ws)
        await browser.command("Page.enable")
        await browser.command("Runtime.enable")
        await browser.command("Network.enable")
        await browser.command("Network.clearBrowserCookies")
        await browser.command(
            "Emulation.setDeviceMetricsOverride",
            {"width": 1440, "height": 1200, "deviceScaleFactor": 1, "mobile": False},
        )

        await browser.command("Page.navigate", {"url": f"{args.base_url}/login"})
        await browser.wait('!!document.querySelector("#tenant-code")')
        await browser.fill("#tenant-code", os.environ.get("T03_TENANT", "acme-t03"))
        await browser.fill("#username", os.environ.get("T03_USERNAME", "m-t03"))
        await browser.fill("#current-password", password)
        await browser.evaluate('document.querySelector("form").requestSubmit()')
        await browser.wait('location.pathname === "/"')

        provider_name = f"Evolution Acceptance {os.getpid()}"
        await browser.command("Page.navigate", {"url": f"{args.base_url}/provider-configs"})
        await browser.wait('document.body.innerText.includes("渠道配置")')
        await browser.click("新增配置")
        await browser.wait("!!document.querySelector('.el-dialog input[maxlength=\"80\"]')")
        await browser.fill('.el-dialog input[maxlength="80"]', provider_name)
        await browser.click("保存")
        await browser.wait(
            f"document.body.innerText.includes({json.dumps(provider_name)})"
        )

        connection_name = f"Browser Acceptance {os.getpid()}"
        await browser.command("Page.navigate", {"url": f"{args.base_url}/connections"})
        await browser.wait('document.body.innerText.includes("企业连接")')
        await browser.wait(
            "[...document.querySelectorAll('button')].some("
            "e=>e.textContent.trim()==='新增连接'&&!e.disabled)"
        )
        await browser.click("新增连接")
        await browser.wait("!!document.querySelector('.el-dialog input[maxlength=\"80\"]')")
        await browser.fill('.el-dialog input[maxlength="80"]', connection_name)
        await browser.evaluate(
            "(function(){const e=document.querySelector('.el-dialog .el-select__wrapper');"
            'if(!e)throw Error("missing provider select");e.click()})()'
        )
        await browser.wait(
            f"[...document.querySelectorAll('.el-select-dropdown__item')]"
            f".some(e=>e.textContent.includes({json.dumps(provider_name)}))"
        )
        await browser.evaluate(
            "(function(){const e=[...document.querySelectorAll('.el-select-dropdown__item')]"
            f".find(e=>e.textContent.includes({json.dumps(provider_name)}));e.click()}})()"
        )
        await browser.click("保存")
        await browser.wait(
            f"document.body.innerText.includes({json.dumps(connection_name)})"
        )
        await browser.evaluate(
            "(function(){const row=[...document.querySelectorAll('tr')]"
            f".find(e=>e.textContent.includes({json.dumps(connection_name)}));"
            'const button=[...row.querySelectorAll("button")].find(e=>e.textContent.trim()==="扫码接入");'
            'if(!button)throw Error("missing scan button");button.click()})()'
        )
        await browser.wait('!!document.querySelector(\'img[alt="Evolution 二维码"]\')')
        qr_source = await browser.evaluate(
            'document.querySelector(\'img[alt="Evolution 二维码"]\').src'
        )
        if not qr_source.startswith("data:image/png;base64,"):
            raise AssertionError("QR is not a PNG data URL")
        Path(args.qr).write_bytes(base64.b64decode(qr_source.split(",", 1)[1]))
        await browser.screenshot(args.screenshot)

        connections = await browser.evaluate(
            "(async()=>await (await fetch('/api/v1/connections?limit=100')).json())()"
        )
        matched = next(
            row for row in connections["data"] if row["name"] == connection_name
        )
        result = {
            "provider_name": provider_name,
            "connection_name": connection_name,
            "connection_id": matched["id"],
            "connection_status": matched["status"],
            "qr_present": bool(qr_source),
            "screenshot": args.screenshot,
            "qr": args.qr,
        }
        Path(args.result).write_text(json.dumps(result, ensure_ascii=False, indent=2))
        print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
