"""Reproduce counter taps with real touch events (CDP) – jitter, slow taps, edge taps, two fingers."""
import asyncio, sys
from playwright.async_api import async_playwright

URL = "http://localhost:8765/index.html"

async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome",
                                    args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"])
        ctx = await b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, permissions=["camera"])
        pg = await ctx.new_page(); errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        await pg.goto(URL); await pg.wait_for_timeout(1200)
        await pg.evaluate("""() => { const s = JSON.parse(localStorage.getItem('hct-settings-v1'));
            s.counter.total = 99; s.ui.seenHint = true; s.style.bgAlpha = Number(new URLSearchParams(location.search).get('bg') ?? s.style.bgAlpha);
            localStorage.setItem('hct-settings-v1', JSON.stringify(s));
            localStorage.setItem('hct-counter-v1', JSON.stringify({n:1, marks:[], doneAt:0})); }""")
        await pg.reload(); await pg.wait_for_timeout(1200)
        if await pg.evaluate("document.body.classList.contains('edit')"):
            await pg.click("#doneBtn")
        cdp = await ctx.new_cdp_session(pg)

        async def touch(points_seq, hold_ms):
            """points_seq: list of (x,y) – first is start, then moves, last is where finger lifts."""
            x0, y0 = points_seq[0]
            await cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x0, "y": y0, "id": 1}]})
            steps = points_seq[1:]
            per = hold_ms / (len(steps) + 1)
            for (x, y) in steps:
                await asyncio.sleep(per / 1000)
                await cdp.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": x, "y": y, "id": 1}]})
            await asyncio.sleep(per / 1000)
            await cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
            await asyncio.sleep(0.15)

        async def n():
            return await pg.evaluate("JSON.parse(localStorage.getItem('hct-counter-v1')).n")

        box = await pg.locator("#counter").bounding_box()
        cx, cy = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
        print(f"counter box: {round(box['width'])}x{round(box['height'])}")

        cases = [
            ("quick tap (80ms, no move)",            [(cx, cy)], 80),
            ("normal tap (150ms, 3px jitter)",       [(cx, cy), (cx + 2, cy + 2), (cx + 3, cy + 1)], 150),
            ("tap with finger roll (12px)",          [(cx, cy), (cx + 6, cy + 5), (cx + 9, cy + 8)], 140),
            ("tap with finger roll (18px)",          [(cx, cy), (cx + 8, cy + 9), (cx + 12, cy + 13)], 160),
            ("slow tap 450ms",                       [(cx, cy)], 450),
            ("slow tap 620ms",                       [(cx, cy)], 620),
            ("tap just outside text edge (+10px below box)", [(cx, box['y'] + box['height'] + 10)], 120),
            ("tap 2 quickly #1",                     [(cx, cy)], 70),
            ("tap 2 quickly #2",                     [(cx, cy)], 70),
        ]
        ok = 0
        for name, pts, ms in cases:
            before = await n()
            await touch(pts, ms)
            after = await n()
            good = after == before + 1
            ok += good
            print(("PASS " if good else "FAIL ") + f"{name}: {before} -> {after}")
        # long press should go back exactly one
        before = await n()
        await touch([(cx, cy)], 1000)
        after = await n()
        print(("PASS " if after == before - 1 else "FAIL ") + f"long press 1000ms (-1): {before} -> {after}")
        print("panel opened by mistake:", await pg.evaluate("document.body.classList.contains('edit')"))
        print("errors:", errs)
        print(f"{ok}/{len(cases)} taps registered")
        await b.close()

asyncio.run(main())
