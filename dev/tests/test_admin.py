"""管理ページ（別の端末）：視聴者ごとのコイン・1タップのハート数・コメント禁止・退出、ギフトの値段"""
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

HN = "document.getElementById('liveLikeN').textContent"
VN = "document.getElementById('likeN').textContent"
COIN = "document.getElementById('coinN').textContent"
STAT = "document.getElementById('amState').textContent"

def row(name): return f'#amList .amr:has(.nm:text-is("{name}"))'
def rowjs(name, sel=""): return "([...document.querySelectorAll('#amList .amr')].find(r => r.querySelector('.nm').textContent === '" + name + "') || document.createElement('div'))" + (f".querySelector('{sel}')" if sel else "")

async def main():
    proc = ensure_signal_server()
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=[
            "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", "--autoplay-policy=no-user-gesture-required"])
        errs = []
        hctx = await b.new_context(viewport={"width": 390, "height": 844}, permissions=["camera", "microphone"])
        host = await hctx.new_page(); host.on("pageerror", lambda e: errs.append("host: " + str(e)))
        host.on("dialog", lambda d: asyncio.ensure_future(d.accept()))
        await host.goto(URL); await host.wait_for_timeout(1500)
        if not await host.evaluate("document.body.classList.contains('edit')"):
            await host.evaluate("document.getElementById('gear').click()")
        await host.click("#liveBtn")
        admin_link = await host.input_value("#admUrl")
        check("host: admin link has id and key", "#admin=" in admin_link and len(admin_link.split(".")[-1]) >= 20, admin_link)
        check("admin link differs from post and watch links", admin_link != await host.input_value("#postUrl") and admin_link != await host.input_value("#liveUrl"))

        # 配信前に管理ページを開く
        actx = await b.new_context(viewport={"width": 820, "height": 1180})
        adm = await actx.new_page(); adm.on("pageerror", lambda e: errs.append("admin: " + str(e)))
        adm.on("dialog", lambda d: asyncio.ensure_future(d.accept()))
        await adm.goto(admin_link)
        check("admin: only the admin screen", await adm.is_visible("#adminView") and not await adm.is_visible("#stage"))
        check("admin: not live yet", await wait_for(adm, STAT + ".includes('配信していません')", 15000), await adm.evaluate(STAT))

        await host.fill("#inLivePass", PASS); await host.uncheck("#chkMic")
        await host.click("#liveStart")
        await wait_for(host, "document.getElementById('liveStatus').textContent === '配信中'")
        link = await host.input_value("#liveUrl")
        check("admin: connected, live", await wait_for(adm, STAT + " === '配信中'", 20000), await adm.evaluate(STAT))
        await host.click("#doneBtn"); await host.wait_for_timeout(300)

        async def viewer(name):
            c = await b.new_context(viewport={"width": 390, "height": 844})
            v = await c.new_page(); v.on("pageerror", lambda e: errs.append(f"viewer {name}: " + str(e)))
            await v.goto(link); await v.wait_for_timeout(300)
            await v.evaluate(f"localStorage.setItem('hct-chatname-v1', '{name}')")
            await v.fill("#watchPass", PASS); await v.click("#camStartBtn")
            await wait_for(v, "document.body.classList.contains('synced') && !document.getElementById('chatBar').classList.contains('hidden')", 15000)
            await v.wait_for_timeout(500)
            return c, v
        ca, a = await viewer("たろう")
        cb, bb = await viewer("はなこ")
        check("admin: both viewers listed online", await wait_for(adm, f'document.querySelectorAll("#amList .amr:not(.off)").length === 2', 8000))
        check("admin: viewer count unaffected by admin", await a.evaluate("document.getElementById('watchN').textContent") == "2")

        # コイン
        await adm.click(row("たろう") + ' [data-c="100"]')
        check("coin +100 reaches viewer", await wait_for(a, COIN + " === '100'", 6000), await a.evaluate(COIN))
        check("admin shows 🪙 100", await wait_for(adm, rowjs("たろう", ".co") + ".textContent.includes('100')", 4000))
        await adm.click(row("たろう") + ' [data-c="-100"]')
        check("coin −100 takes it back", await wait_for(a, COIN + " === ''", 6000), await a.evaluate(COIN))
        await adm.fill(row("たろう") + " .cn", "300"); await adm.click(row("たろう") + ' [data-cs="1"]')
        check("custom 300 coins", await wait_for(a, COIN + " === '300'", 6000), await a.evaluate(COIN))
        await adm.fill(row("たろう") + " .cn", "50"); await adm.click(row("たろう") + ' [data-cs="-1"]')
        check("custom −50 coins", await wait_for(a, COIN + " === '250'", 6000), await a.evaluate(COIN))

        # ギフトの値段
        await adm.fill("#amGifts label:has-text('バラ') input", "7"); await adm.press("#amGifts label:has-text('バラ') input", "Enter")
        await adm.evaluate("document.querySelector('#amGifts label input').blur()")
        await a.click("#giftOpen")
        check("gift price changed on viewer", await wait_for(a, "document.querySelector('#giftGrid [data-g=rose] .c').textContent === '🪙7'", 6000), await a.evaluate("document.querySelector('#giftGrid [data-g=rose] .c').textContent"))
        await a.click("#giftClose")
        await a.click("#giftOpen"); await a.click("#giftGrid [data-g=rose]")
        check("gift costs the new price", await wait_for(a, COIN + " === '243'", 6000), await a.evaluate(COIN))
        await a.click("#giftClose")

        # 1タップのハート数：たろうだけ10個、全員の標準は2個
        await adm.select_option(row("たろう") + " .ms", "10")
        await a.wait_for_timeout(500)
        await a.mouse.click(200, 420); await a.wait_for_timeout(100); await a.mouse.click(201, 421)
        check("viewer: tap gives 10 right away", await wait_for(a, VN + " === '10'", 4000), await a.evaluate(VN))
        check("host total is 10", await wait_for(host, HN + " === '10'", 6000), await host.evaluate(HN))
        await adm.click('#amDef button[data-k="2"]')
        await bb.wait_for_timeout(600)
        await bb.mouse.click(200, 420); await bb.wait_for_timeout(100); await bb.mouse.click(201, 421)
        check("others: default 2 per tap", await wait_for(host, HN + " === '12'", 6000), await host.evaluate(HN))
        check("admin shows per-person hearts", await wait_for(adm, rowjs("たろう", ".lk") + ".textContent.includes('10')", 4000))
        await a.wait_for_timeout(1500)
        check("viewer count stays 12 (no snap back)", await a.evaluate(VN) == "12", await a.evaluate(VN))
        await adm.screenshot(path=f"{SHOTS}/am0-admin.png")

        # コメント禁止
        await adm.click(row("はなこ") + " [data-mute]")
        await adm.wait_for_timeout(800)
        await bb.evaluate("document.getElementById('chatName').value = 'はなこ'")
        await bb.fill("#chatText", "こんにちは"); await bb.click("#chatSend")
        check("muted viewer sees a notice", await wait_for(bb, "document.getElementById('toast').textContent.includes('コメントできません')", 5000))
        await bb.wait_for_timeout(800)
        check("muted comment not shown to others", not await a.evaluate("document.getElementById('chat').textContent.includes('こんにちは')"))
        await adm.click(row("はなこ") + " [data-mute]")
        await bb.wait_for_timeout(1800)
        await bb.fill("#chatText", "ひさしぶり"); await bb.click("#chatSend")
        check("unmuted comment goes through", await wait_for(a, "document.getElementById('chat').textContent.includes('ひさしぶり')", 6000))

        # 配信から外す
        await adm.click(row("はなこ") + " [data-ban]")
        check("kicked viewer sees notice", await wait_for(bb, "document.getElementById('camMsg').textContent.includes('外されました')", 8000), await bb.evaluate("document.getElementById('camMsg').textContent"))
        await bb.reload(); await bb.wait_for_timeout(500)
        check("kicked viewer cannot rejoin", await wait_for(bb, "document.getElementById('camMsg').textContent.includes('外されました')", 15000))
        check("admin shows banned", await wait_for(adm, rowjs("はなこ") + ".classList.contains('ban')", 4000))
        await adm.click(row("はなこ") + " [data-ban]")
        await bb.reload(); await bb.wait_for_timeout(500)
        ok = await wait_for(bb, "document.body.classList.contains('synced')", 20000)
        check("after unban, viewer can rejoin", ok)

        # 合言葉が違うと使えない／新しいリンクで前のリンクが無効に
        bad = admin_link.rsplit(".", 1)[0] + ".zzzzzzzzzzzzzzzzzzzzzzzz"
        xctx = await b.new_context(); x = await xctx.new_page(); await x.goto(bad)
        check("wrong admin key rejected", await wait_for(x, STAT + ".includes('使えません')", 15000), await x.evaluate(STAT))
        await host.evaluate("document.getElementById('gear').click()"); await host.click("#liveBtn")
        await host.evaluate("document.querySelectorAll('.postbox').forEach(d => d.open = true)")
        await host.click("#admNew")
        check("old admin link stops working", await wait_for(adm, STAT + ".includes('使えません')", 8000), await adm.evaluate(STAT))
        check("new admin link differs", await host.input_value("#admUrl") != admin_link)

        check("no page errors", not errs, errs)
        await b.close()
    if proc: proc.terminate()
    print(f"{sum(results)}/{len(results)} passed")
    sys.exit(0 if all(results) else 1)

asyncio.run(main())
