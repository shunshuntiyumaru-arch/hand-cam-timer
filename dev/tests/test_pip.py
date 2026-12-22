"""視聴者のピクチャ・イン・ピクチャ（小さい画面で見る）：ボタンが出て、押すと小さい画面になり、もう一度押すと戻る"""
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

async def main():
    proc = ensure_signal_server()
    async with async_playwright() as p:
        # 画面ありの Chrome でないとピクチャ・イン・ピクチャは使えないので、headless=new のまま対応の有無だけ見て、動きは確かめられる範囲で確かめる
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=[
            "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", "--autoplay-policy=no-user-gesture-required"])
        errs = []
        hctx = await b.new_context(viewport={"width": 390, "height": 844}, permissions=["camera", "microphone"])
        host = await hctx.new_page(); host.on("pageerror", lambda e: errs.append("host: " + str(e)))
        await host.goto(URL); await host.wait_for_timeout(1500)
        if not await host.evaluate("document.body.classList.contains('edit')"):
            await host.evaluate("document.getElementById('gear').click()")
        await host.click("#liveBtn")
        await host.fill("#inLivePass", PASS)
        await host.click("#liveStart")
        await wait_for(host, "document.getElementById('liveStatus').textContent === '配信中'")
        link = await host.input_value("#liveUrl")
        check("host: no PiP button", not await host.is_visible("#pipBtn"))

        vctx = await b.new_context(viewport={"width": 390, "height": 844})
        v = await vctx.new_page(); v.on("pageerror", lambda e: errs.append("viewer: " + str(e)))
        await v.goto(link); await v.wait_for_timeout(500)
        check("viewer: no PiP button before watching", not await v.is_visible("#pipBtn"))
        await v.fill("#watchPass", PASS); await v.click("#camStartBtn")
        await wait_for(v, "!document.getElementById('chatBar').classList.contains('hidden')", 15000)
        supported = await v.evaluate("document.pictureInPictureEnabled === true")
        print("pictureInPictureEnabled:", supported)
        if supported:
            check("viewer: PiP button shown while watching", await wait_for(v, "!document.getElementById('pipBtn').classList.contains('hidden')", 8000))
            await wait_for(v, "document.getElementById('video').readyState >= 2", 8000)
            for w in (320, 390):                        # 名前が長いので、狭い画面でも折り返さず、左上のボタンや ❤️ と重ならないこと
                await v.set_viewport_size({"width": w, "height": 700}); await v.wait_for_timeout(300)
                hit = await v.evaluate("""() => { const b = document.getElementById('pipBtn'), r = b.getBoundingClientRect(); if (r.height > 36 || r.left < 0) return ['size', r.height, r.left];
                    return [...document.querySelectorAll('button,#likeBox,#likeCount,#watchers')].filter(e => { const q = e.getBoundingClientRect(); return e !== b && !b.contains(e) && !e.contains(b) && q.width && getComputedStyle(e).visibility !== 'hidden' &&
                      q.left < r.right && q.right > r.left && q.top < r.bottom && q.bottom > r.top; }).map(e => e.id || e.className); }""")
                check(f"viewer: PiP button fits at {w}px", hit == [], hit); await v.screenshot(path=f"dev/tests/shots/pip-{w}.png")
            await v.set_viewport_size({"width": 390, "height": 844})
            await v.click("#pipBtn")
            entered = await wait_for(v, "document.pictureInPictureElement === document.getElementById('video')", 5000)
            if entered:
                check("viewer: entered PiP", True)
                check("viewer: button says 元に戻す", await wait_for(v, "document.querySelector('#pipBtn span').textContent === '元に戻す'", 3000))
                check("viewer: sound on after tapping", await v.evaluate("!document.getElementById('video').muted"))
                await v.click("#pipBtn")
                check("viewer: left PiP", await wait_for(v, "!document.pictureInPictureElement", 5000))
            else:
                print("NOTE: this headless Chrome cannot open a PiP window; checked the button only")
                check("viewer: failure shown as toast", await v.evaluate("document.getElementById('toast').textContent.includes('ピクチャインピクチャ')"))
        else:
            check("viewer: PiP button hidden when unsupported", not await v.is_visible("#pipBtn"))
        # ページから離れたら自動で小さい画面にする（離れたことを作り出して、小さい画面を頼んだかを見る）
        check("viewer: autopictureinpicture set", await v.evaluate("document.getElementById('video').hasAttribute('autopictureinpicture') && document.getElementById('video').autoPictureInPicture === true"))
        await v.evaluate("""(() => { const vd = document.getElementById('video'); window.__pipAsk = 0;
          vd.requestPictureInPicture = () => { window.__pipAsk++; return Promise.resolve(); };
          Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => 'hidden' });
          document.dispatchEvent(new Event('visibilitychange')); })()""")
        asked = await v.evaluate("window.__pipAsk")
        check("viewer: leaving the page asks for PiP" if supported else "viewer: leaving the page (PiP unsupported) does nothing", asked == (1 if supported else 0), asked)
        await v.evaluate("Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => 'visible' })")
        check("no page errors", not errs, errs)
        await b.close()
    if proc: proc.terminate()
    print(f"{sum(results)}/{len(results)} passed")
    sys.exit(0 if all(results) else 1)

asyncio.run(main())
