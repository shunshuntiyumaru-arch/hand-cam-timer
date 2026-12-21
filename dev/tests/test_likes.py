"""ハート（TikTok 風）：視聴者が画面をダブルタップするとハートが出て、配信者と全員の画面にハートの合計が出る"""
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

VN = "document.getElementById('likeN').textContent"
HN = "document.getElementById('liveLikeN').textContent"
FX = "document.getElementById('likeFx').children.length"

async def taps(page, n, x=200, y=420, gap=120):
    for _ in range(n):
        await page.mouse.click(x, y); await page.wait_for_timeout(gap)

async def main():
    proc = ensure_signal_server()
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=[
            "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", "--autoplay-policy=no-user-gesture-required"])
        errs = []
        hctx = await b.new_context(viewport={"width": 390, "height": 844}, permissions=["camera", "microphone"])
        host = await hctx.new_page(); host.on("pageerror", lambda e: errs.append("host: " + str(e)))
        await host.add_init_script("window.__chimes = 0; const _o = window.AudioContext && AudioContext.prototype.createOscillator; if (_o) AudioContext.prototype.createOscillator = function () { window.__chimes++; return _o.call(this); };")
        await host.goto(URL); await host.wait_for_timeout(1500)
        if not await host.evaluate("document.body.classList.contains('edit')"):
            await host.evaluate("document.getElementById('gear').click()")
        await host.click("#liveBtn")
        await host.fill("#inLivePass", PASS); await host.uncheck("#chkMic")
        await host.click("#liveStart")
        await wait_for(host, "document.getElementById('liveStatus').textContent === '配信中'")
        link = await host.input_value("#liveUrl")
        await host.click("#doneBtn"); await host.wait_for_timeout(300)

        async def viewer():
            c = await b.new_context(viewport={"width": 390, "height": 844}, has_touch=False)
            v = await c.new_page(); v.on("pageerror", lambda e: errs.append("viewer: " + str(e)))
            await v.goto(link); await v.wait_for_timeout(300)
            await v.fill("#watchPass", PASS); await v.click("#camStartBtn")
            await wait_for(v, "document.body.classList.contains('synced') && !document.getElementById('chatBar').classList.contains('hidden')", 15000)
            await v.wait_for_timeout(600)
            return c, v
        ca, a = await viewer()
        cb, bb = await viewer()
        check("viewer: heart count shown", await a.is_visible("#likes") and await a.evaluate(VN) == "0")
        check("host: heart count in LIVE badge", await host.is_visible("#liveBadge .lk") and await host.evaluate(HN) == "0")

        # 1回だけのタップではハートは出ない
        await a.mouse.click(200, 420); await a.wait_for_timeout(700)
        check("single tap: no heart", await a.evaluate(VN) == "0" and await a.evaluate(FX) == 0)

        # ダブルタップで1つ
        await a.mouse.click(200, 420); await a.wait_for_timeout(120); await a.mouse.click(202, 421)
        check("double tap: big heart at the tap", await a.evaluate("[...document.querySelectorAll('#likeFx .h')].some(e => parseFloat(e.style.fontSize) >= 60)"))
        await a.screenshot(path=f"{SHOTS}/lk0-doubletap.png")
        check("viewer count 1 right away", await a.evaluate(VN) == "1")
        check("host gets 1", await wait_for(host, HN + " === '1'", 5000))
        check("other viewer gets 1", await wait_for(bb, VN + " === '1'", 5000))
        check("other viewer sees floating hearts", await wait_for(bb, FX + " > 0", 3000))

        # 続けて叩くと、叩くたびに増える（ダブルタップのあと3回 → 合計4）
        await a.wait_for_timeout(1200)
        await taps(a, 2); await taps(a, 3)
        check("streak adds per tap", await wait_for(host, HN + " === '5'", 5000), await host.evaluate(HN))
        check("all screens agree", await wait_for(bb, VN + " === '5'", 5000) and await wait_for(a, VN + " === '5'", 5000))
        await host.screenshot(path=f"{SHOTS}/lk1-host.png")
        check("host: hearts make no sound or alert card", await host.evaluate("window.__chimes") == 0 and not await host.evaluate("document.getElementById('hostAlert').classList.contains('in')"))

        # 入力欄やボタンをダブルタップしてもハートは出ない
        await a.wait_for_timeout(800)
        await a.dblclick("#chatText"); await a.wait_for_timeout(900)
        await a.dblclick("#watchers"); await a.wait_for_timeout(900)
        check("double tap on controls: no heart", await a.evaluate(VN) == "5")

        # 1人で何個でも送れる：素早く60回叩くと全部数えられ、全員の数がそろう。叩いている間、数は一度も戻らない
        await a.evaluate("""window.__lk = []; new MutationObserver(() => window.__lk.push(document.getElementById('likeN').textContent))
          .observe(document.getElementById('likeN'), { childList: true, characterData: true, subtree: true })""")
        await a.mouse.click(200, 420); await a.wait_for_timeout(100)
        await taps(a, 60, gap=50)
        await a.wait_for_timeout(3000)
        h, va, vb = await host.evaluate(HN), await a.evaluate(VN), await bb.evaluate(VN)
        check("no per-person limit: all 60 counted, screens agree", h == va == vb == "65", (h, va, vb))
        seq = [int(x) for x in await a.evaluate("window.__lk")]
        check("viewer count never goes back while tapping", seq and all(x <= y for x, y in zip(seq, seq[1:])), seq[:80])

        # あとから入った人にも合計が届く
        cc, c3 = await viewer()
        check("late joiner sees total", await wait_for(c3, VN + f" === '{h}'", 5000), await c3.evaluate(VN))

        # 「見ている人」で、誰がどれだけ送ったか見られる（配信者の配信画面にも出る）
        await c3.click("#watchers")
        check("watchers list shows each person's hearts", await wait_for(c3, "document.getElementById('watchList').textContent.includes('❤️ 65')", 5000), await c3.text_content("#watchList"))
        await a.click("#watchers")
        check("sender sees own hearts", "（あなた）  ❤️ 65" in await a.text_content("#watchList"), await a.text_content("#watchList"))
        await a.mouse.click(200, 700)
        check("host panel shows hearts per person", "❤️65" in await host.text_content("#liveWho"), await host.text_content("#liveWho"))
        await c3.screenshot(path=f"{SHOTS}/lk2-watchlist.png")
        # 配信者：配信中の画面で LIVE を押すと、見ている人と1人ずつのハートが見られる（多い順）
        await host.evaluate("document.body.classList.contains('edit') && document.getElementById('doneBtn').click()"); await host.wait_for_timeout(300)
        await host.click("#liveBadge")
        hw = await host.text_content("#hostWatch")
        check("host: LIVE badge opens the list with hearts", "❤️ 65" in hw and "合計 65" in hw and hw.index("65") < hw.rindex("名前なし"), hw)
        await host.screenshot(path=f"{SHOTS}/lk3-hostlist.png")
        await host.mouse.click(300, 600)
        check("host: list closes on outside tap", not await host.is_visible("#hostWatch"))

        # 配信を止めて始め直しても（iPhone がページを読み込み直したときも同じ）、続きから数える
        host.on("dialog", lambda d: asyncio.ensure_future(d.accept()))
        await host.evaluate("document.getElementById('gear').click()"); await host.click("#liveBtn")
        await host.click("#liveStop"); await host.wait_for_timeout(1500)
        await host.click("#liveStart")
        await wait_for(host, "document.getElementById('liveStatus').textContent === '配信中'")
        check("host restart keeps total", await host.evaluate(HN) == h, await host.evaluate(HN))
        check("viewer after reconnect keeps total", await wait_for(c3, "document.body.classList.contains('synced') && " + VN + f" === '{h}'", 20000), await c3.evaluate(VN))
        await host.click("#liveStop"); await host.wait_for_timeout(1000)
        await host.reload(); await host.wait_for_timeout(1500)
        if not await host.evaluate("document.body.classList.contains('edit')"):
            await host.evaluate("document.getElementById('gear').click()")
        await host.click("#liveBtn"); await host.click("#liveStart")
        await wait_for(host, "document.getElementById('liveStatus').textContent === '配信中'")
        check("host reload keeps total", await host.evaluate(HN) == h, await host.evaluate(HN))
        await wait_for(c3, "document.body.classList.contains('synced')", 20000)
        # 「ハートの数を0にする」で全員0に
        await host.click("#likeReset")
        check("reset: host 0", await wait_for(host, HN + " === '0'", 3000))
        check("reset: viewer 0", await wait_for(c3, VN + " === '0'", 8000), await c3.evaluate(VN))
        check("reset: per-person hearts cleared", "❤️" not in await host.text_content("#liveWho"), await host.text_content("#liveWho"))

        check("no page errors", not errs, errs)
        await b.close()
    if proc: proc.terminate()
    print(f"{sum(results)}/{len(results)} passed")
    sys.exit(0 if all(results) else 1)

asyncio.run(main())
