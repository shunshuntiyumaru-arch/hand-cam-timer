"""みんなで勉強（β）：仲間の配信を小さく並べる。2人が配信し、Aの画面にBの配信が小さく出る"""
import asyncio, sys
from playwright.async_api import async_playwright
sys.path.insert(0, "dev/tests")
from test_live import ensure_signal_server, wait_for

URL = "http://localhost:8765/index.html?room=1&sig=127.0.0.1:9000"
results = []
def check(name, cond, extra=""):
    results.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(extra)) if extra else ""))

async def main():
    proc = ensure_signal_server()
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=[
            "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", "--autoplay-policy=no-user-gesture-required"])
        errs = []
        async def host(name, pw):
            c = await b.new_context(viewport={"width": 390, "height": 844}, permissions=["camera", "microphone"])
            h = await c.new_page(); h.on("pageerror", lambda e: errs.append(f"{name}: " + str(e)))
            await h.goto(URL); await h.wait_for_timeout(1500)
            if not await h.evaluate("document.body.classList.contains('edit')"):
                await h.evaluate("document.getElementById('gear').click()")
            await h.click("#liveBtn"); await h.fill("#inLivePass", pw); await h.fill("#inHostName", name); await h.uncheck("#chkMic")
            await h.click("#liveStart")
            await wait_for(h, "document.getElementById('liveStatus').textContent === '配信中'")
            return h, await h.input_value("#liveUrl")
        a, linka = await host("Aさん", "ぱすA")
        bb, linkb = await host("Bさん", "ぱすB")

        # Aの設定：Bの配信を並べる（パスワード違い→正しいもの）
        await a.evaluate("document.querySelectorAll('details.postbox').forEach(d => d.open = true)")
        check("room box exists with 3 rows", await a.evaluate("document.querySelectorAll('#roomRows .row').length") == 3)
        await a.check("#roomOn")
        await a.locator("#roomRows .rl").nth(0).fill(linkb); await a.locator("#roomRows .rp").nth(0).fill("ぱすB")
        await a.locator("#roomRows .rl").nth(1).fill("でたらめ")
        await a.click("#roomSave")
        await a.click("#doneBtn"); await a.wait_for_timeout(500)
        check("one tile (junk row ignored)", await a.evaluate("document.querySelectorAll('#roomTiles .rtile').length") == 1)
        frame = [f for f in a.frames if "tile=1" in f.url][0]
        check("frame is a viewer in tile mode", await frame.evaluate("document.body.classList.contains('viewer') && document.body.classList.contains('tile')"))
        check("tile connects to B (synced)", await wait_for(frame, "document.body.classList.contains('synced')", 20000))
        check("tile shows B's video (stream, muted)", await frame.evaluate("!!document.getElementById('video').srcObject && document.getElementById('video').muted"))
        check("no viewer UI inside the tile", await frame.evaluate("['chatBar','likes','watchers','pipBtn','gear'].every(i => { const e = document.getElementById(i); return !e || getComputedStyle(e).display === 'none' || e.classList.contains('hidden'); })"))
        check("B sees one viewer (A's tile)", await wait_for(bb, "document.getElementById('liveCount').textContent === '1'", 8000))
        await a.screenshot(path="dev/tests/shots/room-a.png")

        # 音：初期は消音、🔇で出す
        await a.click("#roomTiles .snd"); await a.wait_for_timeout(500)
        check("sound on after tapping", await frame.evaluate("document.getElementById('video').muted === false"))
        await a.click("#roomTiles .snd"); await a.wait_for_timeout(300)
        check("sound off again", await frame.evaluate("document.getElementById('video').muted === true"))

        # 配信の自分の分は今までどおり（Aの視聴者がBの外から入れる）
        c2 = await b.new_context(viewport={"width": 390, "height": 844})
        v = await c2.new_page(); v.on("pageerror", lambda e: errs.append("viewer: " + str(e)))
        await v.goto(linka); await v.wait_for_timeout(300)
        await v.fill("#watchPass", "ぱすA"); await v.click("#camStartBtn")
        check("A's own viewer still works", await wait_for(v, "document.body.classList.contains('synced')", 15000))

        # 使わない → 消える
        await a.reload(); await a.wait_for_timeout(1500)
        check("tile comes back after reload", await a.evaluate("document.querySelectorAll('#roomTiles .rtile').length") == 1)
        if not await a.evaluate("document.body.classList.contains('edit')"):
            await a.evaluate("document.getElementById('gear').click()")
        if not await a.is_visible("#roomOn"): await a.click("#liveBtn")
        await a.evaluate("document.querySelectorAll('details.postbox').forEach(d => d.open = true)")
        await a.uncheck("#roomOn"); await a.click("#roomSave")
        check("tiles removed when switched off", await a.evaluate("document.querySelectorAll('#roomTiles .rtile').length") == 0)
        check("no page errors", not errs, errs)
        await b.close()
    proc and proc.terminate()
    ok = all(results); print(f"{sum(results)}/{len(results)} passed"); sys.exit(0 if ok else 1)

asyncio.run(main())
