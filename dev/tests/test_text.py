"""テキストボックス：追加・入力（複数行）・大きさ・色・背景・ドラッグ・保存・削除と、配信中の動き"""
import asyncio, sys
from playwright.async_api import async_playwright

URL = "http://localhost:8765/index.html"
SHOTS = "dev/tests/shots"
results = []
def check(name, cond, extra=""):
    results.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(extra)) if extra else ""))

async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=[
            "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"])
        ctx = await b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                                  is_mobile=True, has_touch=True, permissions=["camera"])
        pg = await ctx.new_page(); errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        await pg.goto(URL); await pg.wait_for_timeout(1800)

        # タブが7つとも横に収まっている
        tabs = await pg.evaluate("""[...document.querySelectorAll('.tab')].map(t => { const r = t.getBoundingClientRect();
            return [t.textContent, r.left, r.right, t.scrollWidth <= t.clientWidth + 1]; })""")
        check("7 tabs", len(tabs) == 7, [t[0] for t in tabs])
        check("tabs fit on screen", all(t[1] >= 0 and t[2] <= 390 and t[3] for t in tabs), tabs)
        await pg.screenshot(path=f"{SHOTS}/t0-tabs.png", clip={"x": 0, "y": 440, "width": 390, "height": 120})

        await pg.click(".tab[data-pane=p-text]"); await pg.wait_for_timeout(200)
        check("empty message", "まだ文字はありません" in await pg.text_content("#textList"))
        await pg.click("#textAdd"); await pg.wait_for_timeout(200)
        check("one text box on stage", await pg.evaluate("document.querySelectorAll('#texts .textov').length") == 1)
        check("textarea focused", await pg.evaluate("document.activeElement.tagName") == "TEXTAREA")
        await pg.keyboard.type("今日の目標"); await pg.keyboard.press("Enter"); await pg.keyboard.type("数学 20問")
        ov = "#texts .textov:first-child"
        txt = await pg.text_content(ov)
        check("text shown on stage (2 lines)", txt == "今日の目標\n数学 20問", repr(txt))
        h1 = (await pg.locator(ov).bounding_box())["height"]

        # 大きさ・色・背景
        await pg.evaluate("""() => { const r = document.querySelector('#textList [data-k=size]'); r.value = 12; r.dispatchEvent(new Event('input')); }""")
        h2 = (await pg.locator(ov).bounding_box())["height"]
        check("size bigger", h2 > h1 * 1.5, f"{h1:.0f} -> {h2:.0f}")
        await pg.evaluate("""() => { const c = document.querySelector('#textList [data-k=color]'); c.value = '#ffdd00'; c.dispatchEvent(new Event('input')); }""")
        check("color applied", await pg.evaluate(f"getComputedStyle(document.querySelector('{ov}')).color") == "rgb(255, 221, 0)")
        bg_on = await pg.evaluate(f"getComputedStyle(document.querySelector('{ov}')).backgroundColor")
        await pg.click("#textList [data-k=bg]")
        bg_off = await pg.evaluate(f"getComputedStyle(document.querySelector('{ov}')).backgroundColor")
        check("background toggles", bg_on != "rgba(0, 0, 0, 0)" and bg_off == "rgba(0, 0, 0, 0)", f"{bg_on} / {bg_off}")
        await pg.click("#textList [data-k=bg]")
        font = await pg.evaluate(f"getComputedStyle(document.querySelector('{ov}')).fontFamily")
        check("japanese font used", font.startswith('"Noto Sans JP"'), font)

        # ドラッグで動かす
        bx = await pg.locator(ov).bounding_box(); cx, cy = bx["x"] + bx["width"]/2, bx["y"] + bx["height"]/2
        await pg.mouse.move(cx, cy); await pg.mouse.down()
        for i in range(1, 11): await pg.mouse.move(cx, cy - 25 * i)
        await pg.mouse.up(); await pg.wait_for_timeout(200)
        y = await pg.evaluate("JSON.parse(localStorage.getItem('hct-settings-v1')).texts[0].y")
        check("drag moved it up", y < 45, y)
        await pg.screenshot(path=f"{SHOTS}/t1-edit.png")
        # 中央へ（タイマーや問題数と重ならない場所で、配信中の長押しを確かめるため）
        await pg.click("#textList [data-a=center]")
        check("center button", await pg.evaluate("JSON.parse(localStorage.getItem('hct-settings-v1')).texts[0].y") == 50)

        # 2つ目（空のまま）を追加 → 配信中は出さない
        await pg.click("#textAdd"); await pg.wait_for_timeout(200)
        check("two text boxes", await pg.evaluate("document.querySelectorAll('#texts .textov').length") == 2)

        # 開き直しても残る
        await pg.reload(); await pg.wait_for_timeout(1500)
        check("persists after reload", await pg.text_content(ov) == "今日の目標\n数学 20問")
        check("style persists", await pg.evaluate(f"getComputedStyle(document.querySelector('{ov}')).color") == "rgb(255, 221, 0)")

        # 配信中：表示はされるが触っても反応しない（長押しで設定が開く）、空のものは出ない
        if await pg.evaluate("document.body.classList.contains('edit')"):
            await pg.click("#doneBtn"); await pg.wait_for_timeout(400)
        check("shown in broadcast", await pg.is_visible(ov))
        check("empty one hidden in broadcast", not await pg.is_visible("#texts .textov.empty"))
        check("not tappable in broadcast", await pg.evaluate(f"getComputedStyle(document.querySelector('{ov}')).pointerEvents") == "none")
        await pg.screenshot(path=f"{SHOTS}/t2-live.png")
        bx = await pg.locator(ov).bounding_box(); cx, cy = bx["x"] + bx["width"]/2, bx["y"] + bx["height"]/2
        await pg.mouse.move(cx, cy); await pg.mouse.down(); await pg.wait_for_timeout(900); await pg.mouse.up()
        check("long press on text opens settings", await pg.evaluate("document.body.classList.contains('edit')"))

        # 削除
        await pg.click(".tab[data-pane=p-text]"); await pg.wait_for_timeout(200)
        await pg.click("#textList .textrow:nth-child(2) [data-a=del]")
        await pg.click("#textList [data-a=del]")
        check("deleted", await pg.evaluate("document.querySelectorAll('#texts .textov').length") == 0
              and await pg.evaluate("JSON.parse(localStorage.getItem('hct-settings-v1')).texts.length") == 0)

        check("no page errors", not errs, errs)
        await b.close()
    print(f"{sum(results)}/{len(results)} passed")
    sys.exit(0 if all(results) else 1)

asyncio.run(main())
