import asyncio, sys
from playwright.async_api import async_playwright

URL = "http://localhost:8765/index.html"
SHOTS = "dev/tests/shots"
results = []
def check(name, cond, extra=""):
    results.append((name, bool(cond), extra))
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(extra)) if extra else ""))

VISIBLE = "[...document.querySelectorAll('[data-guide]')].filter(e => !e.classList.contains('hidden')).length"

async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=[
            "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"])
        ctx = await b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                                  is_mobile=True, has_touch=True, permissions=["camera"])
        pg = await ctx.new_page()
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        await pg.goto(URL); await pg.wait_for_timeout(2000)

        total = await pg.evaluate("document.querySelectorAll('[data-guide]').length")
        check("guides found", total >= 10, total)
        check("all guides visible at first", await pg.evaluate(VISIBLE) == total)

        await pg.click(".tab[data-pane=p-count]"); await pg.wait_for_timeout(300)
        check("pace-first message shown before 1st problem", await pg.is_visible("#paceFirst"))
        check("pace info empty before 1st problem", (await pg.text_content("#paceInfo")) == "")

        # 1つだけ×で消す（「使い方」の「位置は画面に対する割合…」）
        await pg.click(".tab[data-pane=p-help]"); await pg.wait_for_timeout(200)
        await pg.screenshot(path=f"{SHOTS}/g1-help-before.png")
        await pg.tap("li[data-guide=tip-pos] .gx"); await pg.wait_for_timeout(500)
        check("tip-pos hidden", await pg.evaluate("document.querySelector('[data-guide=tip-pos]').classList.contains('hidden')"))
        check("other tips still visible", await pg.evaluate("!document.querySelector('[data-guide=tip-lock]').classList.contains('hidden')"))
        check("tap on x did not close panel", await pg.evaluate("document.body.classList.contains('edit')"))
        info = await pg.text_content("#wipeInfo")
        check("count updated", info == f"ガイド {total-1}件", info)
        check("undo button shown", await pg.is_visible("#unwipeBtn"))

        # 開き直しても消えたまま
        await pg.reload(); await pg.wait_for_timeout(1500)
        check("hidden persists after reload", await pg.evaluate("document.querySelector('[data-guide=tip-pos]').classList.contains('hidden')"))

        # 証拠隠滅でまとめて消す
        await pg.evaluate("document.body.classList.contains('edit') || document.getElementById('gear').click()")
        await pg.wait_for_timeout(200)
        await pg.click(".tab[data-pane=p-help]")
        await pg.tap("#wipeBtn"); await pg.wait_for_timeout(1500)
        check("all guides hidden", await pg.evaluate(VISIBLE) == 0, await pg.evaluate(VISIBLE))
        check("tips heading hidden", await pg.evaluate("document.querySelector('[data-guide-head=tipsList]').classList.contains('hidden')"))
        check("steps heading hidden", await pg.evaluate("document.querySelector('[data-guide-head=stepsList]').classList.contains('hidden')"))
        check("settings in help still shown", await pg.is_visible("#chkHideGear"))
        check("wipe button disabled", await pg.evaluate("document.getElementById('wipeBtn').disabled"))
        await pg.screenshot(path=f"{SHOTS}/g2-help-after.png")
        await pg.click(".tab[data-pane=p-count]"); await pg.wait_for_timeout(200)
        check("count pane note gone", not await pg.is_visible("[data-guide=eta]"))
        check("pace-first message gone", not await pg.is_visible("#paceFirst"))
        await pg.click(".tab[data-pane=p-style]"); await pg.wait_for_timeout(200)
        lbl = await pg.evaluate("document.querySelector('#posGrid').parentElement.firstChild.textContent.trim()")
        check("inline guide gone, label kept", not await pg.is_visible("[data-guide=pos-drag]") and lbl == "位置", lbl)
        # 配信画面のガイド（説明・ノート・ラベル内の補足）も消える
        for g in ["live-note", "notes", "livepass-who", "nsound-mic", "gsnd", "standalone", "room", "room-manual", "room-pass", "post-own", "hidegear"]:
            check(f"live guide {g} hidden", await pg.evaluate(f"document.querySelector('[data-guide={g}]').classList.contains('hidden')"))

        # 配信画面と使い方に、消えない説明文（決まった文の .note）が残っていない。状態を出す欄は空で始まる
        left = await pg.evaluate("[...document.querySelectorAll('#panel .note:not([data-guide])')].filter(e => !e.id).map(e => e.textContent).filter(t => !t.startsWith('まだ'))")
        check("no untagged explanations left in the panel", left == [], left)
        # あとから増えたガイドも、開き直したときに出ない
        await pg.evaluate("(() => { const k = 'hct-settings-v1', s = JSON.parse(localStorage.getItem(k)); s.ui.hiddenGuides = s.ui.hiddenGuides.filter(g => g !== 'gsnd'); localStorage.setItem(k, JSON.stringify(s)); })()")
        await pg.reload(); await pg.wait_for_timeout(1500)
        check("guides added later stay hidden after a wipe", await pg.evaluate(VISIBLE) == 0, await pg.evaluate(VISIBLE))
        await pg.evaluate("document.body.classList.contains('edit') || document.getElementById('gear').click()"); await pg.wait_for_timeout(300)

        # 元に戻す
        await pg.click(".tab[data-pane=p-help]")
        await pg.tap("#unwipeBtn"); await pg.wait_for_timeout(300)
        check("undo restores all", await pg.evaluate(VISIBLE) == total)
        check("undo button hidden again", not await pg.is_visible("#unwipeBtn"))

        check("no page errors", not errors, errors)
        await b.close()
    ok = sum(1 for r in results if r[1])
    print(f"{ok}/{len(results)} passed")
    sys.exit(0 if ok == len(results) else 1)

asyncio.run(main())
