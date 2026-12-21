"""視聴者の入退室をコメント欄に小さく流す：入室・退室の記録、つなぎ直しは出さない、お知らせやコメント数を増やさない"""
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

SYS = "document.querySelectorAll('#chat .chatmsg.sys').length"
TXT = "[...document.querySelectorAll('#chat .chatmsg.sys')].map(e=>e.textContent).join('|')"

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

        async def viewer(name, ctx=None):
            c = ctx or await b.new_context(viewport={"width": 390, "height": 844})
            v = await c.new_page(); v.on("pageerror", lambda e: errs.append(f"viewer {name}: " + str(e)))
            await v.goto(link); await v.wait_for_timeout(300)
            await v.evaluate(f"localStorage.setItem('hct-chatname-v1', '{name}')")
            await v.fill("#watchPass", PASS); await v.click("#camStartBtn")
            await wait_for(v, "!document.getElementById('chatBar').classList.contains('hidden')", 15000)
            return c, v
        ca, a = await viewer("たろう")
        check("host: join line for たろう", await wait_for(host, TXT + ".includes('たろう が入室')", 5000), await host.evaluate(TXT))
        check("joiner does not see own join", await a.evaluate(SYS) == 0)
        cb, bb = await viewer("はなこ")
        check("host: join line for はなこ", await wait_for(host, TXT + ".includes('はなこ が入室')", 5000))
        check("other viewer sees join", await wait_for(a, TXT + ".includes('はなこ が入室')", 5000))
        check("no big alert / card for sys", await host.evaluate("document.querySelectorAll('#chat .chatmsg.sc').length") == 0)

        # 隠している間は未読に数えない
        await a.evaluate("document.body.classList.add('chathide')")
        before = await a.evaluate("document.getElementById('chatHideN').textContent")
        cc, c3 = await viewer("じろう")
        await wait_for(a, TXT + ".includes('じろう が入室')", 5000)
        check("sys not counted as unread", await a.evaluate("document.getElementById('chatHideN').textContent") == before)
        await a.evaluate("document.body.classList.remove('chathide')")

        # 退室：6秒ためてから出る
        await cb.close()
        await host.wait_for_timeout(1500)
        check("leave is delayed", "はなこ が退室" not in await host.evaluate(TXT))
        check("host: leave line", await wait_for(host, TXT + ".includes('はなこ が退室')", 20000), await host.evaluate(TXT))
        check("viewer sees leave", await wait_for(a, TXT + ".includes('はなこ が退室')", 5000))

        # つなぎ直し（同じブラウザ＝同じ視聴者番号が6秒以内に戻る）は何も出さない
        n0 = await host.evaluate(SYS)
        await c3.reload(); await c3.wait_for_timeout(500)
        if await c3.is_visible("#watchPass"):
            await c3.fill("#watchPass", PASS); await c3.click("#camStartBtn")
        await wait_for(c3, "!document.getElementById('chatBar').classList.contains('hidden')", 15000)
        await host.wait_for_timeout(8000)
        check("quick reconnect adds no line", await host.evaluate(SYS) == n0, (n0, await host.evaluate(TXT)))

        # 保存・遅れて入った人には送らない
        saved = await host.evaluate("localStorage.getItem('hct-chatlog-v1')||''")
        check("sys not persisted", '"sys"' not in saved)
        cd, d = await viewer("さぶろう")
        check("late joiner gets no old lines", await d.evaluate(SYS) == 0)

        check("no page errors", not errs, errs)
        await b.close()
    proc and proc.terminate()
    ok = all(results); print(f"{sum(results)}/{len(results)}"); sys.exit(0 if ok else 1)

asyncio.run(main())
