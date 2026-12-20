"""ダブルタップでの拡大対策が入っていて、しかも普通のタップ（ボタン・問題数）を邪魔していないかを確かめる。
Chrome では iPhone の Safari の拡大そのものは再現できないので、「2回目のタップの既定動作が止められているか」を見る。"""
import asyncio, sys
from playwright.async_api import async_playwright

URL = "http://localhost:8765/index.html"
results = []
def check(name, cond, extra=""):
    results.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(extra)) if extra else ""))

async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome",
                                    args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"])
        ctx = await b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, permissions=["camera"])
        pg = await ctx.new_page(); errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        await pg.goto(URL); await pg.wait_for_timeout(1500)
        cdp = await ctx.new_cdp_session(pg)
        # 各 touchend が既定動作を止められたかを記録（ページ側の処理のあとに走るよう window に付ける）
        await pg.evaluate("""() => { window.__ends = [];
            window.addEventListener('touchend', e => __ends.push(e.defaultPrevented)); }""")

        async def tap(x, y, wait=0.12):
            await cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x, "y": y, "id": 1}]})
            await asyncio.sleep(0.06)
            await cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
            await asyncio.sleep(wait)
        ends = lambda: pg.evaluate("__ends.splice(0)")

        vp = await pg.evaluate("document.querySelector('meta[name=viewport]').content")
        check("viewport has maximum-scale=1", "maximum-scale=1" in vp, vp)
        check("html touch-action manipulation", await pg.evaluate("getComputedStyle(document.documentElement).touchAction") == "manipulation")

        # 設定パネル：＋1ボタンをすばやく2回 → 2回とも数える、止めない
        await pg.click(".tab[data-pane=p-count]"); await pg.wait_for_timeout(200)
        n0 = await pg.evaluate("JSON.parse(localStorage.getItem('hct-counter-v1') || '{\"n\":1}').n")
        bx = await pg.locator("#cPlus").bounding_box(); cx, cy = bx["x"] + bx["width"]/2, bx["y"] + bx["height"]/2
        await ends(); await tap(cx, cy); await tap(cx, cy, 0.4)
        n1 = await pg.evaluate("JSON.parse(localStorage.getItem('hct-counter-v1')).n")
        check("+1 button double tap counts twice", n1 == n0 + 2, f"{n0} -> {n1}")
        check("button taps not blocked", await ends() == [False, False])

        # パネルの文字部分（ボタン以外）をすばやく2回 → 2回目を止める
        await pg.click(".tab[data-pane=p-help]"); await pg.wait_for_timeout(200)
        bx = await pg.locator("[data-guide=step-2]").bounding_box()
        await ends(); await tap(bx["x"] + 30, bx["y"] + 8); await tap(bx["x"] + 30, bx["y"] + 8, 0.4)
        check("text double tap: 2nd blocked", await ends() == [False, True])

        # 配信中：何もないところをすばやく2回 → 2回目を止める。ゆっくり2回なら止めない
        await pg.click("#doneBtn"); await pg.wait_for_timeout(400)
        await ends(); await tap(60, 700); await tap(60, 700, 0.5)
        check("stage double tap: 2nd blocked", await ends() == [False, True])
        await tap(60, 700, 0.5); await tap(60, 700, 0.5)
        check("slow taps not blocked", await ends() == [False, False])

        # 配信中：問題数をすばやく2回 → 2回とも数える
        await pg.wait_for_timeout(500)
        n0 = await pg.evaluate("JSON.parse(localStorage.getItem('hct-counter-v1')).n")
        bx = await pg.locator("#counter").bounding_box(); cx, cy = bx["x"] + bx["width"]/2, bx["y"] + bx["height"]/2
        await tap(cx, cy, 0.15); await tap(cx, cy, 0.4)
        n1 = await pg.evaluate("JSON.parse(localStorage.getItem('hct-counter-v1')).n")
        check("counter double tap counts twice", n1 == n0 + 2, f"{n0} -> {n1}")
        check("panel not opened by mistake", not await pg.evaluate("document.body.classList.contains('edit')"))

        # 全問終わった「全20問 完了！」の表示をすばやく2回 → 2回目を止める（ここで拡大されるという報告があった）
        await pg.evaluate("""() => { localStorage.setItem('hct-counter-v1', JSON.stringify({n: 21, marks: Array(20).fill(null), doneAt: Date.now()})); }""")
        await pg.reload(); await pg.wait_for_timeout(1200)
        await pg.evaluate("""() => { window.__ends = [];
            window.addEventListener('touchend', e => __ends.push(e.defaultPrevented)); }""")
        txt = await pg.text_content("#counterText")
        check("done text shown", "完了" in txt, txt)
        await pg.wait_for_timeout(5500)   # 完了時の点滅が終わるのを待つ
        bx = await pg.locator("#counter").bounding_box(); cx, cy = bx["x"] + bx["width"]/2, bx["y"] + bx["height"]/2
        await ends(); await tap(cx, cy, 0.15); await tap(cx, cy, 0.4)
        check("done counter double tap: 2nd blocked", await ends() == [False, True])
        # 文字の端（タップ範囲を広げた部分）でも同じ
        await tap(bx["x"] + 4, cy, 0.15); await tap(bx["x"] + 4, cy, 0.4)
        check("done counter edge double tap: 2nd blocked", await ends() == [False, True])
        check("still done after taps", "完了" in await pg.text_content("#counterText"))

        check("no page errors", not errs, errs)
        await b.close()
    print(f"{sum(results)}/{len(results)} passed")
    sys.exit(0 if all(results) else 1)

asyncio.run(main())
