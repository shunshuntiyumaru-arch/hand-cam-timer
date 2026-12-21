"""キーボードを閉じる：コメントを送ったあと・入力欄の外を触ったとき・ほかのアプリから戻ったときに、入力欄から外れる"""
import asyncio, sys
from playwright.async_api import async_playwright
sys.path.insert(0, "dev/tests")
from test_live import ensure_signal_server, wait_for

URL = "http://localhost:8765/index.html?sig=127.0.0.1:9000"
PASS = "革命の部屋"
results = []
def check(name, cond, extra=""):
    results.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(extra)) if extra else ""))

FOCUSED = "document.activeElement && document.activeElement.id"

async def main():
    proc = ensure_signal_server()
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=[
            "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", "--autoplay-policy=no-user-gesture-required"])
        errs = []
        hctx = await b.new_context(viewport={"width": 390, "height": 844}, permissions=["camera", "microphone"])
        host = await hctx.new_page(); host.on("pageerror", lambda e: errs.append("host: " + str(e)))
        await host.goto(URL); await host.wait_for_timeout(1500)
        if not await host.evaluate("document.body.classList.contains('edit')"):
            await host.evaluate("document.getElementById('gear').click()")
        await host.click("#liveBtn")
        await host.fill("#inLivePass", PASS); await host.fill("#inHostName", "はると"); await host.uncheck("#chkMic")
        await host.click("#liveStart")
        await wait_for(host, "document.getElementById('liveStatus').textContent === '配信中'")
        link = await host.input_value("#liveUrl")

        c = await b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
        v = await c.new_page(); v.on("pageerror", lambda e: errs.append("viewer: " + str(e)))
        await v.goto(link); await v.wait_for_timeout(300)
        await v.evaluate("localStorage.setItem('hct-chatname-v1', 'たろう')")
        await v.fill("#watchPass", PASS); await v.click("#camStartBtn")
        await wait_for(v, "!document.getElementById('chatBar').classList.contains('hidden')", 15000)
        await v.evaluate("document.getElementById('chatName').value = 'たろう'")

        await v.tap("#chatText"); await v.keyboard.type("やあ")
        check("typing: input focused", await v.evaluate(FOCUSED) == "chatText")
        await v.keyboard.press("Enter")
        check("after sending: keyboard closed", await wait_for(v, f"({FOCUSED}) !== 'chatText'", 3000))

        await v.tap("#chatText")
        check("focused again", await v.evaluate(FOCUSED) == "chatText")
        await v.touchscreen.tap(200, 400)
        check("tap outside: keyboard closed", await wait_for(v, f"({FOCUSED}) !== 'chatText'", 3000))

        await v.tap("#chatText"); await v.keyboard.type("途中")
        await v.tap("#chatSend")
        check("send button: keyboard closed", await wait_for(v, f"({FOCUSED}) !== 'chatText'", 3000))

        await v.tap("#chatText")
        await v.evaluate("Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => 'hidden' }); document.dispatchEvent(new Event('visibilitychange'))")
        check("leaving the page: keyboard closed", await wait_for(v, f"({FOCUSED}) !== 'chatText'", 3000))

        # 配信者のコメント欄も同じ
        await host.click("#doneBtn"); await host.wait_for_timeout(300)
        await host.click("#hostChatBtn"); await host.fill("#chatText", "ありがとう"); await host.press("#chatText", "Enter")
        check("host: keyboard closed after sending", await wait_for(host, f"({FOCUSED}) !== 'chatText'", 3000))

        check("no page errors", not errs, errs)
        await b.close()
    if proc: proc.terminate()
    print(f"{sum(results)}/{len(results)} passed")
    sys.exit(0 if all(results) else 1)

asyncio.run(main())
