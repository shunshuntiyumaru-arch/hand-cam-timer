"""小さい iPhone・横向き・PC の大きさで、見切れ・重なりがないか確かめる（2026-12-24 の見直しで直したところ）"""
import asyncio, sys
from playwright.async_api import async_playwright
sys.path.insert(0, "dev/tests")
from test_live import ensure_signal_server, wait_for

URL = "http://localhost:8765/index.html?sig=127.0.0.1:9000"
PASS = "革命の部屋"
results = []
def check(name, cond, extra=""):
    results.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(extra)) if extra != "" else ""))

R = "(i => { const r = document.getElementById(i).getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; })"
async def rect(pg, i): return await pg.evaluate(R + f"('{i}')")
def hit(a, b): return a[0] < b[2] - 1 and b[0] < a[2] - 1 and a[1] < b[3] - 1 and b[1] < a[3] - 1
async def size(pg, w, h): await pg.set_viewport_size({"width": w, "height": h}); await pg.wait_for_timeout(700)
LAST = """() => { const b = document.getElementById('chat'), e = b.lastElementChild; if (!e) return 'empty';
  return Math.round(e.getBoundingClientRect().bottom - b.getBoundingClientRect().bottom); }"""

async def main():
    proc = ensure_signal_server()
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=[
            "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", "--autoplay-policy=no-user-gesture-required"])
        errs = []
        def watch(pg, n):
            pg.on("pageerror", lambda e: errs.append(n + ": " + str(e)))
            pg.on("dialog", lambda d: asyncio.ensure_future(d.accept()))
        hctx = await b.new_context(viewport={"width": 390, "height": 664}, permissions=["camera", "microphone"])
        host = await hctx.new_page(); watch(host, "host")
        await host.goto(URL); await host.wait_for_timeout(1200)
        if not await host.evaluate("document.body.classList.contains('edit')"):
            await host.evaluate("document.getElementById('gear').click()")
        await host.click("#liveBtn")
        await host.fill("#inLivePass", PASS); await host.uncheck("#chkMic")
        check("host: the alert card is fully hidden at rest", await host.evaluate("getComputedStyle(document.getElementById('hostAlert')).visibility") == "hidden")
        link = await host.input_value("#liveUrl")

        # 視聴者の待ち画面：予定が5件あっても、小さい画面でいちばん上と下まで見られる
        vctx = await b.new_context(viewport={"width": 320, "height": 568})
        v = await vctx.new_page(); watch(v, "viewer")
        await v.goto(link); await v.fill("#watchPass", PASS); await v.click("#camStartBtn"); await v.wait_for_timeout(800)
        await v.evaluate("""() => { document.getElementById('watchHelp').classList.remove('hidden'); document.getElementById('schedBox').classList.remove('hidden');
          document.getElementById('schedList').innerHTML = '<li><span class="when">12/24（木） 18:10　数学の過去問を解く配信</span><span class="memo">大問5つ</span></li>'.repeat(5); }""")
        for w, h in ((320, 568), (568, 320), (844, 340)):
            await size(v, w, h)
            await v.evaluate("document.getElementById('camMsg').scrollTop = 0"); top = (await rect(v, "camMsgText"))[1]
            await v.evaluate("document.getElementById('camMsg').scrollTop = 1e6"); bot = (await rect(v, "schedBox"))[3]
            check(f"waiting {w}x{h}: top and bottom are reachable", top >= 0 and bot <= h, (top, bot))
            check(f"waiting {w}x{h}: no sideways scroll", await v.evaluate("(() => { const e = document.getElementById('camMsg'); return e.scrollWidth <= e.clientWidth; })()"))
        await size(v, 1366, 650); await v.evaluate("document.getElementById('schedBox').classList.add('hidden')")
        a, c = (await rect(v, "camMsgText"))[1], (await rect(v, "watchHelp"))[3]
        check("waiting on PC: centered when it fits", abs(a - (650 - c)) < 12, (a, c))

        await host.click("#liveStart")
        await wait_for(host, "document.getElementById('liveStatus').textContent === '配信中'")
        await wait_for(v, "document.body.classList.contains('synced') && document.body.classList.contains('chaton')", 30000)
        # 配信者が設定を開いている間にコメントがたまっても、閉じたらいちばん新しいものが見える
        await v.fill("#chatName", "とても長い名前の視聴者さんです") if await v.is_visible("#chatName") else None
        for i in range(6):                       # 10秒に5件までなので、間を空ける
            await v.fill("#chatText", f"{i}番目のコメントです。この問題の解き方がよくわからないのでもう一回お願いします"); await v.click("#chatSend"); await v.wait_for_timeout(2150)
        await host.wait_for_timeout(1500); n = await host.evaluate("document.querySelectorAll('#chat .chatmsg:not(.sys)').length"); check("host: got the comments", n == 6, n)
        await host.click("#doneBtn"); await host.wait_for_timeout(500)
        d = await host.evaluate(LAST); check("host: newest comment is visible after closing the panel", d != "empty" and d <= 1, d)
        for w, h in ((320, 568), (375, 553), (390, 844), (568, 320), (1366, 650)):
            await size(host, w, h)
            d = await host.evaluate(LAST); check(f"host {w}x{h}: chat stays at the bottom", d <= 1, d)
            hb = await rect(host, "chatHide")
            check(f"host {w}x{h}: hide button clear of timer, chat and gear", not any([hit(hb, await rect(host, x)) for x in ("timerText", "counterText", "chat", "gear")]) and hb[3] <= h, hb)
        await host.click("#hostChatBtn")
        check("host: hide button makes room for the comment box", not await host.is_visible("#chatHide"))
        await host.click("#hostChatBtn")

        # 視聴者：字幕を出したまま、ボタンとコメントが重ならない
        await v.evaluate("""() => { document.getElementById('notesOpen').classList.remove('hidden'); document.body.classList.add('capon'); document.body.classList.remove('capoff');
          const c = document.getElementById('cap'); c.innerHTML = '<div><span>次は微分の問題を解いていきます。まず式を整理してから、両辺を微分してみましょう</span></div>'; c.classList.add('on'); document.activeElement.blur(); }""")
        for w, h in ((320, 568), (375, 553), (390, 844), (568, 320), (667, 331), (844, 340), (1366, 650)):
            await size(v, w, h)
            ids = ("watchers", "chatHide", "capBtn", "pipBtn", "likes", "notesOpen", "chat", "cap", "chatBar")
            rs = {i: await rect(v, i) for i in ids if await v.is_visible("#" + i)}
            bad = [(x, y) for k, x in enumerate(rs) for y in list(rs)[k + 1:] if hit(rs[x], rs[y])]
            out = [i for i, r in rs.items() if r[0] < 0 or r[1] < 0 or r[2] > w + 1 or r[3] > h + 1]
            check(f"viewer {w}x{h}: nothing overlaps or leaves the screen", not bad and not out and len(rs) >= 7, (bad, out, list(rs)) if bad or out else len(rs))
            d = await v.evaluate(LAST); check(f"viewer {w}x{h}: chat stays at the bottom", d <= 1, d)

        # PayPay の「送る」がいつも見える
        await v.click("#scOpen")
        for w, h in ((320, 568), (667, 331), (1366, 650)):
            await size(v, w, h); r = await rect(v, "scSend")
            check(f"PayPay {w}x{h}: send button is on screen", r[3] <= h and r[1] >= 0, r)
        # PC：入力欄に触れたまま窓の幅を変えても、映像の枠が合う
        await v.click("#scName"); await size(v, 1000, 700)
        st = await rect(v, "stage"); check("PC: video refits while typing", abs((st[0] + st[2]) / 2 - 500) < 3 and (st[2] - st[0] > 995 or st[3] - st[1] > 695), st)

        check("no page errors", not errs, errs)
        await b.close()
    if proc: proc.terminate()
    print(f"{sum(results)}/{len(results)} passed"); sys.exit(0 if all(results) else 1)
asyncio.run(main())
