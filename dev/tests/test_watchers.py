"""視聴者数と見ている人：視聴者の画面の左上に人数、押すと名前の一覧（自分には「あなた」）。配信者の画面にも名前を出す"""
import asyncio, sys
from playwright.async_api import async_playwright
sys.path.insert(0, "dev/tests")
from test_live import ensure_signal_server, wait_for

URL = "http://localhost:8765/index.html?sig=127.0.0.1:9000"
SHOTS = "dev/tests/shots"
PASS = "革命の部屋"
results = []
def check(name, cond, extra=""):
    results.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(extra)) if extra else ""))

N = "document.getElementById('watchN').textContent"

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

        async def viewer(name):
            c = await b.new_context(viewport={"width": 390, "height": 844})
            v = await c.new_page(); v.on("pageerror", lambda e: errs.append(f"viewer {name}: " + str(e)))
            await v.goto(link); await v.wait_for_timeout(300)
            if name: await v.evaluate(f"localStorage.setItem('hct-chatname-v1', '{name}')")
            await v.fill("#watchPass", PASS); await v.click("#camStartBtn")
            await wait_for(v, "!document.getElementById('chatBar').classList.contains('hidden')", 15000)
            return c, v
        ca, a = await viewer("たろう")
        check("viewer: count shown", await a.is_visible("#watchers"))
        check("viewer: 1 watching", await wait_for(a, N + " === '1'", 5000))
        cb, bb = await viewer("")
        check("both see 2", await wait_for(a, N + " === '2'", 5000) and await wait_for(bb, N + " === '2'", 5000))
        await a.click("#watchers")
        lst = await a.text_content("#watchList")
        check("list has host, me and the other", "はると" in lst and "たろう（あなた）" in lst and "名前なし" in lst, lst)
        await a.screenshot(path=f"{SHOTS}/w0-viewer-list.png")
        await a.mouse.click(200, 500)
        check("list closes on outside tap", not await a.is_visible("#watchList"))
        check("host panel shows names", "たろう" in await host.text_content("#liveWho") and "名前なし" in await host.text_content("#liveWho"))

        # 名前なしの人がコメントで名前を決めると、一覧も変わる
        await bb.fill("#chatName", "はなこ"); await bb.fill("#chatText", "こんにちは"); await bb.click("#chatSend")
        check("name update reaches others", await wait_for(a, "document.getElementById('watchList').textContent.includes('はなこ')", 8000))
        check("host panel updated", await wait_for(host, "document.getElementById('liveWho').textContent.includes('はなこ')", 5000))

        # 1人抜けると人数が減る
        await cb.close()
        check("count drops to 1 when someone leaves", await wait_for(a, N + " === '1'", 20000))

        check("no page errors", not errs, errs)
        await b.close()
    if proc: proc.terminate()
    print(f"{sum(results)}/{len(results)} passed")
    sys.exit(0 if all(results) else 1)

asyncio.run(main())
