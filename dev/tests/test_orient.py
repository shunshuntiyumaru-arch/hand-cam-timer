"""縦画面・横画面は配信者が決める：視聴者の画面には、配信者の画面と同じ縦横の比率の枠で映像とタイマーなどを出す"""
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

STAGE = "(() => { const r = document.getElementById('stage').getBoundingClientRect(); return [Math.round(r.left), Math.round(r.top), Math.round(r.width), Math.round(r.height)]; })()"
REL = """(() => { const s = document.getElementById('stage').getBoundingClientRect(), t = document.getElementById('timer').getBoundingClientRect();
  return [(t.left - s.left) / s.width, (t.top - s.top) / s.height, t.height / Math.min(s.width, s.height)]; })()"""

async def main():
    proc = ensure_signal_server()
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=[
            "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", "--autoplay-policy=no-user-gesture-required"])
        errs = []
        hctx = await b.new_context(viewport={"width": 844, "height": 390}, permissions=["camera", "microphone"])   # 配信者は横画面
        host = await hctx.new_page(); host.on("pageerror", lambda e: errs.append("host: " + str(e)))
        host.on("dialog", lambda d: asyncio.ensure_future(d.accept()))
        await host.goto(URL); await host.wait_for_timeout(1500)
        if not await host.evaluate("document.body.classList.contains('edit')"):
            await host.evaluate("document.getElementById('gear').click()")
        await host.click("#liveBtn")
        await host.fill("#inLivePass", PASS); await host.uncheck("#chkMic")
        await host.click("#liveStart")
        await wait_for(host, "document.getElementById('liveStatus').textContent === '配信中'")
        link = await host.input_value("#liveUrl")
        await host.click("#doneBtn"); await host.wait_for_timeout(300)

        vctx = await b.new_context(viewport={"width": 390, "height": 844})              # 視聴者は縦に持っている
        v = await vctx.new_page(); v.on("pageerror", lambda e: errs.append("viewer: " + str(e)))
        await v.goto(link); await v.wait_for_timeout(500)
        check("before watching: full screen", await v.evaluate(STAGE) == [0, 0, 390, 844])
        await v.fill("#watchPass", PASS); await v.click("#camStartBtn")
        await wait_for(v, "document.body.classList.contains('synced')", 15000)
        await v.wait_for_timeout(500)
        st = await v.evaluate(STAGE)
        check("landscape host → wide frame on portrait viewer", st[2] == 390 and abs(st[3] - 180) <= 1 and abs(st[1] - (844 - 180) / 2) <= 1, st)
        hr, vr = await host.evaluate(REL), await v.evaluate(REL)
        check("timer at the same place and size as host", all(abs(a - c) < 0.02 for a, c in zip(hr, vr)), (hr, vr))
        await v.screenshot(path=f"{SHOTS}/o0-viewer-landscape-host.png")

        # 配信者がコメントを打つ（キーボードで高さが小さくなる）→ 視聴者の枠は細長くならない
        await host.evaluate("document.getElementById('hostChatBtn').click()"); await host.wait_for_timeout(200)
        await host.evaluate("document.getElementById('chatText').focus()")
        await host.set_viewport_size({"width": 844, "height": 140}); await host.wait_for_timeout(1500)
        st2 = await v.evaluate(STAGE)
        check("host keyboard: viewer frame unchanged", st2 == st, (st, st2))
        await host.evaluate("document.activeElement.blur()")
        await host.set_viewport_size({"width": 844, "height": 390}); await host.wait_for_timeout(1500)
        check("host keyboard closed: still same", await v.evaluate(STAGE) == st)
        await host.evaluate("document.getElementById('hostChatBtn').click()")
        # 視聴者がキーボードを出しても枠は動かず、閉じたら真ん中に戻る
        await v.evaluate("document.getElementById('chatText').focus()")
        await v.set_viewport_size({"width": 390, "height": 420}); await v.wait_for_timeout(600)
        check("viewer keyboard: frame does not move", await v.evaluate(STAGE) == st)
        await v.evaluate("document.activeElement.blur()")
        await v.set_viewport_size({"width": 390, "height": 844}); await v.wait_for_timeout(800)
        check("viewer keyboard closed: centered", await v.evaluate(STAGE) == st)

        # 視聴者がスマホを横にすると、枠が大きくなる
        await v.set_viewport_size({"width": 844, "height": 390}); await v.wait_for_timeout(400)
        check("viewer rotated: frame fills", await v.evaluate(STAGE) == [0, 0, 844, 390], await v.evaluate(STAGE))

        # 配信者が縦にすると、視聴者の枠も縦になる
        await host.set_viewport_size({"width": 390, "height": 844})
        ok = await wait_for(v, "(() => { const r = document.getElementById('stage').getBoundingClientRect(); return r.height > r.width; })()", 8000)
        st = await v.evaluate(STAGE)
        check("portrait host → tall frame", ok and st[3] == 390 and abs(st[2] - 180) <= 1, st)
        await v.set_viewport_size({"width": 390, "height": 844}); await v.wait_for_timeout(400)
        check("portrait host + portrait viewer → full screen", await v.evaluate(STAGE) == [0, 0, 390, 844], await v.evaluate(STAGE))
        hr, vr = await host.evaluate(REL), await v.evaluate(REL)
        check("timer matches after rotation", all(abs(a - c) < 0.02 for a, c in zip(hr, vr)), (hr, vr))

        # 配信が止まったら、案内は画面いっぱい
        await host.evaluate("document.getElementById('liveStop').click()")
        await wait_for(v, "!document.getElementById('camMsg').classList.contains('hidden')", 8000)
        r = await v.evaluate("(() => { const r = document.getElementById('camMsg').getBoundingClientRect(); return [r.width, r.height]; })()")
        check("waiting message covers the screen", r == [390, 844], r)

        check("no page errors", not errs, errs)
        await b.close()
    if proc: proc.terminate()
    print(f"{sum(results)}/{len(results)} passed")
    sys.exit(0 if all(results) else 1)

asyncio.run(main())
