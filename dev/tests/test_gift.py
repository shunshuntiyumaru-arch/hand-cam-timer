"""ギフト：応援を配信者が「受け取り済み」にするとコインが届き、コインでギフトを贈ると全員に演出が出る（配信1人＋視聴2人）"""
import asyncio, sys
from playwright.async_api import async_playwright
sys.path.insert(0, "dev/tests")
from test_live import ensure_signal_server, wait_for

URL = "http://localhost:8765/index.html?sig=127.0.0.1:9000"
SHOTS = "dev/tests/shots"
PASS = "革命の部屋"
LINK = "https://pay.paypay.ne.jp/abcDEF123456"
results = []
def check(name, cond, extra=""):
    results.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(extra)) if extra else ""))

COIN = "document.getElementById('coinN').textContent"
ROW = "[...document.querySelectorAll('#giftBar .giftrow')].find(r => r.textContent.includes('{0}'))"

async def main():
    proc = ensure_signal_server()
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=[
            "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", "--autoplay-policy=no-user-gesture-required"])
        errs = []
        hctx = await b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True,
                                   has_touch=True, permissions=["camera", "microphone"])
        host = await hctx.new_page(); host.on("pageerror", lambda e: errs.append("host: " + str(e)))
        prod = []; hctx.on("request", lambda r: prod.append(r.method + " " + r.url) if "firestore.googleapis.com" in r.url else None)
        host.on("dialog", lambda d: asyncio.ensure_future(d.accept()))
        await host.goto(URL); await host.wait_for_timeout(1500)
        if not await host.evaluate("document.body.classList.contains('edit')"):
            await host.evaluate("document.getElementById('gear').click()")
        await host.click("#liveBtn")
        await host.fill("#inLivePass", PASS); await host.uncheck("#chkMic")
        await host.click("#liveStart")
        await wait_for(host, "document.getElementById('liveStatus').textContent === '配信中'")
        link = await host.input_value("#liveUrl")

        ctxs, vs = [], []
        for i, name in enumerate(["たろう", "はなこ"]):
            c = await b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
            v = await c.new_page(); v.on("pageerror", lambda e, i=i: errs.append(f"viewer{i}: " + str(e)))
            await v.goto(link); await v.wait_for_timeout(500)
            await v.evaluate(f"localStorage.setItem('hct-chatname-v1', '{name}')")
            await v.reload(); await v.wait_for_timeout(500)
            await v.fill("#watchPass", PASS); await v.click("#camStartBtn")
            await wait_for(v, "!document.getElementById('chatBar').classList.contains('hidden')", 15000)
            ctxs.append(c); vs.append(v)
        a, bb = vs
        await host.click("#doneBtn"); await host.wait_for_timeout(300)
        check("viewer: 🎁 button shown", await a.is_visible("#giftOpen"))
        check("host: no 🎁 button", not await host.is_visible("#giftOpen"))
        check("viewer: no coins at first", await a.evaluate(COIN) == "")
        await a.click("#giftOpen")
        check("gift sheet opens with 8 gifts", await a.evaluate("document.querySelectorAll('#giftGrid button').length") == 8)
        check("all gifts disabled without coins", await a.evaluate("[...document.querySelectorAll('#giftGrid button')].every(b => b.disabled)"))
        await a.click("#giftClose")

        # 応援 → 受け取るまではコインなし → 受け取り済みにするとコインが届く
        await a.click("#scOpen"); await a.fill("#scAmount", "160"); await a.fill("#scLink", LINK); await a.click("#scSend")
        await host.evaluate("document.getElementById('gear').click()"); await host.click("#liveBtn")
        await wait_for(host, "document.querySelectorAll('#scList .scitem').length === 1", 8000)
        check("host: row says coins given on receipt", "受け取るとコインを渡します" in await host.text_content("#scList .scitem"))
        await a.wait_for_timeout(500)
        check("no coins before receipt", await a.evaluate(COIN) == "")
        await host.check("#scList .scitem input")
        check("viewer gets 160 coins", await wait_for(a, COIN + " === '160'", 8000))
        check("viewer toast about coins", "160コインをもらいました" in await a.text_content("#toast"))
        check("host: row shows coins given", "渡し済み" in await host.text_content("#scList .scitem"))
        check("host: coin list", "たろう 160" in await host.text_content("#coinList"))
        check("other viewer has no coins", await bb.evaluate(COIN) == "")

        # ギフト：花火（150）を贈る → 全員に演出、残り10
        await host.click("#doneBtn")
        await a.click("#giftOpen")
        check("crown (500) disabled, fireworks (150) enabled",
              await a.is_disabled("#giftGrid [data-g=crown]") and not await a.is_disabled("#giftGrid [data-g=fireworks]"))
        await a.screenshot(path=f"{SHOTS}/gf0-sheet.png")
        await a.click("#giftGrid [data-g=fireworks]")
        r = ROW.format("花火を贈りました")
        check("gift banner on host", await wait_for(host, f"!!{r} && {r}.textContent.includes('たろう')", 8000))
        check("gift banner on other viewer", await wait_for(bb, f"!!{r}", 8000))
        check("big effect shown", await bb.evaluate("!!document.querySelector('#giftFx .big')"))
        await bb.wait_for_timeout(900)
        await bb.screenshot(path=f"{SHOTS}/gf1-fireworks.png")
        check("coins left 10", await wait_for(a, COIN + " === '10'", 8000))
        check("host coin list updated", await wait_for(host, "document.getElementById('coinList').textContent.includes('たろう 10')", 5000))

        # 小さいギフトを続けて贈ると ×2, ×3 とまとまる
        await a.wait_for_timeout(500)
        for _ in range(3):
            await a.click("#giftGrid [data-g=rose]"); await a.wait_for_timeout(350)
        r2 = ROW.format("バラを贈りました")
        check("combo ×3", await wait_for(bb, f"!!{r2} && {r2}.querySelector('.gx').textContent === '×3'", 8000))
        check("coins left 7", await wait_for(a, COIN + " === '7'", 8000))
        await bb.screenshot(path=f"{SHOTS}/gf2-combo.png")

        # コインが足りないギフトは配信者が断る（ボタンを無理に押しても）
        await a.evaluate("document.querySelector('#giftGrid [data-g=coffee]').disabled = false")
        await a.evaluate("document.querySelector('#giftGrid [data-g=coffee]').click()")
        await a.wait_for_timeout(1500)
        check("not enough coins: no coffee banner", not await bb.evaluate(f"!!{ROW.format('コーヒー')}"))
        check("coins still 7", await a.evaluate(COIN) == "7")

        # 読み込み直してもコインは残る（スマホごとの番号で数える）
        await a.reload(); await a.wait_for_timeout(500)
        check("auto-reconnect after reload", await wait_for(a, "!document.getElementById('chatBar').classList.contains('hidden')", 15000))
        check("coins kept after reload", await wait_for(a, COIN + " === '7'", 8000))

        # 受け取り済みを外すとコインを戻す（0より下にはしない）
        await host.evaluate("document.getElementById('gear').click()"); await host.click("#liveBtn")
        await host.uncheck("#scList .scitem input")
        check("coins revoked", await wait_for(a, COIN + " === ''", 8000))

        check("test run never touches the production database", not prod, prod[:3])
        check("no page errors", not errs, errs)
        await b.close()
    if proc: proc.terminate()
    print(f"{sum(results)}/{len(results)} passed")
    sys.exit(0 if all(results) else 1)

asyncio.run(main())
