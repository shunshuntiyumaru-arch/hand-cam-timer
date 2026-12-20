import asyncio, json, sys
from playwright.async_api import async_playwright

URL = "http://localhost:8765/index.html"
SHOTS = "dev/tests/shots"
results = []
def check(name, cond, extra=""):
    results.append((name, bool(cond), extra))
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(extra)) if extra else ""))

async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=[
            "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"])
        ctx = await b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                                  is_mobile=True, has_touch=True, permissions=["camera"])
        pg = await ctx.new_page()
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        await pg.goto(URL)
        await pg.wait_for_timeout(2500)
        await pg.evaluate("document.fonts.ready")

        check("first visit opens panel", await pg.evaluate("document.body.classList.contains('edit')"))
        vw = await pg.evaluate("document.getElementById('video').videoWidth")
        check("camera video playing", vw > 0, f"videoWidth={vw}")
        check("cam message hidden", await pg.evaluate("document.getElementById('camMsg').classList.contains('hidden')"))
        await pg.screenshot(path=f"{SHOTS}/01-edit-timer.png")

        # countdown 3s
        await pg.fill("#inM", "0"); await pg.dispatch_event("#inM", "change")
        await pg.fill("#inS", "3"); await pg.dispatch_event("#inS", "change")
        t0 = await pg.text_content("#timerText")
        check("countdown shows 00:03", t0 == "00:03", t0)
        await pg.click("#startBtn")
        await pg.wait_for_timeout(1300)
        t1 = await pg.text_content("#timerText")
        check("countdown ticking", t1 in ("00:02", "00:01"), t1)
        await pg.wait_for_timeout(2600)
        t2 = await pg.text_content("#timerText")
        check("countdown reaches 00:00", t2 == "00:00", t2)
        check("blinks at end", await pg.evaluate("document.getElementById('timer').classList.contains('done')"))
        await pg.click("#resetBtn")

        # stopwatch mode
        await pg.click("#modeSeg button[data-v=stopwatch]")
        await pg.click("#startBtn"); await pg.wait_for_timeout(1200)
        sw = await pg.text_content("#timerText")
        check("stopwatch counts up", sw == "00:01", sw)

        # counter
        await pg.click(".tab[data-pane=p-count]")
        await pg.fill("#inTotal", "5"); await pg.dispatch_event("#inTotal", "change")
        await pg.click("#cPlus"); await pg.click("#cPlus")
        ct = await pg.text_content("#counterText")
        check("counter +2 -> 第3問 / 全5問", ct == "第3問 / 全5問", ct)
        await pg.select_option("#selCFmt", "left")
        ct = await pg.text_content("#counterText")
        check("format 残り", ct == "残り3問", ct)
        await pg.select_option("#selCFmt", "mon")
        await pg.screenshot(path=f"{SHOTS}/02-edit-counter.png")

        # style
        await pg.click(".tab[data-pane=p-style]")
        await pg.select_option("#selFont", "DotGothic16")
        await pg.evaluate("""() => { const r=document.getElementById('rSize'); r.value=22; r.dispatchEvent(new Event('input')); }""")
        await pg.click("#posGrid button[data-pos='100,0']")
        await pg.wait_for_timeout(800)
        await pg.evaluate("document.fonts.ready")
        ff = await pg.evaluate("getComputedStyle(document.getElementById('timer')).fontFamily")
        check("font applied", "DotGothic16" in ff, ff)
        # document.fonts.check() は使わない。Google Fonts は数字を含む区切りファイルを重ねて配るため、
        # 表示に使われない側が未読込のまま残り、ずっと false になる（スタイルシート到着前は逆に true になる）。
        # 代わりに「DotGothic16 のフォントファイルが実際に1つ以上読み込まれたか」を見る。
        try:
            await pg.wait_for_function("""() => [...document.fonts].some(f =>
                f.family.replace(/["']/g, '') === 'DotGothic16' && f.status === 'loaded')""", timeout=15000); loaded=True
        except Exception:
            loaded=False
        check("DotGothic16 loaded", loaded)
        rect = await pg.evaluate("(() => { const r=document.getElementById('timer').getBoundingClientRect(); return [r.left,r.top,r.right,r.bottom]; })()")
        check("timer inside screen after 右上", rect[0] >= 0 and rect[1] >= 0 and rect[2] <= 390 and rect[3] <= 844, rect)

        # image
        await pg.click(".tab[data-pane=p-image]")
        await pg.set_input_files("#fileIn", "dev/tests/test-badge.png")
        await pg.wait_for_timeout(800)
        n = await pg.evaluate("document.querySelectorAll('.imgov').length")
        check("image overlay added", n == 1, n)
        rows = await pg.evaluate("document.querySelectorAll('.imgrow').length")
        check("image listed in panel", rows == 1, rows)
        await pg.evaluate("""() => { const r=document.querySelector('.imgrow input[data-k=w]'); r.value=60; r.dispatchEvent(new Event('input')); }""")

        # collapse panel, then drag the image upward
        await pg.click("#minBtn")
        box = await pg.locator(".imgov").bounding_box()
        cx, cy = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
        await pg.mouse.move(cx, cy); await pg.mouse.down()
        for i in range(1, 11):
            await pg.mouse.move(cx, cy - 25 * i)
        await pg.mouse.up()
        box2 = await pg.locator(".imgov").bounding_box()
        check("image dragged up", box2["y"] < box["y"] - 150, (round(box["y"]), round(box2["y"])))
        await pg.screenshot(path=f"{SHOTS}/03-edit-collapsed.png")

        # live mode
        await pg.click("#minBtn")
        await pg.click("#doneBtn")
        check("live mode", not await pg.evaluate("document.body.classList.contains('edit')"))
        await pg.wait_for_timeout(300)
        await pg.tap("#counter")
        ct = await pg.text_content("#counterText")
        check("tap counter -> 第4問", ct == "第4問 / 全5問", ct)
        # long-press counter = -1
        cb = await pg.locator("#counter").bounding_box()
        await pg.mouse.move(cb["x"] + cb["width"] / 2, cb["y"] + cb["height"] / 2)
        await pg.mouse.down(); await pg.wait_for_timeout(900); await pg.mouse.up()
        ct = await pg.text_content("#counterText")
        check("long-press counter -> 第3問", ct == "第3問 / 全5問", ct)
        check("panel stays closed after counter long-press", not await pg.evaluate("document.body.classList.contains('edit')"))
        # finish all: 3 -> 6 (done) ; stopwatch should stop
        running_before = await pg.evaluate("JSON.parse(localStorage.getItem('hct-timer-v1')).running")
        for _ in range(3):
            await pg.tap("#counter")
        ct = await pg.text_content("#counterText")
        check("counter completes", ct == "全5問 完了！", ct)
        running_after = await pg.evaluate("JSON.parse(localStorage.getItem('hct-timer-v1')).running")
        check("timer stops at completion", running_before and not running_after, (running_before, running_after))
        # tap timer toggles
        await pg.tap("#timer")
        check("tap timer starts", await pg.evaluate("JSON.parse(localStorage.getItem('hct-timer-v1')).running"))
        await pg.tap("#timer")
        check("tap timer pauses", not await pg.evaluate("JSON.parse(localStorage.getItem('hct-timer-v1')).running"))
        await pg.wait_for_timeout(3500)  # let toast fade
        await pg.screenshot(path=f"{SHOTS}/04-live.png")

        # long-press background -> panel
        await pg.mouse.move(100, 450); await pg.mouse.down(); await pg.wait_for_timeout(900); await pg.mouse.up()
        check("long-press background opens panel", await pg.evaluate("document.body.classList.contains('edit')"))
        await pg.click("#doneBtn")

        # reload persistence
        await pg.reload(); await pg.wait_for_timeout(2500)
        check("not first visit after reload (panel closed)", not await pg.evaluate("document.body.classList.contains('edit')"))
        ff = await pg.evaluate("getComputedStyle(document.getElementById('timer')).fontFamily")
        check("font persisted", "DotGothic16" in ff, ff)
        n = await pg.evaluate("document.querySelectorAll('.imgov img').length")
        nat = await pg.evaluate("(() => { const i=document.querySelector('.imgov img'); return i ? i.naturalWidth : 0; })()")
        check("image persisted (IndexedDB)", n == 1 and nat > 0, (n, nat))
        ct = await pg.text_content("#counterText")
        check("counter persisted", ct == "全5問 完了！", ct)
        tt = await pg.text_content("#timerText")
        check("paused stopwatch persisted", tt not in ("00:00", ""), tt)

        # landscape
        await pg.set_viewport_size({"width": 844, "height": 390})
        await pg.wait_for_timeout(400)
        await pg.mouse.move(400, 200); await pg.mouse.down(); await pg.wait_for_timeout(900); await pg.mouse.up()
        await pg.click(".tab[data-pane=p-count]")
        await pg.wait_for_timeout(300)
        await pg.screenshot(path=f"{SHOTS}/05-landscape-edit.png")
        for sel in ("#timer", "#counter", ".imgov"):
            rect = await pg.evaluate(f"(() => {{ const r=document.querySelector('{sel}').getBoundingClientRect(); return [r.left,r.top,r.right,r.bottom]; }})()")
            check(f"{sel} inside screen in landscape", rect[0] >= -0.5 and rect[1] >= -0.5 and rect[2] <= 844.5 and rect[3] <= 390.5, [round(v) for v in rect])
        await pg.click("#doneBtn"); await pg.wait_for_timeout(4000)
        await pg.screenshot(path=f"{SHOTS}/06-landscape-live.png")
        await pg.set_viewport_size({"width": 390, "height": 844}); await pg.wait_for_timeout(400)
        rect = await pg.evaluate("(() => { const r=document.getElementById('timer').getBoundingClientRect(); return [r.left,r.top,r.right,r.bottom]; })()")
        check("timer back in place in portrait", rect[1] < 60, [round(v) for v in rect])

        check("no page errors", not errors, errors[:5])
        await b.close()
    fails = [r for r in results if not r[1]]
    print(f"\n{len(results)-len(fails)}/{len(results)} passed")

asyncio.run(main())
