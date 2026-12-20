import asyncio, json
from playwright.async_api import async_playwright

URL = "http://localhost:8765/index.html"
res = []
def check(name, cond, extra=""):
    res.append(bool(cond)); print(("PASS " if cond else "FAIL ") + name + (f"  {extra}" if extra != "" else ""))

async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome",
                                    args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"])
        ctx = await b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                                  is_mobile=True, has_touch=True, permissions=["camera"])
        pg = await ctx.new_page(); errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        await pg.goto(URL); await pg.wait_for_timeout(1500)

        # 状態を直接作る：ストップウォッチ10分経過、全5問、2問終了（4分・8分で終了）→ 平均4分
        await pg.evaluate("""() => {
          const s = JSON.parse(localStorage.getItem('hct-settings-v1'));
          s.timer.mode = 'stopwatch'; s.counter.total = 5; s.counter.etaFmt = 'left'; s.counter.eta = true;
          s.counter.paceMode = 'auto'; s.ui.seenHint = true;
          localStorage.setItem('hct-settings-v1', JSON.stringify(s));
          localStorage.setItem('hct-timer-v1', JSON.stringify({running:true, startAt: Date.now()-600000, acc:0}));
          localStorage.setItem('hct-counter-v1', JSON.stringify({n:3, marks:[240000, 480000], doneAt:0}));
        }""")
        await pg.reload(); await pg.wait_for_timeout(1500)
        sub = await pg.text_content("#counterSub")
        # 残り3問（今の問題含む）、今の問題に2分使用 → 4*2 + (4-2) = 10分
        check("auto pace: あと 10分", sub == "あと 10分", sub)

        await pg.evaluate("""() => { const s=JSON.parse(localStorage.getItem('hct-settings-v1')); s.counter.etaFmt='eta';
          localStorage.setItem('hct-settings-v1', JSON.stringify(s)); }""")
        await pg.reload(); await pg.wait_for_timeout(1200)
        sub = await pg.text_content("#counterSub")
        exp = await pg.evaluate("(() => { const d=new Date(Date.now()+600000); return '終了予定 '+d.getHours()+':'+String(d.getMinutes()).padStart(2,'0'); })()")
        exp2 = await pg.evaluate("(() => { const d=new Date(Date.now()+540000); return '終了予定 '+d.getHours()+':'+String(d.getMinutes()).padStart(2,'0'); })()")
        check("eta format shows clock time ~10min ahead", sub in (exp, exp2) or sub.startswith("終了予定 翌"), (sub, exp))

        # 実際に +1 すると、その時点の作業時間が記録される（約10分）→ 3問で10分 → 平均3分20秒
        await pg.tap("#counter")
        c = await pg.evaluate("JSON.parse(localStorage.getItem('hct-counter-v1'))")
        check("+1 records work time", c["n"] == 4 and len(c["marks"]) == 3 and 599000 < c["marks"][2] < 605000, c)
        await pg.evaluate("""() => { const s=JSON.parse(localStorage.getItem('hct-settings-v1')); s.counter.etaFmt='both';
          localStorage.setItem('hct-settings-v1', JSON.stringify(s)); }""")
        await pg.reload(); await pg.wait_for_timeout(1200)
        sub = await pg.text_content("#counterSub")
        # 残り2問、平均約3分20秒、今の問題は0分 → 約6分40秒 → 切り上げ7分
        check("both format: （あと7分）", sub.endswith("（あと7分）") and sub.startswith("終了予定 "), sub)

        # 長押しで−1 → marks も1つ戻る
        cb = await pg.locator("#counter").bounding_box()
        await pg.mouse.move(cb["x"] + cb["width"]/2, cb["y"] + cb["height"]/2)
        await pg.mouse.down(); await pg.wait_for_timeout(900); await pg.mouse.up()
        c = await pg.evaluate("JSON.parse(localStorage.getItem('hct-counter-v1'))")
        check("-1 drops last mark", c["n"] == 3 and len(c["marks"]) == 2, c)

        # 固定ペース：1問5分、残り3問、今の問題に10-8=2分 → 5*2+3 = 13分
        await pg.evaluate("""() => { const s=JSON.parse(localStorage.getItem('hct-settings-v1')); s.counter.etaFmt='left';
          s.counter.paceMode='fixed'; s.counter.paceMin=5; localStorage.setItem('hct-settings-v1', JSON.stringify(s)); }""")
        await pg.reload(); await pg.wait_for_timeout(1200)
        sub = await pg.text_content("#counterSub")
        check("fixed pace: あと 13分", sub == "あと 13分", sub)

        # 最初の1問前（auto）→ 目安5分×5問 = 25分、タイマー未開始
        await pg.evaluate("""() => { const s=JSON.parse(localStorage.getItem('hct-settings-v1')); s.counter.paceMode='auto';
          localStorage.setItem('hct-settings-v1', JSON.stringify(s));
          localStorage.setItem('hct-timer-v1', JSON.stringify({running:false,startAt:0,acc:0}));
          localStorage.setItem('hct-counter-v1', JSON.stringify({n:1, marks:[], doneAt:0})); }""")
        await pg.reload(); await pg.wait_for_timeout(1200)
        sub = await pg.text_content("#counterSub")
        check("before first problem uses fallback: あと 25分", sub == "あと 25分", sub)

        # 1時間超えの表示
        await pg.evaluate("""() => { const s=JSON.parse(localStorage.getItem('hct-settings-v1')); s.counter.total=20; s.counter.paceMin=4;
          localStorage.setItem('hct-settings-v1', JSON.stringify(s)); }""")
        await pg.reload(); await pg.wait_for_timeout(1200)
        sub = await pg.text_content("#counterSub")
        check("long duration: あと 1時間20分", sub == "あと 1時間20分", sub)

        # 全問終了 → 終了 HH:MM
        await pg.evaluate("""() => { const s=JSON.parse(localStorage.getItem('hct-settings-v1')); s.counter.total=2;
          localStorage.setItem('hct-settings-v1', JSON.stringify(s)); }""")
        await pg.reload(); await pg.wait_for_timeout(1000)
        await pg.tap("#counter"); await pg.tap("#counter")
        sub = await pg.text_content("#counterSub"); main_ = await pg.text_content("#counterText")
        check("done shows 終了 time", main_ == "全2問 完了！" and sub.startswith("終了 "), (main_, sub))

        # 画面の見た目（設定パネル：問題数タブ）
        await pg.evaluate("""() => { const s=JSON.parse(localStorage.getItem('hct-settings-v1')); s.counter.total=20; s.counter.etaFmt='both';
          localStorage.setItem('hct-settings-v1', JSON.stringify(s));
          localStorage.setItem('hct-timer-v1', JSON.stringify({running:true, startAt: Date.now()-1500000, acc:0}));
          localStorage.setItem('hct-counter-v1', JSON.stringify({n:6, marks:[300000,560000,900000,1150000,1400000], doneAt:0})); }""")
        await pg.reload(); await pg.wait_for_timeout(2500)
        await pg.screenshot(path="dev/tests/shots/07-eta-live.png")
        await pg.mouse.move(100, 600); await pg.mouse.down(); await pg.wait_for_timeout(900); await pg.mouse.up()
        await pg.click(".tab[data-pane=p-count]")
        await pg.evaluate("document.getElementById('chkEta').scrollIntoView({block:'start'})")
        await pg.wait_for_timeout(700)
        await pg.screenshot(path="dev/tests/shots/08-eta-panel.png")
        info = await pg.text_content("#paceInfo")
        check("panel shows average pace", info.startswith("今の平均ペース：1問 4分40秒（5問終了）"), info)

        check("no page errors", not errs, errs)
        await b.close()
    print(f"\n{sum(res)}/{len(res)} passed")
asyncio.run(main())
